#!/usr/bin/env python3
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import QByteArray, QEvent, Qt, QUrl, pyqtSlot
from PyQt6.QtGui import QCursor, QDesktopServices, QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton,
    QVBoxLayout, QWidget, QStackedWidget, QSizePolicy
)

APP_VERSION = "3.0.0"
AUTOSTART_PATH = os.path.expanduser("~/.config/autostart/sinergia-welcome.desktop")
SYSTEM_AUTOSTART_PATH = "/etc/xdg/autostart/sinergia-welcome.desktop"
SCRIPT_DIR = Path(__file__).resolve().parent

ICONS_JSON_CANDIDATES = [
    SCRIPT_DIR / "icons.json",
    Path("/usr/share/sinergia-welcome/icons.json"),
]
LOGO_CANDIDATES = [
    str(SCRIPT_DIR / "welcome.svg"),
    "/usr/share/sinergia-welcome/welcome.svg",
    "/usr/share/icons/hicolor/scalable/apps/welcome.svg",
    "/usr/share/icons/hicolor/scalable/apps/sinergia-welcome.svg",
    "/usr/share/pixmaps/welcome.svg",
    "/usr/share/pixmaps/sinergia-welcome.svg",
]

CYAN_L, CYAN_D = "#0097a7", "#26c6da"
NEUTRAL_L, NEUTRAL_D = "#475569", "#e2e8f0"
WARM_AMBER = "#f59e0b"


def load_icons_catalog() -> tuple[dict, dict]:
    for candidate in ICONS_JSON_CANDIDATES:
        if candidate.exists():
            try:
                with open(candidate, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("icons"):
                    return data["icons"], data.get("_meta", {})
            except Exception as e:
                print(f"Error leyendo {candidate}: {e}")

    return {
        "dot": '<circle cx="12" cy="12" r="9"/>',
        "rocket": '<path d="M4.5 16.5c-1.5 1.26-2 5-2 5s3.74-.5 5-2c.71-.84.7-2.13-.09-2.91a2.18 2.18 0 0 0-2.91-.09Z"/>',
        "info": '<circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/>',
        "search": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
        "wiki": '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>'
    }, {
        "viewBox": "0 0 24 24",
        "stroke-width": 1.8,
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
        "fill": "none",
        "recolor_token": "currentColor",
    }


ICONS, ICONS_META = load_icons_catalog()


def _wrap_svg(body: str, color: str) -> str:
    m = ICONS_META
    body_tinted = body.replace(m.get("recolor_token", "currentColor"), color)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{m.get("viewBox", "0 0 24 24")}" '
        f'fill="{m.get("fill", "none")}" stroke="{color}" '
        f'stroke-width="{m.get("stroke-width", 1.8)}" '
        f'stroke-linecap="{m.get("stroke-linecap", "round")}" '
        f'stroke-linejoin="{m.get("stroke-linejoin", "round")}">{body_tinted}</svg>'
    )


def render_svg_icon(key: str, color: str, size: int = 22) -> QPixmap:
    renderer = QSvgRenderer(QByteArray(_wrap_svg(ICONS.get(key, ICONS.get("dot", "")), color).encode("utf-8")))
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(p)
    p.end()
    return pm


def render_logo(size: int = 48) -> QPixmap:
    for path in LOGO_CANDIDATES:
        p = Path(path)
        if p.exists() and p.suffix.lower() == ".svg":
            try:
                r = QSvgRenderer(str(p))
                pm = QPixmap(size, size)
                pm.fill(Qt.GlobalColor.transparent)
                painter = QPainter(pm)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                r.render(painter)
                painter.end()
                if not pm.isNull():
                    return pm
            except Exception:
                pass
        elif p.exists() and p.suffix.lower() in (".png", ".jpg", ".jpeg"):
            pm = QPixmap(str(p)).scaled(
                size, size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            if not pm.isNull():
                return pm
    return render_svg_icon("rocket", CYAN_D, size - 8)


def detect_desktop() -> str:
    return (
        os.environ.get("XDG_CURRENT_DESKTOP", "").split(":")[0].strip()
        or os.environ.get("DESKTOP_SESSION", "Desconocido").capitalize()
        or "Desconocido"
    )


def detect_kernel() -> str:
    return platform.release()


def _read_system_metrics() -> tuple[str, str, str]:
    ram_str = disk_str = uptime_str = "—"
    try:
        mem = {}
        with open("/proc/meminfo", encoding="utf-8") as f:
            for line in f:
                if line.startswith(("MemTotal:", "MemAvailable:")):
                    key, val = line.split(":", 1)
                    mem[key.strip()] = int(val.split()[0])
        total_mem = mem.get("MemTotal", 0)
        avail_mem = mem.get("MemAvailable", 0)
        if total_mem > 0 and avail_mem >= 0:
            ram_str = f"{int((total_mem - avail_mem) / total_mem * 100)}%"
    except Exception:
        ram_str = "—"

    try:
        _, used_disk, total_disk = shutil.disk_usage("/")
        if total_disk > 0:
            disk_str = f"{int(used_disk / total_disk * 100)}%"
    except Exception:
        disk_str = "—"

    try:
        with open("/proc/uptime", encoding="utf-8") as f:
            uptime_sec = float(f.read().split()[0])
        hours, mins = int(uptime_sec // 3600), int((uptime_sec % 3600) // 60)
        uptime_str = f"{hours}h {mins}m"
    except Exception:
        uptime_str = "—"

    return ram_str, disk_str, uptime_str


def get_system_stats() -> str:
    ram_str, disk_str, uptime_str = _read_system_metrics()
    return f"Uso de RAM: {ram_str}\nDisco (/): {disk_str}\nEncendido: {uptime_str}"


class ToolButton(QPushButton):
    def __init__(self, icon_key: str, title: str, subtitle: str, role: str = "normal", parent=None):
        super().__init__(parent)
        self._icon_key = icon_key
        self._role = role
        self._title = title
        self._subtitle = subtitle

        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setMinimumHeight(56)
        self.setFlat(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 6, 12, 6)
        lay.setSpacing(10)

        self.icon_box = QLabel()
        self.icon_box.setFixedSize(32, 32)
        self.icon_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.icon_box, 0, Qt.AlignmentFlag.AlignVCenter)

        txt = QVBoxLayout()
        txt.setSpacing(2)
        txt.setContentsMargins(0, 0, 0, 0)

        self.lbl_title = QLabel(title)
        self.lbl_title.setStyleSheet("font-weight: bold; font-size: 10pt;")
        self.lbl_sub = QLabel(subtitle)
        self.lbl_sub.setStyleSheet("font-size: 8.5pt;")

        txt.addWidget(self.lbl_title)
        txt.addWidget(self.lbl_sub)
        lay.addLayout(txt, 1)

    def apply_theme(self, is_light: bool):
        c_title = "#1d1d1f" if is_light else "#f1f3f5"
        c_sub = "#5f6368" if is_light else "#9aa0a6"

        bg = "#ffffff" if is_light else "#181b20"
        hov = "#f4f6f8" if is_light else "#20242c"
        border = "rgba(0,0,0,0.1)" if is_light else "rgba(255,255,255,0.06)"

        if self._role == "primary":
            ic, i_bg = (CYAN_L, "rgba(0, 151, 167, 0.14)") if is_light else (CYAN_D, "rgba(38, 198, 218, 0.16)")
        elif self._role == "warn":
            ic, i_bg = WARM_AMBER, ("rgba(245, 158, 11, 0.14)" if is_light else "rgba(245, 158, 11, 0.16)")
        else:
            ic, i_bg = (NEUTRAL_L, "rgba(71, 85, 105, 0.08)") if is_light else (NEUTRAL_D, "rgba(226, 232, 240, 0.08)")

        self.icon_box.setStyleSheet(f"background-color: {i_bg}; border-radius: 8px;")
        self.icon_box.setPixmap(render_svg_icon(self._icon_key, ic, 20))
        self.lbl_title.setStyleSheet(f"color: {c_title}; font-weight: bold; font-size: 10pt;")
        self.lbl_sub.setStyleSheet(f"color: {c_sub}; font-size: 8.5pt;")

        self.setStyleSheet(f"""
            ToolButton {{
                background: {bg};
                border: 1px solid {border};
                border-radius: 10px;
                text-align: left;
            }}
            ToolButton:hover {{ background: {hov}; border-color: {ic}; }}
        """)


class HeaderWidget(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("appHeader")
        self.setFixedHeight(76)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(12)

        self.logo = QLabel()
        self.logo.setFixedSize(48, 48)
        self.logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.logo.setPixmap(render_logo(48))
        lay.addWidget(self.logo)

        txt = QVBoxLayout()
        txt.setSpacing(0)
        self.title = QLabel("SinergiaLinux")
        self.title.setStyleSheet("font-weight: bold; font-size: 16pt;")
        self.subtitle = QLabel("Centro de Control")
        self.subtitle.setStyleSheet("font-size: 10pt;")
        txt.addWidget(self.title)
        txt.addWidget(self.subtitle)
        lay.addLayout(txt, 1)

        self.chip = QLabel(f"{detect_desktop()} · Kernel {detect_kernel()}")
        self.chip.setStyleSheet("font-size: 9pt;")
        self.chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.chip.setFixedHeight(24)
        lay.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignVCenter)

    def apply_theme(self, is_light: bool):
        gt, gb = ("#e6f7fa", "#f4f6f8") if is_light else ("#0f1a1e", "#101216")
        c_t, c_s = ("#1d1d1f", "#5f6368") if is_light else ("#f1f3f5", "#9aa0a6")
        c_bg, c_c = ("rgba(0, 151, 167, 0.14)", "#00838f") if is_light else ("rgba(38, 198, 218, 0.18)", "#4dd0e1")

        self.setStyleSheet(
            f"HeaderWidget#appHeader {{ border-top-left-radius: 12px; border-top-right-radius: 12px; "
            f"border: none; background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {gt}, stop:1 {gb}); }}"
        )
        self.title.setStyleSheet(f"color: {c_t}; font-weight: bold; font-size: 16pt;")
        self.subtitle.setStyleSheet(f"color: {c_s}; font-size: 10pt;")
        self.chip.setStyleSheet(
            f"background-color: {c_bg}; color: {c_c}; border-radius: 12px; "
            f"padding: 2px 10px; font-weight: bold; font-size: 9pt;"
        )


class SinergiaWelcome(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setProperty("class", "sinergia-welcome")
        for c in LOGO_CANDIDATES:
            if Path(c).exists():
                self.setWindowIcon(QIcon(c))
                break

        self.setWindowTitle("Sinergia Welcome - Centro de Control")
        self.setMinimumSize(820, 600)
        self.resize(940, 680)
        self.init_ui()
        self.actualizar_estilo()

    def init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(14, 14, 14, 12)
        root.setSpacing(10)

        self.header = HeaderWidget()
        root.addWidget(self.header)

        tab_bar_layout = QHBoxLayout()
        tab_bar_layout.setSpacing(0)

        self.btn_tab_welcome = QPushButton("Bienvenida")
        self.btn_tab_tools = QPushButton("Herramientas")
        self.tab_buttons = [self.btn_tab_welcome, self.btn_tab_tools]

        for btn in self.tab_buttons:
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.setFixedSize(140, 36)
            tab_bar_layout.addWidget(btn)

        self.btn_tab_welcome.clicked.connect(lambda: self.switch_tab(0))
        self.btn_tab_tools.clicked.connect(lambda: self.switch_tab(1))

        center_tabs = QHBoxLayout()
        center_tabs.addStretch()
        center_tabs.addLayout(tab_bar_layout)
        center_tabs.addStretch()
        root.addLayout(center_tabs)

        self.stack = QStackedWidget()
        self.tab_welcome = QWidget()
        self.tab_tools = QWidget()
        self.stack.addWidget(self.tab_welcome)
        self.stack.addWidget(self.tab_tools)
        root.addWidget(self.stack, 1)

        self.setup_welcome_tab()
        self.setup_tools_tab()
        self.switch_tab(0)

        footer = QHBoxLayout()
        footer.setContentsMargins(4, 4, 4, 0)
        if not os.path.exists(AUTOSTART_PATH) and not os.path.exists(SYSTEM_AUTOSTART_PATH):
            try:
                self.crear_archivo_autostart(hidden=False)
            except Exception as e:
                print(f"No se pudo crear autostart: {e}")

        self.chk_autostart = QCheckBox("Mostrar esta ventana al iniciar el sistema")
        self.chk_autostart.setObjectName("chkAutostart")
        self.chk_autostart.setStyleSheet("font-size: 9pt;")
        self.chk_autostart.setChecked(self.is_autostart_enabled())
        self.chk_autostart.toggled.connect(self.toggle_autostart)
        self.chk_autostart.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        footer.addWidget(self.chk_autostart, 1)

        self.lbl_version = QLabel(f"v{APP_VERSION}")
        self.lbl_version.setObjectName("lblVersion")
        self.lbl_version.setStyleSheet("font-size: 8pt; margin-right: 8px;")
        footer.addWidget(self.lbl_version, 0)

        self.btn_about = QPushButton()
        self.btn_about.setObjectName("btnAbout")
        self.btn_about.setFixedSize(24, 24)
        self.btn_about.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_about.setToolTip("Acerca de Sinergia Welcome")
        self.btn_about.clicked.connect(self.open_about)
        footer.addWidget(self.btn_about, 0)

        root.addLayout(footer)

    def switch_tab(self, index):
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.tab_buttons):
            btn.setProperty("active", i == index)
        self.update_tab_styles()

    def update_tab_styles(self):
        palette = QApplication.palette()
        is_light = palette.color(palette.ColorRole.Window).lightness() > 128

        if is_light:
            t_p, t_m, s_c = "#1d1d1f", "#5f6368", "#00838f"
            tab_bg, tab_bg_hov = "transparent", "#e1e5ea"
        else:
            t_p, t_m, s_c = "#f1f3f5", "#9aa0a6", "#4dd0e1"
            tab_bg, tab_bg_hov = "transparent", "#1f242b"

        for btn in self.tab_buttons:
            is_active = btn.property("active")
            bg = tab_bg_hov if is_active else tab_bg
            color = s_c if is_active else t_m
            b_border = f"2px solid {s_c}" if is_active else "2px solid transparent"

            btn.setStyleSheet(f"""
                QPushButton {{
                    background: {bg};
                    color: {color};
                    font-weight: bold;
                    font-size: 10.5pt;
                    border: none;
                    border-bottom: {b_border};
                    border-top-left-radius: 8px;
                    border-top-right-radius: 8px;
                }}
                QPushButton:hover {{
                    background: {tab_bg_hov};
                    color: {t_p};
                }}
            """)

    def setup_welcome_tab(self):
        lay = QVBoxLayout(self.tab_welcome)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(20)

        main_h = QHBoxLayout()
        main_h.setSpacing(24)

        left = QVBoxLayout()
        left.setSpacing(12)

        self.state_card = QFrame()
        self.state_card.setObjectName("stateCard")
        sl = QVBoxLayout(self.state_card)
        sl.setContentsMargins(16, 16, 16, 16)
        sl.setSpacing(8)

        self.lbl_state_title = QLabel("Estado del sistema")
        self.lbl_state_title.setStyleSheet("font-weight: bold; font-size: 10pt;")
        sl.addWidget(self.lbl_state_title)

        self.lbl_state_body = QLabel(get_system_stats())
        self.lbl_state_body.setStyleSheet("font-size: 9.5pt;")
        sl.addWidget(self.lbl_state_body)
        left.addWidget(self.state_card)

        self.btn_update = ToolButton("update", "Actualizar Sistema", "Pacman + AUR en un clic", role="primary")
        self.btn_update.clicked.connect(self.on_update_clicked)
        left.addWidget(self.btn_update)

        self.btn_store = ToolButton("store", "Sinergia Store", "Tienda de aplicaciones", role="primary")
        self.btn_store.clicked.connect(self.on_store_clicked)
        left.addWidget(self.btn_store)
        left.addStretch()

        main_h.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(12)

        self.big_logo = QLabel()
        self.big_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.big_logo.setPixmap(render_logo(80))
        right.addWidget(self.big_logo)

        self.lbl_comunidad = QLabel("Recursos y Comunidad")
        self.lbl_comunidad.setStyleSheet("font-weight: bold; font-size: 11pt;")
        self.lbl_comunidad.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right.addWidget(self.lbl_comunidad)

        com_box = QVBoxLayout()
        com_box.setSpacing(8)

        self.btn_yt = ToolButton("youtube", "YouTube", "@Sinergia-Comunidad-Linuxera", role="normal")
        self.btn_yt.clicked.connect(self.open_yt)
        self.btn_tg = ToolButton("telegram", "Telegram", "Canal de la Comunidad", role="normal")
        self.btn_tg.clicked.connect(self.open_tg)
        self.btn_wiki = ToolButton("wiki", "Instalador / Guía", "Sinergia Installer", role="normal")
        self.btn_wiki.clicked.connect(self.open_wiki)
        self.btn_repo = ToolButton("repo", "Sitio Web Oficial", "Repositorio Sinergia", role="normal")
        self.btn_repo.clicked.connect(self.open_repo)

        for b in [self.btn_yt, self.btn_tg, self.btn_wiki, self.btn_repo]:
            com_box.addWidget(b)

        right.addLayout(com_box)
        right.addStretch()

        main_h.addLayout(right, 1)
        lay.addLayout(main_h)
        lay.addStretch()

    def setup_tools_tab(self):
        lay = QVBoxLayout(self.tab_tools)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(12)

        self.search_bar = QLineEdit()
        self.search_bar.setPlaceholderText("🔍 Buscar herramienta...")
        self.search_bar.setFixedHeight(36)
        self.search_bar.textChanged.connect(self.filter_tools)
        lay.addWidget(self.search_bar)

        self.lbl_tools = QLabel("Todas las Herramientas")
        self.lbl_tools.setStyleSheet("font-weight: bold; font-size: 11pt; margin-top: 6px;")
        lay.addWidget(self.lbl_tools)

        grid = QGridLayout()
        grid.setSpacing(10)

        tools = [
            ("mirrors", "Refrescar Mirrors", "Optimizar servidores", self.on_mirrors_clicked, "normal"),
            ("clean", "Limpiar Caché", "Huérfanos y temporales", self.on_clean_clicked, "normal"),
            ("info", "Info Sistema", "Datos del hardware", self.on_info_clicked, "normal"),
            ("net", "Probar Red", "Test de conexión", self.on_net_clicked, "normal"),
            ("iso", "Grabar ISO", "DD Burner", self.on_burner_clicked, "normal"),
            ("services", "Servicios", "Gestor systemd", self.on_services_clicked, "normal"),
            ("aur", "AUR Helper", "Paquetes comunidad", self.on_aur_clicked, "normal"),
            ("logs", "Ver Logs", "Errores del sistema", self.on_logs_clicked, "normal"),
            ("dns", "DNS Manager", "Configurar DNS", self.on_dns_clicked, "normal"),
            ("top", "Sinergia Top", "Monitor TUI", self.on_top_clicked, "normal"),
            ("codec", "Codec Fixer", "Reparar multimedia", self.on_codec_clicked, "normal"),
            ("peripherals", "Periféricos", "Impresoras y más", self.on_perifericos_clicked, "normal"),
            ("doctor", "Repo Doctor", "Diagnóstico de pacman", self.on_repo_doctor_clicked, "normal"),
            ("grub", "GRUB Manager", "Configurar arranque GRUB", self.on_grub_manager_clicked, "normal"),
            ("drivers", "Kernel Manager", "Instalar y quitar kernels", self.on_kernel_manager_clicked, "normal"),
        ]

        self.grid_buttons = []
        for i, (icon_key, title, subtitle, slot, role) in enumerate(tools):
            btn = ToolButton(icon_key, title, subtitle, role)
            btn.clicked.connect(slot)
            grid.addWidget(btn, i // 3, i % 3)
            self.grid_buttons.append(btn)

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        lay.addLayout(grid)
        lay.addStretch()

    def filter_tools(self, text):
        t = text.lower()
        for btn in self.grid_buttons:
            visible = t in btn._title.lower() or t in btn._subtitle.lower()
            btn.setVisible(visible)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.ApplicationPaletteChange:
            self.actualizar_estilo()
        super().changeEvent(event)

    def actualizar_estilo(self):
        palette = QApplication.palette()
        is_light = palette.color(palette.ColorRole.Window).lightness() > 128

        if is_light:
            w_bg, t_p, t_m = "#f4f6f8", "#1d1d1f", "#5f6368"
            c_bg, c_bd, s_c = "#ffffff", "#e1e5ea", "#00838f"
            btn_a_hov = "#eef2f5"
            search_bg, search_bd = "#ffffff", "#e1e5ea"
        else:
            w_bg, t_p, t_m = "#101216", "#f1f3f5", "#9aa0a6"
            c_bg, c_bd, s_c = "#181b20", "rgba(255, 255, 255, 0.06)", "#4dd0e1"
            btn_a_hov = "#20242c"
            search_bg, search_bd = "#181b20", "rgba(255,255,255,0.1)"

        self.header.apply_theme(is_light)
        for b in [
            self.btn_update, self.btn_store, self.btn_yt,
            self.btn_tg, self.btn_wiki, self.btn_repo, *self.grid_buttons
        ]:
            b.apply_theme(is_light)

        self.btn_about.setIcon(QIcon(render_svg_icon("info", t_m, 20)))
        self.update_tab_styles()

        self.setStyleSheet(f"""
            QMainWindow {{ background-color: {w_bg}; }}
            QLabel {{ color: {t_p}; }}
            QLabel#lblVersion {{ color: {t_m}; }}
            QCheckBox#chkAutostart {{ color: {s_c}; font-weight: bold; }}
            QFrame#stateCard {{ background-color: {c_bg}; border: 1px solid {c_bd}; border-radius: 12px; }}
            QLineEdit {{
                background: {search_bg};
                color: {t_p};
                border: 1px solid {search_bd};
                border-radius: 8px;
                padding: 4px 12px;
                font-size: 10pt;
            }}
            QLineEdit:focus {{ border-color: {s_c}; }}
            QPushButton#btnAbout {{ background: transparent; border: none; border-radius: 12px; }}
            QPushButton#btnAbout:hover {{ background-color: {btn_a_hov}; }}
        """)
        for lbl in (self.lbl_tools, self.lbl_comunidad):
            lbl.setStyleSheet(f"color: {s_c}; font-weight: bold; font-size: 11pt;")
        self.lbl_state_title.setStyleSheet(f"color: {s_c}; font-weight: bold; font-size: 10pt;")
        self.lbl_state_body.setStyleSheet(f"color: {t_m}; font-size: 9.5pt;")

    # --- Slots de acciones ---
    @pyqtSlot()
    def on_update_clicked(self):
        cmd = (
            "sudo pacman -Syu --noconfirm && "
            "{ if command -v yay >/dev/null 2>&1; then yay -Syu --noconfirm; elif command -v paru >/dev/null 2>&1; then paru -Syu --noconfirm; fi; } && "
            "echo '' && echo '¡Actualización completada con éxito!' && sleep 8"
        )
        self.run_in_terminal(cmd)

    @pyqtSlot()
    def on_store_clicked(self):
        self.run_app("sinergia-store")

    @pyqtSlot()
    def on_mirrors_clicked(self):
        self.run_app("sinergia-reflector-top")

    @pyqtSlot()
    def on_clean_clicked(self):
        reply = QMessageBox.question(
            self,
            "Confirmar Limpieza",
            "¿Seguro que deseas limpiar la caché y paquetes huérfanos?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.run_app("sinergia-cleaner")

    @pyqtSlot()
    def on_burner_clicked(self):
        self.run_app("sinergia-dd-burner")

    @pyqtSlot()
    def on_services_clicked(self):
        self.run_app("sinergia-service-manager")

    @pyqtSlot()
    def on_aur_clicked(self):
        self.run_app("sinergia-aur-helper")

    @pyqtSlot()
    def on_top_clicked(self):
        self.run_in_terminal("sinergia-top")

    @pyqtSlot()
    def on_dns_clicked(self):
        self.run_app("sinergia-dns-manager")

    @pyqtSlot()
    def on_codec_clicked(self):
        self.run_app("sinergia-codec-fixer")

    @pyqtSlot()
    def on_perifericos_clicked(self):
        self.run_app("sinergia-perifericos")

    @pyqtSlot()
    def on_repo_doctor_clicked(self):
        self.run_app("sinergia-repo-doctor")

    @pyqtSlot()
    def on_grub_manager_clicked(self):
        self.run_app("sinergia-grub-manager")

    @pyqtSlot()
    def on_kernel_manager_clicked(self):
        self.run_app("sinergia-kernel-manager")

    @pyqtSlot()
    def on_info_clicked(self):
        self.run_in_terminal(
            "fastfetch" if shutil.which("fastfetch")
            else ("neofetch" if shutil.which("neofetch") else "uname -a && lscpu")
        )

    @pyqtSlot()
    def on_net_clicked(self):
        self.run_in_terminal("ping -c 4 1.1.1.1 && ping -c 4 google.com")

    @pyqtSlot()
    def on_logs_clicked(self):
        self.run_in_terminal("journalctl -p 3 -xb")

    @pyqtSlot()
    def open_yt(self):
        QDesktopServices.openUrl(QUrl("https://www.youtube.com/@Sinergia-Comunidad-Linuxera"))

    @pyqtSlot()
    def open_tg(self):
        QDesktopServices.openUrl(QUrl("https://t.me/Guias_NovumSinergia"))

    @pyqtSlot()
    def open_wiki(self):
        QDesktopServices.openUrl(QUrl("https://github.com/Nacho-Telmo/sinergia-installer"))

    @pyqtSlot()
    def open_repo(self):
        QDesktopServices.openUrl(QUrl("https://nacho-telmo.github.io/sinergia-installer/"))

    @pyqtSlot()
    def open_about(self):
        msg = QMessageBox(self)
        msg.setWindowTitle("Acerca de Sinergia Welcome")
        msg.setText("<h3>Sinergia Welcome</h3><p>Centro de Control de SinergiaLinux</p>")
        msg.setInformativeText(
            f"<b>Versión:</b> {APP_VERSION}<br>"
            "<b>Entorno:</b> " + detect_desktop() + "<br>"
            "<b>Kernel:</b> " + detect_kernel() + "<br><br>"
            "Desarrollado para la comunidad de SinergiaLinux.<br>"
            "<a href='https://nacho-telmo.github.io/sinergia-repo/'>Sitio web oficial</a>"
        )
        msg.setIconPixmap(render_logo(64))
        msg.exec()

    def run_in_terminal(self, command_str):
        shell_cmd = f"{command_str}; echo ''; read -n 1 -s -r -p 'Presioná una tecla para cerrar...'"
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()

        launchers = []
        for env_cmd in (os.environ.get("TERMINAL", ""), "xdg-terminal-exec"):
            exe = env_cmd.split()[0] if env_cmd else ""
            if exe and shutil.which(exe) and exe not in launchers:
                launchers.append(exe)

        if "XFCE" in desktop:
            preferred = ["xfce4-terminal", "konsole", "gnome-terminal", "ptyxis", "kgx", "alacritty", "kitty", "foot", "wezterm", "tilix", "terminator", "mate-terminal", "lxterminal", "xterm"]
        elif "KDE" in desktop or "PLASMA" in desktop:
            preferred = ["konsole", "xfce4-terminal", "gnome-terminal", "ptyxis", "kgx", "alacritty", "kitty", "foot", "wezterm", "tilix", "terminator", "mate-terminal", "lxterminal", "xterm"]
        elif "GNOME" in desktop:
            preferred = ["gnome-terminal", "ptyxis", "kgx", "xfce4-terminal", "konsole", "alacritty", "kitty", "foot", "wezterm", "tilix", "terminator", "mate-terminal", "lxterminal", "xterm"]
        else:
            preferred = ["xfce4-terminal", "konsole", "gnome-terminal", "ptyxis", "kgx", "alacritty", "kitty", "foot", "wezterm", "tilix", "terminator", "mate-terminal", "lxterminal", "xterm"]

        candidates = []
        for term in launchers + [t for t in preferred if t not in launchers]:
            if not shutil.which(term):
                continue
            if term in ("gnome-terminal", "ptyxis", "kgx"):
                candidates.append((term, [term, "--", "bash", "-c", shell_cmd]))
            elif term == "xfce4-terminal":
                candidates.append((term, [term, "--disable-server", "-x", "bash", "-c", shell_cmd]))
            elif term == "wezterm":
                candidates.append((term, [term, "start", "--", "bash", "-c", shell_cmd]))
            elif term == "terminator":
                candidates.append((term, [term, "-x", "bash", "-c", shell_cmd]))
            else:
                candidates.append((term, [term, "-e", "bash", "-c", shell_cmd]))

        for term, argv in candidates:
            try:
                subprocess.Popen(
                    argv,
                    start_new_session=True,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return
            except Exception as e:
                print(f"Error al abrir terminal con {term}: {e}")

        QMessageBox.warning(
            self,
            "Terminal no encontrada",
            "No se encontró ningún emulador de terminal compatible en el sistema.",
        )

    def run_app(self, app_name):
        if not shutil.which(app_name):
            QMessageBox.warning(
                self,
                "Herramienta no encontrada",
                f"El ejecutable '{app_name}' no está instalado en el sistema.",
            )
            return
        try:
            subprocess.Popen(
                [app_name],
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception as e:
            print(f"Error al lanzar app: {e}")

    def is_autostart_enabled(self):
        if os.path.exists(AUTOSTART_PATH):
            try:
                with open(AUTOSTART_PATH, "r", encoding="utf-8") as f:
                    return not any(line.strip().lower() == "hidden=true" for line in f)
            except Exception:
                return True
        return os.path.exists(SYSTEM_AUTOSTART_PATH)

    def crear_archivo_autostart(self, hidden=False):
        os.makedirs(os.path.dirname(AUTOSTART_PATH), exist_ok=True)
        hidden_line = "Hidden=true\n" if hidden else ""
        content = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Sinergia Welcome\n"
            "Exec=/usr/bin/sinergia-welcome\n"
            "Icon=sinergia-welcome\n"
            "Terminal=false\n"
            "Categories=Utility;\n"
            "X-KDE-autostart-phase=2\n"
            f"{hidden_line}"
        )
        with open(AUTOSTART_PATH, "w", encoding="utf-8") as f:
            f.write(content)

    @pyqtSlot(bool)
    def toggle_autostart(self, checked):
        if checked:
            self.crear_archivo_autostart(hidden=False)
        elif os.path.exists(SYSTEM_AUTOSTART_PATH):
            self.crear_archivo_autostart(hidden=True)
        elif os.path.exists(AUTOSTART_PATH):
            os.remove(AUTOSTART_PATH)


if __name__ == "__main__":
    QApplication.setDesktopFileName("sinergia-welcome")
    app = QApplication(sys.argv)
    window = SinergiaWelcome()
    window.show()
    sys.exit(app.exec())
