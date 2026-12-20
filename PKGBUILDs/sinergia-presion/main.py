#!/usr/bin/env python3
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QDate, QMarginsF, Qt
from PyQt6.QtGui import QFont, QIcon, QPageLayout, QPageSize, QTextDocument
from PyQt6.QtPrintSupport import QPrinter
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDateEdit,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

DATA_DIR = Path.home() / ".local" / "share" / "sinergia-presion"
DATA_FILE = DATA_DIR / "registros.json"

LOGO_CANDIDATES = [
    "/usr/share/sinergia-presion/logo.svg",
    "/usr/share/icons/hicolor/scalable/apps/sinergia-presion.svg",
    "/usr/share/pixmaps/sinergia-presion.svg",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.svg"),
]


def load_app_icon() -> QIcon:
    for path in LOGO_CANDIDATES:
        if os.path.exists(path):
            icon = QIcon(path)
            if not icon.isNull():
                return icon
    return QIcon.fromTheme("sinergia-presion")


def normalize_iso_date(raw_date: str) -> str:
    raw = (raw_date or "").strip()
    for fmt in ("yyyy-MM-dd", "dd-MM-yyyy", "dd-MM-yy"):
        qd = QDate.fromString(raw, fmt)
        if qd.isValid():
            return qd.toString("yyyy-MM-dd")
    return raw


def format_date_dmy(iso_date: str) -> str:
    norm = normalize_iso_date(iso_date)
    qd = QDate.fromString(norm, "yyyy-MM-dd")
    return qd.toString("dd-MM-yy") if qd.isValid() else iso_date


def load_records() -> list[dict]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not DATA_FILE.exists():
        return []
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if not isinstance(data, list):
                return []
            normalized = []
            for item in data:
                if not isinstance(item, dict):
                    continue
                rec = dict(item)
                rec["fecha"] = normalize_iso_date(str(rec.get("fecha", "")))
                normalized.append(rec)
            return normalized
    except Exception as exc:
        print(f"Error cargando registros: {exc}", file=sys.stderr)
        return []


def save_records(records: list[dict]) -> bool:
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp_file = DATA_FILE.with_suffix(".json.tmp")
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)
        tmp_file.replace(DATA_FILE)
        return True
    except Exception as exc:
        print(f"Error guardando registros: {exc}", file=sys.stderr)
        return False


def classify_bp(sys_val: int, dia_val: int) -> str:
    if sys_val >= 180 or dia_val >= 120:
        return "Crisis / Muy alta"
    if sys_val >= 140 or dia_val >= 90:
        return "Alta (Etapa 2)"
    if sys_val >= 130 or dia_val >= 80:
        return "Elevada / Etapa 1"
    if sys_val < 90 or dia_val < 60:
        return "Baja"
    return "Normal"


class SinergiaPresion(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Sinergia Presión")
        icon = load_app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.resize(1040, 700)
        self.setStyleSheet("""
            QMainWindow { background-color: #121212; color: #ffffff; }
            QGroupBox {
                background-color: #1a1a1a;
                border: 1px solid #2b2b2b;
                border-radius: 8px;
                margin-top: 10px;
                padding: 14px;
                font-weight: bold;
                color: #00acc1;
            }
            QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; }
            QLabel { color: #e0e0e0; }
            QLineEdit, QComboBox, QDateEdit, QSpinBox {
                background-color: #121212;
                color: #ffffff;
                border: 1px solid #333333;
                border-radius: 6px;
                padding: 6px 8px;
            }
            QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QSpinBox:focus {
                border: 1px solid #00acc1;
            }
            QTableWidget {
                background-color: #1a1a1a;
                color: #ffffff;
                border: 1px solid #2b2b2b;
                border-radius: 8px;
                gridline-color: #2b2b2b;
            }
            QTableWidget::item:selected {
                background-color: #00acc1;
                color: #ffffff;
            }
            QHeaderView::section {
                background-color: #222222;
                color: #00acc1;
                padding: 8px;
                border: none;
                font-weight: bold;
            }
            QStatusBar {
                background-color: #1a1a1a;
                color: #cfd8dc;
                border-top: 1px solid #2b2b2b;
            }
        """)

        self.records: list[dict] = load_records()
        self.editing_key: tuple[str, str] | None = None
        self.init_ui()
        self.refresh_table()

    def init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        # Cabecera
        header = QHBoxLayout()
        title = QLabel("Sinergia Presión")
        title.setFont(QFont("Sans", 16, QFont.Weight.Bold))
        header.addWidget(title)
        header.addStretch()

        self.lbl_summary = QLabel("")
        self.lbl_summary.setStyleSheet("color: #00acc1; font-weight: bold;")
        header.addWidget(self.lbl_summary)
        layout.addLayout(header)

        # Formulario de carga / edición
        self.form_box = QGroupBox("Nueva medición (08:00 / 20:00)")
        form_layout = QHBoxLayout(self.form_box)
        form_layout.setSpacing(10)

        self.date_input = QDateEdit(QDate.currentDate())
        self.date_input.setCalendarPopup(True)
        self.date_input.setDisplayFormat("dd-MM-yy")

        self.slot_input = QComboBox()
        now_hour = datetime.now().hour
        self.slot_input.addItems(["08:00", "20:00"])
        self.slot_input.setCurrentIndex(1 if now_hour >= 14 else 0)

        self.sys_input = QSpinBox()
        self.sys_input.setRange(60, 260)
        self.sys_input.setValue(120)
        self.sys_input.setSuffix(" mmHg")

        self.dia_input = QSpinBox()
        self.dia_input.setRange(40, 160)
        self.dia_input.setValue(80)
        self.dia_input.setSuffix(" mmHg")

        self.pulse_input = QSpinBox()
        self.pulse_input.setRange(30, 220)
        self.pulse_input.setValue(70)
        self.pulse_input.setSuffix(" ppm")

        self.note_input = QLineEdit()
        self.note_input.setPlaceholderText("Nota opcional (ej.: en reposo)")

        self.btn_save = QPushButton("Guardar")
        self.btn_save.setStyleSheet(
            "background-color: #00acc1; color: white; font-weight: bold; padding: 8px 16px; border-radius: 6px;"
        )
        self.btn_save.clicked.connect(self.add_record)

        form_layout.addWidget(QLabel("Fecha:"))
        form_layout.addWidget(self.date_input)
        form_layout.addWidget(QLabel("Toma:"))
        form_layout.addWidget(self.slot_input)
        form_layout.addWidget(QLabel("Sistólica:"))
        form_layout.addWidget(self.sys_input)
        form_layout.addWidget(QLabel("Diastólica:"))
        form_layout.addWidget(self.dia_input)
        form_layout.addWidget(QLabel("Pulso:"))
        form_layout.addWidget(self.pulse_input)
        form_layout.addWidget(self.note_input, stretch=1)
        form_layout.addWidget(self.btn_save)
        layout.addWidget(self.form_box)

        # Filtros y acciones
        actions = QHBoxLayout()
        self.filter_slot = QComboBox()
        self.filter_slot.addItems(["Todas las tomas", "08:00", "20:00"])
        self.filter_slot.currentTextChanged.connect(self.refresh_table)

        self.patient_input = QLineEdit()
        self.patient_input.setPlaceholderText("Nombre del paciente para el PDF (opcional)")
        self.patient_input.setFixedWidth(260)

        self.btn_edit = QPushButton("Editar")
        self.btn_edit.setEnabled(False)
        self.btn_edit.setStyleSheet(
            "background-color: #00838f; color: white; font-weight: bold; padding: 8px 14px; border-radius: 6px;"
        )
        self.btn_edit.clicked.connect(self.edit_selected)

        self.btn_cancel_edit = QPushButton("Cancelar edición")
        self.btn_cancel_edit.setVisible(False)
        self.btn_cancel_edit.setStyleSheet(
            "background-color: #333333; color: white; font-weight: bold; padding: 8px 14px; border-radius: 6px;"
        )
        self.btn_cancel_edit.clicked.connect(self.cancel_edit)

        self.btn_del = QPushButton("Eliminar selección")
        self.btn_del.setEnabled(False)
        self.btn_del.setStyleSheet(
            "background-color: #b71c1c; color: white; font-weight: bold; padding: 8px 14px; border-radius: 6px;"
        )
        self.btn_del.clicked.connect(self.delete_selected)

        self.btn_pdf = QPushButton("Generar reporte PDF")
        self.btn_pdf.setStyleSheet(
            "background-color: #00acc1; color: white; font-weight: bold; padding: 8px 16px; border-radius: 6px;"
        )
        self.btn_pdf.clicked.connect(self.export_pdf)

        actions.addWidget(QLabel("Filtro:"))
        actions.addWidget(self.filter_slot)
        actions.addStretch()
        actions.addWidget(self.patient_input)
        actions.addWidget(self.btn_edit)
        actions.addWidget(self.btn_cancel_edit)
        actions.addWidget(self.btn_del)
        actions.addWidget(self.btn_pdf)
        layout.addLayout(actions)

        # Tabla
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([
            "Fecha", "Toma", "Sistólica", "Diastólica", "Pulso (ppm)", "Referencia", "Nota"
        ])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self.on_selection_changed)
        layout.addWidget(self.table, stretch=1)

        self.statusBar().showMessage("Listo.")

    def on_selection_changed(self):
        has_row = self.table.currentRow() >= 0
        self.btn_edit.setEnabled(has_row)
        self.btn_del.setEnabled(has_row)

    def edit_selected(self):
        row = self.table.currentRow()
        if row < 0:
            return
        fecha_item = self.table.item(row, 0)
        toma_item = self.table.item(row, 1)
        if not fecha_item or not toma_item:
            return

        fecha = normalize_iso_date(fecha_item.data(Qt.ItemDataRole.UserRole) or fecha_item.text())
        toma = toma_item.text()
        record = next(
            (r for r in self.records if normalize_iso_date(r.get("fecha", "")) == fecha and r.get("toma") == toma),
            None,
        )
        if not record:
            return

        self.editing_key = (fecha, toma)
        qdate = QDate.fromString(fecha, "yyyy-MM-dd")
        if qdate.isValid():
            self.date_input.setDate(qdate)
        self.slot_input.setCurrentText(toma)
        self.sys_input.setValue(int(record["sistolica"]))
        self.dia_input.setValue(int(record["diastolica"]))
        self.pulse_input.setValue(int(record["pulso"]))
        self.note_input.setText(record.get("nota", ""))

        fecha_show = format_date_dmy(fecha)
        self.form_box.setTitle(f"Editando medición ({fecha_show} · {toma})")
        self.btn_save.setText("Actualizar")
        self.btn_cancel_edit.setVisible(True)
        self.statusBar().showMessage(
            f"Editando {fecha_show} ({toma}) — tocá Actualizar para guardar cambios.", 6000
        )

    def cancel_edit(self):
        self.editing_key = None
        self.form_box.setTitle("Nueva medición (08:00 / 20:00)")
        self.btn_save.setText("Guardar")
        self.btn_cancel_edit.setVisible(False)
        self.note_input.clear()
        self.statusBar().showMessage("Edición cancelada.", 3000)

    def filtered_records(self) -> list[dict]:
        slot = self.filter_slot.currentText()
        rows = self.records
        if slot in ("08:00", "20:00"):
            rows = [r for r in rows if r.get("toma") == slot]
        return sorted(
            rows,
            key=lambda r: (normalize_iso_date(r.get("fecha", "")), r.get("toma", "")),
            reverse=True,
        )

    def add_record(self):
        fecha = self.date_input.date().toString("yyyy-MM-dd")
        toma = self.slot_input.currentText()
        sys_val = self.sys_input.value()
        dia_val = self.dia_input.value()
        pulse = self.pulse_input.value()
        nota = self.note_input.text().strip()

        was_editing = self.editing_key is not None
        existed_target = any(
            normalize_iso_date(r.get("fecha", "")) == fecha and r.get("toma") == toma
            for r in self.records
        )

        keys_to_remove = {(fecha, toma)}
        if self.editing_key is not None:
            keys_to_remove.add((normalize_iso_date(self.editing_key[0]), self.editing_key[1]))

        new_records = [
            r for r in self.records
            if (normalize_iso_date(r.get("fecha", "")), r.get("toma")) not in keys_to_remove
        ]
        new_records.append({
            "fecha": fecha,
            "toma": toma,
            "sistolica": sys_val,
            "diastolica": dia_val,
            "pulso": pulse,
            "nota": nota,
        })

        if not save_records(new_records):
            QMessageBox.critical(
                self,
                "Error al guardar",
                f"No se pudo escribir en {DATA_FILE}. Revisá permisos o espacio en disco.",
            )
            return

        self.records = new_records
        self.editing_key = None
        self.form_box.setTitle("Nueva medición (08:00 / 20:00)")
        self.btn_save.setText("Guardar")
        self.btn_cancel_edit.setVisible(False)
        self.note_input.clear()

        if self.filter_slot.currentText() not in ("Todas las tomas", toma):
            self.filter_slot.setCurrentText("Todas las tomas")
        else:
            self.refresh_table()

        fecha_show = format_date_dmy(fecha)
        if was_editing:
            msg = "Medición actualizada."
        elif existed_target:
            msg = "Medición reemplazada."
        else:
            msg = "Medición guardada."
        self.statusBar().showMessage(f"{msg} ({fecha_show} · {toma})", 4000)

    def delete_selected(self):
        row = self.table.currentRow()
        if row < 0:
            return
        fecha_item = self.table.item(row, 0)
        toma_item = self.table.item(row, 1)
        if not fecha_item or not toma_item:
            return

        fecha = normalize_iso_date(fecha_item.data(Qt.ItemDataRole.UserRole) or fecha_item.text())
        toma = toma_item.text()
        fecha_show = format_date_dmy(fecha)

        ans = QMessageBox.question(
            self,
            "Eliminar",
            f"¿Eliminar la medición del {fecha_show} ({toma})?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            new_records = [
                r for r in self.records
                if not (normalize_iso_date(r.get("fecha", "")) == fecha and r.get("toma") == toma)
            ]
            if not save_records(new_records):
                QMessageBox.critical(
                    self,
                    "Error al guardar",
                    f"No se pudo actualizar {DATA_FILE}.",
                )
                return
            self.records = new_records
            if self.editing_key == (fecha, toma):
                self.cancel_edit()
            self.refresh_table()
            self.statusBar().showMessage(f"Medición eliminada ({fecha_show} · {toma}).", 4000)

    def refresh_table(self):
        rows = self.filtered_records()
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            sys_v = int(r["sistolica"])
            dia_v = int(r["diastolica"])
            fecha_iso = normalize_iso_date(r.get("fecha", ""))
            vals = [
                format_date_dmy(fecha_iso),
                r["toma"],
                f"{sys_v} mmHg",
                f"{dia_v} mmHg",
                f"{r['pulso']} ppm",
                classify_bp(sys_v, dia_v),
                r.get("nota", ""),
            ]
            for c, val in enumerate(vals):
                item = QTableWidgetItem(str(val))
                if c == 0:
                    item.setData(Qt.ItemDataRole.UserRole, fecha_iso)
                if c in (1, 2, 3, 4):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(i, c, item)

        self.on_selection_changed()

        if rows:
            avg_s = sum(int(r["sistolica"]) for r in rows) / len(rows)
            avg_d = sum(int(r["diastolica"]) for r in rows) / len(rows)
            avg_p = sum(int(r["pulso"]) for r in rows) / len(rows)
            self.lbl_summary.setText(
                f"Promedio ({len(rows)} tomas): {avg_s:.0f}/{avg_d:.0f} mmHg · {avg_p:.0f} ppm"
            )
        else:
            self.lbl_summary.setText("Sin mediciones cargadas")

    def export_pdf(self):
        rows = sorted(
            self.filtered_records(),
            key=lambda r: (normalize_iso_date(r.get("fecha", "")), r.get("toma", "")),
        )
        if not rows:
            QMessageBox.information(self, "Sin datos", "No hay mediciones para exportar.")
            return

        default_name = f"reporte-presion-{datetime.now().strftime('%d-%m-%y')}.pdf"
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar reporte PDF", str(Path.home() / default_name), "Archivos PDF (*.pdf)"
        )
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"

        patient = self.patient_input.text().strip() or "No especificado"
        avg_s = sum(int(r["sistolica"]) for r in rows) / len(rows)
        avg_d = sum(int(r["diastolica"]) for r in rows) / len(rows)
        avg_p = sum(int(r["pulso"]) for r in rows) / len(rows)

        trs = "".join(
            f"<tr>"
            f"<td>{format_date_dmy(r['fecha'])}</td>"
            f"<td align='center'>{r['toma']}</td>"
            f"<td align='center'>{r['sistolica']}</td>"
            f"<td align='center'>{r['diastolica']}</td>"
            f"<td align='center'>{r['pulso']}</td>"
            f"<td>{classify_bp(int(r['sistolica']), int(r['diastolica']))}</td>"
            f"<td>{r.get('nota', '')}</td>"
            f"</tr>"
            for r in rows
        )

        html = f"""
        <html>
        <body style="font-family: Sans, Arial; color: #111; margin: 18px;">
          <h2 style="margin:0 0 6px 0; color:#00838f;">Reporte de Presión Arterial y Pulso</h2>
          <p style="margin:0 0 12px 0; font-size:10pt;">
            <strong>Paciente:</strong> {patient}  |
            <strong>Generado:</strong> {datetime.now().strftime('%d-%m-%y %H:%M')}  |
            <strong>Tomas:</strong> {len(rows)}
          </p>
          <p style="margin:0 0 14px 0; font-size:10pt; background:#eef9fb; padding:8px; border-left:4px solid #00acc1;">
            <strong>Promedios:</strong> Sistólica {avg_s:.1f} mmHg · Diastólica {avg_d:.1f} mmHg · Pulso {avg_p:.1f} ppm
          </p>
          <table border="1" cellspacing="0" cellpadding="6" width="100%" style="border-collapse:collapse; font-size:9.5pt;">
            <tr style="background:#e0f7fa;">
              <th>Fecha</th><th>Toma</th><th>Sistólica</th><th>Diastólica</th><th>Pulso (ppm)</th><th>Referencia</th><th>Nota</th>
            </tr>
            {trs}
          </table>
          <p style="margin-top:14px; font-size:8.5pt; color:#555;">
            Nota: Registro orientativo para control personal y consulta médica.
          </p>
        </body>
        </html>
        """

        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(path)
        printer.setPageLayout(
            QPageLayout(
                QPageSize(QPageSize.PageSizeId.A4),
                QPageLayout.Orientation.Portrait,
                QMarginsF(10, 10, 10, 10),
                QPageLayout.Unit.Millimeter,
            )
        )

        doc = QTextDocument()
        doc.setHtml(html)
        doc.print(printer)

        self.statusBar().showMessage(f"PDF exportado en {path}", 5000)
        QMessageBox.information(self, "PDF generado", f"Reporte guardado en:\n{path}")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setDesktopFileName("sinergia-presion")
    app_icon = load_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)
    win = SinergiaPresion()
    win.show()
    sys.exit(app.exec())
