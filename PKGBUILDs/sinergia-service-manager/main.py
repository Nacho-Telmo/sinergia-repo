#!/usr/bin/env python3
import os
from pathlib import Path
import subprocess
import sys
import time

os.environ["QT_QPA_PLATFORM"] = "xcb"

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

LOGO_CANDIDATES = [
    Path("/usr/share/sinergia-service-manager/logo.svg"),
    Path("/usr/share/icons/hicolor/scalable/apps/sinergia-service-manager.svg"),
    Path("/usr/share/pixmaps/sinergia-service-manager.svg"),
    Path(__file__).resolve().parent / "logo.svg",
]

GUFW_PID_FILE = Path("/tmp/gufw.pid")
UFW_CONF_FILE = Path("/etc/ufw/ufw.conf")
LIVE_REFRESH_MS = 2500


def load_service_icon() -> QIcon:
  for candidate in LOGO_CANDIDATES:
    if candidate.exists():
      icon = QIcon(str(candidate))
      if not icon.isNull():
        return icon
  return QIcon()


class ServiceStatusDialog(QDialog):

  def __init__(self, service: str, parent=None):
    super().__init__(parent)
    self.setWindowTitle(f"Estado y Log — {service}")
    self.resize(780, 480)

    layout = QVBoxLayout(self)
    layout.setContentsMargins(14, 14, 14, 14)
    layout.setSpacing(10)

    header = QLabel(f"Unidad systemd: <b>{service}</b>")
    layout.addWidget(header)

    self.output = QPlainTextEdit()
    self.output.setReadOnly(True)
    self.output.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
    self.output.setFont(QFont("Monospace", 9))
    layout.addWidget(self.output)

    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(self.reject)
    buttons.accepted.connect(self.accept)
    layout.addWidget(buttons)

    self.cargar_detalle(service)

  def cargar_detalle(self, service: str):
    secciones = []

    try:
      res_status = subprocess.run(
          ["systemctl", "status", service, "--no-pager", "--full"],
          capture_output=True,
          text=True,
      )
      estado_txt = (res_status.stdout or res_status.stderr).strip()
      secciones.append(f"=== systemctl status {service} ===\n{estado_txt}")
    except Exception as e:
      secciones.append(
          f"=== systemctl status {service} ===\nError al consultar estado: {e}"
      )

    try:
      res_log = subprocess.run(
          [
              "journalctl",
              "-u",
              service,
              "-n",
              "40",
              "--no-pager",
              "--output=short-iso",
          ],
          capture_output=True,
          text=True,
      )
      log_txt = (
          res_log.stdout or res_log.stderr
      ).strip() or "(Sin entradas recientes en el journal)"
      secciones.append(
          f"\n=== Últimas 40 líneas de journalctl -u {service} ===\n{log_txt}"
      )
    except Exception as e:
      secciones.append(
          f"\n=== journalctl -u {service} ===\nError al leer logs: {e}"
      )

    self.output.setPlainText("\n".join(secciones))


class SinergiaServiceManager(QMainWindow):

  def __init__(self, app_icon: QIcon | None = None):
    super().__init__()
    self.modo_experto = False
    self._refrescando = False
    self.setProperty("class", "sinergia-service-manager")

    icon = (
        app_icon
        if (app_icon and not app_icon.isNull())
        else load_service_icon()
    )
    if not icon.isNull():
      self.setWindowIcon(icon)

    self.setWindowTitle("Sinergia Service Manager - Gestor de Servicios")
    self.setMinimumSize(760, 460)
    self.resize(760, 460)
    self.init_ui()
    self.cargar_servicios()
    self._init_live_timer()

  def _init_live_timer(self):
    self.live_timer = QTimer(self)
    self.live_timer.setInterval(LIVE_REFRESH_MS)
    self.live_timer.timeout.connect(self._actualizar_en_caliente)
    self.live_timer.start()

  def _actualizar_en_caliente(self):
    if self._refrescando or not self.isVisible() or self.isMinimized():
      return
    if self.modo_experto and self.search_input.hasFocus():
      return
    self.cargar_servicios(preservar_seleccion=True, forzar_privilegios=False)

  def init_ui(self):
    central_widget = QWidget()
    self.setCentralWidget(central_widget)
    layout = QVBoxLayout(central_widget)
    layout.setContentsMargins(20, 20, 20, 20)
    layout.setSpacing(10)

    # Barra superior con título y botón Modo Experto
    top_bar = QHBoxLayout()
    top_bar.addStretch()

    title_box = QVBoxLayout()
    title_box.setSpacing(2)
    title = QLabel("⚙️ Gestor de Servicios de Sistema")
    title.setFont(QFont("Sans", 14, QFont.Weight.Bold))
    title.setAlignment(Qt.AlignmentFlag.AlignCenter)
    title_box.addWidget(title)

    self.subtitle = QLabel(
        "Administrá los servicios principales de Arch Linux fácilmente"
    )
    self.subtitle.setFont(QFont("Sans", 10))
    self.subtitle.setStyleSheet("color: #888;")
    self.subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
    title_box.addWidget(self.subtitle)

    top_bar.addLayout(title_box)
    top_bar.addStretch()

    self.btn_experto = QPushButton("🛠️ Modo Experto")
    self.btn_experto.setCheckable(True)
    self.btn_experto.setCursor(Qt.CursorShape.PointingHandCursor)
    self.btn_experto.setToolTip(
        "Mostrar todos los servicios systemd del sistema"
    )
    self.btn_experto.toggled.connect(self.toggle_modo_experto)
    top_bar.addWidget(self.btn_experto, 0, Qt.AlignmentFlag.AlignTop)

    layout.addLayout(top_bar)

    # Barra de filtrado (buscador visible en Modo Experto + filtro rápido siempre disponible)
    filter_bar = QHBoxLayout()
    filter_bar.setSpacing(8)

    self.search_input = QLineEdit()
    self.search_input.setPlaceholderText(
        "🔍 Filtrar servicios por nombre o descripción..."
    )
    self.search_input.setClearButtonEnabled(True)
    self.search_input.textChanged.connect(self.aplicar_filtros)
    self.search_input.setVisible(False)
    filter_bar.addWidget(self.search_input, 1)

    lbl_filtro = QLabel("Mostrar:")
    filter_bar.addWidget(lbl_filtro)

    self.cmb_filtro = QComboBox()
    self.cmb_filtro.addItems(["Todos", "🟢 Solo activos", "🔒 Solo habilitados"])
    self.cmb_filtro.currentIndexChanged.connect(self.aplicar_filtros)
    filter_bar.addWidget(self.cmb_filtro)

    layout.addLayout(filter_bar)

    # Tabla de servicios
    self.tabla = QTableWidget()
    self.tabla.setColumnCount(3)
    self.tabla.setHorizontalHeaderLabels(
        ["Servicio", "Descripción", "Estado / Inicio"]
    )
    self.tabla.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    self.tabla.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
    self.tabla.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    self.tabla.horizontalHeader().setSectionResizeMode(
        0, QHeaderView.ResizeMode.ResizeToContents
    )
    self.tabla.horizontalHeader().setSectionResizeMode(
        1, QHeaderView.ResizeMode.Stretch
    )
    self.tabla.horizontalHeader().setSectionResizeMode(
        2, QHeaderView.ResizeMode.ResizeToContents
    )
    layout.addWidget(self.tabla)

    # Botonera de acciones
    btn_layout = QHBoxLayout()

    btn_refresh = QPushButton("🔄 Actualizar")
    btn_refresh.clicked.connect(
        lambda: self.cargar_servicios(
            preservar_seleccion=True, forzar_privilegios=True
        )
    )
    btn_layout.addWidget(btn_refresh)

    btn_status = QPushButton("📋 Estado / Log")
    btn_status.clicked.connect(self.ver_estado_log)
    btn_layout.addWidget(btn_status)

    btn_start = QPushButton("▶️ Iniciar")
    btn_start.clicked.connect(lambda: self.ejecutar_accion("start"))
    btn_layout.addWidget(btn_start)

    btn_stop = QPushButton("⏹️ Detener")
    btn_stop.clicked.connect(lambda: self.ejecutar_accion("stop"))
    btn_layout.addWidget(btn_stop)

    btn_enable = QPushButton("🔒 Habilitar")
    btn_enable.clicked.connect(lambda: self.ejecutar_accion("enable"))
    btn_layout.addWidget(btn_enable)

    btn_disable = QPushButton("🔓 Deshabilitar")
    btn_disable.clicked.connect(lambda: self.ejecutar_accion("disable"))
    btn_layout.addWidget(btn_disable)

    layout.addLayout(btn_layout)

  def toggle_modo_experto(self, checked: bool):
    self.modo_experto = checked
    self.search_input.setVisible(checked)
    if checked:
      self.btn_experto.setText("👤 Modo Simple")
      self.subtitle.setText(
          "Modo Experto: todos los servicios systemd instalados en el sistema"
      )
      self.resize(880, 560)
    else:
      self.btn_experto.setText("🛠️ Modo Experto")
      self.subtitle.setText(
          "Administrá los servicios principales de Arch Linux fácilmente"
      )
      self.search_input.clear()
      self.resize(760, 460)
    self.cargar_servicios(forzar_privilegios=False)

  def aplicar_filtros(self):
    texto = (
        self.search_input.text().strip().lower() if self.modo_experto else ""
    )
    modo_filtro = (
        self.cmb_filtro.currentIndex()
    )  # 0: Todos, 1: Solo activos, 2: Solo habilitados

    for row in range(self.tabla.rowCount()):
      serv_item = self.tabla.item(row, 0)
      desc_item = self.tabla.item(row, 1)
      estado_item = self.tabla.item(row, 2)
      if not serv_item or not desc_item or not estado_item:
        continue

      serv = serv_item.text().lower()
      desc = desc_item.text().lower()
      estado = estado_item.text()

      coincide_texto = (not texto) or (texto in serv) or (texto in desc)
      if modo_filtro == 1:
        coincide_estado = "🟢 Activo" in estado
      elif modo_filtro == 2:
        coincide_estado = "🔒 Habilitado" in estado
      else:
        coincide_estado = True

      self.tabla.setRowHidden(row, not (coincide_texto and coincide_estado))

  def obtener_gestor_pantalla(self) -> str:
    """Detecta dinámicamente qué gestor de pantalla (DM) está activo o configurado."""
    try:
      res = subprocess.run(
          [
              "systemctl",
              "show",
              "display-manager.service",
              "--property=Id",
              "--value",
          ],
          capture_output=True,
          text=True,
          check=True,
      )
      dm = res.stdout.strip()
      if dm and dm != "display-manager.service":
        return dm
    except Exception:
      pass

    candidatos = [
        "gdm.service",
        "sddm.service",
        "lightdm.service",
        "lxdm.service",
        "xdm.service",
    ]
    for cand in candidatos:
      try:
        res = subprocess.run(
            ["systemctl", "is-enabled", cand], capture_output=True, text=True
        )
        if res.stdout.strip() in {"enabled", "enabled-runtime", "linked"}:
          return cand
      except Exception:
        continue

    return "sddm.service"

  def _leer_estado_ufw_conf(self) -> bool | None:
    """Lee ENABLED=yes/no desde /etc/ufw/ufw.conf si es legible."""
    if not UFW_CONF_FILE.exists():
      return None
    try:
      for line in UFW_CONF_FILE.read_text(
          encoding="utf-8", errors="ignore"
      ).splitlines():
        clean = line.strip().lower()
        if clean.startswith("enabled="):
          val = clean.split("=", 1)[1].strip().strip('"').strip("'")
          if val == "yes":
            return True
          if val == "no":
            return False
    except Exception:
      return None
    return None

  def _interpretar_salida_ufw(self, texto: str) -> bool | None:
    salida = texto.lower()
    if "status: inactive" in salida or "estado: inactivo" in salida:
      return False
    if "status: active" in salida or "estado: activo" in salida:
      return True
    return None

  def _ufw_esta_activo(self, forzar_privilegios: bool = False) -> bool:
    """Consulta el estado real de UFW usando pkexec ufw status si se fuerza privilegios."""
    if forzar_privilegios:
      try:
        res = subprocess.run(
            ["pkexec", "ufw", "status"], capture_output=True, text=True
        )
        estado = self._interpretar_salida_ufw(
            f"{res.stdout or ''}\n{res.stderr or ''}"
        )
        if estado is not None:
          return estado
      except Exception:
        pass

    for cmd in (["ufw", "status"], ["sudo", "-n", "ufw", "status"]):
      try:
        res = subprocess.run(cmd, capture_output=True, text=True)
        estado = self._interpretar_salida_ufw(
            f"{res.stdout or ''}\n{res.stderr or ''}"
        )
        if estado is not None:
          return estado
      except Exception:
        continue

    conf_estado = self._leer_estado_ufw_conf()
    if conf_estado is not None:
      return conf_estado

    return False

  def _servicio_esta_realmente_activo(
      self, service: str, forzar_privilegios: bool = False
  ) -> bool:
    """Comprueba si el servicio está activo, incluyendo el estado real de UFW."""
    res_active = subprocess.run(
        ["systemctl", "is-active", service], capture_output=True, text=True
    )
    if res_active.stdout.strip() != "active":
      return False

    if service == "ufw.service":
      return self._ufw_esta_activo(forzar_privilegios=forzar_privilegios)

    return True

  def obtener_servicio_firewall(
      self, forzar_privilegios: bool = False
  ) -> tuple[str, str]:
    """Detecta qué servicio de cortafuegos está activo, habilitado o instalado."""
    candidatos = [
        ("ufw.service", "Firewall del Sistema (UFW)"),
        ("firewalld.service", "Firewall del Sistema (firewalld)"),
        ("nftables.service", "Firewall del Sistema (nftables)"),
        ("iptables.service", "Firewall del Sistema (iptables)"),
    ]

    for unit, desc in candidatos:
      if self._servicio_esta_realmente_activo(
          unit, forzar_privilegios=forzar_privilegios
      ):
        return unit, desc

    for unit, desc in candidatos:
      res = subprocess.run(
          ["systemctl", "is-enabled", unit], capture_output=True, text=True
      )
      if res.stdout.strip() in {"enabled", "enabled-runtime", "linked"}:
        return unit, desc

    for unit, desc in candidatos:
      res = subprocess.run(
          ["systemctl", "cat", unit], capture_output=True, text=True
      )
      if res.returncode == 0:
        return unit, desc

    return "firewalld.service", "Firewall del Sistema"

  def _obtener_todos_los_servicios(
      self, forzar_privilegios: bool = False
  ) -> list[tuple[str, str, bool, str]]:
    """Obtiene todas las unidades .service instaladas junto con su descripción y estado."""
    estados_inicio = {}
    try:
      res_files = subprocess.run(
          [
              "systemctl",
              "list-unit-files",
              "--type=service",
              "--no-pager",
              "--no-legend",
          ],
          capture_output=True,
          text=True,
          check=True,
      )
      for line in res_files.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and "@" not in parts[0]:
          estados_inicio[parts[0]] = parts[1]
    except Exception:
      pass

    activos = {}
    descripciones = {}
    try:
      res_units = subprocess.run(
          [
              "systemctl",
              "list-units",
              "--type=service",
              "--all",
              "--no-pager",
              "--no-legend",
          ],
          capture_output=True,
          text=True,
          check=True,
      )
      for line in res_units.stdout.splitlines():
        clean = line.lstrip("● ").strip()
        parts = clean.split(None, 4)
        if len(parts) >= 4 and "@" not in parts[0]:
          unit = parts[0]
          activos[unit] = parts[2] == "active"
          descripciones[unit] = parts[4] if len(parts) == 5 else unit
    except Exception:
      pass

    lista = []
    for unit in sorted(estados_inicio.keys()):
      desc = descripciones.get(unit, unit.removesuffix(".service"))
      if unit == "ufw.service":
        activo = self._ufw_esta_activo(forzar_privilegios=forzar_privilegios)
      else:
        activo = activos.get(unit, False)
      estado_init = estados_inicio.get(unit, "static")
      lista.append((unit, desc, activo, estado_init))
    return lista

  def _limpiar_pid_huerfano_gufw(self, service: str):
    """Si se opera sobre ufw.service y existe /tmp/gufw.pid sin proceso gufw corriendo, lo limpia."""
    if service != "ufw.service" or not GUFW_PID_FILE.exists():
      return
    res = subprocess.run(["pgrep", "-f", "gufw"], capture_output=True, text=True)
    if res.returncode != 0:
      try:
        GUFW_PID_FILE.unlink(missing_ok=True)
      except Exception:
        pass

  def _seleccionar_servicio_por_nombre(self, nombre_servicio: str | None):
    if not nombre_servicio:
      return
    for row in range(self.tabla.rowCount()):
      item = self.tabla.item(row, 0)
      if item and item.text() == nombre_servicio:
        self.tabla.selectRow(row)
        break

  def cargar_servicios(
      self, preservar_seleccion: bool = False, forzar_privilegios: bool = False
  ):
    if self._refrescando:
      return
    self._refrescando = True
    try:
      servicio_actual = None
      if preservar_seleccion and self.tabla.currentRow() >= 0:
        cur_item = self.tabla.item(self.tabla.currentRow(), 0)
        if cur_item:
          servicio_actual = cur_item.text()

      self.tabla.setRowCount(0)

      if not self.modo_experto:
        dm_service = self.obtener_gestor_pantalla()
        nombres_dm = {
            "gdm.service": "Gestor de Sesión (GDM - GNOME)",
            "sddm.service": "Gestor de Sesión (SDDM - KDE)",
            "lightdm.service": "Gestor de Sesión (LightDM)",
            "lxdm.service": "Gestor de Sesión (LXDM)",
        }
        dm_desc = nombres_dm.get(dm_service, f"Gestor de Sesión ({dm_service})")
        fw_service, fw_desc = self.obtener_servicio_firewall(
            forzar_privilegios=forzar_privilegios
        )

        servicios_comunes = [
            ("NetworkManager.service", "Gestor de Red"),
            ("bluetooth.service", "Servicio Bluetooth"),
            ("cups.service", "Sistema de Impresión (CUPS)"),
            ("sshd.service", "Servidor SSH"),
            (dm_service, dm_desc),
            (fw_service, fw_desc),
        ]

        self.tabla.setRowCount(len(servicios_comunes))
        for row, (service, desc) in enumerate(servicios_comunes):
          activo = self._servicio_esta_realmente_activo(
              service, forzar_privilegios=forzar_privilegios
          )

          res_enabled = subprocess.run(
              ["systemctl", "is-enabled", service],
              capture_output=True,
              text=True,
          )
          estado_init = res_enabled.stdout.strip()

          if estado_init in {"enabled", "enabled-runtime", "linked"}:
            inicio_txt = "🔒 Habilitado"
          elif estado_init == "static":
            inicio_txt = "📌 Estático"
          elif estado_init == "masked":
            inicio_txt = "🚫 Enmascarado"
          else:
            inicio_txt = "🔓 Deshabilitado"

          estado_str = (
              f"{'🟢 Activo' if activo else '🔴 Detenido'}  |  {inicio_txt}"
          )
          self.tabla.setItem(row, 0, QTableWidgetItem(service))
          self.tabla.setItem(row, 1, QTableWidgetItem(desc))
          self.tabla.setItem(row, 2, QTableWidgetItem(estado_str))

        self._seleccionar_servicio_por_nombre(servicio_actual)
        self.aplicar_filtros()
        return

      todos = self._obtener_todos_los_servicios(
          forzar_privilegios=forzar_privilegios
      )
      self.tabla.setRowCount(len(todos))
      etiquetas_inicio = {
          "enabled": "🔒 Habilitado",
          "enabled-runtime": "🔒 Habilitado",
          "linked": "🔒 Habilitado",
          "disabled": "🔓 Deshabilitado",
          "static": "📌 Estático",
          "indirect": "🔗 Indirecto",
          "masked": "🚫 Enmascarado",
      }
      for row, (service, desc, activo, estado_init) in enumerate(todos):
        init_txt = etiquetas_inicio.get(estado_init, f"⚙️ {estado_init}")
        estado_str = (
            f"{'🟢 Activo' if activo else '🔴 Detenido'}  |  {init_txt}"
        )
        self.tabla.setItem(row, 0, QTableWidgetItem(service))
        self.tabla.setItem(row, 1, QTableWidgetItem(desc))
        self.tabla.setItem(row, 2, QTableWidgetItem(estado_str))

      self._seleccionar_servicio_por_nombre(servicio_actual)
      self.aplicar_filtros()
    finally:
      self._refrescando = False

  def ver_estado_log(self):
    fila = self.tabla.currentRow()
    if fila < 0:
      QMessageBox.warning(
          self,
          "Selección requerida",
          "Por favor, seleccioná un servicio de la lista.",
      )
      return

    service = self.tabla.item(fila, 0).text()
    dlg = ServiceStatusDialog(service, self)
    dlg.exec()

  def ejecutar_accion(self, accion: str):
    fila = self.tabla.currentRow()
    if fila < 0:
      QMessageBox.warning(
          self,
          "Selección requerida",
          "Por favor, seleccioná un servicio de la lista.",
      )
      return

    service = self.tabla.item(fila, 0).text()

    if self.modo_experto and accion in ("stop", "disable"):
      resp = QMessageBox.question(
          self,
          "Confirmar acción en Modo Experto",
          f"¿Seguro que querés ejecutar '{accion}' sobre '{service}'?\n\n"
          "Detener o deshabilitar servicios esenciales puede afectar la sesión"
          " o el sistema.",
          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
      )
      if resp != QMessageBox.StandardButton.Yes:
        return

    if accion == "start":
      cmd = ["pkexec", "systemctl", "start", service]
    elif accion == "stop":
      cmd = ["pkexec", "systemctl", "stop", service]
    elif accion == "enable":
      cmd = ["pkexec", "systemctl", "enable", "--now", service]
    elif accion == "disable":
      cmd = ["pkexec", "systemctl", "disable", service]
    else:
      return

    try:
      subprocess.run(cmd, capture_output=True, text=True, check=True)
      self._limpiar_pid_huerfano_gufw(service)
      time.sleep(0.5)
      self.cargar_servicios(preservar_seleccion=True, forzar_privilegios=False)
    except subprocess.CalledProcessError as e:
      QMessageBox.critical(
          self,
          "Error",
          f"No se pudo ejecutar la acción '{accion}' en {service}.\n\n"
          f"Detalle:\n{e.stderr.strip()}",
      )


if __name__ == "__main__":
  QApplication.setApplicationName("sinergia-service-manager")
  QApplication.setApplicationDisplayName("Sinergia Service Manager")
  QApplication.setDesktopFileName("sinergia-service-manager")

  app = QApplication(sys.argv)
  app_icon = load_service_icon()
  if not app_icon.isNull():
    app.setWindowIcon(app_icon)

  window = SinergiaServiceManager(app_icon=app_icon)
  window.show()
  sys.exit(app.exec())
