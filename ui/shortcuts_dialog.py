"""Every shortcut and gesture of the editor in one place, with a search."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QVBoxLayout, QWidget,
)

from ui.i18n import translate_text
from ui.widgets.controls import EmptyFilter

# What the mouse and the keys do in the canvas: there is no action to read them from.
GESTURES = (
    ("Lienzo", "Acercar o alejar", ("Ctrl", "Rueda")),
    ("Lienzo", "Ver la página original mientras la mantienes", ("O",)),
    ("Cajas", "Escribir dentro de una caja", ("Doble clic",)),
    ("Cajas", "Pasar a la caja siguiente o anterior al escribir", ("Tab", "Shift+Tab")),
    ("Cajas", "Guardar el texto que escribes", ("Ctrl", "Intro")),
    ("Cajas", "Cancelar el texto que escribes", ("Esc",)),
    ("Cajas", "Añadir o quitar una caja de la selección", ("Ctrl", "Clic")),
    ("Cajas", "Cambiar el tamaño de la letra con la caja", ("Ctrl", "Arrastrar esquina")),
    ("Retoque", "Tamaño del pincel", ("Alt", "Rueda")),
    ("Retoque", "Tamaño del pincel al mover", ("Shift", "Mover")),
    ("Retoque", "Tomar origen del tampón o color del pincel", ("Alt", "Clic")),
    ("Retoque", "Hacer lo contrario con el pincel de máscara", ("Alt",)),
    ("Retoque", "Aplicar la máscara pendiente", ("Intro",)),
    ("Retoque", "Descartar la máscara pendiente", ("Esc",)),
    ("Procesar", "Ir a OCR, Traducir o Limpiar", ("Alt+O", "Alt+T", "Alt+L")),
)
ORDER = ("General", "Lienzo", "Cajas", "Procesar", "Retoque")
# Keys that are alternatives of one another are separated by «o»; parts of one gesture by «+».
ALTERNATIVES = {"Página anterior o siguiente", "Pasar a la caja siguiente o anterior al escribir",
                "Ir a OCR, Traducir o Limpiar"}


class ShortcutsDialog(QDialog):
    def __init__(self, shortcuts: list[tuple[str, str, tuple[str, ...]]], parent=None) -> None:
        """``shortcuts`` are (group, what it does, keys) read from the real actions."""
        super().__init__(parent)
        self.setWindowTitle("Atajos de teclado")
        self.setMinimumSize(460, 420)
        self.resize(520, 600)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar un atajo…")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("Buscar un atajo")
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)
        scroll = QScrollArea()
        scroll.setObjectName("ShortcutsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("ShortcutsBody")
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 8, 0)
        column.setSpacing(4)
        grouped: dict[str, list[tuple[str, tuple[str, ...], bool]]] = {}
        for group, label, keys in shortcuts:
            grouped.setdefault(group, []).append((label, keys, True))
        for group, label, keys in GESTURES:
            grouped.setdefault(group, []).append((label, keys, label in ALTERNATIVES))
        self.rows: list[tuple[QWidget, str]] = []
        self.headings: list[tuple[QLabel, list[QWidget]]] = []
        for group in (*ORDER, *(name for name in grouped if name not in ORDER)):
            entries = grouped.get(group)
            if not entries:
                continue
            heading = QLabel(group)
            heading.setObjectName("SectionTitle")
            heading.setContentsMargins(0, 10, 0, 2)
            column.addWidget(heading)
            members = []
            for label, keys, alternatives in entries:
                row = self._row(label, keys, alternatives)
                column.addWidget(row)
                # Found in either language of the interface.
                words = f"{group} {label} {translate_text(group, 'en')} {translate_text(label, 'en')} {' '.join(keys)}"
                self.rows.append((row, words.casefold()))
                members.append(row)
            self.headings.append((heading, members))
        self.none = EmptyFilter("Ningún atajo con esa búsqueda")
        self.none.cleared.connect(self.search.clear)
        self.none.hide()
        column.addWidget(self.none)
        column.addStretch()
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        hint = QLabel("Las teclas de una sola letra no actúan mientras escribes en un campo.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.search.setFocus()

    @staticmethod
    def _row(label: str, keys: tuple[str, ...], alternatives: bool) -> QWidget:
        row = QFrame()
        row.setObjectName("ShortcutRow")
        grid = QGridLayout(row)
        grid.setContentsMargins(8, 5, 8, 5)
        grid.setHorizontalSpacing(12)
        name = QLabel(label)
        name.setWordWrap(True)
        grid.addWidget(name, 0, 0)
        caps = QHBoxLayout()
        caps.setSpacing(4)
        for index, key in enumerate(keys):
            if index:
                joiner = QLabel("o" if alternatives else "+")
                joiner.setObjectName("Muted")
                caps.addWidget(joiner)
            for part_index, part in enumerate(key.split("+") if len(key) > 1 else [key]):
                if part_index:
                    plus = QLabel("+")
                    plus.setObjectName("Muted")
                    plus.setProperty("kuro_i18n_ignore", True)
                    caps.addWidget(plus)
                cap = QLabel(part)
                cap.setObjectName("KeyCap")
                cap.setAlignment(Qt.AlignCenter)
                caps.addWidget(cap)
        grid.addLayout(caps, 0, 1, Qt.AlignRight | Qt.AlignVCenter)
        grid.setColumnStretch(0, 1)
        return row

    def _filter(self, text: str) -> None:
        words = text.casefold().split()
        any_row = False
        for row, haystack in self.rows:
            shown = all(word in haystack for word in words)
            row.setVisible(shown)
            any_row = any_row or shown
        for heading, members in self.headings:
            heading.setVisible(any(not member.isHidden() for member in members))
        self.none.setVisible(not any_row)
