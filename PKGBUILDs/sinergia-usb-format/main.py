#!/usr/bin/env python3
import json
import os
import shutil
import subprocess
import sys

from PyQt6.QtCore import QProcess
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

HELPER = "/usr/lib/sinergia-usb-format/usb-format-helper"
LOGO_CANDIDATES = [
    "/usr/share/sinergia-usb-format/logo.svg",
    "/usr/share/icons/hicolor/scalable/apps/sinergia-usb-format.svg",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.svg"),
]

FS_OPTIONS = [
    ("vfat", "FAT32 — Máxima compatibilidad (Windows, Mac, Linux, TV)"),
    ("exfat", "exFAT — Archivos grandes (+4 GB) entre Windows y Linux"),
    ("ntfs", "NTFS — Discos externos orientados a Windows"),
    ("ext4", "ext4 — Nativo Linux (permisos POSIX, ideal para respaldos)"),
]


def find_logo() -> str | None:
    for p in LOGO_CANDIDATES:
        if os.path.isfile(p):
            return p
    return None


def list_usb_disks() -> list[tuple[str, str]]:
    out = subprocess.run(
        ["lsblk", "-J", "-o", "NAME,SIZE,MODEL,TRAN,RM,TYPE"],
        capture_output=True,
        text=True,
    )
    if out.returncode != 0:
        return []
    try:
        data = json.loads(out.stdout)
    except Exception:
        return []

    disks: list[tuple[str, str]] = []
    for dev in data.get("blockdevices", []):
        if dev.get("type") != "disk":
            continue
        tran = (dev.get("tran") or "").lower()
        rm = dev.get("rm")
        if tran == "usb" or rm in (True, 1, "1"):
            name = dev.get("name", "")
            size = dev.get("size", "")
            model = (dev.get("model") or "Pendrive / SD").strip()
            disks.append((name, f"/dev/{name} — {model} ({size})"))
    return disks


class UsbFormatter(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Sinergia USB Format")
        self.resize(620, 460)

        logo = find_logo()
        if logo:
            self.setWindowIcon(QIcon(logo))

        self.process: QProcess | None = None
        root = QVBoxLayout(self)

        title = QLabel("Formatear pendrive o tarjeta SD")
        title.setStyleSheet("font-size: 18px; font-weight: bold;")
        root.addWidget(title)

        form = QFormLayout()
        row_dev = QHBoxLayout()
        self.cmb_dev = QComboBox()
        self.btn_reload = QPushButton("Actualizar")
        self.btn_reload.clicked.connect(self.load_disks)
        row_dev.addWidget(self.cmb_dev, 1)
        row_dev.addWidget(self.btn_reload)
        form.addRow("Dispositivo USB:", row_dev)

        self.cmb_fs = QComboBox()
        for fs_code, fs_desc in FS_OPTIONS:
            self.cmb_fs.addItem(fs_desc, fs_code)
        form.addRow("Sistema de archivos:", self.cmb_fs)

        self.txt_label = QLineEdit("SINERGIA_USB")
        self.txt_label.setMaxLength(16)
        form.addRow("Etiqueta:", self.txt_label)

        root.addLayout(form)

        actions = QHBoxLayout()
        self.btn_format = QPushButton("Formatear ahora")
        self.btn_format.clicked.connect(self.start_format)
        actions.addWidget(self.btn_format)

        self.btn_eject = QPushButton("Expulsar seguro")
        self.btn_eject.clicked.connect(self.eject_disk)
        actions.addWidget(self.btn_eject)
        root.addLayout(actions)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        root.addWidget(self.log, 1)

        self.load_disks()

    def load_disks(self) -> None:
        self.cmb_dev.clear()
        disks = list_usb_disks()
        if not disks:
            self.cmb_dev.addItem("No se detectaron unidades USB removibles", "")
            self.btn_format.setEnabled(False)
            self.btn_eject.setEnabled(False)
            return
        for dev_name, label in disks:
            self.cmb_dev.addItem(label, dev_name)
        self.btn_format.setEnabled(True)
        self.btn_eject.setEnabled(True)

    def start_format(self) -> None:
        dev_name = self.cmb_dev.currentData()
        fs_code = self.cmb_fs.currentData()
        label = self.txt_label.text().strip() or "SINERGIA_USB"
        if not dev_name:
            return

        reply = QMessageBox.warning(
            self,
            "Confirmar borrado",
            f"Se borrarán TODOS los datos de /dev/{dev_name} y se formateará como {fs_code}. ¿Continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        if not os.path.isfile(HELPER):
            QMessageBox.critical(self, "Error", f"No se encontró {HELPER}")
            return

        self.btn_format.setEnabled(False)
        self.log.appendPlainText(f"=== Formateando /dev/{dev_name} ({fs_code}) ===")

        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self._on_out)
        proc.finished.connect(self._on_done)
        self.process = proc
        proc.start("pkexec", [HELPER, dev_name, fs_code, label])

    def _on_out(self) -> None:
        if self.process is None:
            return
        txt = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if txt.strip():
            lines = []
            for raw_line in txt.splitlines():
                # Conserva solo el último segmento tras \r y limpia caracteres de control
                last_segment = raw_line.split("\r")[-1]
                cleaned = "".join(ch for ch in last_segment if ch >= " " or ch == "\t").strip()
                if cleaned:
                    lines.append(cleaned)
            if lines:
                self.log.appendPlainText("\n".join(lines))

    def _on_done(self, code: int, _status: QProcess.ExitStatus) -> None:
        self._on_out()
        self.process = None
        self.btn_format.setEnabled(True)
        self.load_disks()
        if code == 0:
            QMessageBox.information(self, "Listo", "Unidad formateada correctamente.")
        else:
            QMessageBox.warning(self, "Aviso", f"El formateo finalizó con código {code}.")

    def eject_disk(self) -> None:
        dev_name = self.cmb_dev.currentData()
        if not dev_name or not shutil.which("udisksctl"):
            QMessageBox.warning(self, "Aviso", "No se pudo expulsar (falta udisksctl o unidad).")
            return

        parts = subprocess.run(
            ["lsblk", "-rn", "-o", "PATH,MOUNTPOINT", f"/dev/{dev_name}"],
            capture_output=True,
            text=True,
        )
        if parts.returncode == 0:
            for line in parts.stdout.splitlines():
                cols = line.strip().split(None, 1)
                if len(cols) == 2 and cols[1]:
                    unm = subprocess.run(
                        ["udisksctl", "unmount", "-b", cols[0]],
                        capture_output=True,
                        text=True,
                    )
                    if unm.returncode != 0:
                        QMessageBox.warning(
                            self,
                            "Error",
                            unm.stderr.strip() or f"No se pudo desmontar {cols[0]}.",
                        )
                        return

        res = subprocess.run(
            ["udisksctl", "power-off", "-b", f"/dev/{dev_name}"],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0:
            QMessageBox.information(self, "Expulsado", f"/dev/{dev_name} se puede desconectar.")
            self.load_disks()
        else:
            QMessageBox.warning(self, "Error", res.stderr.strip() or "No se pudo expulsar.")


def main() -> None:
    app = QApplication(sys.argv)
    app.setDesktopFileName("sinergia-usb-format")
    win = UsbFormatter()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
