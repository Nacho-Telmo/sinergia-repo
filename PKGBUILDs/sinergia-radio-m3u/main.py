#!/usr/bin/env python3
import json, os, shutil, socket, subprocess, sys
from pathlib import Path
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices, QFont, QIcon
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

DATA_DIR = Path.home() / ".local" / "share" / "sinergia-radio-m3u"
DATA_FILE = DATA_DIR / "radios.json"
CATEGORIES = ["Noticias", "Deportes", "Rock", "Pop", "Folklore", "Tango", "Cumbia / Tropical", "Electrónica", "Clásica / Jazz", "Variedades"]
LOGO_CANDIDATES = [
    "/usr/share/sinergia-radio-m3u/logo.svg",
    "/usr/share/icons/hicolor/scalable/apps/sinergia-radio-m3u.svg",
    "/usr/share/pixmaps/sinergia-radio-m3u.svg",
    str(Path(__file__).resolve().parent / "logo.svg"),
]


IPC_SOCK = Path("/tmp/sinergia-radio-mpv.sock")

def mpv_cmd(command: list) -> bool:
    if not IPC_SOCK.exists():
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(0.8)
            s.connect(str(IPC_SOCK))
            payload = json.dumps({"command": command}).encode("utf-8") + b"\n"
            s.sendall(payload)
        return True
    except Exception:
        return False

def load_app_icon() -> QIcon:
    for p in LOGO_CANDIDATES:
        if os.path.exists(p):
            ic = QIcon(p)
            if not ic.isNull():
                return ic
    return QIcon.fromTheme("sinergia-radio-m3u")


DEFAULT_RADIOS = [
    {'nombre': 'Radio Nacional Folklórica 98.7 (AR)', 'categoria': 'Folklore', 'url': 'http://sa.mp3.icecast.magma.edge-access.net:7200/sc_rad38', 'favorita': True},
    {'nombre': 'Nacional Rock 93.7 (AR)', 'categoria': 'Rock', 'url': 'http://sa.mp3.icecast.magma.edge-access.net:7200/sc_rad39', 'favorita': True},
    {'nombre': 'Urbana Play 104.3 (AR)', 'categoria': 'Variedades', 'url': 'https://live-ar1.cdnrad.com/hls/radio-285/live.m3u8', 'favorita': True},
    {'nombre': 'RNE Radio Nacional (ES)', 'categoria': 'Noticias', 'url': 'https://dispatcher.rndfnk.com/crtve/rne1/alm/mp3/high', 'favorita': True},
    {'nombre': 'RNE Radio 3 (ES)', 'categoria': 'Rock', 'url': 'https://rtvelivestream.rtve.es/rtvesec/rne/rne_r3_main.m3u8', 'favorita': False},
    {'nombre': 'Cadena SER (ES)', 'categoria': 'Noticias', 'url': 'https://playerservices.streamtheworld.com/api/livestream-redirect/CADENASER.mp3', 'favorita': False},
    {'nombre': 'LOS40 España (ES)', 'categoria': 'Pop', 'url': 'https://playerservices.streamtheworld.com/api/livestream-redirect/LOS40.mp3', 'favorita': False},
    {'nombre': 'Onda Cero (ES)', 'categoria': 'Noticias', 'url': 'https://atres-live.ondacero.es/live/ondacero/master.m3u8', 'favorita': False},
    {'nombre': 'COPE (ES)', 'categoria': 'Noticias', 'url': 'http://wecast-bl02.flumotion.com/copesedes/sevilla.mp3', 'favorita': False},
    {'nombre': 'W Radio México (MX)', 'categoria': 'Noticias', 'url': 'https://playerservices.streamtheworld.com/api/livestream-redirect/WRADIO.mp3', 'favorita': False},
    {'nombre': 'Reactor 105.7 (MX)', 'categoria': 'Rock', 'url': 'https://s2.mexside.net/8002/stream', 'favorita': False},
    {'nombre': 'Caracol Radio (CO)', 'categoria': 'Noticias', 'url': 'https://playerservices.streamtheworld.com/api/livestream-redirect/CARACOL_RADIOAAC.aac', 'favorita': False},
    {'nombre': 'Blu Radio (CO)', 'categoria': 'Noticias', 'url': 'https://playerservices.streamtheworld.com/api/livestream-redirect/BLURADIO.mp3', 'favorita': False},
    {'nombre': 'Radio Cooperativa (CL)', 'categoria': 'Noticias', 'url': 'https://unlimited3-cl.dps.live/cooperativafm/mp3/icecast.audio', 'favorita': False},
    {'nombre': 'Radio Concierto (CL)', 'categoria': 'Variedades', 'url': 'https://playerservices.streamtheworld.com/api/livestream-redirect/CONCIERTO.mp3', 'favorita': False},
    {'nombre': 'El Espectador 810 AM (UY)', 'categoria': 'Noticias', 'url': 'https://espectador-1.nty.uy/', 'favorita': False},
    {'nombre': 'Del Sol FM 99.5 (UY)', 'categoria': 'Variedades', 'url': 'http://radio.dl.uy:9950/radio', 'favorita': False},
]

def load_radios() -> list[dict]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not DATA_FILE.exists():
        seeded = [dict(r) for r in DEFAULT_RADIOS]
        save_radios(seeded)
        return seeded
    try:
        data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            if not data:
                seeded = [dict(r) for r in DEFAULT_RADIOS]
                save_radios(seeded)
                return seeded
            return data
        return []
    except Exception as exc:
        print(f"Error cargando radios: {exc}", file=sys.stderr)
        return []

def save_radios(radios: list[dict]) -> bool:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = DATA_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(radios, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(DATA_FILE)
        return True
    except Exception as exc:
        print(f"Error guardando radios: {exc}", file=sys.stderr)
        return False

def parse_m3u(file_path: str) -> list[dict]:
    parsed, name = [], ""
    for raw in Path(file_path).read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXTINF"):
            name = line.split(",", 1)[1].strip() if "," in line else ""
        elif not line.startswith("#") and line.startswith(("http://", "https://", "rtmp://", "rtsp://")):
            parsed.append({"nombre": name or line.split("/")[-1] or "Radio", "categoria": "Variedades", "url": line, "favorita": False})
            name = ""
    return parsed

class SinergiaRadioM3U(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Sinergia Radio M3U")
        ic = load_app_icon()
        if not ic.isNull():
            self.setWindowIcon(ic)
        self.resize(1040, 680)
        self.setStyleSheet("QMainWindow{background:#121212;color:#fff;}QGroupBox{background:#1a1a1a;border:1px solid #2b2b2b;border-radius:8px;margin-top:10px;padding:14px;font-weight:bold;color:#00acc1;}QLabel,QCheckBox{color:#e0e0e0;}QLineEdit,QComboBox{background:#121212;color:#fff;border:1px solid #333;border-radius:6px;padding:6px 8px;}QTableWidget{background:#1a1a1a;color:#fff;border:1px solid #2b2b2b;border-radius:8px;gridline-color:#2b2b2b;}QTableWidget::item:selected{background:#00acc1;color:#fff;}QHeaderView::section{background:#222;color:#00acc1;padding:8px;border:none;font-weight:bold;}QStatusBar{background:#1a1a1a;color:#cfd8dc;}")
        self.radios = load_radios()
        self.editing_url = None
        self.mpv_path = shutil.which("mpv")
        self.player_proc = None
        self.volume = 80
        self.muted = False
        self.paused = False
        self.init_ui()
        self.refresh_table()

    def init_ui(self):
        c = QWidget(); self.setCentralWidget(c)
        lay = QVBoxLayout(c); lay.setContentsMargins(16, 16, 16, 16); lay.setSpacing(12)
        hdr = QHBoxLayout()
        t = QLabel("Sinergia Radio M3U"); t.setFont(QFont("Sans", 16, QFont.Weight.Bold))
        self.lbl_count = QLabel(""); self.lbl_count.setStyleSheet("color:#00acc1;font-weight:bold;")
        hdr.addWidget(t); hdr.addStretch(); hdr.addWidget(self.lbl_count); lay.addLayout(hdr)

        self.form_box = QGroupBox("Nueva emisora"); fl = QHBoxLayout(self.form_box)
        self.name_in = QLineEdit(); self.name_in.setPlaceholderText("Nombre")
        self.cat_in = QComboBox(); self.cat_in.addItems(CATEGORIES)
        self.url_in = QLineEdit(); self.url_in.setPlaceholderText("https://...")
        self.fav_cb = QCheckBox("Favorita")
        self.btn_save = QPushButton("Guardar"); self.btn_save.setStyleSheet("background:#00acc1;color:#fff;font-weight:bold;padding:8px 16px;border-radius:6px;")
        self.btn_save.clicked.connect(self.save_item)
        for w in (QLabel("Nombre:"), self.name_in, QLabel("Cat:"), self.cat_in, QLabel("URL:"), self.url_in, self.fav_cb, self.btn_save):
            fl.addWidget(w)
        lay.addWidget(self.form_box)

        act = QHBoxLayout()
        self.search_in = QLineEdit(); self.search_in.setPlaceholderText("Buscar..."); self.search_in.setFixedWidth(200); self.search_in.textChanged.connect(self.refresh_table)
        self.filter_cat = QComboBox(); self.filter_cat.addItems(["Todas", "Solo favoritas"] + CATEGORIES); self.filter_cat.currentTextChanged.connect(self.refresh_table)
        self.btn_edit = QPushButton("Editar"); self.btn_edit.setEnabled(False); self.btn_edit.clicked.connect(self.edit_item)
        self.btn_cancel = QPushButton("Cancelar"); self.btn_cancel.setVisible(False); self.btn_cancel.clicked.connect(self.cancel_edit)
        self.btn_del = QPushButton("Eliminar"); self.btn_del.setEnabled(False); self.btn_del.clicked.connect(self.del_item)
        b_imp = QPushButton("Importar M3U"); b_imp.clicked.connect(self.import_m3u)
        b_exp = QPushButton("Exportar M3U"); b_exp.clicked.connect(self.export_m3u)
        for w in (self.search_in, self.filter_cat): act.addWidget(w)
        act.addStretch()
        b_base = QPushButton("Cargar base"); b_base.setToolTip("Agregar radios latinas y españolas faltantes"); b_base.clicked.connect(self.seed_defaults)
        for w in (self.btn_edit, self.btn_cancel, self.btn_del, b_base, b_imp, b_exp): act.addWidget(w)
        lay.addLayout(act)

        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["Fav", "Nombre", "Categoría", "URL"])
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl.itemSelectionChanged.connect(self.on_sel)
        self.tbl.doubleClicked.connect(self.play_sel)
        lay.addWidget(self.tbl, stretch=1)

        pb = QHBoxLayout()
        self.lbl_now = QLabel("En espera.")
        self.btn_prev = QPushButton("⏮"); self.btn_prev.setToolTip("Anterior"); self.btn_prev.clicked.connect(self.play_prev)
        self.btn_play = QPushButton("▶"); self.btn_play.setEnabled(False); self.btn_play.setToolTip("Reproducir"); self.btn_play.clicked.connect(self.play_sel)
        self.btn_pause = QPushButton("⏸"); self.btn_pause.setEnabled(False); self.btn_pause.setToolTip("Pausar / Reanudar"); self.btn_pause.clicked.connect(self.toggle_pause)
        self.btn_stop = QPushButton("⏹"); self.btn_stop.setEnabled(False); self.btn_stop.setToolTip("Detener"); self.btn_stop.clicked.connect(self.stop_pb)
        self.btn_next = QPushButton("⏭"); self.btn_next.setToolTip("Siguiente"); self.btn_next.clicked.connect(self.play_next)
        self.btn_vol_down = QPushButton("Vol -"); self.btn_vol_down.clicked.connect(lambda: self.change_volume(-10))
        self.lbl_vol = QLabel(f"{self.volume}%")
        self.btn_vol_up = QPushButton("Vol +"); self.btn_vol_up.clicked.connect(lambda: self.change_volume(10))
        self.btn_mute = QPushButton("Mute"); self.btn_mute.clicked.connect(self.toggle_mute)
        for w in (self.lbl_now, self.btn_prev, self.btn_play, self.btn_pause, self.btn_stop, self.btn_next, self.btn_vol_down, self.lbl_vol, self.btn_vol_up, self.btn_mute):
            pb.addWidget(w, stretch=1 if w is self.lbl_now else 0)
        lay.addLayout(pb)
        self.statusBar().showMessage("mpv listo" if self.mpv_path else "Sin mpv: abre en reproductor externo")

    def on_sel(self):
        ok = self.tbl.currentRow() >= 0
        for b in (self.btn_edit, self.btn_del, self.btn_play): b.setEnabled(ok)

    def filtered(self):
        q, cat = self.search_in.text().strip().lower(), self.filter_cat.currentText()
        rows = self.radios
        if cat == "Solo favoritas": rows = [r for r in rows if r.get("favorita")]
        elif cat != "Todas": rows = [r for r in rows if r.get("categoria") == cat]
        if q: rows = [r for r in rows if q in r.get("nombre", "").lower() or q in r.get("url", "").lower()]
        return sorted(rows, key=lambda r: (not bool(r.get("favorita")), r.get("nombre", "").lower()))

    def save_item(self):
        n, cat, u, fav = self.name_in.text().strip(), self.cat_in.currentText(), self.url_in.text().strip(), self.fav_cb.isChecked()
        if not n or not u.startswith(("http://", "https://", "rtmp://", "rtsp://")):
            QMessageBox.warning(self, "Datos inválidos", "Completá nombre y URL válida."); return
        rem = {u} | ({self.editing_url} if self.editing_url else set())
        new = [r for r in self.radios if r.get("url") not in rem] + [{"nombre": n, "categoria": cat, "url": u, "favorita": fav}]
        if not save_radios(new): QMessageBox.critical(self, "Error", "No se pudo guardar."); return
        self.radios = new; self.cancel_edit(True); self.refresh_table()

    def edit_item(self):
        row = self.tbl.currentRow()
        if row < 0: return
        u = self.tbl.item(row, 3).text()
        r = next((x for x in self.radios if x.get("url") == u), None)
        if not r: return
        self.editing_url = u; self.name_in.setText(r["nombre"]); self.cat_in.setCurrentText(r["categoria"]); self.url_in.setText(u); self.fav_cb.setChecked(bool(r.get("favorita")))
        self.form_box.setTitle("Editando emisora"); self.btn_save.setText("Actualizar"); self.btn_cancel.setVisible(True)

    def cancel_edit(self, silent=False):
        self.editing_url = None; self.form_box.setTitle("Nueva emisora"); self.btn_save.setText("Guardar"); self.btn_cancel.setVisible(False)
        self.name_in.clear(); self.url_in.clear(); self.fav_cb.setChecked(False)

    def del_item(self):
        row = self.tbl.currentRow()
        if row < 0: return
        n, u = self.tbl.item(row, 1).text(), self.tbl.item(row, 3).text()
        if QMessageBox.question(self, "Eliminar", f"¿Eliminar {n}?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            new = [r for r in self.radios if r.get("url") != u]
            if save_radios(new):
                self.radios = new; self.cancel_edit(True); self.refresh_table()


    def seed_defaults(self):
        seen = {r.get("url") for r in self.radios}
        added = 0
        for r in DEFAULT_RADIOS:
            if r["url"] not in seen:
                self.radios.append(dict(r)); seen.add(r["url"]); added += 1
        if added:
            save_radios(self.radios); self.refresh_table()
        self.statusBar().showMessage(f"Base latina/española: {added} agregadas.", 4000)

    def import_m3u(self):
        p, _ = QFileDialog.getOpenFileName(self, "Importar M3U", str(Path.home()), "M3U (*.m3u *.m3u8)")
        if not p: return
        seen = {r.get("url") for r in self.radios}; added = 0
        for it in parse_m3u(p):
            if it["url"] not in seen: self.radios.append(it); seen.add(it["url"]); added += 1
        if added: save_radios(self.radios)
        self.refresh_table(); self.statusBar().showMessage(f"Importadas {added}.", 4000)

    def export_m3u(self):
        rows = self.filtered()
        if not rows: return
        p, _ = QFileDialog.getSaveFileName(self, "Exportar M3U", str(Path.home() / "radios.m3u"), "M3U (*.m3u)")
        if not p: return
        if not p.endswith((".m3u", ".m3u8")): p += ".m3u"
        lines = ["#EXTM3U"] + [f"#EXTINF:-1,{r['nombre']}\n{r['url']}" for r in rows]
        Path(p).write_text("\n".join(lines) + "\n", encoding="utf-8")

    def play_sel(self):
        row = self.tbl.currentRow()
        if row < 0: return
        n, u = self.tbl.item(row, 1).text(), self.tbl.item(row, 3).text()
        if not self.mpv_path: QDesktopServices.openUrl(QUrl(u)); return
        self.stop_pb()
        try:
            IPC_SOCK.unlink(missing_ok=True)
        except Exception:
            pass
        self.player_proc = subprocess.Popen(
            [
                self.mpv_path, "--no-video", "--quiet",
                "--user-agent=Mozilla/5.0",
                f"--volume={self.volume}",
                f"--input-ipc-server={IPC_SOCK}",
                u,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.paused = False
        self.btn_pause.setEnabled(True); self.btn_pause.setText("⏸")
        self.btn_stop.setEnabled(True)
        self.lbl_now.setText(f"Reproduciendo: {n}")

    def toggle_pause(self):
        if not self.player_proc or self.player_proc.poll() is not None: return
        if mpv_cmd(["cycle", "pause"]):
            self.paused = not self.paused
            self.btn_pause.setText("▶" if self.paused else "⏸")
            self.statusBar().showMessage("Pausado." if self.paused else "Reanudado.", 2000)

    def change_volume(self, delta: int):
        self.volume = max(0, min(130, self.volume + delta))
        self.lbl_vol.setText(f"{self.volume}%")
        mpv_cmd(["set_property", "volume", self.volume])
        self.statusBar().showMessage(f"Volumen: {self.volume}%", 1800)

    def toggle_mute(self):
        self.muted = not self.muted
        mpv_cmd(["set_property", "mute", self.muted])
        self.btn_mute.setText("Unmute" if self.muted else "Mute")
        self.statusBar().showMessage("Silenciado." if self.muted else "Audio activo.", 1800)

    def play_prev(self):
        total = self.tbl.rowCount()
        if total == 0: return
        cur = self.tbl.currentRow()
        self.tbl.selectRow((cur - 1) % total if cur >= 0 else 0)
        self.play_sel()

    def play_next(self):
        total = self.tbl.rowCount()
        if total == 0: return
        cur = self.tbl.currentRow()
        self.tbl.selectRow((cur + 1) % total if cur >= 0 else 0)
        self.play_sel()

    def stop_pb(self):
        if self.player_proc and self.player_proc.poll() is None:
            self.player_proc.terminate()
            try:
                self.player_proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.player_proc.kill()
        self.player_proc = None; self.paused = False
        self.btn_pause.setEnabled(False); self.btn_pause.setText("⏸")
        self.btn_stop.setEnabled(False); self.lbl_now.setText("En espera.")
        try:
            IPC_SOCK.unlink(missing_ok=True)
        except Exception:
            pass
    def refresh_table(self):
        rows = self.filtered(); self.tbl.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = ["★" if r.get("favorita") else "☆", r.get("nombre", ""), r.get("categoria", ""), r.get("url", "")]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c in (0, 2): it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.tbl.setItem(i, c, it)
        self.on_sel(); self.lbl_count.setText(f"{len(rows)} emisoras")

    def closeEvent(self, e):
        self.stop_pb(); super().closeEvent(e)

if __name__ == "__main__":
    app = QApplication(sys.argv); app.setDesktopFileName("sinergia-radio-m3u")
    ic = load_app_icon()
    if not ic.isNull(): app.setWindowIcon(ic)
    w = SinergiaRadioM3U(); w.show(); sys.exit(app.exec())
