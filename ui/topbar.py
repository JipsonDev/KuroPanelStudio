"""Primary document actions and an always-accessible application menu."""
from pathlib import Path
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QActionGroup, QGuiApplication, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QVBoxLayout, QWidget

from ui.theme import color
from ui.widgets.controls import ModernButton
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
        self.setObjectName("TopBar")
        self.setFixedHeight(52)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 10, 0)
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
        self.save_button = ModernButton("Guardar", "HeaderNav", icon_name="save")
        self.save_button.setToolTip("Guardar proyecto (Ctrl+S)")
        self.save_button.clicked.connect(lambda: self.action_requested.emit("save_project"))
        layout.addWidget(self.save_button)
        self.export_button = ModernButton("Exportar", "HeaderNav", icon_name="download")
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
        layout.addStretch(1)
        self._navigation_index = layout.count()
        self.navigation = None
        layout.addStretch(1)
        self.history_buttons = {}
        for icon_name, action, tip in (("undo", "undo", "Deshacer (Ctrl+Z)"), ("redo", "redo", "Rehacer (Ctrl+Y)")):
            button = ModernButton("", "HeaderNav", icon_name=icon_name)
            button.setFixedSize(34, 32)
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.clicked.connect(lambda _, value=action: self.action_requested.emit(value))
            self.history_buttons[action] = button
            layout.addWidget(button)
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
                              ("Marca de agua…", "watermark"), ("Buscar actualizaciones…", "check_updates")):
            self.app_menu.addAction(label).triggered.connect(lambda _, value=action: self.action_requested.emit(value))
        self.menu_button.setMenu(self.app_menu)
        layout.addWidget(self.menu_button)

    def set_details_menu(self, menu: QMenu) -> None:
        menu.setTitle("Detalles del sistema")
        self.app_menu.addSeparator()
        self.app_menu.addMenu(menu)

    def confirm_save(self) -> None:
        """Answer Ctrl+S on the button itself: a check for a moment."""
        self.save_button.setIcon(icon("check", color("success")))
        QTimer.singleShot(1200, self.save_button, lambda: self.save_button.setIcon(
            icon("save", color("text2"))))

    def set_start(self, start: bool) -> None:
        """Before a chapter is open there is nothing to edit, save or export."""
        for widget in (self.navigation, self.save_button, self.export_button, self.focus_button,
                       *self.history_buttons.values()):
            if widget is not None:
                widget.setVisible(not start)
        self.adapt_to_width(self.width())

    def set_focus_mode(self, enabled: bool) -> None:
        self.focus_button.setChecked(enabled)

    def set_navigation(self, navigation: QWidget) -> None:
        """Put the tools in the middle, between the document and the app actions."""
        self.navigation = navigation
        self.layout().insertWidget(self._navigation_index, navigation)

    def adapt_to_width(self, width: int) -> None:
        """Give up names, the least needed first, until everything fits whole.

        Measured instead of fixed widths: it depends on the font and language.
        """
        self.subtitle.hide()
        for step in range(6):
            # The tools keep their names the longest: the document actions are
            # three well-known icons with a tooltip.
            for button, text in ((self.open_button, "Abrir"), (self.save_button, "Guardar"), (self.export_button, "Exportar")):
                button.setText(text if step < 2 else "")
                button.setAccessibleName(text)
            if self.navigation is not None:
                self.navigation.set_icon_only(step >= 4)
                self.navigation.layout().activate()
                self.navigation.updateGeometry()
            self.layout().invalidate()
            if self.layout().sizeHint().width() + 16 <= width:
                break
