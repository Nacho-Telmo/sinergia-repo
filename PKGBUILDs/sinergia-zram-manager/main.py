#!/usr/bin/env python3
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
import sys

from PyQt6.QtCore import QEvent, QProcess, Qt
from PyQt6.QtGui import QFont, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

ZRAM_CONF_PATH = Path("/etc/systemd/zram-generator.conf")
SYSCTL_CONF_PATH = Path("/etc/sysctl.d/99-sinergia-zram.conf")


def cargar_icono() -> QIcon:
    for ruta in (
        Path("/usr/share/icons/hicolor/scalable/apps/sinergia-zram-manager.svg"),
        Path(__file__).resolve().parent / "logo.svg",
    ):
        if ruta.is_file():
            icono = QIcon(str(ruta))
            if not icono.isNull():
                return icono
    return QIcon.fromTheme("drive-harddisk")


class SinergiaZramManager(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setProperty("class", "sinergia-zram-manager")
        self.setWindowTitle("Sinergia ZRAM Manager")
        self.setWindowIcon(cargar_icono())
        self.resize(780, 650)

        self.ram_total_mib = self.obtener_ram_total_mib()

        self.proc = QProcess(self)
        self.proc.readyReadStandardOutput.connect(self._leer_proc)
        self.proc.readyReadStandardError.connect(self._leer_proc)
        self.proc.finished.connect(self._fin_proc)

        self.init_ui()
        self.actualizar_estilo_segun_tema()
        self.actualizar_vista_previa()
        self.refrescar_estado()

    def init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)

        titulo = QLabel("Sinergia ZRAM Manager — Memoria Comprimida en RAM")
        titulo.setFont(QFont("Sans Serif", 13, QFont.Weight.Bold))
        titulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(titulo)

        grp_estado = QGroupBox("Estado actual de memoria, ZRAM y Swap")
        est_layout = QVBoxLayout(grp_estado)
        est_layout.setContentsMargins(12, 16, 12, 10)
        self.lbl_estado = QLabel("Analizando...")
        self.lbl_estado.setFont(QFont("Monospace", 9))
        self.lbl_estado.setWordWrap(True)
        self.lbl_estado.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        est_layout.addWidget(self.lbl_estado)
        layout.addWidget(grp_estado)

        grp_cfg = QGroupBox("Configuración de ZRAM (/etc/systemd/zram-generator.conf)")
        cfg_layout = QFormLayout(grp_cfg)
        cfg_layout.setContentsMargins(14, 18, 14, 12)
        cfg_layout.setSpacing(10)

        self.cmb_modo_tam = QComboBox()
        self.cmb_modo_tam.addItems([
            "Porcentaje de RAM física (%)",
            "Tamaño fijo en MiB",
        ])
        self.cmb_modo_tam.currentIndexChanged.connect(self._on_modo_cambiado)
        cfg_layout.addRow("Modo de tamaño:", self.cmb_modo_tam)

        self.spn_valor_tam = QSpinBox()
        self.spn_valor_tam.setRange(10, 200)
        self.spn_valor_tam.setValue(50)
        self.spn_valor_tam.setSuffix(" %")
        self.spn_valor_tam.valueChanged.connect(self.actualizar_vista_previa)
        cfg_layout.addRow("Cantidad:", self.spn_valor_tam)

        self.lbl_calculo_mib = QLabel("")
        self.lbl_calculo_mib.setFont(QFont("Monospace", 9))
        cfg_layout.addRow("Tamaño resultante:", self.lbl_calculo_mib)

        self.cmb_algoritmo = QComboBox()
        self.cmb_algoritmo.addItems(["zstd", "lz4", "lzo-rle"])
        self.cmb_algoritmo.currentTextChanged.connect(self.actualizar_vista_previa)
        cfg_layout.addRow("Algoritmo de compresión:", self.cmb_algoritmo)

        self.spn_prioridad = QSpinBox()
        self.spn_prioridad.setRange(1, 32767)
        self.spn_prioridad.setValue(100)
        self.spn_prioridad.valueChanged.connect(self.actualizar_vista_previa)
        cfg_layout.addRow("Prioridad de Swap:", self.spn_prioridad)

        self.spn_swappiness = QSpinBox()
        self.spn_swappiness.setRange(1, 200)
        self.spn_swappiness.setValue(100)
        self.spn_swappiness.valueChanged.connect(self.actualizar_vista_previa)
        cfg_layout.addRow("vm.swappiness (sysctl):", self.spn_swappiness)

        layout.addWidget(grp_cfg)

        btns_top = QHBoxLayout()
        self.btn_aplicar_persistente = QPushButton("💾 Guardar y activar ZRAM (persistente)")
        self.btn_aplicar_persistente.setFixedHeight(36)
        self.btn_aplicar_persistente.clicked.connect(self.aplicar_zram_persistente)
        btns_top.addWidget(self.btn_aplicar_persistente)

        self.btn_activar_vivo = QPushButton("⚡ Crear / activar /dev/zram0 ahora")
        self.btn_activar_vivo.setFixedHeight(36)
        self.btn_activar_vivo.clicked.connect(self.activar_zram_en_vivo)
        btns_top.addWidget(self.btn_activar_vivo)
        layout.addLayout(btns_top)

        btns_bottom = QHBoxLayout()
        self.btn_desactivar = QPushButton("🛑 Desactivar y eliminar ZRAM")
        self.btn_desactivar.setFixedHeight(36)
        self.btn_desactivar.clicked.connect(self.desactivar_zram)
        btns_bottom.addWidget(self.btn_desactivar)

        btn_refresh = QPushButton("🔄 Refrescar estado")
        btn_refresh.setFixedHeight(36)
        btn_refresh.clicked.connect(self.refrescar_estado)
        btns_bottom.addWidget(btn_refresh)
        layout.addLayout(btns_bottom)

        grp_log = QGroupBox("Vista previa de configuración y salida de comandos")
        log_layout = QVBoxLayout(grp_log)
        log_layout.setContentsMargins(12, 16, 12, 10)
        self.txt_salida = QPlainTextEdit()
        self.txt_salida.setReadOnly(True)
        self.txt_salida.setFont(QFont("Monospace", 9))
        log_layout.addWidget(self.txt_salida)
        layout.addWidget(grp_log, 1)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.ApplicationPaletteChange:
            self.actualizar_estilo_segun_tema()
        super().changeEvent(event)

    def actualizar_estilo_segun_tema(self):
        is_light = (
            QApplication.palette()
            .color(QApplication.palette().ColorRole.Window)
            .lightness()
            > 128
        )
        if is_light:
            self.setStyleSheet("""
                QMainWindow { background-color: #f5f5f5; color: #222222; }
                QGroupBox { font-weight: bold; border: 1px solid #cccccc; border-radius: 6px; margin-top: 10px; padding-top: 8px; }
                QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 10px; padding: 0 5px; }
                QPushButton { background-color: #ffffff; color: #222222; border: 1px solid #00acc1; border-radius: 6px; font-weight: bold; padding: 4px 10px; }
                QPushButton:hover { background-color: #eaeaea; border: 1px solid #00838f; }
                QPlainTextEdit, QComboBox, QSpinBox { background-color: #ffffff; color: #1e1e1e; border: 1px solid #cccccc; border-radius: 6px; padding: 3px 6px; }
            """)
        else:
            self.setStyleSheet("""
                QMainWindow { background-color: #121212; color: #ffffff; }
                QGroupBox { font-weight: bold; color: #ffffff; border: 1px solid #333333; border-radius: 6px; margin-top: 10px; padding-top: 8px; }
                QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 10px; padding: 0 5px; color: #ffffff; }
                QLabel { color: #eeeeee; }
                QPushButton { background-color: #1e1e1e; color: #ffffff; border: 1px solid #00acc1; border-radius: 6px; font-weight: bold; padding: 4px 10px; }
                QPushButton:hover { background-color: #2d2d2d; border: 1px solid #ffffff; }
                QPlainTextEdit, QComboBox, QSpinBox { background-color: #181818; color: #e0e0e0; border: 1px solid #333333; border-radius: 6px; padding: 3px 6px; }
            """)

    @staticmethod
    def run_cmd(args: list[str]) -> str:
        if not shutil.which(args[0]):
            return f"[{args[0]} no disponible]"
        try:
            res = subprocess.run(args, capture_output=True, text=True, timeout=5)
            return (res.stdout or res.stderr or "").strip()
        except Exception as exc:
            return f"[error ejecutando {' '.join(args)}: {exc}]"

    @staticmethod
    def obtener_ram_total_mib() -> int:
        try:
            for linea in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
                if linea.startswith("MemTotal:"):
                    kib = int(linea.split()[1])
                    return max(256, kib // 1024)
        except Exception:
            pass
        return 4096

    def _on_modo_cambiado(self, idx: int):
        self.spn_valor_tam.blockSignals(True)
        if idx == 0:
            self.spn_valor_tam.setRange(10, 200)
            self.spn_valor_tam.setValue(50)
            self.spn_valor_tam.setSuffix(" %")
        else:
            max_mib = max(512, self.ram_total_mib * 2)
            self.spn_valor_tam.setRange(256, max_mib)
            self.spn_valor_tam.setValue(max(512, self.ram_total_mib // 2))
            self.spn_valor_tam.setSuffix(" MiB")
        self.spn_valor_tam.blockSignals(False)
        self.actualizar_vista_previa()

    def calcular_tamano_mib(self) -> int:
        if self.cmb_modo_tam.currentIndex() == 0:
            pct = self.spn_valor_tam.value()
            return max(256, int(round(self.ram_total_mib * (pct / 100.0))))
        return self.spn_valor_tam.value()

    def generar_texto_zram_conf(self) -> str:
        alg = self.cmb_algoritmo.currentText()
        prio = self.spn_prioridad.value()
        if self.cmb_modo_tam.currentIndex() == 0:
            pct = self.spn_valor_tam.value()
            if pct == 100:
                size_expr = "ram"
            elif pct == 50:
                size_expr = "ram / 2"
            else:
                size_expr = f"ram * {pct} / 100"
        else:
            size_expr = str(self.spn_valor_tam.value())

        return (
            "# Generado por Sinergia ZRAM Manager\n"
            "[zram0]\n"
            f"zram-size = {size_expr}\n"
            f"compression-algorithm = {alg}\n"
            f"swap-priority = {prio}\n"
        )

    def actualizar_vista_previa(self):
        mib = self.calcular_tamano_mib()
        gib = mib / 1024.0
        self.lbl_calculo_mib.setText(
            f"{mib} MiB ({gib:.2f} GiB) sobre {self.ram_total_mib} MiB de RAM física"
        )
        preview = (
            "--- Vista previa de /etc/systemd/zram-generator.conf ---\n"
            + self.generar_texto_zram_conf()
            + f"\n--- /etc/sysctl.d/99-sinergia-zram.conf ---\nvm.swappiness = {self.spn_swappiness.value()}\n"
        )
        self.txt_salida.setPlainText(preview)

    def refrescar_estado(self):
        hora = datetime.now().strftime("%H:%M:%S")
        zram_out = self.run_cmd(["zramctl"])
        swaps_out = self.run_cmd(["swapon", "--show"])
        swappiness = self.run_cmd(["sysctl", "-n", "vm.swappiness"])
        tiene_zram_gen = ZRAM_CONF_PATH.is_file()
        pkg_zram_gen = shutil.which("zram-generator") is not None or Path(
            "/usr/lib/systemd/system-generators/zram-generator"
        ).is_file()

        lineas = [
            f"Actualizado: {hora} | RAM total: {self.ram_total_mib} MiB | vm.swappiness actual: {swappiness}",
            f"zram-generator instalado: {'sí' if pkg_zram_gen else 'no (solo activación en vivo o instalar zram-generator)'} | zram-generator.conf: {'presente' if tiene_zram_gen else 'no creado'}",
            f"\nDispositivos ZRAM (zramctl):\n{zram_out or '  [ningún dispositivo zram activo]'}",
            f"\nSwap activa (swapon --show):\n{swaps_out or '  [sin swap activa]'}",
        ]
        self.lbl_estado.setText("\n".join(lineas))

    def _lanzar_pkexec(self, shell_cmd: str):
        if self.proc.state() != QProcess.ProcessState.NotRunning:
            return
        if not shutil.which("pkexec"):
            QMessageBox.critical(
                self, "Polkit no disponible", "No se encontró 'pkexec'."
            )
            return
        self.txt_salida.appendPlainText(f"\n==> Ejecutando con pkexec:\n{shell_cmd}\n")
        self.proc.start("pkexec", ["bash", "-c", shell_cmd])

    def _leer_proc(self):
        out = (
            bytes(self.proc.readAllStandardOutput())
            + bytes(self.proc.readAllStandardError())
        ).decode("utf-8", errors="replace")
        if out.strip():
            self.txt_salida.appendPlainText(out.rstrip("\n"))

    def _fin_proc(self, exit_code, _status):
        self.refrescar_estado()
        self.txt_salida.appendPlainText(f"\n==> Proceso finalizado (código {exit_code}).")

    def aplicar_zram_persistente(self):
        tiene_gen = Path("/usr/lib/systemd/system-generators/zram-generator").is_file()
        if not tiene_gen:
            QMessageBox.warning(
                self,
                "Falta zram-generator",
                "El paquete 'zram-generator' no está instalado.\n\n"
                "Podés instalarlo con 'sudo pacman -S zram-generator' o usar "
                "el botón 'Crear / activar /dev/zram0 ahora' para activarlo en vivo.",
            )
            return

        conf_txt = self.generar_texto_zram_conf()
        swappiness = self.spn_swappiness.value()
        msg = (
            f"Se escribirá {ZRAM_CONF_PATH}, se aplicará vm.swappiness={swappiness} "
            "y se reiniciará systemd-zram-setup@zram0.service.\n\n¿Continuar?"
        )
        if (
            QMessageBox.question(
                self,
                "Aplicar ZRAM persistente",
                msg,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return

        cmd = (
            f"cat << 'EOF' >| {ZRAM_CONF_PATH}\n{conf_txt}EOF\n"
            f"printf 'vm.swappiness = {swappiness}\\n' >| {SYSCTL_CONF_PATH}\n"
            "sysctl --system >/dev/null\n"
            "systemctl daemon-reload\n"
            "systemctl restart systemd-zram-setup@zram0.service\n"
            "zramctl && swapon --show"
        )
        self._lanzar_pkexec(cmd)

    def activar_zram_en_vivo(self):
        mib = self.calcular_tamano_mib()
        alg = self.cmb_algoritmo.currentText()
        prio = self.spn_prioridad.value()
        swappiness = self.spn_swappiness.value()

        msg = (
            f"Se creará/reconfigurará /dev/zram0 en vivo con:\n"
            f"• Tamaño: {mib} MiB\n"
            f"• Algoritmo: {alg}\n"
            f"• Prioridad: {prio}\n"
            f"• vm.swappiness: {swappiness}\n\n¿Continuar?"
        )
        if (
            QMessageBox.question(
                self,
                "Activar ZRAM en vivo",
                msg,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return

        cmd = (
            "modprobe zram\n"
            "swapoff /dev/zram0 2>/dev/null || true\n"
            "zramctl --reset /dev/zram0 2>/dev/null || true\n"
            f"DEV=$(zramctl --find --size {mib}M --algorithm {alg})\n"
            "mkswap \"$DEV\"\n"
            f"swapon --priority {prio} \"$DEV\"\n"
            f"sysctl -w vm.swappiness={swappiness}\n"
            "zramctl && swapon --show"
        )
        self._lanzar_pkexec(cmd)

    def desactivar_zram(self):
        msg = (
            "Se desactivará /dev/zram0, se liberará su memoria y se eliminará "
            f"{ZRAM_CONF_PATH} (si existe).\n\n¿Continuar?"
        )
        if (
            QMessageBox.question(
                self,
                "Desactivar ZRAM",
                msg,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return

        cmd = (
            "systemctl stop systemd-zram-setup@zram0.service 2>/dev/null || true\n"
            "swapoff /dev/zram0 2>/dev/null || true\n"
            "zramctl --reset /dev/zram0 2>/dev/null || true\n"
            f"rm -f {ZRAM_CONF_PATH} {SYSCTL_CONF_PATH}\n"
            "systemctl daemon-reload\n"
            "swapon --show || true"
        )
        self._lanzar_pkexec(cmd)


if __name__ == "__main__":
    QApplication.setDesktopFileName("sinergia-zram-manager")
    app = QApplication(sys.argv)
    icono = cargar_icono()
    if not icono.isNull():
        app.setWindowIcon(icono)
    win = SinergiaZramManager()
    win.show()
    sys.exit(app.exec())
