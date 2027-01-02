#!/usr/bin/env python3
import os
import sys
import subprocess
import shutil
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QGridLayout, QScrollArea, QFrame, QMessageBox,
    QTabWidget, QDialog, QCheckBox, QLineEdit
)
from PyQt6.QtCore import Qt, QTimer, QElapsedTimer, QFileSystemWatcher
from PyQt6.QtGui import QFont, QIcon

LOGO_CANDIDATES = [
    "/usr/share/sinergia-store/logo.svg",
    "/usr/share/icons/hicolor/scalable/apps/sinergia-store.svg",
    "/usr/share/pixmaps/sinergia-store.svg",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.svg"),
]

SINERGIA_REPO_STORE_PKGS = {
    "sinergia-appimage-manager",
    "sinergia-firewall-gui",
    "sinergia-free-ram",
    "sinergia-grub-manager",
    "sinergia-guard",
    "sinergia-icon-theme",
    "sinergia-kernel-manager",
    "sinergia-local-share",
    "sinergia-longplay",
    "sinergia-metadata-cleaner",
    "sinergia-presion",
    "sinergia-radio-m3u",
    "sinergia-recetas",
    "sinergia-usb-format",
    "sinergia-video-compressor",
    "sinergia-ytdlp-gui",
    "sinergia-zram-manager",
    "stacer-bin",
}


def get_aur_helper() -> str | None:
    for helper in ("yay", "paru"):
        if shutil.which(helper):
            return helper
    return None


def get_desktop_env() -> str:
    return os.environ.get("XDG_CURRENT_DESKTOP", "").upper()


def resolve_dynamic_specs() -> dict[str, tuple[str, str, str]]:
    """Resuelve los ítems chk_* según el entorno de escritorio actual."""
    desktop = get_desktop_env()
    is_kde = "KDE" in desktop or "PLASMA" in desktop
    is_gnome = "GNOME" in desktop
    is_xfce = "XFCE" in desktop

    firefox_spec = ("🌐 Firefox", "firefox", "Arch Extra")

    if is_kde:
        pdf_spec = ("📄 Okular", "okular", "Arch Extra")
    elif is_gnome:
        pdf_spec = ("📄 Evince", "evince", "Arch Extra")
    elif is_xfce:
        pdf_spec = ("📄 Atril", "atril", "Arch Extra")
    else:
        pdf_spec = ("📄 Okular", "okular", "Arch Extra")

    thunderbird_spec = ("📧 Thunderbird", "thunderbird", "Arch Extra")

    if is_kde:
        transmission_spec = ("🧲 Transmission (Qt)", "transmission-qt", "Arch Extra")
    elif is_gnome:
        transmission_spec = ("🧲 Transmission (GTK)", "transmission-gtk", "Arch Extra")
    else:
        transmission_spec = ("🧲 Transmission", "transmission-gtk", "Arch Extra")

    if is_kde:
        archive_spec = ("🗜️ Ark", "ark", "Arch Extra")
    elif is_gnome:
        archive_spec = ("🗜️ File Roller", "file-roller", "Arch Extra")
    elif is_xfce:
        archive_spec = ("🗜️ Engrampa", "engrampa", "Arch Extra")
    else:
        archive_spec = ("🗜️ File Roller", "file-roller", "Arch Extra")

    office_fonts_spec = ("🔤 Fuentes de Office", "ttf-liberation", "Arch Extra")
    win_fonts_spec = ("🔤 Fuentes de Windows", "ttf-ms-fonts", "Chaotic-AUR")

    return {
        "chk_firefox": firefox_spec,
        "chk_pdf_viewer": pdf_spec,
        "chk_thunderbird": thunderbird_spec,
        "chk_transmission": transmission_spec,
        "chk_archive": archive_spec,
        "chk_office_fonts": office_fonts_spec,
        "chk_win_fonts": win_fonts_spec,
    }


def load_store_icon() -> QIcon:
    for path in LOGO_CANDIDATES:
        if os.path.exists(path):
            icon = QIcon(path)
            if not icon.isNull():
                return icon
    return QIcon()


class AppDetailDialog(QDialog):
    def __init__(self, name, description, pkg_name, origin, category, install_cmd, remove_cmd, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Detalles - {name}")
        self.setFixedSize(440, 340)
        icon = load_store_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.setStyleSheet("""
            QDialog {
                background-color: #1e1e1e;
                color: #ffffff;
            }
            QLabel {
                color: #ffffff;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(14)

        lbl_title = QLabel(name)
        lbl_title.setFont(QFont("Sans", 15, QFont.Weight.Bold))
        layout.addWidget(lbl_title)

        lbl_meta = QLabel(f"Categoría: <b>{category}</b> | Origen: <span style='color: #00acc1;'>{origin}</span>")
        lbl_meta.setFont(QFont("Sans", 10))
        layout.addWidget(lbl_meta)

        lbl_desc = QLabel(description)
        lbl_desc.setFont(QFont("Sans", 10))
        lbl_desc.setStyleSheet("color: #cccccc;")
        lbl_desc.setWordWrap(True)
        layout.addWidget(lbl_desc)

        pkg_display = ", ".join(pkg_name) if isinstance(pkg_name, (list, tuple)) else pkg_name
        lbl_pkg = QLabel(f"Paquete(s): <span style='color: #81c784;'>{pkg_display}</span>")
        lbl_pkg.setFont(QFont("Sans", 10))
        lbl_pkg.setWordWrap(True)
        layout.addWidget(lbl_pkg)

        layout.addStretch()

        btn_close = QPushButton("Cerrar")
        btn_close.setFixedHeight(36)
        btn_close.setStyleSheet("""
            QPushButton {
                background-color: #3d3d3d;
                color: white;
                border-radius: 6px;
                font-weight: bold;
                border: none;
            }
            QPushButton:hover {
                background-color: #4d4d4d;
            }
        """)
        btn_close.clicked.connect(self.close)
        layout.addWidget(btn_close)


class SinergiaStore(QMainWindow):
    STYLE_BTN_INSTALL = """
        QPushButton {
            background-color: #00acc1;
            color: white;
            border-radius: 4px;
            font-weight: bold;
            border: none;
            font-size: 9pt;
        }
        QPushButton:hover {
            background-color: #00838f;
        }
    """

    STYLE_BTN_REMOVE = """
        QPushButton {
            background-color: #d32f2f;
            color: white;
            border-radius: 4px;
            font-weight: bold;
            border: none;
            font-size: 9pt;
        }
        QPushButton:hover {
            background-color: #b71c1c;
        }
    """

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Sinergia Store")
        icon = load_store_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.setMinimumSize(880, 660)
        self.resize(1120, 760)
        self.setStyleSheet("""
            QMainWindow {
                background-color: #121212;
            }
            QTabWidget::pane {
                border: none;
            }
            QTabBar::tab {
                background: #1e1e1e;
                color: #aaaaaa;
                padding: 9px 13px;
                margin-right: 4px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                font-weight: bold;
            }
            QTabBar::tab:selected {
                background: #00acc1;
                color: #ffffff;
            }
            QTabBar::tab:hover {
                background: #2a2a2a;
                color: #ffffff;
            }
        """)

        self.installed_pkgs: set[str] = set()
        self.refresh_installed_cache()

        dyn = resolve_dynamic_specs()
        ff_title, ff_pkg, ff_origin = dyn["chk_firefox"]
        pdf_title, pdf_pkg, pdf_origin = dyn["chk_pdf_viewer"]
        tb_title, tb_pkg, tb_origin = dyn["chk_thunderbird"]
        tr_title, tr_pkg, tr_origin = dyn["chk_transmission"]
        arc_title, arc_pkg, arc_origin = dyn["chk_archive"]
        off_title, off_pkg, off_origin = dyn["chk_office_fonts"]
        win_title, win_pkg, win_origin = dyn["chk_win_fonts"]

        self.apps = [
            # Navegadores web opcionales
            (ff_title, "Navegador web adaptado al entorno de escritorio", ff_pkg, f"sudo pacman -S --noconfirm {ff_pkg}", f"sudo pacman -Rns --noconfirm {ff_pkg}", "Internet", ff_origin),
            ("🌐 Chromium", "Navegador web rápido y de código abierto basado en Blink", "chromium", "sudo pacman -S --noconfirm chromium", "sudo pacman -Rns --noconfirm chromium", "Internet", "Arch Extra"),
            ("🦊 LibreWolf", "Navegador centrado en privacidad y seguridad basado en Firefox", "librewolf", "sudo pacman -S --noconfirm librewolf", "sudo pacman -Rns --noconfirm librewolf", "Internet", "Arch Extra"),
            ("🧘 Zen Browser", "Navegador moderno y minimalista enfocado en productividad", "zen-browser-bin", "__AUR_INSTALL__ zen-browser-bin", "__AUR_REMOVE__ zen-browser-bin", "Internet", "Chaotic-AUR"),
            ("🦁 Brave Browser", "Navegador web enfocado en la privacidad", "brave-bin", "sudo pacman -S --noconfirm brave-bin", "sudo pacman -Rns --noconfirm brave-bin", "Internet", "Chaotic-AUR"),
            ("🌐 Vivaldi", "Navegador personalizable basado en Chromium", "vivaldi", "sudo pacman -S --noconfirm vivaldi", "sudo pacman -Rns --noconfirm vivaldi", "Internet", "Chaotic-AUR"),

            # Suites ofimáticas, PDF y correo
            ("📊 ONLYOFFICE", "Suite ofimática compatible con documentos de Office", "onlyoffice-bin", "sudo pacman -S --noconfirm onlyoffice-bin", "sudo pacman -Rns --noconfirm onlyoffice-bin", "Oficina", "Chaotic-AUR"),
            ("📘 LibreOffice", "Suite ofimática libre y completa", "libreoffice-fresh", "sudo pacman -S --noconfirm libreoffice-fresh", "sudo pacman -Rns --noconfirm libreoffice-fresh", "Oficina", "Arch Extra"),
            (pdf_title, "Visor de documentos PDF adaptado al entorno", pdf_pkg, f"sudo pacman -S --noconfirm {pdf_pkg}", f"sudo pacman -Rns --noconfirm {pdf_pkg}", "Oficina", pdf_origin),
            (tb_title, "Cliente de correo electrónico adaptado al entorno", tb_pkg, f"sudo pacman -S --noconfirm {tb_pkg}", f"sudo pacman -Rns --noconfirm {tb_pkg}", "Internet", tb_origin),

            # Clientes de mensajería y comunicación
            ("✈️ Telegram Desktop", "Mensajería instantánea rápida y multiplataforma", "telegram-desktop", "sudo pacman -S --noconfirm telegram-desktop", "sudo pacman -Rns --noconfirm telegram-desktop", "Internet", "Arch Extra"),
            ("💬 Discord", "Chat de voz y comunidades gamer/dev", "discord", "sudo pacman -S --noconfirm discord", "sudo pacman -Rns --noconfirm discord", "Gamer", "Arch Extra"),
            ("💬 ZapZap", "Cliente de escritorio para WhatsApp", "zapzap", "sudo pacman -S --noconfirm zapzap", "sudo pacman -Rns --noconfirm zapzap", "Internet", "Chaotic-AUR"),
            ("🔒 Signal Desktop", "Mensajería privada rápida y segura", "signal-desktop", "sudo pacman -S --noconfirm signal-desktop", "sudo pacman -Rns --noconfirm signal-desktop", "Internet", "Arch Extra"),
            ("📹 Zoom", "Videoconferencias y reuniones en línea", "zoom", "__AUR_INSTALL__ zoom", "__AUR_REMOVE__ zoom", "Internet", "AUR"),

            # Reproductores de audio y video
            ("🎬 VLC Media Player", "Reproductor multimedia universal y versátil", "vlc", "sudo pacman -S --noconfirm vlc", "sudo pacman -Rns --noconfirm vlc", "Multimedia", "Arch Extra"),
            ("🎬 Haruna Video Player", "Reproductor de video basado en mpv", "haruna", "sudo pacman -S --noconfirm haruna", "sudo pacman -Rns --noconfirm haruna", "Multimedia", "Arch Extra"),

            # Clientes BitTorrent
            ("📥 qBittorrent", "Cliente BitTorrent rápido y liviano", "qbittorrent", "sudo pacman -S --noconfirm qbittorrent", "sudo pacman -Rns --noconfirm qbittorrent", "Internet", "Arch Extra"),
            (tr_title, "Cliente BitTorrent adaptado al entorno", tr_pkg, f"sudo pacman -S --noconfirm {tr_pkg}", f"sudo pacman -Rns --noconfirm {tr_pkg}", "Internet", tr_origin),
            ("🧩 Fragments", "Cliente BitTorrent para GNOME", "fragments", "sudo pacman -S --noconfirm fragments", "sudo pacman -Rns --noconfirm fragments", "Internet", "Arch Extra"),

            # Reproductores de audio
            ("🍓 Strawberry", "Reproductor de música y organizador de colección", "strawberry", "sudo pacman -S --noconfirm strawberry", "sudo pacman -Rns --noconfirm strawberry", "Multimedia", "Arch Extra"),
            ("🎵 Elisa", "Reproductor de música limpio y moderno", "elisa", "sudo pacman -S --noconfirm elisa", "sudo pacman -Rns --noconfirm elisa", "Multimedia", "Arch Extra"),
            ("🎧 Amberol", "Reproductor de música minimalista, ideal para GNOME", "amberol", "sudo pacman -S --noconfirm amberol", "sudo pacman -Rns --noconfirm amberol", "Multimedia", "Arch Extra"),
            ("🎶 Audacious", "Reproductor de audio muy liviano", "audacious", "sudo pacman -S --noconfirm audacious", "sudo pacman -Rns --noconfirm audacious", "Multimedia", "Arch Extra"),

            # Edición de audio y música
            ("🎚️ Audacity", "Grabación y edición multipista de audio", "audacity", "sudo pacman -S --noconfirm audacity", "sudo pacman -Rns --noconfirm audacity", "Multimedia", "Arch Extra"),
            ("🎵 Spotify", "Música y streaming en línea", "spotify", "__AUR_INSTALL__ spotify", "__AUR_REMOVE__ spotify", "Multimedia", "Chaotic-AUR"),

            # Diseño gráfico, ilustración, video y 3D
            ("🎨 GIMP", "Edición fotográfica y de imágenes", "gimp", "sudo pacman -S --noconfirm gimp", "sudo pacman -Rns --noconfirm gimp", "Multimedia", "Arch Extra"),
            ("✒️ Inkscape", "Ilustración y diseño vectorial", "inkscape", "sudo pacman -S --noconfirm inkscape", "sudo pacman -Rns --noconfirm inkscape", "Multimedia", "Arch Extra"),
            ("🖌️ Krita", "Pintura digital e ilustración", "krita", "sudo pacman -S --noconfirm krita", "sudo pacman -Rns --noconfirm krita", "Multimedia", "Arch Extra"),
            ("📹 OBS Studio", "Grabación y streaming", "obs-studio", "sudo pacman -S --noconfirm obs-studio", "sudo pacman -Rns --noconfirm obs-studio", "Multimedia", "Arch Extra"),
            ("🎞️ Kdenlive", "Edición de video", "kdenlive", "sudo pacman -S --noconfirm kdenlive", "sudo pacman -Rns --noconfirm kdenlive", "Multimedia", "Arch Extra"),
            ("🧊 Blender", "Modelado 3D y animación", "blender", "sudo pacman -S --noconfirm blender", "sudo pacman -Rns --noconfirm blender", "Multimedia", "Arch Extra"),
            ("🖼️ Koko", "Visor de imágenes y galería para KDE Plasma", "koko", "sudo pacman -S --noconfirm koko", "sudo pacman -Rns --noconfirm koko", "Multimedia", "Arch Extra"),
            ("🖼️ Gwenview", "Visor rápido de imágenes para KDE Plasma", "gwenview", "sudo pacman -S --noconfirm gwenview", "sudo pacman -Rns --noconfirm gwenview", "Multimedia", "Arch Extra"),

            # Aplicaciones de Sinergia Repo (no preinstaladas)
            ("📦 Sinergia AppImage Manager", "Gestor e integrador gráfico de aplicaciones AppImage", "sinergia-appimage-manager", "sudo pacman -S --noconfirm sinergia-appimage-manager", "sudo pacman -Rns --noconfirm sinergia-appimage-manager", "Sistema", "Sinergia Repo"),
            ("🛡️ Sinergia Firewall GUI", "Interfaz gráfica para administrar el cortafuegos del sistema", "sinergia-firewall-gui", "sudo pacman -S --noconfirm sinergia-firewall-gui", "sudo pacman -Rns --noconfirm sinergia-firewall-gui", "Sistema", "Sinergia Repo"),
            ("🧠 Sinergia Free RAM", "Utilidad para liberar y monitorear memoria RAM", "sinergia-free-ram", "sudo pacman -S --noconfirm sinergia-free-ram", "sudo pacman -Rns --noconfirm sinergia-free-ram", "Sistema", "Sinergia Repo"),
            ("⚙ Sinergia GRUB Manager", "Gestor gráfico en PyQt6 para configurar GRUB", "sinergia-grub-manager", "sudo pacman -S --noconfirm sinergia-grub-manager", "sudo pacman -Rns --noconfirm sinergia-grub-manager", "Sistema", "Sinergia Repo"),
            ("🛡 Sinergia Guard", "Interfaz gráfica para ClamAV y consultas opcionales a VirusTotal", "sinergia-guard", "sudo pacman -S --noconfirm sinergia-guard", "sudo pacman -Rns --noconfirm sinergia-guard", "Sistema", "Sinergia Repo"),
            ("🎨 Sinergia Icon Theme", "Tema de íconos personalizado para Sinergia Linux", "sinergia-icon-theme", "sudo pacman -S --noconfirm sinergia-icon-theme", "sudo pacman -Rns --noconfirm sinergia-icon-theme", "Sistema", "Sinergia Repo"),
            ("🧠 Sinergia Kernel Manager", "Gestor gráfico para instalar y administrar kernels en Arch/Sinergia", "sinergia-kernel-manager", "sudo pacman -S --noconfirm sinergia-kernel-manager", "sudo pacman -Rns --noconfirm sinergia-kernel-manager", "Sistema", "Sinergia Repo"),
            ("📤 Sinergia Local Share", "Compartición rápida de archivos en red local", "sinergia-local-share", "sudo pacman -S --noconfirm sinergia-local-share", "sudo pacman -Rns --noconfirm sinergia-local-share", "Internet", "Sinergia Repo"),
            ("🎬 Sinergia LongPlay", "Reproductor y gestor multimedia de sesiones largas", "sinergia-longplay", "sudo pacman -S --noconfirm sinergia-longplay", "sudo pacman -Rns --noconfirm sinergia-longplay", "Multimedia", "Sinergia Repo"),
            ("🧼 Sinergia Metadata Cleaner", "Limpiador gráfico de metadatos en archivos", "sinergia-metadata-cleaner", "sudo pacman -S --noconfirm sinergia-metadata-cleaner", "sudo pacman -Rns --noconfirm sinergia-metadata-cleaner", "Sistema", "Sinergia Repo"),
            ("❤️ Sinergia Presión", "Registro y seguimiento de presión arterial en PyQt6", "sinergia-presion", "sudo pacman -S --noconfirm sinergia-presion", "sudo pacman -Rns --noconfirm sinergia-presion", "Oficina", "Sinergia Repo"),
            ("📻 Sinergia Radio M3U", "Reproductor de radios en línea con listas M3U", "sinergia-radio-m3u", "sudo pacman -S --noconfirm sinergia-radio-m3u", "sudo pacman -Rns --noconfirm sinergia-radio-m3u", "Multimedia", "Sinergia Repo"),
            ("🍲 Sinergia Recetas", "Gestor y organizador de recetas de cocina en PyQt6", "sinergia-recetas", "sudo pacman -S --noconfirm sinergia-recetas", "sudo pacman -Rns --noconfirm sinergia-recetas", "Oficina", "Sinergia Repo"),
            ("💾 Sinergia USB Format", "Formateador gráfico seguro para pendrives y SD (FAT32, exFAT, NTFS, ext4)", "sinergia-usb-format", "sudo pacman -S --noconfirm sinergia-usb-format", "sudo pacman -Rns --noconfirm sinergia-usb-format", "Sistema", "Sinergia Repo"),
            ("🗜️ Sinergia Video Compressor", "Compresor gráfico de video para reducir tamaño de archivos", "sinergia-video-compressor", "sudo pacman -S --noconfirm sinergia-video-compressor", "sudo pacman -Rns --noconfirm sinergia-video-compressor", "Multimedia", "Sinergia Repo"),
            ("📥 Sinergia YT-DLP", "Interfaz gráfica en PyQt6 para yt-dlp", "sinergia-ytdlp-gui", "sudo pacman -S --noconfirm sinergia-ytdlp-gui", "sudo pacman -Rns --noconfirm sinergia-ytdlp-gui", "Multimedia", "Sinergia Repo"),
            ("⚡ Sinergia ZRAM Manager", "Configurador gráfico de memoria comprimida ZRAM", "sinergia-zram-manager", "sudo pacman -S --noconfirm sinergia-zram-manager", "sudo pacman -Rns --noconfirm sinergia-zram-manager", "Sistema", "Sinergia Repo"),
            ("⚡ Stacer", "Optimizador y monitor de sistema", "stacer-bin", "sudo pacman -S --noconfirm stacer-bin", "sudo pacman -Rns --noconfirm stacer-bin", "Sistema", "Sinergia Repo"),

            # Respaldo, discos y limpieza del sistema
            ("🧹 BleachBit", "Limpieza de archivos temporales y caché", "bleachbit", "sudo pacman -S --noconfirm bleachbit", "sudo pacman -Rns --noconfirm bleachbit", "Sistema", "Arch Extra"),
            ("💾 GParted", "Editor gráfico de particiones", "gparted", "sudo pacman -S --noconfirm gparted", "sudo pacman -Rns --noconfirm gparted", "Sistema", "Arch Extra"),
            ("💽 Discos (GNOME Disks)", "Gestión y diagnóstico de unidades", "gnome-disk-utility", "sudo pacman -S --noconfirm gnome-disk-utility", "sudo pacman -Rns --noconfirm gnome-disk-utility", "Sistema", "Arch Extra"),
            ("📦 Flatpak + Flathub", "Soporte de aplicaciones Flatpak sin Discover", "flatpak", "sudo pacman -S --noconfirm flatpak && flatpak remote-add --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo", "sudo pacman -Rns --noconfirm flatpak", "Sistema", "Arch Extra"),
            ("📊 htop", "Monitor interactivo de procesos en terminal", "htop", "sudo pacman -S --noconfirm htop", "sudo pacman -Rns --noconfirm htop", "Sistema", "Arch Extra"),
            ("📈 btop", "Monitor de recursos del sistema en terminal", "btop", "sudo pacman -S --noconfirm btop", "sudo pacman -Rns --noconfirm btop", "Sistema", "Arch Extra"),
            ("📀 Ventoy", "Unidades USB booteables multiboot", "ventoy-bin", "__AUR_INSTALL__ ventoy-bin", "__AUR_REMOVE__ ventoy-bin", "Sistema", "Chaotic-AUR"),
            ("💿 balenaEtcher", "Grabador de imágenes ISO y SD", "balena-etcher", "__AUR_INSTALL__ balena-etcher", "__AUR_REMOVE__ balena-etcher", "Sistema", "Chaotic-AUR"),

            # Ayudantes de AUR
            ("🛠️ yay", "Ayudante de AUR en Go", "yay", "__AUR_INSTALL__ yay", "sudo pacman -Rns --noconfirm yay", "Sistema", "AUR"),
            ("🦀 paru", "Ayudante de AUR en Rust", "paru", "__AUR_INSTALL__ paru", "sudo pacman -Rns --noconfirm paru", "Sistema", "AUR"),

            # Contraseñas y lectura
            ("🔑 KeePassXC", "Gestor de contraseñas local y cifrado", "keepassxc", "sudo pacman -S --noconfirm keepassxc", "sudo pacman -Rns --noconfirm keepassxc", "Sistema", "Arch Extra"),
            ("🔐 Bitwarden", "Gestor de contraseñas", "bitwarden", "sudo pacman -S --noconfirm bitwarden", "sudo pacman -Rns --noconfirm bitwarden", "Sistema", "Arch Extra"),
            ("📚 Calibre", "Biblioteca y lector de libros electrónicos y cómics", "calibre", "sudo pacman -S --noconfirm calibre", "sudo pacman -Rns --noconfirm calibre", "Oficina", "Arch Extra"),

            # Toma de notas y compresión
            ("📓 Obsidian", "Notas y base de conocimiento en Markdown", "obsidian", "sudo pacman -S --noconfirm obsidian", "sudo pacman -Rns --noconfirm obsidian", "Desarrollo", "Arch Extra"),
            ("🗒️ Joplin Desktop", "Notas open source", "joplin-desktop", "__AUR_INSTALL__ joplin-desktop", "__AUR_REMOVE__ joplin-desktop", "Oficina", "Chaotic-AUR"),
            (arc_title, "Gestor de archivos comprimidos adaptado al entorno", arc_pkg, f"sudo pacman -S --noconfirm {arc_pkg}", f"sudo pacman -Rns --noconfirm {arc_pkg}", "Sistema", arc_origin),

            # Fuentes para documentos de Office y acceso remoto
            (off_title, "Fuentes tipográficas para compatibilidad documental", off_pkg, f"sudo pacman -S --noconfirm {off_pkg}", f"sudo pacman -Rns --noconfirm {off_pkg}", "Oficina", off_origin),
            (win_title, "Fuentes tipográficas de Windows para documentos", win_pkg, "sudo pacman -S --noconfirm ttf-ms-fonts", "sudo pacman -Rns --noconfirm ttf-ms-fonts", "Oficina", win_origin),
            ("🖥️ RustDesk", "Acceso y control remoto de escritorio", "rustdesk", "sudo pacman -S --noconfirm rustdesk", "sudo pacman -Rns --noconfirm rustdesk", "Internet", "Arch Extra"),
            ("🖥️ Remmina", "Cliente de escritorio remoto (RDP, VNC, SSH)", "remmina", "sudo pacman -S --noconfirm remmina", "sudo pacman -Rns --noconfirm remmina", "Internet", "Arch Extra"),

            # Plataformas, compatibilidad y rendimiento en juegos
            ("🎮 Steam", "Plataforma de videojuegos", "steam", "sudo pacman -S --noconfirm steam", "sudo pacman -Rns --noconfirm steam", "Gamer", "Arch Multilib"),
            ("🕹️ Lutris", "Gestor unificado de videojuegos en Linux", "lutris", "sudo pacman -S --noconfirm lutris", "sudo pacman -Rns --noconfirm lutris", "Gamer", "Arch Extra"),
            ("🎮 Heroic Games Launcher", "Lanzador de juegos de Epic, GOG y Amazon", "heroic-games-launcher-bin", "__AUR_INSTALL__ heroic-games-launcher-bin", "__AUR_REMOVE__ heroic-games-launcher-bin", "Gamer", "Chaotic-AUR"),
            ("🍷 Wine Staging + Winetricks", "Compatibilidad de Windows y utilidades Winetricks", ["wine-staging", "winetricks"], "sudo pacman -S --noconfirm wine-staging winetricks", "sudo pacman -Rns --noconfirm wine-staging winetricks", "Gamer", "Arch Extra"),
            ("⚡ GameMode", "Optimización dinámica del sistema para juegos", ["gamemode", "lib32-gamemode"], "sudo pacman -S --noconfirm gamemode lib32-gamemode", "sudo pacman -Rns --noconfirm gamemode lib32-gamemode", "Gamer", "Arch Multilib"),
            ("📊 MangoHud", "Overlay de rendimiento (FPS, CPU, GPU) para juegos", "mangohud", "sudo pacman -S --noconfirm mangohud", "sudo pacman -Rns --noconfirm mangohud", "Gamer", "Arch Extra"),

            # Editores y herramientas de desarrollo
            ("📝 Visual Studio Code", "Editor de código y extensiones", "visual-studio-code-bin", "sudo pacman -S --noconfirm chaotic-aur/visual-studio-code-bin", "sudo pacman -Rns --noconfirm visual-studio-code-bin", "Desarrollo", "Chaotic-AUR"),
            ("🔀 Meld", "Comparación visual de archivos, carpetas y Git", "meld", "sudo pacman -S --noconfirm meld", "sudo pacman -Rns --noconfirm meld", "Desarrollo", "Arch Extra"),
        ]

        self.app_cards = []

        self._activation_timer = QElapsedTimer()
        self._activation_timer.start()

        self._refresh_debounce = QTimer(self)
        self._refresh_debounce.setSingleShot(True)
        self._refresh_debounce.setInterval(400)
        self._refresh_debounce.timeout.connect(self.reload_state_and_ui)

        self._pacman_watcher = QFileSystemWatcher(self)
        if os.path.isdir("/var/lib/pacman/local"):
            self._pacman_watcher.addPath("/var/lib/pacman/local")
        self._pacman_watcher.directoryChanged.connect(self._schedule_hot_refresh)
        self._pacman_watcher.fileChanged.connect(self._schedule_hot_refresh)

        self.init_ui()

    def _schedule_hot_refresh(self, _path=None):
        if os.path.isdir("/var/lib/pacman/local") and "/var/lib/pacman/local" not in self._pacman_watcher.directories():
            self._pacman_watcher.addPath("/var/lib/pacman/local")
        self._refresh_debounce.start()

    def refresh_installed_cache(self):
        try:
            res = subprocess.run(
                ["pacman", "-Qq"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode == 0:
                self.installed_pkgs = set(res.stdout.splitlines())
        except Exception:
            pass

    def init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(12)

        header_layout = QHBoxLayout()
        title_label = QLabel("🚀 Sinergia Store - Centro de Software")
        title_label.setFont(QFont("Sans", 16, QFont.Weight.Bold))
        title_label.setStyleSheet("color: #ffffff;")
        header_layout.addWidget(title_label)
        header_layout.addStretch()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Buscar app o paquete...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setFixedWidth(240)
        self.search_input.setStyleSheet("""
            QLineEdit {
                background-color: #1e1e1e;
                color: #ffffff;
                border: 1px solid #333333;
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 10pt;
            }
            QLineEdit:focus {
                border: 1px solid #00acc1;
            }
        """)
        self.search_input.textChanged.connect(self.apply_filters)
        header_layout.addWidget(self.search_input)

        btn_refresh = QPushButton("🔄")
        btn_refresh.setToolTip("Actualizar estado de paquetes instalados")
        btn_refresh.setFixedSize(34, 34)
        btn_refresh.setStyleSheet("""
            QPushButton {
                background-color: #1e1e1e;
                color: white;
                border-radius: 6px;
                border: 1px solid #333333;
                font-size: 11pt;
            }
            QPushButton:hover {
                background-color: #2a2a2a;
                border: 1px solid #00acc1;
            }
        """)
        btn_refresh.clicked.connect(self.reload_state_and_ui)
        header_layout.addWidget(btn_refresh)

        main_layout.addLayout(header_layout)

        self.tabs = QTabWidget()
        categories = ["Todas", "Sinergia Repo", "Internet", "Multimedia", "Gamer", "Desarrollo", "Oficina", "Sistema"]
        for cat in categories:
            tab = QWidget()
            self.tabs.addTab(tab, cat)
        self.tabs.currentChanged.connect(self.apply_filters)
        main_layout.addWidget(self.tabs)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")

        self.scroll_content = QWidget()
        self.grid_layout = QGridLayout(self.scroll_content)
        self.grid_layout.setSpacing(14)
        self.grid_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        for name, desc, pkg_name, install_cmd, remove_cmd, category, origin in self.apps:
            card_info = self.create_app_card(name, desc, pkg_name, install_cmd, remove_cmd, category, origin)
            self.app_cards.append(card_info)
            self.grid_layout.addWidget(card_info['card_widget'], 0, 0)

        batch_layout = QHBoxLayout()
        self.btn_batch_action = QPushButton("🚀 Ejecutar lote (0 para instalar, 0 para desinstalar)")
        self.btn_batch_action.setFixedHeight(42)
        self.btn_batch_action.setEnabled(False)
        self.btn_batch_action.setStyleSheet("""
            QPushButton {
                background-color: #00acc1;
                color: white;
                border-radius: 6px;
                font-weight: bold;
                font-size: 11pt;
            }
            QPushButton:disabled {
                background-color: #2a2a2a;
                color: #666666;
                border: 1px solid #3d3d3d;
            }
            QPushButton:hover:enabled {
                background-color: #00838f;
            }
        """)
        self.btn_batch_action.clicked.connect(self.run_batch_action)
        batch_layout.addWidget(self.btn_batch_action)
        main_layout.addLayout(batch_layout)

        self.update_card_states()
        self.apply_filters()

        scroll.setWidget(self.scroll_content)
        main_layout.addWidget(scroll)

    def reload_state_and_ui(self):
        self.refresh_installed_cache()
        self.update_card_states()
        self.apply_filters()

    def create_app_card(self, name, desc, pkg_name, install_cmd, remove_cmd, category, origin):
        card = QFrame()
        card.setFixedSize(265, 205)
        card.setStyleSheet("""
            QFrame {
                background-color: #1a1a1a;
                border-radius: 10px;
                border: 1px solid #282828;
            }
            QFrame:hover {
                border: 1px solid #00acc1;
            }
        """)

        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 14, 14, 14)
        card_layout.setSpacing(8)

        top_row = QHBoxLayout()
        lbl_name = QLabel(name)
        lbl_name.setFont(QFont("Sans", 11, QFont.Weight.Bold))
        lbl_name.setStyleSheet("color: #ffffff; border: none;")
        lbl_name.setWordWrap(True)
        top_row.addWidget(lbl_name)
        top_row.addStretch()

        btn_info = QPushButton("ℹ️")
        btn_info.setFixedSize(28, 28)
        btn_info.setStyleSheet("""
            QPushButton {
                background-color: #2a2a2a;
                color: white;
                border-radius: 4px;
                border: none;
                font-size: 10pt;
            }
            QPushButton:hover {
                background-color: #3d3d3d;
            }
        """)
        btn_info.setToolTip("Ver detalles de la aplicación")
        btn_info.clicked.connect(lambda _=False, n=name, d=desc, p=pkg_name, o=origin, c=category, ic=install_cmd, rc=remove_cmd: self.show_app_details(n, d, p, o, c, ic, rc))
        top_row.addWidget(btn_info)
        card_layout.addLayout(top_row)

        if "Arch" in origin or "Extra" in origin or "Multilib" in origin:
            origin_color = "#00acc1"
        elif "Chaotic" in origin or "AUR" in origin:
            origin_color = "#7e57c2"
        else:
            origin_color = "#ffb74d"

        lbl_origin = QLabel(f"<b>{origin}</b>")
        lbl_origin.setFont(QFont("Sans", 8))
        lbl_origin.setStyleSheet(f"color: {origin_color}; border: none;")
        card_layout.addWidget(lbl_origin)

        lbl_desc = QLabel(desc)
        lbl_desc.setFont(QFont("Sans", 9))
        lbl_desc.setStyleSheet("color: #999999; border: none;")
        lbl_desc.setWordWrap(True)
        card_layout.addWidget(lbl_desc)

        card_layout.addStretch()

        bottom_row = QHBoxLayout()
        chk_select = QCheckBox("Seleccionar")
        chk_select.setStyleSheet("color: #aaaaaa; border: none; font-size: 9pt;")
        chk_select.stateChanged.connect(self.update_batch_button_state)
        bottom_row.addWidget(chk_select)
        bottom_row.addStretch()

        btn_action = QPushButton("Instalar")
        btn_action.setFixedSize(88, 30)
        btn_action.setStyleSheet(self.STYLE_BTN_INSTALL)
        btn_action.clicked.connect(lambda _=False, p=pkg_name, ic=install_cmd, rc=remove_cmd: self.execute_action(p, ic, rc))
        bottom_row.addWidget(btn_action)

        card_layout.addLayout(bottom_row)

        pkg_str = " ".join(pkg_name) if isinstance(pkg_name, (list, tuple)) else pkg_name
        search_blob = f"{name} {desc} {pkg_str} {category} {origin}".lower()

        return {
            'name': name,
            'desc': desc,
            'pkg_name': pkg_name,
            'install_cmd': install_cmd,
            'remove_cmd': remove_cmd,
            'category': category,
            'origin': origin,
            'search_blob': search_blob,
            'card_widget': card,
            'btn_action': btn_action,
            'chk': chk_select,
            'installed': False,
        }

    def show_app_details(self, name, desc, pkg_name, origin, category, install_cmd, remove_cmd):
        dialog = AppDetailDialog(name, desc, pkg_name, origin, category, install_cmd, remove_cmd, self)
        dialog.exec()

    def check_if_installed(self, pkg_name) -> bool:
        pkgs = list(pkg_name) if isinstance(pkg_name, (list, tuple)) else [pkg_name]
        return all(pkg in self.installed_pkgs for pkg in pkgs)

    def apply_filters(self):
        cat_name = self.tabs.tabText(self.tabs.currentIndex())
        query = self.search_input.text().strip().lower()

        row = 0
        col = 0
        avail_w = max(600, self.scroll_content.width() or (self.width() - 60))
        max_cols = max(2, avail_w // 285)

        for info in self.app_cards:
            if cat_name == "Sinergia Repo":
                pkg = info['pkg_name']
                pkg_ok = (
                    (pkg in SINERGIA_REPO_STORE_PKGS)
                    if isinstance(pkg, str)
                    else any(p in SINERGIA_REPO_STORE_PKGS for p in pkg)
                )
                cat_ok = (info['origin'] == "Sinergia Repo") and pkg_ok
            elif cat_name == "Todas":
                cat_ok = True
            else:
                cat_ok = (info['category'] == cat_name)

            search_ok = (not query or query in info['search_blob'])
            visible = cat_ok and search_ok

            card = info['card_widget']
            card.setVisible(visible)
            if visible:
                self.grid_layout.addWidget(card, row, col)
                col += 1
                if col >= max_cols:
                    col = 0
                    row += 1

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self.apply_filters)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.ActivationChange and self.isActiveWindow():
            if self._activation_timer.elapsed() > 250:
                self._activation_timer.restart()
                self.reload_state_and_ui()

    def update_card_states(self):
        for info in self.app_cards:
            installed = self.check_if_installed(info['pkg_name'])
            info['installed'] = installed
            btn = info['btn_action']

            if installed:
                btn.setText("Desinstalar")
                btn.setStyleSheet(self.STYLE_BTN_REMOVE)
            else:
                btn.setText("Instalar")
                btn.setStyleSheet(self.STYLE_BTN_INSTALL)
        self.update_batch_button_state()

    def update_batch_button_state(self):
        installs = 0
        removals = 0
        for info in self.app_cards:
            if info['chk'].isChecked():
                if info['installed']:
                    removals += 1
                else:
                    installs += 1

        total = installs + removals
        if total == 0:
            self.btn_batch_action.setText("🚀 Ejecutar lote (0 para instalar, 0 para desinstalar)")
            self.btn_batch_action.setEnabled(False)
        else:
            parts = []
            if installs > 0:
                parts.append(f"{installs} para instalar")
            if removals > 0:
                parts.append(f"{removals} para desinstalar")
            self.btn_batch_action.setText(f"🚀 Ejecutar lote ({', '.join(parts)})")
            self.btn_batch_action.setEnabled(True)

    def _launch_in_terminal(self, full_cmd):
        desktop = get_desktop_env()
        candidates = []
        env_term = os.environ.get("TERMINAL", "").strip()
        if env_term:
            candidates.append(env_term.split()[0])

        if "XFCE" in desktop:
            preferred = ["xfce4-terminal", "konsole", "kgx", "gnome-terminal", "ptyxis", "alacritty", "kitty", "foot", "wezterm", "tilix", "mate-terminal", "lxterminal", "xterm"]
        elif "KDE" in desktop or "PLASMA" in desktop:
            preferred = ["konsole", "xfce4-terminal", "kgx", "gnome-terminal", "ptyxis", "alacritty", "kitty", "foot", "wezterm", "tilix", "mate-terminal", "lxterminal", "xterm"]
        elif "GNOME" in desktop:
            preferred = ["kgx", "gnome-terminal", "ptyxis", "xfce4-terminal", "konsole", "alacritty", "kitty", "foot", "wezterm", "tilix", "mate-terminal", "lxterminal", "xterm"]
        else:
            preferred = ["konsole", "xfce4-terminal", "kgx", "gnome-terminal", "ptyxis", "alacritty", "kitty", "foot", "wezterm", "tilix", "mate-terminal", "lxterminal", "xterm"]

        for p in preferred:
            if p not in candidates:
                candidates.append(p)

        term_path = None
        term_name = None
        for cand in candidates:
            found = shutil.which(cand)
            if found:
                term_path = found
                term_name = os.path.basename(found)
                break

        if not term_path:
            QMessageBox.warning(self, "Terminal no encontrada", "No se encontró ningún emulador de terminal compatible en el sistema.")
            return False

        if term_name in ("gnome-terminal", "kgx", "ptyxis"):
            args = [term_path, "--", "bash", "-c", full_cmd]
        elif term_name == "wezterm":
            args = [term_path, "start", "--", "bash", "-c", full_cmd]
        elif term_name == "xfce4-terminal":
            args = [term_path, "--disable-server", "-x", "bash", "-c", full_cmd]
        else:
            args = [term_path, "-e", "bash", "-c", full_cmd]

        subprocess.Popen(
            args,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True

    def execute_action(self, pkg_name, install_cmd, remove_cmd):
        installed = self.check_if_installed(pkg_name)
        raw_cmd = remove_cmd if installed else install_cmd
        cmd = self._resolve_shell_cmd(raw_cmd)
        if not cmd:
            return
        action_name = "Desinstalación" if installed else "Instalación"

        full_cmd = f"{cmd}; echo ''; echo '¡{action_name} finalizada! Cerrando terminal en 3 segundos...'; sleep 3"
        try:
            self._launch_in_terminal(full_cmd)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo iniciar el proceso: {e}")

    def run_batch_action(self):
        installs = []
        removals = []
        for info in self.app_cards:
            if info['chk'].isChecked():
                if info['installed']:
                    resolved = self._resolve_shell_cmd(info['remove_cmd'])
                    if not resolved:
                        return
                    removals.append(resolved)
                else:
                    resolved = self._resolve_shell_cmd(info['install_cmd'])
                    if not resolved:
                        return
                    installs.append(resolved)

        all_cmds = []
        if installs:
            all_cmds.append(" && ".join(installs))
        if removals:
            all_cmds.append(" && ".join(removals))

        if not all_cmds:
            return

        combined_cmd = " && ".join(all_cmds)
        full_cmd = f"{combined_cmd}; echo ''; echo '¡Operación por lote finalizada! Cerrando terminal en 3 segundos...'; sleep 3"

        try:
            if self._launch_in_terminal(full_cmd):
                for info in self.app_cards:
                    info['chk'].setChecked(False)
                self.update_batch_button_state()
        except Exception as e:
            print(f"Error al ejecutar operaciones por lote: {e}")

    def _resolve_shell_cmd(self, raw_cmd: str, require_helper_for_remove: bool = False) -> str | None:
        parts = raw_cmd.split()
        if not parts:
            return None
        if parts[0] == "__AUR_INSTALL__":
            helper = get_aur_helper()
            if not helper:
                QMessageBox.warning(
                    self,
                    "Falta asistente de AUR",
                    "No se encontró 'yay' ni 'paru' en el sistema. Instalá uno de los dos para instalar este paquete.",
                )
                return None
            return " ".join([helper, "-S", "--noconfirm"] + parts[1:])
        if parts[0] == "__AUR_REMOVE__":
            helper = get_aur_helper()
            if helper:
                return " ".join([helper, "-R", "--noconfirm"] + parts[1:])
            if require_helper_for_remove:
                QMessageBox.warning(
                    self,
                    "Falta asistente de AUR",
                    "No se encontró 'yay' ni 'paru' en el sistema.",
                )
                return None
            return " ".join(["sudo", "pacman", "-Rns", "--noconfirm"] + parts[1:])
        return raw_cmd


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setDesktopFileName("sinergia-store")
    window = SinergiaStore()
    window.show()
    sys.exit(app.exec())
