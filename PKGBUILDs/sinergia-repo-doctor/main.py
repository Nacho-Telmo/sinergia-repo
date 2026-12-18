#!/usr/bin/env python3
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QFont, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

PACMAN_DB_LOCK = "/var/lib/pacman/db.lck"
PACMAN_CONF = "/etc/pacman.conf"
PACMAN_LOG = "/var/log/pacman.log"

STATUS_LABELS = {
    "OK": "CORRECTO",
    "WARN": "AVISO",
    "ERROR": "ERROR",
}

LOGO_CANDIDATES = [
    "/usr/share/sinergia-repo-doctor/logo.svg",
    "/usr/share/icons/hicolor/scalable/apps/sinergia-repo-doctor.svg",
    "/usr/share/pixmaps/sinergia-repo-doctor.svg",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.svg"),
]


def load_doctor_icon() -> QIcon:
    for path in LOGO_CANDIDATES:
        if os.path.exists(path):
            icon = QIcon(path)
            if not icon.isNull():
                return icon
    return QIcon.fromTheme("sinergia-repo-doctor")


@dataclass
class CheckResult:
    key: str
    title: str
    status: str  # "OK", "WARN", "ERROR"
    summary: str
    detail: str
    fix_cmd: str | None = None
    fix_label: str = "Reparar"
    requires_confirm_lock: bool = False


def get_aur_helper() -> str | None:
    for helper in ("yay", "paru"):
        if shutil.which(helper):
            return helper
    return None


def get_desktop_env() -> str:
    return os.environ.get("XDG_CURRENT_DESKTOP", "").upper()


def run_cmd(args: list[str], timeout: int = 5) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except Exception as exc:
        return 1, "", str(exc)


class DoctorWorker(QThread):
    finished_checks = pyqtSignal(list, str)

    def run(self):
        results: list[CheckResult] = []
        report_lines: list[str] = ["=== Reporte de Sinergia Repo Doctor ==="]

        # 1. Lock de pacman
        lock_exists = os.path.exists(PACMAN_DB_LOCK)
        rc_pgrep, pgrep_out, _ = run_cmd(["pgrep", "-x", "pacman|yay|paru"])
        active_procs = [p for p in pgrep_out.splitlines() if p.strip()]
        if lock_exists and active_procs:
            results.append(
                CheckResult(
                    key="db_lock",
                    title="Bloqueo de base de datos (db.lck)",
                    status="WARN",
                    summary="Existe db.lck y hay un proceso de paquetes en ejecución.",
                    detail=f"PIDs activos: {', '.join(active_procs)}. Esperá a que termine antes de tocar nada.",
                    fix_cmd=None,
                )
            )
        elif lock_exists:
            results.append(
                CheckResult(
                    key="db_lock",
                    title="Bloqueo de base de datos (db.lck)",
                    status="ERROR",
                    summary="Archivo db.lck huérfano detectado.",
                    detail="Un proceso anterior de pacman/AUR se interrumpió y dejó el bloqueo activo.",
                    fix_cmd=f"sudo rm -f {PACMAN_DB_LOCK}",
                    fix_label="Quitar lock",
                    requires_confirm_lock=True,
                )
            )
        else:
            results.append(
                CheckResult(
                    key="db_lock",
                    title="Bloqueo de base de datos (db.lck)",
                    status="OK",
                    summary="Sin bloqueos residuales en /var/lib/pacman.",
                    detail="La base local está disponible para operar.",
                )
            )

        # 2. Repositorios en /etc/pacman.conf
        conf_text = ""
        if os.path.exists(PACMAN_CONF):
            try:
                with open(PACMAN_CONF, "r", encoding="utf-8", errors="replace") as f:
                    conf_text = f.read()
            except Exception as exc:
                conf_text = f"ERROR: {exc}"

        has_sinergia = bool(re.search(r"^\s*\[sinergia-repo\]", conf_text, re.M))
        has_multilib = bool(re.search(r"^\s*\[multilib\]", conf_text, re.M))
        has_chaotic = bool(re.search(r"^\s*\[chaotic-aur\]", conf_text, re.M))
        if has_sinergia and has_multilib:
            detail_repos = "Incluye soporte para paquetes de Sinergia y juegos de 32 bits."
            if has_chaotic:
                detail_repos += " [chaotic-aur] también activo."
            results.append(
                CheckResult(
                    key="repos",
                    title="Repositorios [sinergia-repo] y [multilib]",
                    status="OK",
                    summary="Repositorios principales habilitados en pacman.conf.",
                    detail=detail_repos,
                )
            )
        elif has_sinergia:
            results.append(
                CheckResult(
                    key="repos",
                    title="Repositorios [sinergia-repo] y [multilib]",
                    status="WARN",
                    summary="[sinergia-repo] activo, pero [multilib] no está habilitado.",
                    detail="Si instalás Steam o librerías lib32, vas a necesitar [multilib].",
                )
            )
        else:
            results.append(
                CheckResult(
                    key="repos",
                    title="Repositorios [sinergia-repo] y [multilib]",
                    status="ERROR",
                    summary="No se encontró [sinergia-repo] en /etc/pacman.conf.",
                    detail="Revisá docs/setup.sh o el asistente de repositorio de Sinergia.",
                )
            )

        # 3. Keyrings
        rc_arch_k, arch_k_out, _ = run_cmd(["pacman", "-Q", "archlinux-keyring"])
        rc_sin_k, sin_k_out, _ = run_cmd(["pacman", "-Q", "sinergia-keyring"])
        rc_chaotic_k, chaotic_k_out, _ = run_cmd(["pacman", "-Q", "chaotic-keyring"])
        missing_k = []
        if rc_arch_k != 0:
            missing_k.append("archlinux-keyring")
        if rc_sin_k != 0:
            missing_k.append("sinergia-keyring")
        if rc_chaotic_k != 0:
            missing_k.append("chaotic-keyring")

        if not missing_k:
            results.append(
                CheckResult(
                    key="keyrings",
                    title="Llaveros GPG (archlinux / sinergia / chaotic-keyring)",
                    status="OK",
                    summary=f"{arch_k_out} | {sin_k_out} | {chaotic_k_out}",
                    detail="Claves de firma instaladas.",
                )
            )
        else:
            results.append(
                CheckResult(
                    key="keyrings",
                    title="Llaveros GPG",
                    status="WARN",
                    summary=f"Faltan: {', '.join(missing_k)}",
                    detail="Puede provocar fallos de verificación al sincronizar.",
                    fix_cmd=f"sudo pacman -Sy --noconfirm --needed {' '.join(missing_k)}",
                    fix_label="Instalar claves",
                )
            )

        # 4. Asistente AUR (yay o paru)
        helper = get_aur_helper()
        if helper:
            results.append(
                CheckResult(
                    key="aur_helper",
                    title="Asistente de AUR (yay / paru)",
                    status="OK",
                    summary=f"Detectado: {helper}",
                    detail="Compatible con sinergia-store y sinergia-welcome.",
                )
            )
        else:
            results.append(
                CheckResult(
                    key="aur_helper",
                    title="Asistente de AUR (yay / paru)",
                    status="WARN",
                    summary="No se detectó yay ni paru en PATH.",
                    detail="Los paquetes de pacman funcionan igual; AUR requiere un helper.",
                    fix_cmd="sudo pacman -S --noconfirm --needed base-devel git",
                    fix_label="Prep. base-devel",
                )
            )

        # 5. Reloj / NTP (tolerante con estados de systemd-timesyncd / chronyd en VMs)
        rc_ntp_sync, ntp_sync_out, _ = run_cmd(
            ["timedatectl", "show", "-p", "NTPSynchronized", "--value"]
        )
        rc_ntp_unit, ntp_unit_out, _ = run_cmd(
            ["timedatectl", "show", "-p", "NTP", "--value"]
        )
        rc_timesyncd, timesyncd_out, _ = run_cmd(
            ["systemctl", "is-active", "systemd-timesyncd"]
        )
        rc_chrony, chrony_out, _ = run_cmd(
            ["systemctl", "is-active", "chronyd"]
        )

        is_synced = rc_ntp_sync == 0 and ntp_sync_out.strip().lower() == "yes"
        ntp_enabled = rc_ntp_unit == 0 and ntp_unit_out.strip().lower() == "yes"
        active_service = None
        if rc_timesyncd == 0 and timesyncd_out.strip() == "active":
            active_service = "systemd-timesyncd"
        elif rc_chrony == 0 and chrony_out.strip() == "active":
            active_service = "chronyd"

        if is_synced:
            results.append(
                CheckResult(
                    key="clock",
                    title="Sincronización horaria (NTP)",
                    status="OK",
                    summary="Reloj sincronizado por NTP.",
                    detail="Un desfasaje horario grande rompe TLS y firmas GPG.",
                )
            )
        elif ntp_enabled and active_service:
            results.append(
                CheckResult(
                    key="clock",
                    title="Sincronización horaria (NTP)",
                    status="OK",
                    summary=f"Servicio NTP activo ({active_service}).",
                    detail="NTP habilitado; NTPSynchronized aún no reportó 'yes' en D-Bus.",
                )
            )
        else:
            results.append(
                CheckResult(
                    key="clock",
                    title="Sincronización horaria (NTP)",
                    status="WARN",
                    summary="NTP no reporta sincronización activa.",
                    detail="Un desfasaje horario grande rompe TLS y firmas GPG.",
                    fix_cmd="sudo systemctl enable --now systemd-timesyncd && sudo timedatectl set-ntp true",
                    fix_label="Activar NTP",
                )
            )

        # 6. Espacio en disco (/)
        usage = shutil.disk_usage("/")
        free_gb = usage.free / (1024**3)
        if free_gb < 5:
            st = "ERROR"
        elif free_gb < 15:
            st = "WARN"
        else:
            st = "OK"
        results.append(
            CheckResult(
                key="disk",
                title="Espacio libre en raíz (/)",
                status=st,
                summary=f"{free_gb:.1f} GiB disponibles",
                detail="Recomendado mantener margen libre antes de actualizaciones grandes.",
                fix_cmd="sudo paccache -rk2" if shutil.which("paccache") else None,
                fix_label="Limpiar caché (2)",
            )
        )

        # 7. Archivos .pacnew pendientes
        pacnew_files: list[str] = []
        rc_find, find_out, _ = run_cmd(
            ["find", "/etc", "-name", "*.pacnew", "-maxdepth", "3"], timeout=8
        )
        if rc_find == 0 and find_out:
            pacnew_files = find_out.splitlines()

        if not pacnew_files:
            results.append(
                CheckResult(
                    key="pacnew",
                    title="Archivos de configuración .pacnew",
                    status="OK",
                    summary="No se encontraron .pacnew pendientes en /etc.",
                    detail="Sin fusiones de configuración pendientes.",
                )
            )
        else:
            results.append(
                CheckResult(
                    key="pacnew",
                    title="Archivos de configuración .pacnew",
                    status="WARN",
                    summary=f"{len(pacnew_files)} archivo(s) .pacnew detectado(s).",
                    detail="\n".join(pacnew_files[:8]),
                    fix_cmd="sudo DIFFPROG=meld pacdiff" if shutil.which("meld") else "sudo pacdiff",
                    fix_label="Abrir pacdiff",
                )
            )

        # Resumen de log
        log_tail = ""
        if os.path.exists(PACMAN_LOG):
            try:
                with open(PACMAN_LOG, "r", encoding="utf-8", errors="replace") as f:
                    lines = f.readlines()[-120:]
                err_lines = [
                    ln.strip()
                    for ln in lines
                    if any(k in ln.lower() for k in ("error", "failed", "warning", "pacnew"))
                ]
                log_tail = "\n".join(err_lines[-25:]) or "Sin avisos recientes en pacman.log."
            except Exception as exc:
                log_tail = f"No se pudo leer pacman.log: {exc}"

        for r in results:
            status_label = STATUS_LABELS.get(r.status, r.status)
            report_lines.append(f"[{status_label}] {r.title}: {r.summary}")
        report_lines.append("\n--- Últimos avisos pacman.log ---")
        report_lines.append(log_tail)

        self.finished_checks.emit(results, "\n".join(report_lines))


class CommandPreviewDialog(QDialog):
    def __init__(self, title: str, cmd: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Confirmar acción - {title}")
        self.setFixedSize(480, 220)
        icon = load_doctor_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.setStyleSheet("background-color: #1e1e1e; color: #ffffff;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        lbl = QLabel("Se abrirá una terminal para ejecutar este comando:")
        lbl.setStyleSheet("color: #cccccc;")
        layout.addWidget(lbl)

        box = QTextEdit()
        box.setReadOnly(True)
        box.setPlainText(cmd)
        box.setStyleSheet("background-color: #121212; color: #81c784; border: 1px solid #333; padding: 8px;")
        layout.addWidget(box)

        row = QHBoxLayout()
        row.addStretch()
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)
        btn_run = QPushButton("Ejecutar en terminal")
        btn_run.setStyleSheet("background-color: #00acc1; color: white; font-weight: bold; padding: 6px 14px;")
        btn_run.clicked.connect(self.accept)
        row.addWidget(btn_cancel)
        row.addWidget(btn_run)
        layout.addLayout(row)


class RepoDoctorWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Sinergia Repo Doctor")
        icon = load_doctor_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.resize(920, 700)
        self.setStyleSheet("QMainWindow { background-color: #121212; color: #ffffff; }")
        self.last_report = ""
        self.worker: DoctorWorker | None = None
        self.init_ui()
        self.run_diagnostics()

    def init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        title = QLabel("🩺 Sinergia Repo Doctor")
        title.setFont(QFont("Sans", 16, QFont.Weight.Bold))
        header.addWidget(title)
        header.addStretch()

        self.btn_scan = QPushButton("🔄 Reanalizar")
        self.btn_scan.setFixedHeight(36)
        self.btn_scan.setStyleSheet("background-color: #00acc1; color: white; font-weight: bold; border-radius: 6px; padding: 0 14px;")
        self.btn_scan.clicked.connect(self.run_diagnostics)
        header.addWidget(self.btn_scan)

        btn_copy = QPushButton("📋 Copiar reporte")
        btn_copy.setFixedHeight(36)
        btn_copy.setStyleSheet("background-color: #2a2a2a; color: white; border-radius: 6px; padding: 0 14px;")
        btn_copy.clicked.connect(self.copy_report)
        header.addWidget(btn_copy)

        layout.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; }")
        self.cards_container = QWidget()
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setSpacing(10)
        self.cards_layout.addStretch()
        scroll.setWidget(self.cards_container)
        layout.addWidget(scroll, stretch=3)

        lbl_log = QLabel("Reporte / Avisos recientes de pacman.log")
        lbl_log.setFont(QFont("Sans", 10, QFont.Weight.Bold))
        lbl_log.setStyleSheet("color: #bbbbbb;")
        layout.addWidget(lbl_log)

        self.report_box = QTextEdit()
        self.report_box.setReadOnly(True)
        self.report_box.setMaximumHeight(170)
        self.report_box.setStyleSheet("background-color: #181818; color: #d0d0d0; border: 1px solid #2b2b2b; border-radius: 6px;")
        layout.addWidget(self.report_box)

    def run_diagnostics(self):
        self.btn_scan.setEnabled(False)
        self.btn_scan.setText("Analizando...")
        self.worker = DoctorWorker()
        self.worker.finished_checks.connect(self.render_results)
        self.worker.start()

    def render_results(self, results: list[CheckResult], report_text: str):
        self.last_report = report_text
        self.report_box.setPlainText(report_text)

        while self.cards_layout.count() > 1:
            item = self.cards_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        colors = {"OK": "#2e7d32", "WARN": "#ef6c00", "ERROR": "#c62828"}
        for r in results:
            card = QFrame()
            card.setStyleSheet("QFrame { background-color: #1a1a1a; border: 1px solid #2d2d2d; border-radius: 8px; }")
            row = QHBoxLayout(card)
            row.setContentsMargins(14, 12, 14, 12)

            status_label = STATUS_LABELS.get(r.status, r.status)
            badge = QLabel(status_label)
            badge.setFixedWidth(92)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setStyleSheet(f"background-color: {colors.get(r.status, '#444')}; color: white; font-weight: bold; border-radius: 5px; padding: 4px;")
            row.addWidget(badge)

            text_col = QVBoxLayout()
            t = QLabel(r.title)
            t.setFont(QFont("Sans", 11, QFont.Weight.Bold))
            s = QLabel(r.summary)
            s.setStyleSheet("color: #dddddd;")
            d = QLabel(r.detail)
            d.setStyleSheet("color: #999999; font-size: 9pt;")
            d.setWordWrap(True)
            text_col.addWidget(t)
            text_col.addWidget(s)
            text_col.addWidget(d)
            row.addLayout(text_col, stretch=1)

            if r.fix_cmd:
                btn = QPushButton(r.fix_label)
                btn.setStyleSheet("background-color: #00acc1; color: white; font-weight: bold; border-radius: 5px; padding: 8px 12px;")
                btn.clicked.connect(lambda _=False, res=r: self.confirm_and_run(res))
                row.addWidget(btn)

            self.cards_layout.insertWidget(self.cards_layout.count() - 1, card)

        self.btn_scan.setEnabled(True)
        self.btn_scan.setText("🔄 Reanalizar")

    def confirm_and_run(self, res: CheckResult):
        assert res.fix_cmd is not None
        if res.requires_confirm_lock:
            ans = QMessageBox.question(
                self,
                "Confirmar limpieza de lock",
                "¿Verificaste que no hay ningún pacman, yay o paru corriendo en otra consola?",
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

        dlg = CommandPreviewDialog(res.title, res.fix_cmd, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        full_cmd = f"{res.fix_cmd}; echo ''; echo 'Listo. Cerrando en 3s...'; sleep 3"
        self._launch_in_terminal(full_cmd)

    def _launch_in_terminal(self, full_cmd: str):
        desktop = get_desktop_env()
        candidates = []
        env_term = os.environ.get("TERMINAL", "").strip()
        if env_term:
            candidates.append(env_term.split()[0])

        if "XFCE" in desktop:
            preferred = ["xfce4-terminal", "konsole", "kgx", "gnome-terminal", "alacritty", "kitty", "xterm"]
        elif "GNOME" in desktop:
            preferred = ["kgx", "gnome-terminal", "ptyxis", "konsole", "xfce4-terminal", "alacritty", "kitty", "xterm"]
        else:
            preferred = ["konsole", "xfce4-terminal", "kgx", "gnome-terminal", "alacritty", "kitty", "xterm"]

        for p in preferred:
            if p not in candidates:
                candidates.append(p)

        term_path = next((shutil.which(c) for c in candidates if shutil.which(c)), None)
        if not term_path:
            QMessageBox.warning(self, "Terminal no encontrada", "No se encontró un emulador de terminal compatible.")
            return

        name = os.path.basename(term_path)
        if name in ("gnome-terminal", "kgx", "ptyxis"):
            args = [term_path, "--", "bash", "-c", full_cmd]
        elif name == "xfce4-terminal":
            args = [term_path, "--disable-server", "-x", "bash", "-c", full_cmd]
        else:
            args = [term_path, "-e", "bash", "-c", full_cmd]

        subprocess.Popen(args, start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def copy_report(self):
        QApplication.clipboard().setText(self.last_report)
        QMessageBox.information(self, "Copiado", "El diagnóstico se copió al portapapeles.")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setDesktopFileName("sinergia-repo-doctor")
    app_icon = load_doctor_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)
    win = RepoDoctorWindow()
    win.show()
    sys.exit(app.exec())
