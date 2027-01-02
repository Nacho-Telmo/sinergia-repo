#!/usr/bin/python3
"""Sinergia Guard — local, on-demand antivirus interface for Linux Mint."""
import datetime as dt
import base64
import collections
import hashlib
import ipaddress
import time
import urllib.error
import urllib.parse
import urllib.request
import getpass
import json
import os
from pathlib import Path
import queue
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import uuid
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

VERSION = "1.1.0 (Arch)"
CLAM = "/usr/bin/clamscan"
SYSTEMCTL = "/usr/bin/systemctl"
PKEXEC = "/usr/bin/pkexec"
UFW = "/usr/bin/ufw"
HOME = Path.home()
DATA = Path(os.environ.get("XDG_DATA_HOME", str(HOME / ".local/share"))) / "sinergia-guard"
VAULT = DATA / "cuarentena"
HISTORY = DATA / "historial.json"
BG, SURFACE, WHITE = "#f0f4f6", "#ffffff", "#ffffff"
NAVY, INK, MUTED, LINE = "#142b35", "#15343c", "#537078", "#dbe6e8"
TEAL, TEAL_DARK, PALE = "#137d70", "#0b6559", "#e6f5f1"
RED, AMBER = "#b33939", "#966015"

def now():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")

def private_dir(path):
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise RuntimeError("La carpeta privada no es segura: " + str(path))
    path.chmod(0o700)

def save_json(path, data):
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def load_json(path, default):
    try:
        with path.open(encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default

def cmd_output(args, timeout=30):
    proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors="replace", timeout=timeout, check=False)
    return proc.returncode, proc.stdout.strip()

def under(path, base):
    try:
        path.relative_to(base)
        return True
    except ValueError:
        return False

def scan_args(targets):
    return [CLAM, "--recursive=yes", "--infected", "--stdout", "--cross-fs=no",
            "--follow-dir-symlinks=0", "--follow-file-symlinks=0",
            "--exclude-dir=^" + re.escape(str(VAULT.resolve())) + "($|/)",
            *[str(Path(p).absolute()) for p in targets]]

def parse_detection(line, targets):
    if not line.endswith(" FOUND") or ": " not in line:
        return None
    name, sig = line[:-6].rsplit(": ", 1)
    p = Path(name)
    if not p.is_absolute() or not sig:
        return None
    try:
        resolved = p.resolve(strict=True)
        if resolved != p or under(resolved, VAULT.resolve()):
            return None
        if not resolved.is_file():
            return None
        for target in targets:
            if resolved == target or (target.is_dir() and under(resolved, target)):
                return (str(resolved), sig)
    except (OSError, RuntimeError):
        pass
    return None

def file_stamp(s):
    return (s.st_dev, s.st_ino, s.st_uid, s.st_size, s.st_mtime_ns, s.st_ctime_ns)

def regular_source(path):
    if path.resolve(strict=True) != path or under(path, VAULT.resolve()):
        raise RuntimeError("No se permiten enlaces simbólicos ni archivos de cuarentena.")
    s = path.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_uid != os.getuid() or s.st_nlink != 1:
        raise RuntimeError("Solo se permiten archivos normales de tu propiedad, sin enlaces adicionales.")
    return s

def quarantine_file(path, signature, verifier=None):
    """Recheck a selected file; safely store a private copy before removing it."""
    path = Path(path)
    before = regular_source(path)
    if verifier is None:
        verifier = lambda p: cmd_output([CLAM, "--infected", "--no-summary", "--stdout",
                                         "--follow-file-symlinks=0", str(p)], timeout=300)[0]
    if verifier(path) != 1:
        raise RuntimeError("ClamAV no confirmó la amenaza al volver a analizar. No se movió el archivo.")
    if file_stamp(regular_source(path)) != file_stamp(before):
        raise RuntimeError("El archivo cambió durante la comprobación. No se movió.")
    private_dir(VAULT)
    ident = uuid.uuid4().hex
    folder = VAULT / ident
    folder.mkdir(mode=0o700)
    payload = folder / "payload.bin"
    info = {"id": ident, "original": str(path), "signature": signature, "date": now(),
            "size": before.st_size}
    copied = False
    removed = False
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            if file_stamp(os.fstat(source.fileno())) != file_stamp(before):
                raise RuntimeError("El archivo cambió antes de copiarse.")
            out = os.open(payload, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(out, "wb") as dest:
                shutil.copyfileobj(source, dest, 1024 * 1024)
                dest.flush()
                os.fsync(dest.fileno())
            if file_stamp(os.fstat(source.fileno())) != file_stamp(before):
                raise RuntimeError("El archivo cambió durante la copia.")
        copied = True
        save_json(folder / "info.json", info)
        if file_stamp(regular_source(path)) != file_stamp(before):
            raise RuntimeError("El archivo cambió. Se conservó el original.")
        os.unlink(path)
        removed = True
        return info
    except Exception:
        if not removed:
            shutil.rmtree(folder, ignore_errors=True)
        elif copied:
            # Keep the only copy.
            pass
        raise

def vault_items():
    results = []
    for folder in VAULT.iterdir():
        if folder.is_symlink() or not folder.is_dir() or not re.fullmatch(r"[0-9a-f]{32}", folder.name):
            continue
        info = load_json(folder / "info.json", {})
        if isinstance(info, dict) and info.get("id") == folder.name and (folder / "payload.bin").is_file():
            results.append(info)
    return sorted(results, key=lambda x: x.get("date", ""), reverse=True)

def restore_file(ident, destination):
    if not re.fullmatch(r"[0-9a-f]{32}", ident):
        raise RuntimeError("Identificador inválido.")
    folder = VAULT / ident
    if folder.is_symlink() or not folder.is_dir():
        raise RuntimeError("Entrada de cuarentena inválida.")
    src = folder / "payload.bin"
    dst = Path(destination)
    if not dst.is_absolute() or under(dst.resolve(), VAULT.resolve()):
        raise RuntimeError("Destino inválido.")
    # Never overwrite, and do not restore executable permissions.
    fd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    created = False
    try:
        with os.fdopen(fd, "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise RuntimeError("Archivo en cuarentena inválido.")
            out = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            created = True
            with os.fdopen(out, "wb") as dest:
                shutil.copyfileobj(source, dest, 1024 * 1024)
                dest.flush()
                os.fsync(dest.fileno())
    except Exception:
        if created:
            try: dst.unlink()
            except OSError: pass
        raise
    # Destination exists in full before removing the quarantined copy.
    try:
        shutil.rmtree(folder)
    except OSError:
        return False
    return True

def user_dirs():
    dirs = []
    for category, names in [("DOWNLOAD", ["Descargas", "Downloads"]),
                            ("DOCUMENTS", ["Documentos", "Documents"]),
                            ("DESKTOP", ["Escritorio", "Desktop"])]:
        candidate = None
        try:
            code, val = cmd_output(["/usr/bin/xdg-user-dir", category], 3)
            p = Path(val)
            if code == 0 and p.is_dir() and p != HOME:
                candidate = p
        except (OSError, subprocess.SubprocessError):
            pass
        if not candidate:
            candidate = next((HOME / n for n in names if (HOME / n).is_dir()), None)
        if candidate and candidate not in dirs:
            dirs.append(candidate)
    return dirs

# VirusTotal is deliberately independent of local antivirus scanning.
VT_BASE = "https://www.virustotal.com/api/v3"
VT_MAX_FILE = 32_000_000
VT_MAX_RESPONSE = 12_000_000

class VTError(RuntimeError):
    pass

class VTNotFound(VTError):
    pass

class VTNoRedirect(urllib.request.HTTPRedirectHandler):
    """Do not forward the API key to a redirected hostname."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def vt_validate_key(key):
    key = key.strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", key):
        raise VTError("Ingresá tu clave API de VirusTotal (sin espacios).")
    return key

def vt_public_ip(value):
    try:
        addr = ipaddress.ip_address(value)
    except ValueError:
        raise VTError("Ingresá una dirección IP válida, sin puerto.")
    if not addr.is_global or addr.is_multicast or addr.is_unspecified:
        raise VTError("Por privacidad, solo se permiten direcciones IP públicas.")
    return str(addr)

def vt_domain(value):
    host = value.strip().rstrip(".").lower()
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        raise VTError("Dominio inválido.")
    if len(host) > 253 or "." not in host or not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
        for part in host.split(".")
    ):
        raise VTError("Ingresá un dominio público, sin http:// ni rutas.")
    if host.split(".")[-1] in {"local", "localhost", "lan", "internal", "home", "test", "invalid", "example", "onion", "corp"}:
        raise VTError("No se permiten nombres de redes privadas o especiales.")
    if not re.search("[a-z]", host.split(".")[-1]):
        raise VTError("Usá la opción IP para direcciones numéricas.")
    return host

def vt_url(value):
    # URLs can contain tokens and identifiers; keep queries and fragments out.
    if len(value) > 2048 or any(c.isspace() or ord(c) < 32 for c in value) or "?" in value or "#" in value or "\\" in value:
        raise VTError("Usá una URL pública sin espacios, parámetros ni fragmentos.")
    try:
        parsed = urllib.parse.urlsplit(value)
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        raise VTError("URL inválida.")
    if parsed.scheme.lower() not in {"http", "https"} or not host or parsed.username is not None or parsed.password is not None:
        raise VTError("Ingresá una URL http:// o https:// sin credenciales.")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        vt_domain(host)
    else:
        vt_public_ip(host)
    if port is not None and port not in (80, 443):
        raise VTError("Por privacidad solo se permiten los puertos web estándar.")
    return value

def vt_hash(value):
    value = value.strip().lower()
    if not re.fullmatch(r"[a-f0-9]{64}", value):
        raise VTError("El SHA-256 debe tener 64 caracteres hexadecimales.")
    return value

def vt_read_file(name, upload=False, expected_stamp=None):
    """Hash a regular, non-symlink file; optionally read a bounded sample."""
    p = Path(name).absolute()
    if p.resolve(strict=True) != p or under(p, VAULT.resolve()):
        raise VTError("No se permiten enlaces simbólicos ni archivos en cuarentena.")
    before = p.lstat()
    if expected_stamp is not None and file_stamp(before) != expected_stamp:
        raise VTError("El archivo cambió después de la confirmación. Volvé a seleccionarlo.")
    if not stat.S_ISREG(before.st_mode):
        raise VTError("Elegí un archivo normal.")
    if upload and before.st_size > VT_MAX_FILE:
        raise VTError("Esta versión solo permite subir archivos de hasta 32 MB.")
    digest = hashlib.sha256()
    data = bytearray() if upload else None
    fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if file_stamp(os.fstat(stream.fileno())) != file_stamp(before):
            raise VTError("El archivo cambió antes de ser leído.")
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
            if data is not None:
                data.extend(block)
                if len(data) > VT_MAX_FILE:
                    raise VTError("El archivo excede el límite de 32 MB.")
        if file_stamp(os.fstat(stream.fileno())) != file_stamp(before):
            raise VTError("El archivo cambió durante la lectura; no se envió.")
    return digest.hexdigest(), bytes(data) if data is not None else None

def vt_endpoint(kind, value):
    value = value.strip()
    if kind == "SHA-256":
        return "/files/" + vt_hash(value)
    if kind == "URL":
        encoded = base64.urlsafe_b64encode(vt_url(value).encode("utf-8")).decode("ascii").rstrip("=")
        return "/urls/" + encoded
    if kind == "Dominio":
        return "/domains/" + vt_domain(value)
    if kind == "IP pública":
        return "/ip_addresses/" + urllib.parse.quote(vt_public_ip(value), safe="")
    raise VTError("Tipo de consulta desconocido.")

def vt_report(data):
    obj = data.get("data", {})
    if not isinstance(obj, dict):
        raise VTError("Respuesta no reconocida de VirusTotal.")
    attrs = obj.get("attributes", {})
    if not isinstance(attrs, dict):
        raise VTError("Respuesta no reconocida de VirusTotal.")
    status = str(attrs.get("status", ""))
    stats = attrs.get("last_analysis_stats", attrs.get("stats", {}))
    results = attrs.get("last_analysis_results", attrs.get("results", {}))
    if not isinstance(stats, dict):
        stats = {}
    if not isinstance(results, dict):
        results = {}
    def count(key):
        v = stats.get(key)
        return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0
    malicious, suspicious = count("malicious"), count("suspicious")
    undetected, harmless = count("undetected"), count("harmless")
    total = sum(v for v in stats.values() if isinstance(v, int) and not isinstance(v, bool) and v >= 0)
    has_result = bool(stats) and status not in ("queued", "in-progress")
    if status in ("queued", "in-progress"):
        headline = "Análisis pendiente · consultá más tarde"
    elif not has_result:
        headline = "Sin estadísticas de análisis disponibles"
    elif malicious or suspicious:
        headline = f"Detecciones: {malicious} maliciosas · {suspicious} sospechosas"
    else:
        headline = "Sin detecciones maliciosas o sospechosas en este informe"
    rows = [
        f"Estado: {status or 'informe disponible'}",
        f"Maliciosas: {malicious}  |  Sospechosas: {suspicious}",
        f"Sin detección: {undetected}  |  Inofensivas según el motor: {harmless}",
        f"Total de resultados: {total}" if has_result else "Resultados aún incompletos o no disponibles.",
    ]
    stamp = attrs.get("last_analysis_date", attrs.get("date"))
    if isinstance(stamp, (int, float)):
        try:
            rows.append("Fecha del informe: " + dt.datetime.fromtimestamp(stamp).astimezone().strftime("%d/%m/%Y %H:%M"))
        except (OverflowError, OSError, ValueError):
            pass
    extras = {k: stats[k] for k in ("timeout", "confirmed-timeout", "failure", "type-unsupported") if isinstance(stats.get(k), int) and stats[k]}
    if extras:
        rows.append("Otros resultados: " + ", ".join(f"{k}: {v}" for k, v in extras.items()))
    if results:
        rows.append("\nRESULTADOS POR MOTOR")
        for key, val in sorted(results.items(), key=lambda item: (str(item[1].get("category", "")) not in ("malicious", "suspicious") if isinstance(item[1], dict) else True, str(item[0]).lower()))[:250]:
            if not isinstance(val, dict):
                continue
            name = str(val.get("engine_name", key))[:100]
            category = str(val.get("category", ""))[:100]
            result = str(val.get("result") or "")[:300]
            rows.append(f"{name}: {category}" + (f" — {result}" if result else ""))
    rows.append("\nUna ausencia de detecciones no garantiza que el elemento sea seguro.")
    return {"headline": headline, "report": "\n".join(rows), "counts": (malicious, suspicious, undetected, total) if has_result else None}

class VTClient:
    def __init__(self):
        self.calls = collections.deque()
        self.lock = threading.Lock()
        self.opener = urllib.request.build_opener(VTNoRedirect())

    def request(self, key, endpoint, method="GET", body=None, content_type=None):
        key = vt_validate_key(key)
        if not re.fullmatch(r"/(?:files(?:/[a-f0-9]{64})?|urls(?:/[A-Za-z0-9_-]+)?|domains/[a-z0-9.-]+|ip_addresses/[A-Za-z0-9.%]+|analyses/[A-Za-z0-9_=-]+)", endpoint):
            raise VTError("Ruta de API inválida.")
        with self.lock:
            timestamp = time.monotonic()
            while self.calls and timestamp - self.calls[0] >= 60:
                self.calls.popleft()
            if len(self.calls) >= 4:
                raise VTError("Límite local de 4 consultas por minuto. Esperá un momento.")
            self.calls.append(timestamp)
        headers = {"x-apikey": key, "Accept": "application/json", "User-Agent": "SinergiaGuard/1.1"}
        if content_type:
            headers["Content-Type"] = content_type
        req = urllib.request.Request(VT_BASE + endpoint, data=body, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=50) as response:
                raw = response.read(VT_MAX_RESPONSE + 1)
            if len(raw) > VT_MAX_RESPONSE:
                raise VTError("El informe es demasiado grande.")
            value = json.loads(raw)
            if not isinstance(value, dict) or not isinstance(value.get("data"), dict):
                raise VTError("VirusTotal devolvió una respuesta no reconocida.")
            return value
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise VTNotFound("No hay informe disponible en VirusTotal.")
            if exc.code in (401, 403):
                raise VTError("Clave API inválida o sin permiso para esta operación.")
            if exc.code == 429:
                raise VTError("Cuota de VirusTotal agotada. Esperá antes de consultar nuevamente.")
            raise VTError(f"VirusTotal respondió con error HTTP {exc.code}.")
        except (urllib.error.URLError, TimeoutError, OSError):
            raise VTError("No se pudo conectar de forma segura con VirusTotal. Revisá Internet.")
        except (ValueError, UnicodeError):
            raise VTError("VirusTotal devolvió datos que no se pudieron interpretar.")

    def lookup(self, key, kind, value):
        if kind == "Archivo":
            value, _ = vt_read_file(value)
            kind = "SHA-256"
        endpoint = vt_endpoint(kind, value)
        try:
            report = vt_report(self.request(key, endpoint))
        except VTNotFound:
            report = {"headline": "Sin informe disponible", "report": "No se encontró un informe para el elemento. Esto no indica que sea seguro.", "counts": None}
        if kind == "SHA-256":
            report["report"] = "SHA-256 local: " + value + "\n\n" + report["report"]
        return report

    def submit(self, key, kind, value, expected_stamp=None):
        if kind == "Archivo":
            digest, payload = vt_read_file(value, upload=True, expected_stamp=expected_stamp)
            boundary = "SinergiaGuard-" + uuid.uuid4().hex
            # Do not send the original filename, which may contain personal data.
            body = (("--" + boundary + "\r\nContent-Disposition: form-data; name=\"file\"; filename=\"sample.bin\"\r\nContent-Type: application/octet-stream\r\n\r\n").encode("ascii")
                    + payload + ("\r\n--" + boundary + "--\r\n").encode("ascii"))
            data = self.request(key, "/files", method="POST", body=body, content_type="multipart/form-data; boundary=" + boundary)
            note = "SHA-256: " + digest
        elif kind == "URL":
            body = urllib.parse.urlencode({"url": vt_url(value)}).encode("ascii")
            data = self.request(key, "/urls", method="POST", body=body, content_type="application/x-www-form-urlencoded")
            note = "URL enviada a análisis."
        else:
            raise VTError("Solo pueden enviarse archivos o URLs.")
        ident = data["data"].get("id")
        if not isinstance(ident, str) or not re.fullmatch(r"[A-Za-z0-9_=-]{1,512}", ident):
            raise VTError("La solicitud fue aceptada pero no se recibió un identificador válido.")
        return {"headline": "Solicitud de análisis enviada", "report": note + "\n\nUsá «Consultar análisis» más tarde para obtener el resultado.", "counts": None, "analysis_id": ident}

    def analysis(self, key, ident):
        if not re.fullmatch(r"[A-Za-z0-9_=-]{1,512}", ident):
            raise VTError("Identificador de análisis inválido.")
        report = vt_report(self.request(key, "/analyses/" + ident))
        report["analysis_id"] = ident
        return report


class Guard(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Sinergia Guard")
        self.geometry("1080x720")
        try:
            _icon_path = Path(__file__).resolve().parent / "logo.png"
            if not _icon_path.exists():
                _icon_path = Path("/usr/share/sinergia-guard/logo.png")
            if _icon_path.exists():
                self._icon_img = tk.PhotoImage(file=str(_icon_path))
                self.iconphoto(True, self._icon_img)
        except Exception:
            pass
        self.minsize(900, 650)
        self.configure(bg=BG)
        private_dir(DATA)
        private_dir(VAULT)
        self.events = queue.Queue()
        self.history = load_json(HISTORY, [])
        if not isinstance(self.history, list):
            self.history = []
        self.detections = {}
        self.qitems = {}
        self.reports = {}
        self.nav = {}
        self.busy = False
        self.scanning = False
        self.proc = None
        self.cancel = threading.Event()
        self.log_lines = []
        self.scan_targets = []
        self.scan_title = ""
        self.scan_time = ""
        self.status = tk.StringVar(value="Listo para analizar")
        self.engine = tk.StringVar(value="Comprobando motor…")
        self.updater = tk.StringVar(value="Comprobando actualización…")
        self.last_scan = tk.StringVar(value="Sin análisis registrados")
        self.detection_count = tk.StringVar(value="0")
        self.vault_count = tk.StringVar(value=str(len(vault_items())))
        self.scan_result = tk.StringVar(value="Seleccioná un tipo de análisis.")
        self.style_setup()
        self.build()
        self.refresh_history()
        self.refresh_vault()
        self.refresh_status()
        self.show("Inicio")
        self.after(100, self.poll)
        self.protocol("WM_DELETE_WINDOW", self.close)

    def style_setup(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure("Treeview", background=WHITE, fieldbackground=WHITE, foreground=INK,
                    rowheight=31, borderwidth=0, font=("DejaVu Sans", 10))
        s.configure("Treeview.Heading", background=PALE, foreground=INK,
                    font=("DejaVu Sans", 10, "bold"), relief="flat")
        s.map("Treeview", background=[("selected", TEAL)], foreground=[("selected", WHITE)])
        s.configure("Guard.Horizontal.TProgressbar", troughcolor=PALE, background=TEAL,
                    bordercolor=PALE, lightcolor=TEAL, darkcolor=TEAL, thickness=8)

    def label(self, parent, text="", *, var=None, size=11, bold=False, color=INK, bg=BG, **kwargs):
        return tk.Label(parent, text=text, textvariable=var, bg=bg, fg=color,
                        font=("DejaVu Sans", size, "bold" if bold else "normal"), **kwargs)

    def button(self, parent, text, command, secondary=False, **kw):
        color = PALE if secondary else TEAL
        return tk.Button(parent, text=text, command=command, bg=color, fg=TEAL_DARK if secondary else WHITE,
                         activebackground="#d3eae4" if secondary else TEAL_DARK,
                         activeforeground=INK if secondary else WHITE, relief="flat",
                         cursor="hand2", font=("DejaVu Sans", 10, "bold"),
                         padx=13, pady=9, bd=0, **kw)

    def panel(self, parent, **kw):
        return tk.Frame(parent, bg=SURFACE, highlightbackground=LINE, highlightthickness=1, **kw)

    def header(self, page, title, description):
        self.label(page, title, size=24, bold=True).pack(anchor="w")
        self.label(page, description, size=11, color=MUTED, justify="left", wraplength=720).pack(anchor="w", pady=(3,16))

    def build(self):
        sidebar=tk.Frame(self,bg=NAVY,width=224)
        sidebar.pack(side="left",fill="y")
        sidebar.pack_propagate(False)
        mark=tk.Canvas(sidebar,width=46,height=52,bg=NAVY,highlightthickness=0)
        mark.pack(anchor="w",padx=20,pady=(28,0))
        mark.create_polygon(23,3,42,11,39,32,23,47,7,32,4,11,fill="#42c9ad",outline="")
        mark.create_line(13,25,20,32,33,17,fill=NAVY,width=4,capstyle="round",joinstyle="round")
        self.label(sidebar,"SINERGIA",bg=NAVY,color=WHITE,size=19,bold=True).pack(anchor="w",padx=20)
        self.label(sidebar,"GUARD",bg=NAVY,color="#6be2c5",size=12,bold=True).pack(anchor="w",padx=20,pady=(0,26))
        for name in ("Inicio","Analizar","Cuarentena","Historial","VirusTotal","Herramientas"):
            b=tk.Button(sidebar,text=name,anchor="w",command=lambda n=name:self.show(n),bg=NAVY,
                        fg="#c8e2e5",activebackground="#28505b",activeforeground=WHITE,
                        relief="flat",bd=0,padx=20,pady=12,font=("DejaVu Sans",11,"bold"),cursor="hand2")
            b.pack(fill="x",padx=10,pady=2)
            self.nav[name]=b
        bottom=tk.Frame(sidebar,bg=NAVY)
        bottom.pack(side="bottom",fill="x",padx=20,pady=20)
        self.label(bottom,"ClamAV",bg=NAVY,color="#6be2c5",size=11,bold=True).pack(anchor="w")
        self.label(bottom,"Análisis bajo demanda",bg=NAVY,color="#c8e2e5",size=9).pack(anchor="w",pady=(4,0))
        self.label(bottom,"Versión "+VERSION,bg=NAVY,color="#9ab7bd",size=9).pack(anchor="w",pady=(9,0))
        top=tk.Frame(self,bg=WHITE,height=51,highlightbackground=LINE,highlightthickness=1)
        top.pack(side="top",fill="x")
        top.pack_propagate(False)
        self.label(top,"  Seguridad local",bg=WHITE,size=11,bold=True).pack(side="left",padx=16)
        self.label(top,var=self.status,bg=WHITE,color=TEAL_DARK,size=10).pack(side="right",padx=18)
        self.main=tk.Frame(self,bg=BG)
        self.main.pack(fill="both",expand=True,padx=25,pady=22)
        self.pages={name:tk.Frame(self.main,bg=BG) for name in self.nav}
        self.build_home()
        self.build_scan()
        self.build_vault()
        self.build_history()
        self.build_tools()
        self.build_vt()

    def show(self,name):
        for page in self.pages.values(): page.pack_forget()
        self.pages[name].pack(fill="both",expand=True)
        for n,b in self.nav.items():
            b.config(bg="#28505b" if n==name else NAVY,fg=WHITE if n==name else "#c8e2e5")

    def build_home(self):
        p=self.pages["Inicio"]
        self.header(p,"Panel de seguridad","Analizá tus archivos y mantené al día las firmas de ClamAV.")
        hero=tk.Frame(p,bg=TEAL_DARK)
        hero.pack(fill="x",pady=(0,15))
        self.label(hero,"ClamAV · Motor antivirus",bg=TEAL_DARK,color=WHITE,size=15,bold=True).pack(anchor="w",padx=19,pady=(15,5))
        self.label(hero,var=self.engine,bg=TEAL_DARK,color="#def9ef",size=10,wraplength=620,justify="left").pack(anchor="w",padx=19)
        self.label(hero,var=self.updater,bg=TEAL_DARK,color="#def9ef",size=10,wraplength=620,justify="left").pack(anchor="w",padx=19,pady=(5,15))
        cards=tk.Frame(p,bg=BG); cards.pack(fill="x",pady=(0,17))
        for i,(title,var) in enumerate([("Último análisis",self.last_scan),("Detecciones actuales",self.detection_count),("En cuarentena",self.vault_count)]):
            cards.columnconfigure(i,weight=1,uniform="cards")
            card=self.panel(cards); card.grid(row=0,column=i,sticky="nsew",padx=(0,8) if i<2 else (0,0))
            self.label(card,title,bg=WHITE,color=MUTED,size=9).pack(anchor="w",padx=13,pady=(12,5))
            self.label(card,var=var,bg=WHITE,color=INK,size=13,bold=True,wraplength=155,justify="left").pack(anchor="w",padx=13,pady=(0,13))
        self.label(p,"Iniciar un análisis",size=14,bold=True).pack(anchor="w",pady=(0,8))
        for title,desc,fn in [
            ("Rápido","Descargas, documentos y escritorio",self.quick_scan),
            ("Completo personal","Tu carpeta personal, sin otros sistemas de archivos",lambda:self.start_scan([HOME],"Completo personal")),
            ("Personalizado","Elegí un archivo, carpeta o pendrive",lambda:self.show("Analizar"))]:
            r=self.panel(p); r.pack(fill="x",pady=(0,7))
            t=tk.Frame(r,bg=WHITE);t.pack(side="left",fill="both",expand=True,padx=13,pady=9)
            self.label(t,title,bg=WHITE,bold=True,size=11).pack(anchor="w")
            self.label(t,desc,bg=WHITE,color=MUTED,size=9,wraplength=410,justify="left").pack(anchor="w")
            self.button(r,"Analizar" if title!="Personalizado" else "Elegir",fn,secondary=True).pack(side="right",padx=13,pady=8)
        self.label(p,"No ofrece protección en tiempo real. Un análisis sin detecciones no garantiza que el equipo esté libre de malware.",color=MUTED,size=9,wraplength=700,justify="left").pack(anchor="w",pady=(4,0))

    def build_scan(self):
        p=self.pages["Analizar"]
        self.header(p,"Análisis antivirus","Elegí los archivos que querés examinar. No se necesita acceso de administrador.")
        row=tk.Frame(p,bg=BG);row.pack(fill="x")
        for text,fn in [("Rápido",self.quick_scan),("Personal completo",lambda:self.start_scan([HOME],"Completo personal")),
                         ("Archivo",self.pick_file),("Carpeta / USB",self.pick_folder)]:
            self.button(row,text,fn,secondary=True).pack(side="left",padx=(0,6))
        bar=tk.Frame(p,bg=BG);bar.pack(fill="x",pady=(13,7))
        self.progress=ttk.Progressbar(bar,mode="indeterminate",style="Guard.Horizontal.TProgressbar")
        self.progress.pack(side="left",fill="x",expand=True,pady=8)
        self.stop_btn=self.button(bar,"Detener",self.stop_scan,secondary=True,state="disabled")
        self.stop_btn.pack(side="right",padx=(10,0))
        self.label(p,var=self.scan_result,size=10,color=MUTED,justify="left",wraplength=740).pack(anchor="w",pady=(0,10))
        self.label(p,"Detecciones confirmables",bold=True,size=12).pack(anchor="w",pady=(0,5))
        self.scan_tree=self.tree(p,("path","signature"),("Archivo","Firma"),(390,190),height=4)
        self.scan_tree.pack_container.pack(fill="x")
        row=tk.Frame(p,bg=BG);row.pack(fill="x",pady=7)
        self.button(row,"Poner selección en cuarentena",self.quarantine_selected).pack(side="left")
        self.label(p,"Registro del motor",bold=True,size=11).pack(anchor="w",pady=(2,6))
        self.log=self.textbox(p,height=8)
        self.log.master.pack(fill="both",expand=True)

    def tree(self,parent,cols,headings,widths,height=6):
        frame=tk.Frame(parent,bg=WHITE,highlightbackground=LINE,highlightthickness=1)
        tree=ttk.Treeview(frame,columns=cols,show="headings",height=height,selectmode="browse")
        for col,head,w in zip(cols,headings,widths):
            tree.heading(col,text=head);tree.column(col,width=w,minwidth=75,stretch=True)
        sb=ttk.Scrollbar(frame,orient="vertical",command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right",fill="y");tree.pack(side="left",fill="both",expand=True)
        # pack the containing frame when called via tree.pack
        tree.pack_container=frame
        return tree

    def textbox(self,parent,height=10):
        frame=self.panel(parent)
        box=tk.Text(frame,wrap="word",font=("DejaVu Sans Mono",9),bg=WHITE,fg=INK,
                    relief="flat",padx=8,pady=8,state="disabled",height=height)
        sb=ttk.Scrollbar(frame,command=box.yview)
        sb.pack(side="right",fill="y");box.pack(side="left",fill="both",expand=True)
        box.configure(yscrollcommand=sb.set)
        return box

    def build_vault(self):
        p=self.pages["Cuarentena"]
        self.header(p,"Cuarentena","Los archivos aislados quedan en una carpeta privada y sin permiso de ejecución.")
        self.vault_tree=self.tree(p,("original","sig","date"),("Archivo original","Firma","Fecha"),(330,175,140),height=12)
        self.vault_tree.pack_container.pack(fill="both",expand=True)
        self.button(p,"Restaurar archivo seleccionado",self.restore_selected,secondary=True).pack(anchor="w",pady=12)
        self.label(p,"Restaurar puede reintroducir malware. Hacelo solo si tenés certeza de que es un falso positivo.",color=AMBER,size=10,wraplength=730,justify="left").pack(anchor="w")

    def build_history(self):
        p=self.pages["Historial"]
        self.header(p,"Historial de análisis","Consultá el estado y el registro de los análisis ejecutados en este equipo.")
        self.hist_tree=self.tree(p,("date","type","result"),("Fecha","Tipo de análisis","Resultado"),(185,225,240),height=7)
        self.hist_tree.pack_container.pack(fill="x",pady=(0,10))
        self.hist_tree.bind("<<TreeviewSelect>>",self.history_detail)
        self.hist_log=self.textbox(p,height=9);self.hist_log.master.pack(fill="both",expand=True)

    def build_tools(self):
        p=self.pages["Herramientas"]
        self.header(p,"Herramientas","Comprobá las firmas, el servicio de actualización y el cortafuegos UFW.")
        self.label(p,var=self.engine,color=INK,size=11,wraplength=720,justify="left").pack(anchor="w",pady=5)
        self.label(p,var=self.updater,color=MUTED,size=10,wraplength=720,justify="left").pack(anchor="w",pady=(0,12))
        row=tk.Frame(p,bg=BG);row.pack(fill="x",pady=8)
        self.button(row,"Verificar estado",self.refresh_status,secondary=True).pack(side="left",padx=(0,8))
        self.button(row,"Solicitar actualización",self.request_update).pack(side="left")
        self.label(p,"La actualización reinicia FreshClam. En Arch, configurá primero las firmas si todavía no están disponibles (consultá README.es). No repitas reinicios frecuentes.",color=MUTED,size=9,wraplength=720,justify="left").pack(anchor="w",pady=(0,20))
        self.button(p,"Consultar cortafuegos UFW",self.firewall,secondary=True).pack(anchor="w",pady=(0,8))
        self.tools_log=self.textbox(p,height=12);self.tools_log.master.pack(fill="both",expand=True)

    def build_vt(self):
        p = self.pages["VirusTotal"]
        self.header(p, "VirusTotal", "Reputación en línea complementaria a ClamAV. No reemplaza al antivirus local.")
        self.vt_client = VTClient()
        self.vt_key = tk.StringVar()
        self.vt_kind = tk.StringVar(value="Archivo")
        self.vt_value = tk.StringVar()
        self.vt_headline = tk.StringVar(value="Sin consultas realizadas")
        self.vt_counts = tk.StringVar(value="Maliciosas —    Sospechosas —    Sin detección —    Total —")
        self.vt_analysis_id = None
        cfg = self.panel(p)
        cfg.pack(fill="x", pady=(0, 10))
        row = tk.Frame(cfg, bg=WHITE); row.pack(fill="x", padx=12, pady=(10, 4))
        self.label(row, "Clave API", bg=WHITE, bold=True, size=10).pack(side="left", padx=(0, 8))
        self.vt_key_entry = ttk.Entry(row, textvariable=self.vt_key, show="•")
        self.vt_key_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.button(row, "Borrar clave", self.vt_clear_key, secondary=True).pack(side="right")
        self.label(cfg, "La clave queda solo en memoria hasta cerrar la aplicación. Nunca se guarda en disco.", bg=WHITE, color=MUTED, size=9, wraplength=670, justify="left").pack(anchor="w", padx=12)
        row = tk.Frame(cfg, bg=WHITE); row.pack(fill="x", padx=12, pady=(9, 4))
        combo = ttk.Combobox(row, textvariable=self.vt_kind, state="readonly", width=12,
                             values=("Archivo", "SHA-256", "URL", "Dominio", "IP pública"))
        combo.pack(side="left", padx=(0, 8))
        combo.bind("<<ComboboxSelected>>", self.vt_kind_changed)
        self.vt_entry = ttk.Entry(row, textvariable=self.vt_value)
        self.vt_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.vt_pick = self.button(row, "Elegir archivo", self.vt_choose_file, secondary=True)
        self.vt_pick.pack(side="right")
        bar = tk.Frame(cfg, bg=WHITE); bar.pack(fill="x", padx=12, pady=(5, 8))
        self.button(bar, "Consultar reputación", self.vt_lookup).pack(side="left")
        self.vt_submit_btn = self.button(bar, "Enviar a análisis", self.vt_submit, secondary=True)
        self.vt_submit_btn.pack(side="left", padx=(6, 0))
        self.vt_poll_btn = self.button(bar, "Consultar análisis", self.vt_check_analysis, secondary=True, state="disabled")
        self.vt_poll_btn.pack(side="left", padx=(6, 0))
        self.label(cfg, "Consulta: solo SHA-256 para archivos. Las consultas de URL, dominio o IP comparten ese indicador con VirusTotal. No envíes datos privados.", bg=WHITE, color=AMBER, size=9, justify="left", wraplength=670).pack(anchor="w",padx=12,pady=(0,10))
        hero = tk.Frame(p, bg=TEAL_DARK); hero.pack(fill="x", pady=(0, 8))
        self.label(hero, var=self.vt_headline, bg=TEAL_DARK, color=WHITE, size=12, bold=True, justify="left", wraplength=670).pack(anchor="w", padx=13, pady=(10, 3))
        self.label(hero, var=self.vt_counts, bg=TEAL_DARK, color="#def9ef", size=10, justify="left", wraplength=670).pack(anchor="w", padx=13, pady=(0, 10))
        self.vt_log = self.textbox(p, height=9)
        self.vt_log.master.pack(fill="both", expand=True)
        self.set_text(self.vt_log, "Ingresá tu propia clave API de VirusTotal Community desde tu perfil. La API pública es para uso personal/no comercial, sujeta a límites de 4 solicitudes por minuto y 500 por día.\n\nNo se envía nada en segundo plano. Para archivos, consultá primero su hash. Una subida de archivo o URL necesita autorización explícita y puede quedar disponible para terceros.")
        self.label(p, "La ausencia de detecciones no garantiza seguridad. No se almacenan informes de VirusTotal en el historial local.", color=MUTED, size=9, wraplength=680, justify="left").pack(anchor="w", pady=(5, 0))

    def vt_clear_key(self):
        if self.busy:
            return
        self.vt_key.set("")
        self.vt_analysis_id = None
        self.vt_poll_btn.config(state="disabled")
        self.vt_counts.set("Maliciosas —    Sospechosas —    Sin detección —    Total —")
        self.vt_headline.set("Clave borrada")
        self.set_text(self.vt_log, "La clave y el último informe visible se quitaron de la sesión.")

    def vt_kind_changed(self, event=None):
        self.vt_value.set("")
        is_file = self.vt_kind.get() == "Archivo"
        self.vt_pick.config(state="normal" if is_file else "disabled")
        self.vt_submit_btn.config(state="normal" if self.vt_kind.get() in ("Archivo", "URL") else "disabled")

    def vt_choose_file(self):
        name = filedialog.askopenfilename(parent=self, initialdir=str(HOME), title="Archivo para consultar en VirusTotal")
        if name:
            self.vt_value.set(name)

    def vt_input(self):
        key = vt_validate_key(self.vt_key.get())
        kind, value = self.vt_kind.get(), self.vt_value.get().strip()
        if not value:
            raise VTError("Elegí un archivo o ingresá el indicador que querés consultar.")
        if kind != "Archivo":
            vt_endpoint(kind, value)
        return key, kind, value

    def vt_lookup(self):
        if self.busy:
            return
        try:
            key, kind, value = self.vt_input()
        except VTError as exc:
            messagebox.showerror("VirusTotal", str(exc), parent=self); return
        if kind in ("Archivo", "SHA-256"):
            warning = "Se enviará únicamente el SHA-256 a VirusTotal, no el contenido del archivo. El servicio puede registrar la consulta."
        else:
            warning = "Se compartirá este indicador con VirusTotal, que puede registrarlo en su base de datos. No incluyas información privada.\n\n" + value
        if not messagebox.askyesno("Consulta externa", warning + "\n\n¿Continuar?", parent=self):
            return
        self.vt_headline.set("Consultando VirusTotal…")
        self.vt_counts.set("Maliciosas —    Sospechosas —    Sin detección —    Total —")
        self.set_text(self.vt_log, "Esperando respuesta…")
        self.run_job("Consultando VirusTotal…", lambda: self.vt_client.lookup(key, kind, value), "vt_result")

    def vt_submit(self):
        if self.busy:
            return
        try:
            key, kind, value = self.vt_input()
            expected_stamp = None
            if kind not in ("Archivo", "URL"):
                raise VTError("Solo se pueden enviar archivos o URLs a análisis.")
            if kind == "Archivo":
                path = Path(value).absolute()
                if path.resolve(strict=True) != path or not stat.S_ISREG(path.lstat().st_mode) or under(path, VAULT.resolve()):
                    raise VTError("Elegí un archivo normal, sin enlaces y fuera de la cuarentena.")
                expected_stamp = file_stamp(path.lstat())
                if path.stat().st_size > VT_MAX_FILE:
                    raise VTError("El límite de esta versión es 32 MB por archivo.")
        except (VTError, OSError) as exc:
            messagebox.showerror("VirusTotal", str(exc), parent=self); return
        if kind == "Archivo":
            disclosure = "Se enviará el CONTENIDO COMPLETO de este archivo a VirusTotal. El archivo puede compartirse con la comunidad y socios de seguridad. No envíes documentos privados, contraseñas, información personal o material confidencial."
        else:
            disclosure = "La URL completa se enviará a VirusTotal para análisis. El indicador puede quedar accesible a terceros. No envíes URLs privadas o con identificadores sensibles."
        if not messagebox.askyesno("Confirmar envío externo", disclosure + "\n\n" + value + "\n\n¿Confirmás el envío?", icon="warning", parent=self):
            return
        self.vt_headline.set("Enviando a análisis…")
        self.vt_counts.set("Maliciosas —    Sospechosas —    Sin detección —    Total —")
        self.set_text(self.vt_log, "Esperando respuesta…")
        self.run_job("Enviando a VirusTotal…", lambda: self.vt_client.submit(key, kind, value, expected_stamp), "vt_result")

    def vt_check_analysis(self):
        if self.busy or not self.vt_analysis_id:
            return
        try:
            key = vt_validate_key(self.vt_key.get())
        except VTError as exc:
            messagebox.showerror("VirusTotal", str(exc), parent=self); return
        ident = self.vt_analysis_id
        self.vt_headline.set("Consultando análisis…")
        self.run_job("Consultando análisis de VirusTotal…", lambda: self.vt_client.analysis(key, ident), "vt_result")

    def vt_show_result(self, value):
        self.vt_headline.set(value.get("headline", "Informe de VirusTotal"))
        self.set_text(self.vt_log, value.get("report", ""))
        counts = value.get("counts")
        if counts is None:
            self.vt_counts.set("Maliciosas —    Sospechosas —    Sin detección —    Total —")
        else:
            self.vt_counts.set("Maliciosas %d    Sospechosas %d    Sin detección %d    Total %d" % counts)
        if value.get("analysis_id"):
            self.vt_analysis_id = value["analysis_id"]
            self.vt_poll_btn.config(state="normal")


    def set_text(self,box,text,append=False):
        box.configure(state="normal")
        if not append: box.delete("1.0","end")
        box.insert("end",text)
        if append: box.see("end")
        box.configure(state="disabled")

    def refresh_status(self):
        def work():
            try:
                code,version=cmd_output([CLAM,"--version"],15)
                engine=version if version and code==0 else "Motor o firmas no disponibles."
                if code==0 and version.count("/")<2:
                    engine += " · Firmas aún no confirmadas"
            except (OSError,subprocess.SubprocessError):
                engine="No se pudo consultar ClamAV."
            try:
                code,service=cmd_output([SYSTEMCTL,"is-active","clamav-freshclam.service"],10)
                update="FreshClam: "+("servicio activo" if code==0 else (service or "no disponible"))
            except (OSError,subprocess.SubprocessError):
                update="No se pudo consultar FreshClam."
            self.events.put(("status",(engine,update)))
        threading.Thread(target=work,daemon=True).start()

    def quick_scan(self):
        dirs=user_dirs()
        if not dirs:
            messagebox.showinfo("Análisis rápido","No encontré las carpetas habituales. Elegí una carpeta manualmente.",parent=self)
            self.pick_folder()
        else: self.start_scan(dirs,"Rápido")

    def pick_file(self):
        name=filedialog.askopenfilename(parent=self,initialdir=str(HOME),title="Archivo para analizar")
        if name:self.start_scan([Path(name)],"Archivo")

    def pick_folder(self):
        media=Path("/media")/getpass.getuser()
        name=filedialog.askdirectory(parent=self,initialdir=str(media if media.is_dir() else HOME),title="Carpeta o pendrive para analizar")
        if name:self.start_scan([Path(name)],"Carpeta / USB")

    def start_scan(self,paths,kind):
        if self.busy:
            messagebox.showinfo("Operación en curso","Esperá a que termine la operación actual.",parent=self);return
        if not os.path.isfile(CLAM):
            messagebox.showerror("Falta ClamAV","Instalá clamav y clamav-freshclam con el gestor de paquetes.",parent=self);return
        try:
            targets=[Path(p).resolve(strict=True) for p in paths]
            if any(under(p,VAULT.resolve()) or not (p.is_file() or p.is_dir()) for p in targets):
                raise ValueError("No se puede analizar esa ruta.")
        except Exception as e:
            messagebox.showerror("Ruta incorrecta",str(e),parent=self);return
        self.busy=self.scanning=True
        self.cancel.clear();self.proc=None
        self.scan_targets=targets;self.scan_title=kind;self.scan_time=now()
        self.log_lines=[];self.detections.clear()
        for i in self.scan_tree.get_children():self.scan_tree.delete(i)
        self.detection_count.set("0")
        self.set_text(self.log,"")
        self.status.set("Análisis en curso")
        self.scan_result.set("Analizando: "+", ".join(map(str,targets)))
        self.show("Analizar")
        self.progress.start(12);self.stop_btn.config(state="normal")
        def work():
            try:
                self.proc=subprocess.Popen(scan_args(targets),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                   text=True,errors="replace",bufsize=1,env={**os.environ,"LC_ALL":"C"})
                if self.cancel.is_set():self.proc.terminate()
                for line in self.proc.stdout:
                    self.events.put(("line",line.rstrip("\n")))
                code=self.proc.wait()
                self.events.put(("done",(code,self.cancel.is_set())))
            except Exception as e:
                self.events.put(("line","ERROR: "+str(e)))
                self.events.put(("done",(2,self.cancel.is_set())))
            finally:self.proc=None
        threading.Thread(target=work,daemon=True).start()

    def stop_scan(self):
        if not self.scanning:return
        self.cancel.set()
        self.scan_result.set("Deteniendo…")
        self.stop_btn.config(state="disabled")
        try:
            if self.proc and self.proc.poll() is None:self.proc.terminate()
        except OSError:pass

    def add_line(self,line):
        if len(self.log_lines)<5000:self.log_lines.append(line)
        self.set_text(self.log,line+"\n",append=True)
        # bound UI memory for very large scans
        if int(self.log.index("end-1c").split(".")[0])>6000:
            self.log.config(state="normal");self.log.delete("1.0","1000.0");self.log.config(state="disabled")
        finding=parse_detection(line,self.scan_targets)
        if finding and finding[0] not in self.detections:
            path,sig=finding
            ident=self.scan_tree.insert("","end",values=(path,sig))
            self.detections[path]=(ident,sig)
            self.detection_count.set(str(len(self.detections)))

    def finish_scan(self,code,cancelled):
        self.progress.stop();self.stop_btn.config(state="disabled")
        self.scanning=self.busy=False
        warnings=any("ERROR" in x.upper() or "WARNING" in x.upper() or
                     (x.startswith("Total errors:") and x.split(":")[-1].strip()!="0") for x in self.log_lines)
        if cancelled:result="Cancelado"
        elif code==1:result="Amenazas detectadas" + (" · con avisos" if warnings else "")
        elif code!=0:result="Error o análisis incompleto"
        elif warnings:result="Sin detecciones · con avisos"
        else:result="Sin detecciones"
        self.status.set("Listo para analizar")
        self.scan_result.set(result+" · Revisá el registro del motor.")
        self.history.insert(0,{"date":self.scan_time,"type":self.scan_title,"result":result,
                               "paths":list(map(str,self.scan_targets)),"log":"\n".join(self.log_lines)[:250000]})
        self.history=self.history[:50]
        try:save_json(HISTORY,self.history)
        except Exception as e:messagebox.showwarning("Historial",str(e),parent=self)
        self.refresh_history()

    def refresh_history(self):
        for i in self.hist_tree.get_children():self.hist_tree.delete(i)
        self.reports={}
        for report in self.history:
            if not isinstance(report,dict):continue
            ident=self.hist_tree.insert("","end",values=(report.get("date","")[:16].replace("T"," "),report.get("type",""),report.get("result","")))
            self.reports[ident]=report
        if self.history:
            r=self.history[0]
            self.last_scan.set(r.get("result","") if isinstance(r,dict) else "Sin registro")

    def history_detail(self,event=None):
        selected=self.hist_tree.selection()
        if selected:
            report=self.reports[selected[0]]
            self.set_text(self.hist_log,"Rutas: "+", ".join(report.get("paths",[]))+"\n\n"+report.get("log",""))

    def refresh_vault(self):
        for i in self.vault_tree.get_children():self.vault_tree.delete(i)
        self.qitems={}
        for info in vault_items():
            item=self.vault_tree.insert("","end",values=(info.get("original",""),info.get("signature",""),info.get("date","")[:16].replace("T"," ")))
            self.qitems[item]=info
        self.vault_count.set(str(len(self.qitems)))

    def quarantine_selected(self):
        if self.busy:return
        sel=self.scan_tree.selection()
        if not sel:
            messagebox.showinfo("Cuarentena","Seleccioná un archivo detectado.",parent=self);return
        path,sig=self.scan_tree.item(sel[0],"values")
        if not messagebox.askyesno("Confirmar cuarentena","Se volverá a analizar este archivo y, solo si ClamAV confirma la detección, se moverá a la cuarentena privada.\n\n"+path+"\n\n¿Continuar?",parent=self):return
        self.run_job("Verificando y aislando archivo…",lambda:quarantine_file(path,sig),"quarantined")

    def restore_selected(self):
        if self.busy:return
        sel=self.vault_tree.selection()
        if not sel:
            messagebox.showinfo("Restaurar","Seleccioná un archivo de cuarentena.",parent=self);return
        info=self.qitems[sel[0]]
        if not messagebox.askyesno("Advertencia","Restaurar este archivo puede reintroducir malware. Solo restaurá si estás seguro de que es un falso positivo. ¿Continuar?",parent=self):return
        original=Path(info["original"])
        path=filedialog.asksaveasfilename(parent=self,title="Destino (no se sobrescriben archivos)",
             initialfile=original.name,initialdir=str(original.parent if original.parent.is_dir() else HOME),confirmoverwrite=False)
        if path:self.run_job("Restaurando archivo…",lambda:restore_file(info["id"],path),"restored")

    def run_job(self,status,callback,tag):
        if self.busy:
            messagebox.showinfo("Operación en curso","Esperá a que termine la operación actual.",parent=self);return
        self.busy=True;self.status.set(status)
        def work():
            try:self.events.put((tag,callback()))
            except Exception as e:self.events.put(("vt_error" if tag=="vt_result" else "job_error",str(e)))
        threading.Thread(target=work,daemon=True).start()

    def request_update(self):
        if not messagebox.askyesno("Actualizar firmas","Se solicitará autorización de administrador para reiniciar el servicio FreshClam. No se puede garantizar que la descarga termine inmediatamente. ¿Continuar?",parent=self):return
        self.run_job("Solicitando actualización…",lambda:cmd_output([PKEXEC,SYSTEMCTL,"restart","clamav-freshclam.service"],120),"updated")

    def firewall(self):
        if not os.path.exists(UFW):
            messagebox.showinfo("UFW","UFW no está instalado. Consultá la documentación del paquete si querés añadirlo; no se activa automáticamente.",parent=self);return
        if not messagebox.askyesno("Consultar UFW","Se solicitará autorización para consultar el estado del cortafuegos. No se modificará su configuración. ¿Continuar?",parent=self):return
        self.run_job("Consultando cortafuegos…",lambda:cmd_output([PKEXEC,UFW,"status","verbose"],120),"firewall")

    def poll(self):
        try:
            # Limit one batch to keep the interface responsive.
            for _ in range(100):
                tag,value=self.events.get_nowait()
                if tag=="status":
                    self.engine.set(value[0]);self.updater.set(value[1])
                elif tag=="line":self.add_line(value)
                elif tag=="done":self.finish_scan(*value)
                else:
                    self.busy=False;self.status.set("Listo para analizar")
                    if tag=="vt_result":self.vt_show_result(value)
                    elif tag=="vt_error":
                        self.vt_headline.set("Consulta no completada")
                        self.vt_counts.set("Maliciosas —    Sospechosas —    Sin detección —    Total —")
                        self.set_text(self.vt_log,value)
                    elif tag=="job_error":messagebox.showerror("No se completó",value,parent=self)
                    elif tag=="quarantined":
                        path=value["original"]
                        if path in self.detections:
                            ident,_=self.detections.pop(path);self.scan_tree.delete(ident)
                        self.detection_count.set(str(len(self.detections)))
                        self.refresh_vault()
                        messagebox.showinfo("Cuarentena","Archivo aislado correctamente.",parent=self)
                    elif tag=="restored":
                        self.refresh_vault()
                        messagebox.showinfo("Restauración","Archivo restaurado sin permisos de ejecución." if value else "Archivo restaurado; no se pudo quitar la copia de cuarentena.",parent=self)
                    elif tag in ("updated","firewall"):
                        code,out=value
                        msg=out or ("Solicitud aceptada. Comprobá las firmas nuevamente en unos minutos." if code==0 and tag=="updated" else ("Consulta completada." if code==0 else "Operación no completada."))
                        self.set_text(self.tools_log,msg)
                        if tag=="updated":self.refresh_status()
        except queue.Empty: pass
        self.after(100,self.poll)

    def close(self):
        if self.busy:
            messagebox.showinfo("Operación en curso","Detené el análisis o esperá a que termine la operación antes de cerrar.",parent=self);return
        self.destroy()

def main():
    if os.getuid()==0:
        raise SystemExit("Ejecutá Sinergia Guard como usuario normal, no con sudo.")
    root=Guard()
    root.mainloop()

if __name__ == "__main__":
    main()
