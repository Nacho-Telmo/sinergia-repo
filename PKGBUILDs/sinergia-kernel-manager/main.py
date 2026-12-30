
#!/usr/bin/env python3
import os
import shutil
import subprocess
import sys

from PyQt6.QtCore import QProcess
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

HELPER = "/usr/lib/sinergia-kernel-manager/kernel-apply-helper"
LOGO_CANDIDATES = [
    "/usr/share/sinergia-kernel-manager/logo.svg",
    "/usr/share/icons/hicolor/scalable/apps/sinergia-kernel-manager.svg",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.svg"),
]

KERNELS = [
    ("linux", "Kernel estable principal de Arch / Sinergia"),
    ("linux-lts", "Soporte extendido (ideal para respaldo y estabilidad)"),
    ("linux-zen", "Ajustes de latencia y respuesta para escritorio"),
    ("linux-hardened", "Enfoque en seguridad y mitigaciones extra"),
]


def find_logo() -> str | None:
    for path in LOGO_CANDIDATES:
        if os.path.isfile(path):
            return path
    return None


def is_installed(pkg: str) -> bool:
    return (
        subprocess.run(
            ["pacman", "-Q", pkg],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
        == 0
    )


def repo_has_pkg(pkg: str) -> bool:
    return (
        subprocess.run(
            ["pacman", "-Si", pkg],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
        == 0
    )


def is_running_kernel(pkg: str, release: str) -> bool:
    rel = release.lower()
    if pkg == "linux":
        return not any(tag in rel for tag in ("-lts", "-zen", "-hardened"))
    suffix = pkg.removeprefix("linux-")
    return f"-{suffix}" in rel or rel.endswith(suffix)


class KernelManager(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Sinergia Kernel Manager")
        self.resize(700, 580)

        logo_path = find_logo()
        if logo_path:
            self.setWindowIcon(QIcon(logo_path))

        self.process: QProcess | None = None
        self.current_action = ""
        self.current_pkgs: list[str] = []
        self.pkg_checkboxes: dict[str, QCheckBox] = {}

        root = QVBoxLayout(self)

        header = QLabel("Gestor de kernels — lote o un clic")
        header.setStyleSheet("font-size: 18px; font-weight: bold;")
        root.addWidget(header)

        opts = QHBoxLayout()
        self.chk_grub = QCheckBox("Regenerar GRUB al terminar")
        self.chk_grub.setChecked(shutil.which("grub-mkconfig") is not None)
        opts.addWidget(self.chk_grub)

        self.chk_headers = QCheckBox("Incluir headers (-headers)")
        self.chk_headers.setChecked(True)
        opts.addWidget(self.chk_headers)

        opts.addStretch()
        self.btn_select_avail = QPushButton("Marcar disponibles")
        self.btn_select_avail.clicked.connect(self.select_available)
        opts.addWidget(self.btn_select_avail)

        self.btn_clear = QPushButton("Limpiar")
        self.btn_clear.clicked.connect(self.clear_selection)
        opts.addWidget(self.btn_clear)

        self.btn_refresh = QPushButton("Actualizar")
        self.btn_refresh.clicked.connect(self.refresh)
        opts.addWidget(self.btn_refresh)
        root.addLayout(opts)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        self.list_layout = QVBoxLayout(container)
        scroll.setWidget(container)
        root.addWidget(scroll, 2)

        batch_bar = QHBoxLayout()
        self.btn_install_batch = QPushButton("Instalar seleccionados")
        self.btn_install_batch.clicked.connect(lambda: self.start_batch("install"))
        batch_bar.addWidget(self.btn_install_batch)

        self.btn_remove_batch = QPushButton("Quitar seleccionados")
        self.btn_remove_batch.clicked.connect(lambda: self.start_batch("remove"))
        batch_bar.addWidget(self.btn_remove_batch)
        root.addLayout(batch_bar)

        log_label = QLabel("Salida del proceso")
        log_label.setStyleSheet("font-weight: bold;")
        root.addWidget(log_label)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(160)
        root.addWidget(self.log_view, 1)

        self.refresh()

    def set_controls_enabled(self, enabled: bool) -> None:
        for widget in (
            self.chk_grub,
            self.chk_headers,
            self.btn_select_avail,
            self.btn_clear,
            self.btn_refresh,
            self.btn_install_batch,
            self.btn_remove_batch,
        ):
            widget.setEnabled(enabled)
        for chk in self.pkg_checkboxes.values():
            chk.setEnabled(enabled)

    def select_available(self) -> None:
        for chk in self.pkg_checkboxes.values():
            if chk.property("selectable") is True:
                chk.setChecked(True)

    def clear_selection(self) -> None:
        for chk in self.pkg_checkboxes.values():
            chk.setChecked(False)

    def refresh(self) -> None:
        if self.process is not None and self.process.state() != QProcess.ProcessState.NotRunning:
            return

        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.pkg_checkboxes.clear()

        running = os.uname().release
        for pkg, desc in KERNELS:
            installed = is_installed(pkg)
            available = installed or repo_has_pkg(pkg)
            in_use = is_running_kernel(pkg, running)

            row = QFrame()
            row.setFrameShape(QFrame.Shape.StyledPanel)
            hl = QHBoxLayout(row)

            chk = QCheckBox()
            selectable = available or (installed and not in_use)
            chk.setProperty("selectable", selectable)
            chk.setProperty("pkg_name", pkg)
            chk.setProperty("installed", installed)
            chk.setProperty("in_use", in_use)
            chk.setEnabled(selectable)
            self.pkg_checkboxes[pkg] = chk
            hl.addWidget(chk)

            info = QVBoxLayout()
            title = QLabel(f"<b>{pkg}</b>")
            sub = QLabel(desc)
            if in_use:
                status = f"En uso ({running})"
            elif installed:
                status = "Instalado"
            elif available:
                status = "Disponible en repos"
            else:
                status = "No disponible en repos actuales"

            info.addWidget(title)
            info.addWidget(sub)
            info.addWidget(QLabel(f"Estado: {status}"))
            hl.addLayout(info, 1)

            btn = QPushButton("Quitar" if installed else "Instalar")
            if installed:
                btn.setEnabled(not in_use)
                btn.clicked.connect(lambda _, p=pkg: self.start_pkgs("remove", [p]))
            else:
                btn.setEnabled(available)
                btn.clicked.connect(lambda _, p=pkg: self.start_pkgs("install", [p]))

            hl.addWidget(btn)
            self.list_layout.addWidget(row)

        self.list_layout.addStretch()

    def start_batch(self, action: str) -> None:
        selected = [
            pkg for pkg, chk in self.pkg_checkboxes.items() if chk.isChecked()
        ]
        if not selected:
            QMessageBox.information(self, "Sin selección", "Marcá al menos un kernel.")
            return

        if action == "install":
            pkgs = [
                p for p in selected if not self.pkg_checkboxes[p].property("installed")
            ]
            if not pkgs:
                QMessageBox.information(
                    self, "Nada para instalar", "Todos los kernels marcados ya están instalados."
                )
                return
        else:
            blocked = [p for p in selected if self.pkg_checkboxes[p].property("in_use")]
            if blocked:
                QMessageBox.warning(
                    self,
                    "Kernel en uso",
                    f"No podés quitar el kernel activo: {', '.join(blocked)}",
                )
                return
            pkgs = [p for p in selected if self.pkg_checkboxes[p].property("installed")]
            if not pkgs:
                QMessageBox.information(
                    self, "Nada para quitar", "Ninguno de los kernels marcados está instalado."
                )
                return

        self.start_pkgs(action, pkgs)

    def start_pkgs(self, action: str, pkgs: list[str]) -> None:
        if not os.path.isfile(HELPER):
            QMessageBox.critical(self, "Error", f"No se encontró {HELPER}")
            return

        regen = "1" if self.chk_grub.isChecked() else "0"
        with_headers = "1" if self.chk_headers.isChecked() else "0"

        self.current_action = action
        self.current_pkgs = pkgs
        self.log_view.appendPlainText(
            f"=== {action.upper()} {', '.join(pkgs)} (grub={regen}, headers={with_headers}) ==="
        )
        self.set_controls_enabled(False)

        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self._on_output)
        proc.finished.connect(self._on_finished)
        self.process = proc

        proc.start("pkexec", [HELPER, action, regen, with_headers, *pkgs])

    def _on_output(self) -> None:
        if self.process is None:
            return
        data = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if data:
            self.log_view.appendPlainText(data.rstrip())

    def _on_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        self._on_output()
        ok = exit_status == QProcess.ExitStatus.NormalExit and exit_code == 0
        action = self.current_action
        pkgs_txt = ", ".join(self.current_pkgs)
        self.process = None
        self.set_controls_enabled(True)
        self.refresh()

        if ok:
            QMessageBox.information(
                self, "Listo", f"Operación '{action}' completada para: {pkgs_txt}."
            )
        else:
            QMessageBox.warning(
                self,
                "Aviso",
                f"La operación '{action}' sobre {pkgs_txt} terminó con código {exit_code}.",
            )


def main() -> None:
    app = QApplication(sys.argv)
    app.setDesktopFileName("sinergia-kernel-manager")
    win = KernelManager()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
