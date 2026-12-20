#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

DATA_DIR = Path.home() / ".local" / "share" / "sinergia-recetas"
DATA_FILE = DATA_DIR / "recetas.json"

LOGO_CANDIDATES = [
    "/usr/share/sinergia-recetas/logo.svg",
    "/usr/share/icons/hicolor/scalable/apps/sinergia-recetas.svg",
    "/usr/share/pixmaps/sinergia-recetas.svg",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.svg"),
]


def load_recipe_icon() -> QIcon:
    for path in LOGO_CANDIDATES:
        if os.path.exists(path):
            icon = QIcon(path)
            if not icon.isNull():
                return icon
    return QIcon.fromTheme("sinergia-recetas")


CATEGORIES = [
    "Todas",
    "Platos principales",
    "Pastas y arroces",
    "Parrilla y horno",
    "Panadería",
    "Postres",
    "Sopas y guisos",
]

DEFAULT_RECIPES = [
    {
        "titulo": "Pollo al horno con papas",
        "categoria": "Parrilla y horno",
        "porciones": "4 porciones",
        "temperatura": "200 °C (horno precalentado)",
        "tiempo": "55 min",
        "ingredientes": [
            "4 cuartos traseros de pollo",
            "800 g de papas en cubos medianos",
            "1 cebolla grande en pluma",
            "3 dientes de ajo picados",
            "4 cdas de aceite de oliva",
            "1 cdta de pimentón dulce",
            "Sal, pimienta y romero a gusto",
        ],
        "preparacion": [
            "Precalentar el horno a 200 °C y aceitar una fuente amplia.",
            "Mezclar las papas con la cebolla, el ajo, la mitad del aceite, pimentón, sal y pimienta.",
            "Colocar las papas en la fuente y apoyar el pollo encima con la piel hacia arriba.",
            "Pincelar el pollo con el resto del aceite, salpimentar y agregar romero.",
            "Hornear durante 45 a 55 minutos hasta que la piel esté dorada y las papas tiernas.",
        ],
    },
    {
        "titulo": "Ñoquis de papa caseros",
        "categoria": "Pastas y arroces",
        "porciones": "4 porciones",
        "temperatura": "Fuego medio (agua hirviendo)",
        "tiempo": "40 min",
        "ingredientes": [
            "1 kg de papas blancas",
            "300 g de harina 0000",
            "1 huevo",
            "1 cdta de sal",
            "Nuez moscada a gusto",
        ],
        "preparacion": [
            "Hervir las papas con cáscara hasta que estén tiernas.",
            "Pelarlas en caliente y hacer un puré bien liso; dejar entibiar.",
            "Agregar el huevo, la sal, la nuez moscada y la harina de a poco sin amasar de más.",
            "Formar rollos finos, cortar los ñoquis y pasarlos por un tenedor.",
            "Hervir en abundante agua con sal; retirar con espumadera apenas suban a la superficie.",
        ],
    },
    {
        "titulo": "Pan casero rápido",
        "categoria": "Panadería",
        "porciones": "1 pan grande",
        "temperatura": "200 °C (horno con vapor inicial)",
        "tiempo": "35 min",
        "ingredientes": [
            "500 g de harina 000",
            "300 ml de agua tibia",
            "10 g de levadura fresca (o 3 g seca)",
            "10 g de sal",
            "1 cda de aceite",
        ],
        "preparacion": [
            "Disolver la levadura en el agua tibia y mezclar con el aceite.",
            "Integrar la harina y la sal; amasar 8 a 10 minutos hasta lograr un bollo liso.",
            "Dejar levar tapado unos 45 minutos hasta que duplique volumen.",
            "Dar forma, hacer cortes superficiales y dejar descansar 15 minutos.",
            "Hornear a 200 °C durante 30 a 35 minutos hasta dorar la corteza.",
        ],
    },
]


def load_recipes() -> list[dict]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not DATA_FILE.exists():
        save_recipes(DEFAULT_RECIPES)
        return list(DEFAULT_RECIPES)
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else list(DEFAULT_RECIPES)
    except Exception:
        return list(DEFAULT_RECIPES)


def save_recipes(recipes: list[dict]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(recipes, f, ensure_ascii=False, indent=2)


class RecipeDialog(QDialog):
    def __init__(self, recipe: dict | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Editar receta" if recipe else "Nueva receta")
        icon = load_recipe_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.setMinimumSize(560, 620)
        self.setStyleSheet("""
            QDialog { background-color: #1a1a1a; color: #ffffff; }
            QLabel { color: #dddddd; }
            QLineEdit, QComboBox, QTextEdit {
                background-color: #121212;
                color: #ffffff;
                border: 1px solid #333333;
                border-radius: 6px;
                padding: 6px 8px;
            }
            QLineEdit:focus, QComboBox:focus, QTextEdit:focus {
                border: 1px solid #00acc1;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        self.in_titulo = QLineEdit()
        self.in_titulo.setPlaceholderText("Ej.: Milanesas al horno")
        self.in_categoria = QComboBox()
        self.in_categoria.addItems(CATEGORIES[1:])
        self.in_porciones = QLineEdit()
        self.in_porciones.setPlaceholderText("Ej.: 4 porciones")
        self.in_temperatura = QLineEdit()
        self.in_temperatura.setPlaceholderText("Ej.: 180 °C / Fuego medio")
        self.in_tiempo = QLineEdit()
        self.in_tiempo.setPlaceholderText("Ej.: 40 min")

        form.addRow("Título:", self.in_titulo)
        form.addRow("Categoría:", self.in_categoria)
        form.addRow("Porciones:", self.in_porciones)
        form.addRow("Temperatura:", self.in_temperatura)
        form.addRow("Tiempo de cocción:", self.in_tiempo)
        layout.addLayout(form)

        layout.addWidget(QLabel("Ingredientes (uno por línea):"))
        self.in_ingredientes = QTextEdit()
        self.in_ingredientes.setPlaceholderText("500 g de harina\n2 huevos\n...")
        layout.addWidget(self.in_ingredientes, stretch=1)

        layout.addWidget(QLabel("Preparación (un paso por línea):"))
        self.in_preparacion = QTextEdit()
        self.in_preparacion.setPlaceholderText("Precalentar el horno a 180 °C...\nMezclar los ingredientes...")
        layout.addWidget(self.in_preparacion, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.setStyleSheet("background-color: #333333; color: white; padding: 8px 16px; border-radius: 6px;")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("Guardar")
        btn_save.setStyleSheet("background-color: #00acc1; color: white; font-weight: bold; padding: 8px 16px; border-radius: 6px;")
        btn_save.clicked.connect(self.validate_and_accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

        if recipe:
            self.in_titulo.setText(recipe.get("titulo", ""))
            idx = self.in_categoria.findText(recipe.get("categoria", ""))
            if idx >= 0:
                self.in_categoria.setCurrentIndex(idx)
            self.in_porciones.setText(recipe.get("porciones", ""))
            self.in_temperatura.setText(recipe.get("temperatura", ""))
            self.in_tiempo.setText(recipe.get("tiempo", ""))
            self.in_ingredientes.setPlainText("\n".join(recipe.get("ingredientes", [])))
            self.in_preparacion.setPlainText("\n".join(recipe.get("preparacion", [])))

    def validate_and_accept(self):
        if not self.in_titulo.text().strip():
            QMessageBox.warning(self, "Falta título", "Ingresá un título para la receta.")
            return
        self.accept()

    def get_recipe(self) -> dict:
        ingredientes = [ln.strip() for ln in self.in_ingredientes.toPlainText().splitlines() if ln.strip()]
        preparacion = [ln.strip() for ln in self.in_preparacion.toPlainText().splitlines() if ln.strip()]
        return {
            "titulo": self.in_titulo.text().strip(),
            "categoria": self.in_categoria.currentText(),
            "porciones": self.in_porciones.text().strip() or "Sin especificar",
            "temperatura": self.in_temperatura.text().strip() or "Sin especificar",
            "tiempo": self.in_tiempo.text().strip() or "Sin especificar",
            "ingredientes": ingredientes,
            "preparacion": preparacion,
        }


class SinergiaRecetas(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Sinergia Recetas")
        icon = load_recipe_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.resize(1000, 680)
        self.setStyleSheet("QMainWindow { background-color: #121212; color: #ffffff; }")

        self.recipes: list[dict] = load_recipes()
        self.filtered_indices: list[int] = []
        self.current_recipe_idx: int | None = None

        self.init_ui()
        self.refresh_list()

    def init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(12)

        # Cabecera
        header = QHBoxLayout()
        title = QLabel("🍲 Sinergia Recetas")
        title.setFont(QFont("Sans", 16, QFont.Weight.Bold))
        header.addWidget(title)
        header.addStretch()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Buscar receta o ingrediente...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setFixedWidth(250)
        self.search_input.setStyleSheet("""
            QLineEdit {
                background-color: #1e1e1e;
                color: #ffffff;
                border: 1px solid #333333;
                border-radius: 6px;
                padding: 6px 10px;
            }
            QLineEdit:focus { border: 1px solid #00acc1; }
        """)
        self.search_input.textChanged.connect(self.refresh_list)
        header.addWidget(self.search_input)

        self.cat_filter = QComboBox()
        self.cat_filter.addItems(CATEGORIES)
        self.cat_filter.setStyleSheet("""
            QComboBox {
                background-color: #1e1e1e;
                color: #ffffff;
                border: 1px solid #333333;
                border-radius: 6px;
                padding: 6px 10px;
            }
        """)
        self.cat_filter.currentTextChanged.connect(self.refresh_list)
        header.addWidget(self.cat_filter)

        btn_new = QPushButton("+ Nueva receta")
        btn_new.setFixedHeight(34)
        btn_new.setStyleSheet("background-color: #00acc1; color: white; font-weight: bold; border-radius: 6px; padding: 0 14px;")
        btn_new.clicked.connect(self.add_recipe)
        header.addWidget(btn_new)
        main_layout.addLayout(header)

        # Panel dividido
        splitter = QSplitter(Qt.Orientation.Horizontal)

        self.list_widget = QListWidget()
        self.list_widget.setMinimumWidth(260)
        self.list_widget.setStyleSheet("""
            QListWidget {
                background-color: #1a1a1a;
                border: 1px solid #2b2b2b;
                border-radius: 8px;
                padding: 6px;
                color: #ffffff;
            }
            QListWidget::item {
                padding: 10px;
                border-radius: 6px;
            }
            QListWidget::item:selected {
                background-color: #00acc1;
                color: #ffffff;
                font-weight: bold;
            }
        """)
        self.list_widget.currentRowChanged.connect(self.on_select_recipe)
        splitter.addWidget(self.list_widget)

        # Panel de detalle
        detail_frame = QFrame()
        detail_frame.setStyleSheet("QFrame { background-color: #1a1a1a; border: 1px solid #2b2b2b; border-radius: 8px; }")
        detail_layout = QVBoxLayout(detail_frame)
        detail_layout.setContentsMargins(18, 18, 18, 18)
        detail_layout.setSpacing(12)

        top_bar = QHBoxLayout()
        self.lbl_title = QLabel("Seleccioná una receta")
        self.lbl_title.setFont(QFont("Sans", 15, QFont.Weight.Bold))
        self.lbl_title.setStyleSheet("border: none; color: #ffffff;")
        self.lbl_title.setWordWrap(True)
        top_bar.addWidget(self.lbl_title, stretch=1)

        self.btn_copy = QPushButton("Copiar")
        self.btn_copy.setStyleSheet("background-color: #2a2a2a; color: white; border-radius: 5px; padding: 6px 12px; border: none;")
        self.btn_copy.clicked.connect(self.copy_recipe)
        top_bar.addWidget(self.btn_copy)

        self.btn_edit = QPushButton("Editar")
        self.btn_edit.setStyleSheet("background-color: #00acc1; color: white; font-weight: bold; border-radius: 5px; padding: 6px 12px; border: none;")
        self.btn_edit.clicked.connect(self.edit_recipe)
        top_bar.addWidget(self.btn_edit)

        self.btn_del = QPushButton("Eliminar")
        self.btn_del.setStyleSheet("background-color: #d32f2f; color: white; font-weight: bold; border-radius: 5px; padding: 6px 12px; border: none;")
        self.btn_del.clicked.connect(self.delete_recipe)
        top_bar.addWidget(self.btn_del)
        detail_layout.addLayout(top_bar)

        self.lbl_meta = QLabel("")
        self.lbl_meta.setStyleSheet("border: none; color: #00acc1; font-size: 10pt;")
        self.lbl_meta.setWordWrap(True)
        detail_layout.addWidget(self.lbl_meta)

        self.detail_view = QTextEdit()
        self.detail_view.setReadOnly(True)
        self.detail_view.setStyleSheet("""
            QTextEdit {
                background-color: #121212;
                color: #e0e0e0;
                border: 1px solid #2b2b2b;
                border-radius: 6px;
                padding: 12px;
                font-size: 10.5pt;
            }
        """)
        detail_layout.addWidget(self.detail_view, stretch=1)

        splitter.addWidget(detail_frame)
        splitter.setSizes([300, 700])
        main_layout.addWidget(splitter, stretch=1)

    def refresh_list(self):
        query = self.search_input.text().strip().lower()
        cat = self.cat_filter.currentText()

        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        self.filtered_indices.clear()

        for idx, rec in enumerate(self.recipes):
            cat_ok = cat == "Todas" or rec.get("categoria") == cat
            blob = " ".join([
                rec.get("titulo", ""),
                rec.get("categoria", ""),
                rec.get("temperatura", ""),
                rec.get("tiempo", ""),
                " ".join(rec.get("ingredientes", [])),
            ]).lower()
            if cat_ok and (not query or query in blob):
                self.filtered_indices.append(idx)
                item = QListWidgetItem(f"{rec.get('titulo', 'Sin título')}\n{rec.get('tiempo', '')} · {rec.get('temperatura', '')}")
                self.list_widget.addItem(item)

        self.list_widget.blockSignals(False)

        if self.filtered_indices:
            self.list_widget.setCurrentRow(0)
            self.on_select_recipe(0)
        else:
            self.current_recipe_idx = None
            self.lbl_title.setText("Sin resultados")
            self.lbl_meta.setText("")
            self.detail_view.clear()
            self._set_action_buttons(False)

    def _set_action_buttons(self, enabled: bool):
        self.btn_copy.setEnabled(enabled)
        self.btn_edit.setEnabled(enabled)
        self.btn_del.setEnabled(enabled)

    def on_select_recipe(self, row: int):
        if row < 0 or row >= len(self.filtered_indices):
            self.current_recipe_idx = None
            self._set_action_buttons(False)
            return

        self.current_recipe_idx = self.filtered_indices[row]
        rec = self.recipes[self.current_recipe_idx]
        self._set_action_buttons(True)

        self.lbl_title.setText(rec.get("titulo", ""))
        self.lbl_meta.setText(
            f"Categoría: {rec.get('categoria', '-')}  |  "
            f"Porciones: {rec.get('porciones', '-')}  |  "
            f"Temperatura: {rec.get('temperatura', '-')}  |  "
            f"Tiempo: {rec.get('tiempo', '-')}"
        )

        ing_html = "".join(f"<li>{item}</li>" for item in rec.get("ingredientes", []))
        prep_html = "".join(f"<li>{step}</li>" for step in rec.get("preparacion", []))

        html = f"""
        <h3 style="color:#00acc1; margin-bottom:4px;">Ingredientes</h3>
        <ul>{ing_html or '<li>Sin ingredientes cargados.</li>'}</ul>
        <h3 style="color:#00acc1; margin-top:16px; margin-bottom:4px;">Preparación</h3>
        <ol>{prep_html or '<li>Sin pasos cargados.</li>'}</ol>
        """
        self.detail_view.setHtml(html)

    def add_recipe(self):
        dlg = RecipeDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.recipes.append(dlg.get_recipe())
            save_recipes(self.recipes)
            self.refresh_list()

    def edit_recipe(self):
        if self.current_recipe_idx is None:
            return
        dlg = RecipeDialog(self.recipes[self.current_recipe_idx], parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.recipes[self.current_recipe_idx] = dlg.get_recipe()
            save_recipes(self.recipes)
            self.refresh_list()

    def delete_recipe(self):
        if self.current_recipe_idx is None:
            return
        title = self.recipes[self.current_recipe_idx].get("titulo", "")
        ans = QMessageBox.question(self, "Eliminar receta", f"¿Eliminar '{title}'?")
        if ans == QMessageBox.StandardButton.Yes:
            self.recipes.pop(self.current_recipe_idx)
            save_recipes(self.recipes)
            self.refresh_list()

    def copy_recipe(self):
        if self.current_recipe_idx is None:
            return
        rec = self.recipes[self.current_recipe_idx]
        lines = [
            f"{rec.get('titulo', '')}",
            f"Categoría: {rec.get('categoria', '')} | Porciones: {rec.get('porciones', '')}",
            f"Temperatura: {rec.get('temperatura', '')} | Tiempo: {rec.get('tiempo', '')}",
            "",
            "Ingredientes:",
            *[f"- {i}" for i in rec.get("ingredientes", [])],
            "",
            "Preparación:",
            *[f"{idx + 1}. {p}" for idx, p in enumerate(rec.get("preparacion", []))],
        ]
        QApplication.clipboard().setText("\n".join(lines))
        QMessageBox.information(self, "Copiado", "La receta se copió al portapapeles.")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setDesktopFileName("sinergia-recetas")
    app_icon = load_recipe_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)
    win = SinergiaRecetas()
    win.show()
    sys.exit(app.exec())
