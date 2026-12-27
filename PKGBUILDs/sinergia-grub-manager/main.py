#!/usr/bin/env python3
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

GRUB_DEFAULT_FILE = Path("/etc/default/grub")
GRUB_CFG_FILE = Path("/boot/grub/grub.cfg")
HELPER_PATH = Path("/usr/lib/sinergia-grub-manager/grub-apply-helper")

LOGO_CANDIDATES = [
    "/usr/share/sinergia-grub-manager/logo.svg",
    "/usr/share/icons/hicolor/scalable/apps/sinergia-grub-manager.svg",
    "/usr/share/pixmaps/sinergia-grub-manager.svg",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.svg"),
]


def load_icon() -> QIcon:
    for path in LOGO_CANDIDATES:
        if os.path.exists(path):
            icon = QIcon(path)
            if not icon.isNull():
                return icon
    return QIcon.fromTheme("system-software-update")


def parse_grub_default(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k = k.strip()
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
            v = v[1:-1]
        values[k] = v
    return values


def parse_grub_entries_from_text(content: str) -> list[str]:
    """Extrae rutas jerárquicas de menuentry/submenu desde el contenido de grub.cfg."""
    entries: list[str] = []
    stack: list[str] = []
    menu_re = re.compile(r'^\s*(submenu|menuentry)\s+["\']([^"\']+)["\']')

    for line in content.splitlines():
        m = menu_re.match(line)
        if m:
            kind, title = m.group(1), m.group(2)
            full_path = " > ".join(stack + [title])
            if kind == "menuentry":
                entries.append(full_path)
            else:
                stack.append(title)
            continue
        if stack and re.match(r"^\s*\}\s*$", line):
            stack.pop()

    seen = set()
    uniq = []
    for e in entries:
        if e not in seen:
            seen.add(e)
            uniq.append(e)
    return uniq


def parse_grub_entries(cfg_path: Path) -> list[str]:
    """Extrae rutas jerárquicas de menuentry/submenu desde /boot/grub/grub.cfg."""
    if not cfg_path.exists():
        return []
    try:
        content = cfg_path.read_text(encoding="utf-8", errors="replace")
    except (PermissionError, OSError):
        return []
    return parse_grub_entries_from_text(content)

def build_updated_grub_default(
    original_text: str,
    timeout: int,
    timeout_style: str,
    mode: str,
    default_entry: str,
    keep_theme_flags: bool,
) -> str:
    lines = original_text.splitlines()
    updates: dict[str, str] = {
        "GRUB_TIMEOUT": str(timeout),
        "GRUB_TIMEOUT_STYLE": timeout_style,
    }
    if mode == "saved":
        updates["GRUB_DEFAULT"] = "saved"
        updates["GRUB_SAVEDEFAULT"] = "true"
    elif mode == "entry":
        escaped = default_entry.replace('"', '\\"')
        updates["GRUB_DEFAULT"] = f'"{escaped}"'
        updates["GRUB_SAVEDEFAULT"] = "false"
    else:
        # Solo próximo arranque (grub-reboot)
        updates["GRUB_SAVEDEFAULT"] = "false"

    if keep_theme_flags:
        updates.setdefault("GRUB_GFXMODE", "auto")
        updates.setdefault("GRUB_GFXPAYLOAD_LINUX", "keep")

    seen_keys = set()
    out: list[str] = []
    key_re = re.compile(r"^\s*#?\s*([A-Z0-9_]+)\s*=")

    for line in lines:
        m = key_re.match(line)
        if m and m.group(1) in updates:
            key = m.group(1)
            if key not in seen_keys:
                out.append(f"{key}={updates[key]}")
                seen_keys.add(key)
        else:
            out.append(line)

    for key, val in updates.items():
        if key not in seen_keys:
            out.append(f"{key}={val}")

    return "\n".join(out) + "\n"


class SinergiaGrubManager(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Sinergia GRUB Manager")
        icon = load_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.resize(960, 640)
        self.setStyleSheet("QMainWindow { background-color: #121212; color: #ffffff; }")

        self.grub_cfg = parse_grub_default(GRUB_DEFAULT_FILE)
        self.entries = parse_grub_entries(GRUB_CFG_FILE)

        self.init_ui()
        self.load_current_values()

    def init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        header = QHBoxLayout()
        title = QLabel("⚙️ Sinergia GRUB Manager")
        title.setFont(QFont("Sans", 15, QFont.Weight.Bold))
        header.addWidget(title)
        header.addStretch()

        btn_reload = QPushButton("Recargar")
        btn_reload.setStyleSheet("background-color: #2a2a2a; color: white; padding: 7px 14px; border-radius: 6px;")
        btn_reload.clicked.connect(self.load_current_values)
        header.addWidget(btn_reload)

        btn_read_root = QPushButton("Leer entradas (root)")
        btn_read_root.setStyleSheet("background-color: #264d59; color: white; padding: 7px 14px; border-radius: 6px;")
        btn_read_root.clicked.connect(self.load_entries_with_pkexec)
        header.addWidget(btn_read_root)

        self.btn_apply = QPushButton("Aplicar y regenerar GRUB")
        self.btn_apply.setStyleSheet("background-color: #00acc1; color: white; font-weight: bold; padding: 7px 16px; border-radius: 6px;")
        self.btn_apply.clicked.connect(self.apply_changes)
        header.addWidget(self.btn_apply)
        root.addLayout(header)

        # Duración del menú
        top_card = QFrame()
        top_card.setStyleSheet("QFrame { background-color: #1a1a1a; border: 1px solid #2b2b2b; border-radius: 8px; }")
        top_layout = QHBoxLayout(top_card)
        top_layout.setContentsMargins(14, 12, 14, 12)
        top_layout.setSpacing(14)

        top_layout.addWidget(QLabel("Tiempo de espera (segundos):"))
        self.spin_timeout = QSpinBox()
        self.spin_timeout.setRange(0, 120)
        self.spin_timeout.setValue(5)
        self.spin_timeout.setStyleSheet("background-color: #121212; border: 1px solid #333; border-radius: 5px; padding: 5px 8px;")
        top_layout.addWidget(self.spin_timeout)

        top_layout.addWidget(QLabel("Estilo:"))
        self.combo_style = QComboBox()
        self.combo_style.addItems(["menu", "countdown", "hidden"])
        self.combo_style.setStyleSheet("background-color: #121212; border: 1px solid #333; border-radius: 5px; padding: 5px 8px;")
        top_layout.addWidget(self.combo_style)

        self.chk_keep_theme = QCheckBox("Mantener GFXMODE=auto y GFXPAYLOAD=keep")
        self.chk_keep_theme.setChecked(True)
        top_layout.addWidget(self.chk_keep_theme)
        top_layout.addStretch()
        root.addWidget(top_card)

        # Modo de selección de kernel / entrada
        mode_card = QFrame()
        mode_card.setStyleSheet("QFrame { background-color: #1a1a1a; border: 1px solid #2b2b2b; border-radius: 8px; }")
        mode_layout = QVBoxLayout(mode_card)
        mode_layout.setContentsMargins(14, 12, 14, 12)
        mode_layout.setSpacing(8)

        mode_row = QHBoxLayout()
        self.rb_entry = QRadioButton("Fijar entrada/kernel por defecto")
        self.rb_saved = QRadioButton("Recordar último kernel usado (savedefault)")
        self.rb_once = QRadioButton("Solo próximo arranque (grub-reboot)")
        self.rb_entry.setChecked(True)
        mode_row.addWidget(self.rb_entry)
        mode_row.addWidget(self.rb_saved)
        mode_row.addWidget(self.rb_once)
        mode_row.addStretch()
        mode_layout.addLayout(mode_row)

        self.list_entries = QListWidget()
        self.list_entries.setStyleSheet("""
            QListWidget { background-color: #121212; border: 1px solid #2b2b2b; border-radius: 6px; padding: 4px; }
            QListWidget::item { padding: 7px; border-radius: 4px; }
            QListWidget::item:selected { background-color: #00acc1; color: #ffffff; font-weight: bold; }
        """)
        mode_layout.addWidget(self.list_entries, stretch=1)
        root.addWidget(mode_card, stretch=1)

        # Vista previa de /etc/default/grub resultante
        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setMaximumHeight(170)
        self.preview.setStyleSheet("background-color: #121212; color: #cfd8dc; border: 1px solid #2b2b2b; border-radius: 6px; font-family: monospace;")
        root.addWidget(self.preview)

        for w in (self.spin_timeout, self.combo_style, self.chk_keep_theme, self.rb_entry, self.rb_saved, self.rb_once):
            if isinstance(w, QSpinBox):
                w.valueChanged.connect(self.update_preview)
            elif isinstance(w, QComboBox):
                w.currentTextChanged.connect(self.update_preview)
            else:
                w.toggled.connect(self.update_preview)
        self.list_entries.currentRowChanged.connect(self.update_preview)

        self.lbl_status = QLabel("")
        self.lbl_status.setStyleSheet("color: #90a4ae;")
        root.addWidget(self.lbl_status)

    def load_entries_with_pkexec(self):
        if shutil.which("pkexec") is None or not GRUB_CFG_FILE.exists():
            return
        res = subprocess.run(
            ["pkexec", "cat", str(GRUB_CFG_FILE)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            QMessageBox.warning(
                self,
                "Permisos",
                res.stderr.strip() or "No se pudo leer /boot/grub/grub.cfg.",
            )
            return
        self.entries = parse_grub_entries_from_text(res.stdout)
        self.list_entries.clear()
        for entry in self.entries:
            self.list_entries.addItem(QListWidgetItem(entry))
        theme = self.grub_cfg.get("GRUB_THEME", "(sin tema configurado)")
        perm_note = "" if self.entries or not GRUB_CFG_FILE.exists() else " | Sin lectura directa de grub.cfg (usá Leer entradas (root))"
        has_mkconfig = shutil.which("grub-mkconfig") is not None
        self.lbl_status.setText(
            f"Entradas detectadas: {len(self.entries)} | Tema actual: {theme} | grub-mkconfig: {'OK' if has_mkconfig else 'NO encontrado'}"
        )

    def load_current_values(self):
        self.grub_cfg = parse_grub_default(GRUB_DEFAULT_FILE)
        self.entries = parse_grub_entries(GRUB_CFG_FILE)

        try:
            timeout = int(self.grub_cfg.get("GRUB_TIMEOUT", "5"))
        except ValueError:
            timeout = 5
        self.spin_timeout.setValue(max(0, min(120, timeout)))

        style = self.grub_cfg.get("GRUB_TIMEOUT_STYLE", "menu")
        idx = self.combo_style.findText(style)
        if idx >= 0:
            self.combo_style.setCurrentIndex(idx)

        self.list_entries.clear()
        for entry in self.entries:
            self.list_entries.addItem(QListWidgetItem(entry))

        default_val = self.grub_cfg.get("GRUB_DEFAULT", "0")
        savedefault = self.grub_cfg.get("GRUB_SAVEDEFAULT", "false").lower() == "true"

        if savedefault or default_val == "saved":
            self.rb_saved.setChecked(True)
        else:
            self.rb_entry.setChecked(True)
            for row, entry in enumerate(self.entries):
                if entry == default_val or entry.endswith(f"> {default_val}"):
                    self.list_entries.setCurrentRow(row)
                    break

        theme = self.grub_cfg.get("GRUB_THEME", "(sin tema configurado)")
        has_mkconfig = shutil.which("grub-mkconfig") is not None
        self.btn_apply.setEnabled(has_mkconfig and GRUB_DEFAULT_FILE.exists())
        self.lbl_status.setText(
            f"Entradas detectadas: {len(self.entries)} | Tema actual: {theme} | grub-mkconfig: {'OK' if has_mkconfig else 'NO encontrado'}"
        )
        self.update_preview()

    def current_mode(self) -> str:
        if self.rb_saved.isChecked():
            return "saved"
        if self.rb_once.isChecked():
            return "once"
        return "entry"

    def selected_entry(self) -> str:
        item = self.list_entries.currentItem()
        return item.text() if item else "0"

    def update_preview(self):
        original = GRUB_DEFAULT_FILE.read_text(encoding="utf-8", errors="replace") if GRUB_DEFAULT_FILE.exists() else ""
        updated = build_updated_grub_default(
            original_text=original,
            timeout=self.spin_timeout.value(),
            timeout_style=self.combo_style.currentText(),
            mode=self.current_mode(),
            default_entry=self.selected_entry(),
            keep_theme_flags=self.chk_keep_theme.isChecked(),
        )
        self.preview.setPlainText(updated)

    def apply_changes(self):
        mode = self.current_mode()
        entry = self.selected_entry()

        if mode == "once":
            if shutil.which("grub-reboot") is None:
                QMessageBox.warning(self, "Falta grub-reboot", "No se encontró grub-reboot en el sistema.")
                return
            cmd = ["pkexec", "grub-reboot", entry]
            msg = f"Se programó '{entry}' solo para el próximo arranque."
        else:
            if not HELPER_PATH.exists():
                QMessageBox.warning(
                    self,
                    "Helper no instalado",
                    f"Falta {HELPER_PATH}. En desarrollo podés probar la vista previa y empaquetar el helper con el PKGBUILD.",
                )
                return
            cmd = [
                "pkexec",
                str(HELPER_PATH),
                str(self.spin_timeout.value()),
                self.combo_style.currentText(),
                mode,
                entry,
                "1" if self.chk_keep_theme.isChecked() else "0",
            ]
            msg = "Se actualizó /etc/default/grub (con respaldo) y se regeneró /boot/grub/grub.cfg."

        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            QMessageBox.critical(self, "Error al aplicar", res.stderr.strip() or res.stdout.strip() or "Falló pkexec.")
            return

        QMessageBox.information(self, "Listo", msg)
        self.load_current_values()


def main():
    app = QApplication(sys.argv)
    app.setDesktopFileName("sinergia-grub-manager")
    icon = load_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    win = SinergiaGrubManager()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
