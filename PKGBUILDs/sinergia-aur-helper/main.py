import json
import os
import shlex
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStatusBar,
    QTableView,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

MAX_VISIBLE_ROWS = 150
HEADERS = ["Estado", "Repo", "Paquete", "Versión", "Votos", "Popularidad", "Descripción"]

STYLESHEET = """
QMainWindow, QWidget {
    background-color: #1e1e2e;
    color: #cdd6f4;
    font-size: 10pt;
}
QLineEdit {
    background-color: #11111b;
    color: #cdd6f4;
    border: 1px solid #313244;
    border-radius: 5px;
    padding: 6px 10px;
}
QLineEdit:focus {
    border-color: #89b4fa;
}
QPushButton {
    background-color: #181825;
    color: #cdd6f4;
    border: 1px solid #313244;
    border-radius: 5px;
    padding: 6px 12px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #242438;
    border-color: #89b4fa;
}
QPushButton:disabled {
    background-color: #14141f;
    color: #6c7086;
    border-color: #232334;
}
QPushButton#searchBtn {
    background-color: #89b4fa;
    color: #11111b;
    border: none;
    font-weight: bold;
    min-width: 86px;
}
QPushButton#installBtn {
    background-color: #0284c7;
    color: #ffffff;
    border: none;
    padding: 5px 10px;
    font-size: 9.5pt;
    font-weight: bold;
}
QPushButton#installBtn:disabled {
    background-color: #1e293b;
    color: #64748b;
}
QPushButton#uninstallBtn {
    background-color: #dc2626;
    color: #ffffff;
    border: none;
    padding: 5px 10px;
    font-size: 9.5pt;
    font-weight: bold;
}
QPushButton#uninstallBtn:disabled {
    background-color: #2a181d;
    color: #7f555c;
}
QTableView {
    background-color: #11111b;
    color: #cdd6f4;
    border: 1px solid #313244;
    border-radius: 5px;
    selection-background-color: #313244;
    selection-color: #ffffff;
}
QHeaderView::section {
    background-color: #181825;
    color: #89b4fa;
    font-weight: bold;
    padding: 5px 8px;
    border: none;
    border-right: 1px solid #232334;
    border-bottom: 1px solid #313244;
}
QTabWidget::pane {
    background-color: #11111b;
    border: 1px solid #313244;
    border-radius: 5px;
}
QTabBar::tab {
    background-color: #181825;
    color: #9399b2;
    border: 1px solid #313244;
    border-bottom: none;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    padding: 5px 14px;
    margin-right: 2px;
}
QTabBar::tab:selected {
    background-color: #11111b;
    color: #89b4fa;
    font-weight: bold;
}
QTextEdit, QPlainTextEdit {
    background-color: #11111b;
    color: #cdd6f4;
    border: none;
    padding: 8px;
}
QStatusBar {
    background-color: #11111b;
    color: #9399b2;
    border-top: 1px solid #232334;
}
"""

COLOR_INSTALLED = QColor("#22c55e")
COLOR_NOT_INSTALLED = QColor("#94a3b8")
COLOR_PKG_NAME = QColor("#89b4fa")


def get_installed_packages() -> set[str]:
    try:
        output = subprocess.check_output(["pacman", "-Qq"], text=True)
        return set(output.splitlines())
    except Exception:
        return set()


def detect_aur_helper() -> str | None:
    """Detecta cualquiera de los helpers de AUR soportados (yay o paru)."""
    for helper in ("yay", "paru"):
        if shutil.which(helper):
            return helper
    return None


class AURTableModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list[dict] = []

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return len(HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return HEADERS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self._rows):
            return None

        pkg = self._rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return "Instalado" if pkg.get("is_installed") else "No instalado"
            if col == 1:
                return "aur"
            if col == 2:
                return pkg.get("Name", "")
            if col == 3:
                return pkg.get("Version", "")
            if col == 4:
                return str(pkg.get("NumVotes", 0))
            if col == 5:
                return f"{pkg.get('Popularity', 0.0):.2f}"
            if col == 6:
                return pkg.get("Description", "")

        elif role == Qt.ItemDataRole.ForegroundRole:
            if col == 0:
                return COLOR_INSTALLED if pkg.get("is_installed") else COLOR_NOT_INSTALLED
            if col == 2:
                return COLOR_PKG_NAME

        elif role == Qt.ItemDataRole.TextAlignmentRole:
            if col in (0, 1):
                return Qt.AlignmentFlag.AlignCenter
            if col in (4, 5):
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        return None

    def set_packages(self, packages: list[dict]):
        self.beginResetModel()
        self._rows = packages
        self.endResetModel()

    def get_package(self, row: int) -> dict | None:
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def update_installed_status(self, installed_set: set[str]):
        if not self._rows:
            return False
        changed = False
        for row, pkg in enumerate(self._rows):
            now_installed = pkg.get("Name", "") in installed_set
            if pkg.get("is_installed") != now_installed:
                pkg["is_installed"] = now_installed
                changed = True
                top_left = self.index(row, 0)
                self.dataChanged.emit(top_left, top_left, [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ForegroundRole])
        return changed


class AURSearchWorker(QThread):
    results_ready = pyqtSignal(list, int)

    def __init__(self, query: str):
        super().__init__()
        self.query = query

    def run(self):
        if not self.query.strip():
            self.results_ready.emit([], 0)
            return

        try:
            url = f"https://aur.archlinux.org/rpc/?v=5&type=search&arg={urllib.parse.quote(self.query)}"
            req = urllib.request.Request(url, headers={"User-Agent": "SinergiaAURHelper/1.4"})
            with urllib.request.urlopen(req, timeout=12) as response:
                data = json.loads(response.read().decode())
                if data.get("type") == "search":
                    all_results = data.get("results", [])
                    total_count = len(all_results)
                    visible = all_results[:MAX_VISIBLE_ROWS]
                    installed_packages = get_installed_packages()
                    for pkg in visible:
                        pkg["is_installed"] = pkg.get("Name", "") in installed_packages
                    self.results_ready.emit(visible, total_count)
                else:
                    self.results_ready.emit([], 0)
        except Exception as e:
            print(f"Error en la búsqueda: {e}")
            self.results_ready.emit([], 0)


class InstalledRefreshWorker(QThread):
    installed_ready = pyqtSignal(set)

    def run(self):
        self.installed_ready.emit(get_installed_packages())


class ProcessWatchWorker(QThread):
    finished_action = pyqtSignal(str, int)

    def __init__(self, proc: subprocess.Popen, pkg_name: str):
        super().__init__()
        self.proc = proc
        self.pkg_name = pkg_name

    def run(self):
        returncode = self.proc.wait()
        self.finished_action.emit(self.pkg_name, returncode)


class AURPKGBUILDWorker(QThread):
    pkgbuild_ready = pyqtSignal(str)

    def __init__(self, pkg_name: str):
        super().__init__()
        self.pkg_name = pkg_name

    def run(self):
        if not self.pkg_name:
            self.pkgbuild_ready.emit("No hay paquete seleccionado.")
            return

        try:
            url = f"https://aur.archlinux.org/cgit/aur.git/plain/PKGBUILD?h={urllib.parse.quote(self.pkg_name)}"
            req = urllib.request.Request(url, headers={"User-Agent": "SinergiaAURHelper/1.4"})
            with urllib.request.urlopen(req, timeout=12) as response:
                content = response.read().decode("utf-8", errors="ignore")
                self.pkgbuild_ready.emit(content)
        except Exception as e:
            self.pkgbuild_ready.emit(f"No se pudo cargar el PKGBUILD para {self.pkg_name}.\nError: {e}")


class SinergiaAURWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Sinergia AUR Helper")
        self.setMinimumSize(1050, 740)
        self.setStyleSheet(STYLESHEET)

        self.selected_package_name = None
        self.is_package_installed = False
        self.aur_helper = detect_aur_helper()
        self.search_worker = None
        self.pkgbuild_worker = None
        self.refresh_worker = None
        self.watch_workers = []

        self.pkgbuild_timer = QTimer(self)
        self.pkgbuild_timer.setSingleShot(True)
        self.pkgbuild_timer.setInterval(220)
        self.pkgbuild_timer.timeout.connect(self._start_pkgbuild_fetch)

        self.init_ui()
        self._sync_helper_state()

    def init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(12, 12, 12, 8)
        main_layout.setSpacing(10)

        search_layout = QHBoxLayout()
        search_layout.setSpacing(8)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Buscar paquete en AUR (ej: google-chrome, spotify, visual-studio-code-bin)...")
        self.search_input.returnPressed.connect(self.perform_search)

        self.search_btn = QPushButton("Buscar")
        self.search_btn.setObjectName("searchBtn")
        self.search_btn.clicked.connect(self.perform_search)

        self.reload_btn = QPushButton("🔄 Refrescar")
        self.reload_btn.setToolTip("Actualiza en caliente el estado instalado de los paquetes mostrados")
        self.reload_btn.clicked.connect(self.refresh_installed_hot)

        search_layout.addWidget(self.search_input, stretch=1)
        search_layout.addWidget(self.search_btn)
        search_layout.addWidget(self.reload_btn)
        main_layout.addLayout(search_layout)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setHandleWidth(6)

        self.model = AURTableModel(self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableView.SelectionMode.SingleSelection)

        header = self.table.horizontalHeader()
        for col in range(6):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)

        self.table.setColumnWidth(0, 115)
        self.table.setColumnWidth(1, 55)
        self.table.setColumnWidth(2, 230)
        self.table.setColumnWidth(3, 130)
        self.table.setColumnWidth(4, 75)
        self.table.setColumnWidth(5, 95)

        self.table.selectionModel().currentRowChanged.connect(self.on_row_changed)
        splitter.addWidget(self.table)

        bottom_widget = QWidget()
        bottom_layout = QVBoxLayout(bottom_widget)
        bottom_layout.setContentsMargins(0, 4, 0, 0)
        bottom_layout.setSpacing(8)

        self.tabs = QTabWidget()

        self.details_text = QTextEdit()
        self.details_text.setReadOnly(True)
        self.details_text.setPlaceholderText("Seleccioná un paquete de la lista para ver sus detalles...")
        self.tabs.addTab(self.details_text, "Detalles")

        self.pkgbuild_text = QPlainTextEdit()
        self.pkgbuild_text.setReadOnly(True)
        self.pkgbuild_text.setFont(QFont("Monospace", 10))
        self.pkgbuild_text.setPlaceholderText("El PKGBUILD se cargará aquí para inspeccionarlo...")
        self.tabs.addTab(self.pkgbuild_text, "PKGBUILD")

        bottom_layout.addWidget(self.tabs, stretch=1)

        actions_layout = QHBoxLayout()
        actions_layout.setSpacing(8)

        self.action_status_label = QLabel("")
        self.action_status_label.setStyleSheet("color: #f9e2af; font-size: 9.5pt;")

        self.install_btn = QPushButton("Instalar")
        self.install_btn.setObjectName("installBtn")
        self.install_btn.setFixedWidth(105)
        self.install_btn.setEnabled(False)
        self.install_btn.clicked.connect(self.install_selected_package)

        self.uninstall_btn = QPushButton("Desinstalar")
        self.uninstall_btn.setObjectName("uninstallBtn")
        self.uninstall_btn.setFixedWidth(115)
        self.uninstall_btn.setEnabled(False)
        self.uninstall_btn.clicked.connect(self.uninstall_selected_package)

        actions_layout.addWidget(self.action_status_label)
        actions_layout.addStretch()
        actions_layout.addWidget(self.install_btn)
        actions_layout.addWidget(self.uninstall_btn)

        bottom_layout.addLayout(actions_layout)

        splitter.addWidget(bottom_widget)
        splitter.setSizes([410, 290])
        main_layout.addWidget(splitter, stretch=1)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Listo para buscar en AUR.")

    def _sync_helper_state(self):
        self.aur_helper = detect_aur_helper()
        if self.aur_helper:
            self.install_btn.setToolTip(f"Instalar usando {self.aur_helper}")
            self.status_bar.showMessage(f"Listo para buscar en AUR (helper detectado: {self.aur_helper}).")
        else:
            self.install_btn.setToolTip("Requiere 'yay' o 'paru' instalado")
            self.status_bar.showMessage("Listo para buscar en AUR (sin helper 'yay' ni 'paru' detectado).")

    def perform_search(self):
        query = self.search_input.text().strip()
        if not query:
            self.status_bar.showMessage("Ingresá un término de búsqueda.")
            return

        self.pkgbuild_timer.stop()
        self.search_btn.setEnabled(False)
        self.search_btn.setText("Buscando...")
        self.status_bar.showMessage(f"Buscando '{query}' en AUR...")

        if self.search_worker and self.search_worker.isRunning():
            self.search_worker.quit()
            self.search_worker.wait()

        self.search_worker = AURSearchWorker(query)
        self.search_worker.results_ready.connect(self.handle_results)
        self.search_worker.start()

    def handle_results(self, results: list, total_count: int):
        self.model.set_packages(results)

        self.search_btn.setEnabled(True)
        self.search_btn.setText("Buscar")
        self.install_btn.setEnabled(False)
        self.uninstall_btn.setEnabled(False)
        self.selected_package_name = None
        self.is_package_installed = False
        self.details_text.clear()
        self.pkgbuild_text.clear()

        if total_count > MAX_VISIBLE_ROWS:
            self.status_bar.showMessage(
                f"Mostrando los primeros {len(results)} de {total_count} resultados. Refiná la búsqueda para acotar."
            )
        else:
            self.status_bar.showMessage(f"Se encontraron {len(results)} paquete(s) en AUR.")

    def refresh_installed_hot(self):
        self._sync_helper_state()
        if self.model.rowCount() == 0:
            return
        if self.refresh_worker and self.refresh_worker.isRunning():
            return
        self.refresh_worker = InstalledRefreshWorker()
        self.refresh_worker.installed_ready.connect(self._apply_hot_installed_state)
        self.refresh_worker.start()

    def _apply_hot_installed_state(self, installed_set: set[str]):
        self.model.update_installed_status(installed_set)
        current_row = self.table.currentIndex().row()
        pkg = self.model.get_package(current_row)
        if pkg:
            self.selected_package_name = pkg.get("Name")
            self.is_package_installed = pkg.get("is_installed", False)
            self._update_details(pkg)
            self._sync_action_buttons()

    def _sync_action_buttons(self):
        has_pkg = bool(self.selected_package_name)
        self.install_btn.setEnabled(has_pkg)
        self.uninstall_btn.setEnabled(has_pkg and self.is_package_installed)

    def _update_details(self, pkg: dict):
        estado = "Instalado" if pkg.get("is_installed") else "No instalado"
        texto = (
            f"Estado en el sistema: {estado}\n"
            f"Repositorio: AUR\n"
            f"Paquete: {pkg.get('Name', '')}\n"
            f"Versión: {pkg.get('Version', '')}\n"
            f"Mantenedor: {pkg.get('Maintainer') or 'Ninguno / Huérfano'}\n"
            f"Votos: {pkg.get('NumVotes', 0)} | Popularidad: {pkg.get('Popularity', 0.0):.2f}\n"
            f"URL: {pkg.get('URL') or 'N/D'}\n"
            f"Descripción: {pkg.get('Description') or ''}"
        )
        self.details_text.setPlainText(texto)

    def on_row_changed(self, current: QModelIndex, _previous: QModelIndex):
        pkg = self.model.get_package(current.row())
        if not pkg:
            return

        self.selected_package_name = pkg.get("Name")
        self.is_package_installed = pkg.get("is_installed", False)

        self._update_details(pkg)
        self._sync_action_buttons()

        self.pkgbuild_text.setPlainText("Cargando PKGBUILD...")
        self.pkgbuild_timer.start()

    def _start_pkgbuild_fetch(self):
        if not self.selected_package_name:
            return
        if self.pkgbuild_worker and self.pkgbuild_worker.isRunning():
            self.pkgbuild_worker.quit()
            self.pkgbuild_worker.wait()

        self.pkgbuild_worker = AURPKGBUILDWorker(self.selected_package_name)
        self.pkgbuild_worker.pkgbuild_ready.connect(self.handle_pkgbuild)
        self.pkgbuild_worker.start()

    def handle_pkgbuild(self, content: str):
        self.pkgbuild_text.setPlainText(content)

    def run_in_terminal(self, command_args: list[str]) -> subprocess.Popen | None:
        cmd_str = shlex.join(command_args)

        for launcher in ("xdg-terminal-exec", os.environ.get("TERMINAL", "")):
            if launcher and shutil.which(launcher):
                try:
                    return subprocess.Popen([launcher] + command_args)
                except Exception:
                    pass

        candidates = [
            ("xfce4-terminal", ["xfce4-terminal", "-e", cmd_str]),
            ("gnome-terminal", ["gnome-terminal", "--"] + command_args),
            ("ptyxis", ["ptyxis", "--"] + command_args),
            ("kgx", ["kgx", "--"] + command_args),
            ("konsole", ["konsole", "-e"] + command_args),
            ("alacritty", ["alacritty", "-e"] + command_args),
            ("kitty", ["kitty"] + command_args),
            ("foot", ["foot"] + command_args),
            ("wezterm", ["wezterm", "start", "--"] + command_args),
            ("tilix", ["tilix", "-e", cmd_str]),
            ("terminator", ["terminator", "-x", cmd_str]),
            ("mate-terminal", ["mate-terminal", "-e", cmd_str]),
            ("lxterminal", ["lxterminal", "-e", cmd_str]),
            ("xterm", ["xterm", "-e", cmd_str]),
        ]

        for term, argv in candidates:
            if shutil.which(term):
                try:
                    return subprocess.Popen(argv)
                except Exception as e:
                    QMessageBox.critical(self, "Error", f"No se pudo abrir la terminal ({term}): {e}")
                    return None

        try:
            return subprocess.Popen(command_args)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo ejecutar el comando: {e}")
            return None

    def _watch_process_hot_refresh(self, proc: subprocess.Popen, pkg_name: str, action_label: str):
        self.action_status_label.setText(f"{action_label} '{pkg_name}' en curso...")
        self.status_bar.showMessage(f"{action_label} '{pkg_name}'... se refrescará al finalizar.")

        watcher = ProcessWatchWorker(proc, pkg_name)
        watcher.finished_action.connect(
            lambda name, code, lbl=action_label: self._on_action_finished(name, code, lbl)
        )
        watcher.finished.connect(lambda w=watcher: self._cleanup_watcher(w))
        self.watch_workers.append(watcher)
        watcher.start()

    def _cleanup_watcher(self, watcher: ProcessWatchWorker):
        if watcher in self.watch_workers:
            self.watch_workers.remove(watcher)

    def _on_action_finished(self, pkg_name: str, returncode: int, action_label: str):
        self.action_status_label.setText("")
        if returncode == 0:
            self.status_bar.showMessage(f"{action_label} de '{pkg_name}' completada. Refrescando estado...")
        else:
            self.status_bar.showMessage(
                f"{action_label} de '{pkg_name}' finalizó con código {returncode}. Refrescando estado..."
            )
        self.refresh_installed_hot()

    def install_selected_package(self):
        if not self.selected_package_name:
            return

        helper = detect_aur_helper()
        if not helper:
            QMessageBox.warning(
                self,
                "Falta asistente de AUR",
                "No se encontró 'yay' ni 'paru' en el sistema. Instalá uno de los dos para compilar e instalar paquetes de AUR.",
            )
            return

        cmd = [helper, "-S", "--noconfirm", self.selected_package_name]
        proc = self.run_in_terminal(cmd)
        if proc:
            self._watch_process_hot_refresh(proc, self.selected_package_name, f"Instalación ({helper})")

    def uninstall_selected_package(self):
        if not self.selected_package_name:
            return

        cmd = ["sudo", "pacman", "-Rns", "--noconfirm", self.selected_package_name]
        proc = self.run_in_terminal(cmd)
        if proc:
            self._watch_process_hot_refresh(proc, self.selected_package_name, "Desinstalación")


if __name__ == "__main__":
    QApplication.setStyle("Fusion")
    app = QApplication(sys.argv)
    app.setDesktopFileName("sinergia-aur-helper")
    window = SinergiaAURWindow()
    window.show()
    sys.exit(app.exec())
