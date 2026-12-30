"""Primary document actions and an always-accessible application menu."""
from pathlib import Path
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QActionGroup, QGuiApplication, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QVBoxLayout, QWidget

from ui.theme import color
from ui.widgets.controls import ModernButton, SaveButton
from ui.widgets.icons import icon


def sharp_picture(path: Path, size: int) -> QPixmap:
    """A picture at its size on this screen, whatever the scale of Windows."""
    scale = QGuiApplication.primaryScreen().devicePixelRatio() if QGuiApplication.primaryScreen() else 1.0
    pixels = round(size * scale)
    pixmap = QPixmap(str(path)).scaled(pixels, pixels, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    pixmap.setDevicePixelRatio(scale)
    return pixmap


class TopBar(QFrame):
    action_requested = Signal(str)
    export_format_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._document_text = ""
        self._start = False
        self.setObjectName("TopBar")
        self.setFixedHeight(48)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 10, 0)
        layout.setSpacing(4)
        logo = QLabel()
        logo.setObjectName("BrandLogo")
        logo.setAlignment(Qt.AlignCenter)
        logo.setFixedSize(28, 28)
        logo_path = Path(__file__).resolve().parents[1] / "assets/sample/kuro-logo.png"
        logo.setPixmap(sharp_picture(logo_path, 26)
                       if logo_path.exists() else icon("logo", color("accent"), 28).pixmap(QSize(28, 28)))
        layout.addWidget(logo)
        brand_box = QFrame()
        self.brand_box = brand_box
        brand_layout = QVBoxLayout(brand_box)
        brand_layout.setContentsMargins(8, 0, 20, 0)
        brand_layout.setSpacing(1)
        self.brand = QLabel("KuroPanel Studio")
        self.brand.setObjectName("BrandTitle")
        brand_layout.addWidget(self.brand)
        self.subtitle = QLabel("Espacio de edición de manhuas")
        self.subtitle.setObjectName("BrandCaption")
        brand_layout.addWidget(self.subtitle)
        self.subtitle.hide()
        # The window title and the logo already say it.
        brand_box.hide()
        layout.addWidget(brand_box)
        layout.addSpacing(8)
        self.open_button = ModernButton("Abrir", "HeaderNav", icon_name="folder")
        self.open_button.setToolTip("Abrir capítulo (Ctrl+O) o archivo PSD/PSB")
        open_menu = QMenu(self.open_button)
        for label, action in (("Abrir carpeta del capítulo…", "open_folder"), ("Abrir proyecto editable…", "open_project"), ("Abrir archivo PSD/PSB…", "open_psd")):
            open_menu.addAction(label).triggered.connect(lambda _, value=action: self.action_requested.emit(value))
        self.open_button.setMenu(open_menu)
        layout.addWidget(self.open_button)
        self.save_button = SaveButton("Guardar", "HeaderNav", icon_name="save")
        self.save_button.setToolTip("Guardar proyecto (Ctrl+S)")
        self.save_button.clicked.connect(lambda: self.action_requested.emit("save_project"))
        layout.addWidget(self.save_button)
        self.history_buttons = {}
        for icon_name, action, tip in (("undo", "undo", "Deshacer (Ctrl+Z)"), ("redo", "redo", "Rehacer (Ctrl+Y)")):
            button = ModernButton("", "HeaderNav", icon_name=icon_name)
            button.setFixedSize(34, 32)
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.clicked.connect(lambda _, value=action: self.action_requested.emit(value))
            self.history_buttons[action] = button
            layout.addWidget(button)
        layout.addStretch(1)
        # Placed by hand in the middle of the window, whatever is at each side.
        self.document = QLabel("", self)
        self.document.setObjectName("DocumentLabel")
        self.document.setProperty("kuro_i18n_ignore", True)
        self.document.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.focus_button = ModernButton("", "HeaderNav", icon_name="expand")
        self.focus_button.setFixedSize(34, 32)
        self.focus_button.setCheckable(True)
        self.focus_button.setToolTip("Ocultar o recuperar paneles (Ctrl+Shift+F)")
        self.focus_button.setAccessibleName("Ocultar o recuperar paneles")
        self.focus_button.clicked.connect(lambda: self.action_requested.emit("toggle_focus"))
        layout.addWidget(self.focus_button)
        self.menu_button = ModernButton("", "HeaderNav", icon_name="settings")
        self.menu_button.setFixedSize(34, 32)
        self.menu_button.setToolTip("Proyecto, configuración y marca de agua")
        self.menu_button.setAccessibleName("Menú de aplicación")
        self.app_menu = QMenu(self.menu_button)
        for label, action in (("Cambiar proyecto…", "switch_project"), ("Configuración…", "settings"),
                              ("Marca de agua…", "watermark"), ("Atajos de teclado…", "shortcuts"),
                              ("Buscar actualizaciones…", "check_updates")):
            self.app_menu.addAction(label).triggered.connect(lambda _, value=action: self.action_requested.emit(value))
        self.menu_button.setMenu(self.app_menu)
        layout.addWidget(self.menu_button)
        layout.addSpacing(6)
        self.export_button = ModernButton("Exportar", "Primary", icon_name="download")
        self.export_button.setToolTip("Exportar página, capítulo o tira continua")
        self.export_menu = QMenu(self.export_button)
        self.export_actions = {}
        for label, command in (("Página actual…", "save_current"), ("Capítulo en páginas…", "save_all"), ("Tira continua en PNG…", "save_strip"),
                               ("Listo para subir (cortado y .zip)…", "save_upload")):
            action = self.export_menu.addAction(label)
            action.triggered.connect(lambda _, value=command: self.action_requested.emit(value))
            self.export_actions[command] = action
        self.export_menu.addSeparator()
        formats = self.export_menu.addMenu("Formato de página: PNG")
        self.export_formats = {}
        group = QActionGroup(self)
        group.setExclusive(True)
        for name in ("PNG", "JPG", "WEBP", "PSD"):
            action = formats.addAction(name)
            action.setCheckable(True)
            action.setChecked(name == "PNG")
            group.addAction(action)
            action.triggered.connect(lambda _, value=name: (
                formats.setTitle(f"Formato de página: {value}"), self.export_format_changed.emit(value)))
            self.export_formats[name] = action
        self.export_button.setMenu(self.export_menu)
        layout.addWidget(self.export_button)

    def set_details_menu(self, menu: QMenu) -> None:
        menu.setTitle("Detalles del sistema")
        self.app_menu.addSeparator()
        self.app_menu.addMenu(menu)

    def confirm_save(self) -> None:
        """Answer Ctrl+S on the button itself: a check for a moment."""
        self.save_button.confirm()

    def set_dirty(self, dirty: bool) -> None:
        self.save_button.set_dirty(dirty)
        tip = "Guardar proyecto (Ctrl+S) · Hay cambios sin guardar" if dirty else "Guardar proyecto (Ctrl+S)"
        self.save_button.setToolTip(tip)
        self.save_button.setAccessibleDescription(tip)

    def set_start(self, start: bool) -> None:
        """Before a chapter is open there is nothing to edit, save or export."""
        for widget in (self.save_button, self.export_button, self.focus_button, *self.history_buttons.values()):
            widget.setVisible(not start)
        self._start = bool(start)
        self.adapt_to_width(self.width())

    def set_focus_mode(self, enabled: bool) -> None:
        self.focus_button.setChecked(enabled)

    def set_document(self, name: str) -> None:
        """What is open, in the middle: the chapter and the page."""
        self._document_text = name
        self._place_document()

    def _place_document(self) -> None:
        self.layout().activate()
        left = max((widget.geometry().right() for widget in (self.open_button, self.save_button, *self.history_buttons.values())
                    if not widget.isHidden()), default=0)
        right = min((widget.x() for widget in (self.focus_button, self.menu_button) if not widget.isHidden()),
                    default=self.width())
        room = 2 * min(self.width() // 2 - left, right - self.width() // 2) - 32
        self.document.setVisible(bool(self._document_text) and not self._start and room >= 120)
        text = self.document.fontMetrics().elidedText(self._document_text, Qt.ElideMiddle, max(0, room))
        self.document.setText(text)
        self.document.adjustSize()
        self.document.move((self.width() - self.document.width()) // 2, (self.height() - self.document.height()) // 2)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place_document()

    def adapt_to_width(self, width: int) -> None:
        """Give up names, the least needed first, until everything fits whole.

        Measured instead of fixed widths: it depends on the font and language.
        """
        self.subtitle.hide()
        for step in range(2):
            for button, text in ((self.open_button, "Abrir"), (self.save_button, "Guardar"), (self.export_button, "Exportar")):
                button.setText("" if step else text)
                button.setAccessibleName(text)
            self.layout().invalidate()
            if self.layout().sizeHint().width() + 16 <= width:
                break
        self._place_document()
