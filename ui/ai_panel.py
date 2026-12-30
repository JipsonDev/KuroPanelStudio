"""Compact AI controls that preserve the editor's original panel rhythm."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFrame, QGridLayout, QGroupBox,
                               QHBoxLayout, QLabel, QScrollArea, QSlider,
                               QPushButton, QSizePolicy, QSpinBox, QStackedWidget, QToolButton,
                               QVBoxLayout, QWidget)

from core.ocr_manager import OCR_DEFAULT_MODELS, OCR_PROVIDER_MODELS, OCR_PROVIDERS
from ui.motion import animate, reveal
from ui.theme import color
from ui.widgets.controls import (
    ElidedText, ModernButton, PanelHeading, SectionTitle, SegmentedTrack, StatusLine, StepButton, Switch,
    ValueSlider, WheelGuard, restyle, turn_chevron,
)
from ui.widgets.icons import icon


class ActionCardHeader(QFrame):
    clicked = Signal()
    hovered = Signal(bool)

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self.hovered.emit(True)

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self.hovered.emit(False)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class ActionCard(QFrame):
    """Compact disclosure row for secondary settings."""

    def __init__(self, title: str, subtitle: str) -> None:
        super().__init__()
        self.setObjectName("ActionCard")
        container = QVBoxLayout(self)
        container.setContentsMargins(0, 0, 0, 0)
        container.setSpacing(0)
        self.summary = ActionCardHeader()
        self.summary.setObjectName("ActionCardHeader")
        self.summary.setCursor(Qt.PointingHandCursor)
        summary_layout = QHBoxLayout(self.summary)
        summary_layout.setContentsMargins(0, 7, 0, 7)
        summary_layout.setSpacing(8)
        copy = QVBoxLayout()
        copy.setContentsMargins(0, 0, 0, 0)
        copy.setSpacing(1)
        self.header = QPushButton(title)
        self.header.setObjectName("ActionCardButton")
        self.header.setCheckable(True)
        self.header.setAccessibleDescription(subtitle)
        self.header.setCursor(Qt.PointingHandCursor)
        self.header.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.header.setAccessibleName(title)
        self.summary.setToolTip(subtitle)
        copy.addWidget(self.header, 0, Qt.AlignLeft | Qt.AlignVCenter)
        summary_layout.addLayout(copy)
        # What is chosen inside, so there is no need to open it to know.
        self.value = ElidedText("")
        self.value.setObjectName("ActionCardValue")
        self.value.setProperty("kuro_i18n_ignore", True)
        self.value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.value.setMinimumWidth(0)
        self.value.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        summary_layout.addWidget(self.value, 1)
        self.chevron = QLabel()
        self.chevron.setFixedSize(19, 16)  # with room for the nudge
        self.chevron.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.summary.hovered.connect(self._nudge)
        summary_layout.addWidget(self.chevron)
        container.addWidget(self.summary)
        self.body = QFrame()
        self.body.setObjectName("ActionCardBody")
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 2, 0, 14)
        self.body_layout.setSpacing(8)
        self.body.hide()
        container.addWidget(self.body)
        self.header.toggled.connect(self.set_expanded)
        self.summary.clicked.connect(self.header.click)
        self.set_expanded(False)

    def set_expanded(self, expanded: bool) -> None:
        self.header.blockSignals(True)
        self.header.setChecked(expanded)
        self.header.blockSignals(False)
        turn_chevron(self, expanded, self.chevron.setPixmap)
        reveal(self, self.body, expanded)

    def _nudge(self, on: bool) -> None:
        """The same answer as every other section: its chevron steps aside."""
        def draw(value: float) -> None:
            self._shift = value
            self.chevron.setContentsMargins(round(value), 0, 0, 0)
        animate(self, "nudge", getattr(self, "_shift", 0.0), 3.0 if on else 0.0, 90, draw)

    def is_expanded(self) -> bool:
        return not self.body.isHidden()

    def set_value(self, text: str) -> None:
        self.value.setText(text)
        self.value.setToolTip(text)


class AIOptionsPanel(QScrollArea):
    action_requested = Signal(str)
    mode_changed = Signal(str)
    provider_changed = Signal(str, str, str)
    ai_text_mask_changed = Signal(bool)
    scope_changed = Signal(int)
    # NEW: thickness / margin / opacity / manga-mode now actually reach the rest
    # of the app instead of living only inside the widgets that display them.
    style_options_changed = Signal(str, dict)  # mode, {"thickness", "margin", "opacity", "manga_mode"?}

    MODES = (("ocr", "OCR"), ("translation", "Traducir"), ("clean", "Limpiar"))

    BRUSH_HINTS = {
        None: "Elige un pincel. Shift + mover cambia su tamaño.",
        "paint": "Pintar · Alt + clic toma un color",
        "clone": "Clonar · Alt + clic fija el origen",
        "heal": "Corregir · pinta sobre la mancha",
        "restore": "Restaurar · recupera la imagen original",
        "mask": "Máscara · pinta lo que falta por borrar e Intro",
        "mask_erase": "Máscara · quita lo que no se debe borrar",
    }

    # Centralised sizing so every combo/spinbox in the panel stays visually consistent.
    _COMBO_HEIGHT = 30
    _SPIN_WIDTH = 105
    _SPIN_HEIGHT = 30

    # States of the stylesheet, not colours.
    STATUS_OK = "success"
    STATUS_WARNING = "warning"
    STATUS_NEUTRAL = "neutral"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setFrameShape(QFrame.NoFrame)
        self.setMinimumWidth(250)
        self.setMaximumWidth(370)
        content = QFrame()
        content.setObjectName("AIPanel")
        content.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setWidget(content)
        root = QVBoxLayout(content)
        root.setContentsMargins(16, 10, 16, 16)
        root.setSpacing(8)
        # The bar takes its width from the margin, so opening a section neither
        # shifts the content nor breaks its alignment with the fixed action.
        self.verticalScrollBar().rangeChanged.connect(
            lambda _low, high: root.setContentsMargins(16, 10, 6 if high else 16, 16)
        )
        self.group = QGroupBox("")
        self.group.setObjectName("AIGroup")
        self.group.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        root.addWidget(self.group)
        layout = QVBoxLayout(self.group)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        self._mode_index = {key: i for i, (key, _) in enumerate(self.MODES)}
        self._status_labels: dict[str, QLabel] = {}
        self._style_widgets: dict[str, dict] = {}
        self._primary_buttons: dict[str, ModernButton] = {}
        self._primary_titles: dict[str, str] = {}
        self._primary_actions: dict[str, tuple[str, str, str]] = {}
        self._ready: dict[str, bool] = {}
        self._action_footers: dict[str, QFrame] = {}
        self.current_mode = "ocr"
        self._mask_preview_active = False
        self._open_before_mask: list = []

        self.chapter_count = QLabel(self)
        self.chapter_count.hide()

        self.mode_selector = SegmentedTrack()
        modes = QGridLayout(self.mode_selector)
        modes.setContentsMargins(2, 2, 2, 2)
        modes.setHorizontalSpacing(2)
        modes.setVerticalSpacing(2)
        self.mode_group = QButtonGroup(self)
        self.mode_buttons: dict[str, QToolButton] = {}
        for index, (key, text) in enumerate(self.MODES):
            radio = StepButton()
            radio.setText(text)
            radio.setObjectName("AIMode")
            radio.setToolTip(f"Cambiar al modo {text}")
            radio.setAccessibleName(text)
            radio.setShortcut(f"Alt+{text[0]}")
            radio.setCheckable(True)
            radio.setCursor(Qt.PointingHandCursor)
            radio.setMinimumHeight(28)
            radio.toggled.connect(lambda checked, value=key: checked and self._set_mode(value))
            self.mode_group.addButton(radio, index)
            self.mode_buttons[key] = radio
            radio.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            modes.addWidget(radio, 0, index)
        layout.addWidget(self.mode_selector)

        self.pages = QStackedWidget()
        self.pages.setObjectName("AIModePages")
        self.pages.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.pages.addWidget(self._ocr_page())
        self.pages.addWidget(self._translation_page())
        self.pages.addWidget(self._clean_page())
        layout.addWidget(self.pages)
        # The whole chain is not part of any of the three steps: it goes first.
        layout.insertWidget(0, self.process_chapter_button)
        root.insertWidget(0, PanelHeading("Procesar"))
        self.provider_changed.connect(self._show_choices)
        self._show_choices()
        # The scope and primary action stay in view while the settings scroll.
        self.action_footer = QStackedWidget(self)
        self.action_footer.setObjectName("AIActionFooter")
        self.action_footer.setFixedHeight(96)
        for key, _ in self.MODES:
            self.action_footer.addWidget(self._action_footers[key])
        self.setViewportMargins(0, 0, 0, self.action_footer.height())
        self.mode_buttons["ocr"].setChecked(True)
        root.addStretch()
        self._wheel_guard = WheelGuard(self)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "action_footer"):
            self.action_footer.setGeometry(
                0, self.height() - self.action_footer.height(),
                self.width(), self.action_footer.height(),
            )
            self.action_footer.raise_()

    def set_mode_selector_visible(self, visible: bool) -> None:
        self.mode_selector.setVisible(visible)

    def set_chapter_status(self, count: int) -> None:
        self.chapter_count.setText(f"{count} imagen{'es' if count != 1 else ''} disponible{'s' if count != 1 else ''}.")
        self.detect_scope.setToolTip(f"{count} páginas en el capítulo. El lote conserva las páginas con cajas.")

    # ------------------------------------------------------------------ #
    # Configuration in/out
    # ------------------------------------------------------------------ #
    @staticmethod
    def _select(combo: QComboBox, value: str) -> None:
        index = combo.findText(value)
        if index >= 0:
            combo.setCurrentIndex(index)
        elif combo.isEditable():
            combo.setEditText(value)

    @staticmethod
    def _add_models(combo: QComboBox, models) -> None:
        for model in models:
            model = str(model or "").strip()
            if model and combo.findText(model) < 0:
                combo.addItem(model)

    def set_configuration(self, settings: dict) -> None:
        """Show the saved providers and models, without saving them again.

        Signals stay blocked: selecting a provider used to reset the
        translation model to that provider's default, and every change was
        written back to the settings it had just been read from.
        """
        combos = (self.ocr_provider, self.ocr_model, self.translate_provider,
                  self.translate_model, self.clean_provider, self.clean_model)
        blocked = [combo.blockSignals(True) for combo in combos]
        try:
            self._saved_ocr_models = [str(value) for value in settings["ocr"].get("saved_models", [])]
            self._fill_ocr_models(settings["ocr"]["platform"])
            self._add_models(self.ocr_model, [settings["ocr"]["model"]])
            self._add_models(self.translate_model, [
                *settings["translate"].get("saved_models", []), settings["translate"]["model"],
            ])
            self._select(self.ocr_provider, settings["ocr"]["platform"])
            self._select(self.ocr_model, settings["ocr"]["model"])
            self._select(self.translate_provider, settings["translate"]["platform"])
            self._select(self.translate_model, settings["translate"]["model"])
            self._select(self.clean_provider, settings["clean"]["platform"])
            self._select(self.clean_model, settings["clean"]["model"])
            mask_blocked = self.ai_text_mask.blockSignals(True)
            self.ai_text_mask.setChecked(bool(settings["clean"].get("ai_text_mask", True)))
            self.ai_text_mask.blockSignals(mask_blocked)
        finally:
            for combo, was_blocked in zip(combos, blocked):
                combo.blockSignals(was_blocked)
        self._show_choices()

    def _show_choices(self, *_args) -> None:
        """Write on each closed card what is chosen inside it."""
        self.ocr_settings.set_value(self.ocr_model.currentText().strip())
        self.translation_settings.set_value(self.translate_model.currentText().strip())
        self.clean_settings.set_value(self.clean_model.currentText().split(" · ")[0])

    @staticmethod
    def _model_family(model: str) -> str:
        return "Gemini" if str(model).strip().casefold().startswith(("gemini", "gemma")) else "Alibaba Cloud"

    def _fill_ocr_models(self, provider: str) -> None:
        """List the provider's models plus the ones the user typed for it."""
        current = self.ocr_model.currentText()
        blocked = self.ocr_model.blockSignals(True)
        self.ocr_model.clear()
        self.ocr_model.addItems(list(OCR_PROVIDER_MODELS.get(provider, ())))
        self._add_models(self.ocr_model, [
            model for model in self._saved_ocr_models if self._model_family(model) == provider
        ])
        self.ocr_model.setEditText(current)
        self.ocr_model.blockSignals(blocked)

    def _sync_ocr_model(self, provider: str) -> None:
        self._fill_ocr_models(provider)
        if self._model_family(self.ocr_model.currentText()) != provider:
            blocked = self.ocr_model.blockSignals(True)
            self._select(self.ocr_model, OCR_DEFAULT_MODELS.get(provider, ""))
            self.ocr_model.blockSignals(blocked)
        self.provider_changed.emit("ocr", *self.ocr_configuration())

    def _commit_model(self, mode: str, combo: QComboBox, provider: QComboBox) -> None:
        """Add a typed model to its list and report the selection once."""
        model = combo.currentText().strip()
        if mode == "ocr" and model and model not in self._saved_ocr_models:
            self._saved_ocr_models.insert(0, model)
        if model and combo.findText(model) < 0:
            blocked = combo.blockSignals(True)
            combo.addItem(model)
            combo.setCurrentIndex(combo.findText(model))
            combo.blockSignals(blocked)
        self.provider_changed.emit(mode, provider.currentText(), model)

    @staticmethod
    def _configuration(provider: QComboBox, model: QComboBox) -> tuple[str, str]:
        return provider.currentText(), model.currentText()

    def ocr_configuration(self) -> tuple[str, str]:
        return self._configuration(self.ocr_provider, self.ocr_model)

    def translate_configuration(self) -> tuple[str, str]:
        return self._configuration(self.translate_provider, self.translate_model)

    def clean_configuration(self) -> tuple[str, str]:
        return self._configuration(self.clean_provider, self.clean_model)

    def style_options(self, mode: str) -> dict:
        """Current thickness/margin/opacity/manga-mode values for a page, read live."""
        widgets = self._style_widgets.get(mode, {})
        result = {}
        if "thickness" in widgets:
            result["thickness"] = widgets["thickness"].value()
        if "margin" in widgets:
            result["margin"] = widgets["margin"].value()
        if "opacity" in widgets:
            result["opacity"] = widgets["opacity"].value()
        if "manga" in widgets:
            result["manga_mode"] = widgets["manga"].isChecked()
        return result

    def set_style_options(self, mode: str, options: dict) -> None:
        """Restore saved per-page controls without changing their layout."""
        widgets = self._style_widgets.get(mode, {})
        for key in ("thickness", "margin", "opacity"):
            if key in widgets and key in options:
                widgets[key].blockSignals(True)
                widgets[key].setValue(int(options[key]))
                widgets[key].blockSignals(False)
        if "manga" in widgets and "manga_mode" in options:
            widgets["manga"].blockSignals(True)
            widgets["manga"].setChecked(bool(options["manga_mode"]))
            widgets["manga"].blockSignals(False)

    def set_status(self, mode: str, text: str, state: str = STATUS_NEUTRAL, detail: str = "") -> None:
        """Update a page's status line, e.g. once credentials are actually verified."""
        label = self._status_labels.get(mode)
        if label is not None:
            label.setText(f"\u25cf  {text}")
            label.setToolTip(detail or text)
            self._paint_state(label, state)
            self._sync_status(mode)

    def _sync_status(self, mode: str) -> None:
        """Say something only when it matters.

        «Configurar» on the button already tells that the provider is missing,
        and a neutral state asks for nothing.
        """
        label = self._status_labels[mode]
        label.setVisible(self.is_ready(mode) and label.property("state") != self.STATUS_NEUTRAL)

    @staticmethod
    def _paint_state(label: QLabel, state: str) -> None:
        label.setProperty("state", state)
        restyle(label)

    STEP_DONE_TIP = {"ocr": "Texto leído en esta página", "translation": "Página traducida",
                     "clean": "Página limpiada"}

    def set_steps_done(self, done: dict[str, bool]) -> None:
        """Mark on each step what the page in view already has."""
        for key, text in self.MODES:
            button = self.mode_buttons[key]
            finished = bool(done.get(key, False))
            button.set_done(finished)
            button.setToolTip(self.STEP_DONE_TIP[key] if finished else f"Cambiar al modo {text}")

    def set_ready(self, mode: str, ready: bool, reason: str = "") -> None:
        """Offer configuration as the primary action until a provider is usable."""
        self._ready[mode] = bool(ready)
        button = self._primary_buttons.get(mode)
        if button is not None:
            if ready:
                button.setText(self._primary_titles[mode])
                glyph = {"ocr": "script", "translation": "languages", "clean": "eraser"}.get(mode, "settings")
            else:
                button.setText("Configurar OCR" if mode == "ocr" else "Configurar traducción")
                glyph = "settings"
            if mode != "ocr":
                button.setIcon(icon(glyph, color("on_accent")))
            button.setToolTip(reason if not ready else "")
            # Finding boxes needs no provider, so its scope stays open.
            scope = getattr(self, f"{mode}_scope")
            scope.setEnabled(ready or mode == "ocr")
            scope.setVisible(ready or mode == "ocr")
            if mode in self._status_labels:
                self._sync_status(mode)

    def set_busy(self, busy: bool) -> None:
        """One task at a time: what cannot start now does not look available."""
        for button in (*self._primary_buttons.values(), self.detect_button, self.process_chapter_button):
            if busy and button.hasFocus():
                button.clearFocus()  # or it would jump to the next field
            button.setEnabled(not busy)

    def is_ready(self, mode: str) -> bool:
        return self._ready.get(mode, True)

    # ------------------------------------------------------------------ #
    # Shared builders
    # ------------------------------------------------------------------ #
    @staticmethod
    def _page_layout() -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        page.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        return page, layout

    def _scope_action(self, layout, mode, title, actions, before=None):
        footer = QFrame()
        footer.setObjectName("AIActionFooterPage")
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(16, 12, 16, 12)
        footer_layout.setSpacing(8)
        scope = self._combo(["Caja seleccionada", "Página actual", "Todo el capítulo"])
        scope.setProperty("kuro_i18n_choices", True)
        for index in range(scope.count()):
            scope.setItemData(index, index)
        scope.setAccessibleName(f"Alcance de {title}")
        scope.setCurrentIndex(1)
        scope.currentIndexChanged.connect(self.set_scope)
        footer_layout.addWidget(scope)
        button = ModernButton(title, "Primary", icon_name={
            "ocr": "script", "translation": "languages", "clean": "eraser",
        }.get(mode))
        button.setMinimumHeight(32)
        button.clicked.connect(lambda: self._request_primary_action(mode, scope.currentIndex()))
        if mode == "clean":
            scope.currentIndexChanged.connect(
                lambda index: button.setText("Limpiar capítulo" if index == 2 else title)
            )
        if before is None:
            footer_layout.addWidget(button)
        else:
            # Two actions share the row: the names need all of it.
            button.setIcon(QIcon())
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(before, 1)
            row.addWidget(button, 1)
            footer_layout.addLayout(row)
        self._primary_buttons[mode] = button
        self._primary_titles[mode] = title
        self._primary_actions[mode] = actions
        self._ready[mode] = True
        self._action_footers[mode] = footer
        return scope

    def _request_primary_action(self, mode: str, scope_index: int) -> None:
        if self._ready.get(mode, True):
            self.action_requested.emit(self._primary_actions[mode][scope_index])
        else:
            # Straight to the tab with the keys, not to «Interfaz».
            self.action_requested.emit("settings_ocr" if mode == "ocr" else
                                       "settings_translation" if mode == "translation" else "settings")

    def _detect_scope_follows(self, index: int) -> None:
        # Boxes are found page by page, also when only one of them is to be read.
        if index == 0:
            blocked = self.detect_scope.blockSignals(True)
            self.detect_scope.setCurrentIndex(0)
            self.detect_scope.blockSignals(blocked)

    def set_detection_result(self, text: str) -> None:
        self.detection_status.setText(text)
        self.detection_status.setVisible(bool(text))

    def set_scope(self, index: int) -> None:
        """One scope for every step: choosing «Todo el capítulo» once is enough.

        «Caja seleccionada» stays local to the step where it was chosen.
        """
        if getattr(self, "_syncing_scope", False) or index not in (1, 2):
            return
        self._syncing_scope = True
        try:
            for name in ("ocr_scope", "translation_scope", "clean_scope"):
                combo = getattr(self, name, None)
                if combo is not None and combo.currentIndex() != index and combo.currentIndex() != 0:
                    combo.setCurrentIndex(index)
            detect = getattr(self, "detect_scope", None)
            if detect is not None and detect.currentIndex() != index - 1:
                detect.setCurrentIndex(index - 1)
        finally:
            self._syncing_scope = False
        self.scope_changed.emit(index)

    @classmethod
    def _combo(cls, values: list[str]) -> QComboBox:
        box = QComboBox()
        box.addItems(values)
        box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        box.setMinimumContentsLength(8)
        box.setMinimumWidth(0)
        box.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        box.setMinimumHeight(cls._COMBO_HEIGHT)
        return box

    def _status(self, mode: str, text: str, state: str) -> QLabel:
        status = StatusLine(f"\u25cf  {text}")
        status.setMinimumWidth(0)
        status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        status.setToolTip(text)
        status.setProperty("state", state)
        self._status_labels[mode] = status
        status.setVisible(state != self.STATUS_NEUTRAL)
        return status

    @staticmethod
    def _divider() -> QFrame:
        line = QFrame()
        line.setFixedHeight(1)
        line.setObjectName("Divider")
        return line

    def _action_row(self, layout: QVBoxLayout, buttons: tuple[tuple[str, str, str], ...]) -> list[ModernButton]:
        row = QGridLayout()
        row.setHorizontalSpacing(7)
        row.setVerticalSpacing(7)
        created: list[ModernButton] = []
        for index, (text, action, tip) in enumerate(buttons):
            button = ModernButton(text)
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            if tip:
                button.setToolTip(tip)
            button.clicked.connect(lambda _, value=action: self.action_requested.emit(value))
            created.append(button)
            if len(buttons) == 3 and index == 2:
                row.addWidget(button, 1, 0, 1, 2)
            else:
                row.addWidget(button, index // 2, index % 2)
        layout.addLayout(row)
        return created

    # ------------------------------------------------------------------ #
    # Pages
    # ------------------------------------------------------------------ #
    def _ocr_page(self) -> QWidget:
        page, layout = self._page_layout()
        self.process_chapter_button = ModernButton("Procesar capítulo completo", "Accent", icon_name="workflow")
        self.process_chapter_button.setMinimumHeight(32)
        self.process_chapter_button.setToolTip(
            "Detecta las cajas, lee el texto, limpia y traduce todo el capítulo, en ese orden. "
            "Se detiene en el primer problema y no repite lo que ya está hecho"
        )
        self.process_chapter_button.clicked.connect(lambda: self.action_requested.emit("process_chapter"))
        # One scope for the whole step: this one follows the visible scope of
        # the fixed footer, where both actions of the step live.
        self.detect_scope = self._combo(["Página actual", "Todo el capítulo"])
        self.detect_scope.setParent(page)
        self.detect_scope.hide()
        self.detect_scope.setProperty("kuro_i18n_choices", True)
        self.detect_scope.setItemData(0, "page")
        self.detect_scope.setItemData(1, "chapter")
        self.detect_scope.setAccessibleName("Alcance de detección YOLO")
        self.detect_button = ModernButton("Detectar cajas")
        self.detect_button.setMinimumHeight(32)
        self.detect_button.setMinimumWidth(0)
        self.detect_button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.detect_button.setToolTip(
            "Busca el texto en este equipo, sin usar la API. En lote se conservan las páginas que ya tienen cajas."
        )
        self.detect_button.clicked.connect(lambda: self.action_requested.emit(
            "run_yolo_all" if self.detect_scope.currentIndex() == 1 else "run_yolo"))
        self.detect_scope.currentIndexChanged.connect(lambda index: self.set_scope(index + 1))
        self.detection_status = QLabel()
        self.detection_status.setObjectName("Muted")
        self.detection_status.setWordWrap(True)
        self.detection_status.hide()
        layout.addWidget(self.detection_status)
        self.ocr_settings = ActionCard("Proveedor y modelo", "Configura el motor de OCR")
        config = self.ocr_settings.body_layout
        self.ocr_provider = self._combo(list(OCR_PROVIDERS))
        config.addWidget(QLabel("Proveedor"))
        config.addWidget(self.ocr_provider)
        config.addWidget(QLabel("Modelo"))
        self._saved_ocr_models: list[str] = []
        self.ocr_model = self._combo(list(OCR_PROVIDER_MODELS["Alibaba Cloud"]))
        self.ocr_model.setEditable(True)
        self.ocr_model.setInsertPolicy(QComboBox.NoInsert)
        self.ocr_model.lineEdit().setPlaceholderText("Escribe el identificador del modelo")
        self.ocr_model.setToolTip(
            "Selecciona un modelo o escribe su identificador exacto de Alibaba Cloud"
        )
        self.ocr_provider.currentTextChanged.connect(self._sync_ocr_model)
        self.ocr_model.activated.connect(
            lambda _index: self._commit_model("ocr", self.ocr_model, self.ocr_provider)
        )
        self.ocr_model.lineEdit().editingFinished.connect(
            lambda: self._commit_model("ocr", self.ocr_model, self.ocr_provider)
        )
        config.addWidget(self.ocr_model)
        model_hint = QLabel("Selecciona un modelo o escribe el identificador disponible en tu cuenta.")
        model_hint.setObjectName("Muted")
        model_hint.setWordWrap(True)
        config.addWidget(model_hint)
        layout.addWidget(self._status("ocr", "Configura las credenciales del proveedor", self.STATUS_WARNING))
        action_stack = QVBoxLayout()
        action_stack.setSpacing(9)
        self.ocr_scope = self._scope_action(action_stack, "ocr", "Leer texto", ("run_ocr_api_one", "run_ocr_api", "run_ocr_api_all"), self.detect_button)
        self.ocr_scope.currentIndexChanged.connect(self._detect_scope_follows)
        layout.addLayout(action_stack)
        reread = ModernButton("Releer caja seleccionada")
        reread.setToolTip("Realiza una nueva solicitud al proveedor, aunque haya OCR guardado")
        reread.clicked.connect(lambda: self.action_requested.emit("reread_ocr_one"))
        config.addWidget(reread)
        savings_hint = QLabel("Se reutiliza el OCR guardado. Releer caja realiza una nueva solicitud.")
        savings_hint.setWordWrap(True)
        savings_hint.setObjectName("Muted")
        config.addWidget(savings_hint)
        self.ocr_usage = QLabel("Sesión OCR: sin solicitudes")
        self.ocr_usage.setWordWrap(True)
        self.ocr_usage.setObjectName("Muted")
        config.addWidget(self.ocr_usage)
        layout.addWidget(self.ocr_settings)
        self._add_text_options(layout, mode="ocr", include_mask=False, include_manga=True)
        layout.addStretch()
        return page

    def set_ocr_usage(self, stats: dict) -> None:
        requests = stats.get("requests", 0)
        reported = stats.get("reported_responses", 0)
        tokens = (
            f"{stats.get('input_tokens', 0):,} entrada · {stats.get('output_tokens', 0):,} salida"
            if reported else "tokens no reportados"
        )
        self.ocr_usage.setText(f"Sesión OCR: {requests} solicitud(es)\n{tokens}")
        self.ocr_usage.setToolTip(
            f"Tokens informados por {reported} respuesta(s). Las solicitudes fallidas pueden no informar consumo. "
            "Este contador se reinicia al cerrar la aplicación y no representa el saldo ni la factura de Alibaba."
        )

    def _translation_page(self) -> QWidget:
        page, layout = self._page_layout()
        self.translation_settings = ActionCard("Proveedor y modelo", "Configura el motor de traducción")
        config = self.translation_settings.body_layout
        self.translate_provider = self._combo([
            "Alibaba Cloud", "Gemini", "OpenAI", "DeepSeek", "DeepL",
        ])
        config.addWidget(QLabel("Proveedor"))
        config.addWidget(self.translate_provider)
        self.translate_model = self._combo([
            "qwen-mt-flash", "qwen-mt-plus", "qwen-plus", "gemini-2.5-flash",
            "gpt-5-mini", "deepseek-chat", "deepseek-reasoner", "deepl",
        ])
        self.translate_model.setEditable(True)
        self.translate_model.setInsertPolicy(QComboBox.NoInsert)
        self.translate_model.setToolTip("Selecciona un modelo o escribe el identificador exacto disponible en tu cuenta")
        # One handler: it picks the provider's default model first, so the
        # saved pair never mixes the new provider with the previous model.
        self.translate_provider.currentTextChanged.connect(self._sync_translation_model)
        # Saving on every keystroke stored partial identifiers; commit once.
        self.translate_model.activated.connect(
            lambda _index: self._commit_model("translate", self.translate_model, self.translate_provider)
        )
        self.translate_model.lineEdit().editingFinished.connect(
            lambda: self._commit_model("translate", self.translate_model, self.translate_provider)
        )
        config.addWidget(QLabel("Modelo"))
        config.addWidget(self.translate_model)
        layout.addWidget(self._status("translation", "Proveedor no autenticado", self.STATUS_WARNING))
        self.translation_context = QLabel("Sin proyecto de traducción asignado")
        self.translation_context.setObjectName("Muted")
        self.translation_context.setWordWrap(True)
        layout.addWidget(self.translation_context)
        self.import_context_button = ModernButton("Importar contexto (.txt)", icon_name="download")
        self.import_context_button.setMinimumWidth(0)
        self.import_context_button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.import_context_button.setToolTip(
            "Importa el glosario, el contexto y el estilo de esta obra desde un .txt; incluye el prompt para obtenerlo"
        )
        self.import_context_button.clicked.connect(lambda: self.action_requested.emit("import_context"))
        layout.addWidget(self.import_context_button)
        self.translation_scope = self._scope_action(layout, "translation", "Traducir texto", ("run_translation_one", "run_translation", "run_translation_all"))
        self.unify_font_button = ModernButton("Igualar tamaño de letra del capítulo", icon_name="text")
        self.unify_font_button.setMinimumWidth(0)
        self.unify_font_button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.unify_font_button.setToolTip(
            "Usa en todos los globos de diálogo el tamaño habitual del capítulo; "
            "los globos donde el texto no cabe siguen reduciéndolo"
        )
        self.unify_font_button.clicked.connect(lambda: self.action_requested.emit("unify_font_size"))
        layout.addWidget(self.translation_settings)
        self._add_text_options(
            layout, mode="translation", include_mask=False, include_manga=True, extra=self.unify_font_button)
        layout.addStretch()
        return page

    def set_translation_context(self, project: str, term_count: int) -> None:
        if project:
            self.translation_context.setText(
                f"Proyecto: {project} · " + (
                    "glosario vacío" if term_count < 1 else f"{int(term_count)} término{'s' if term_count > 1 else ''} del glosario")
            )
            self._paint_state(self.translation_context, "")
        else:
            self.translation_context.setText("Sin proyecto asignado · los términos nuevos no se conservarán")
            self._paint_state(self.translation_context, "warning")

    def _sync_translation_model(self, provider: str) -> None:
        preferred = {
            "Alibaba Cloud": "qwen-mt-flash", "Gemini": "gemini-2.5-flash",
            "OpenAI": "gpt-5-mini", "DeepSeek": "deepseek-chat", "DeepL": "deepl",
        }.get(provider)
        if preferred:
            blocked = self.translate_model.blockSignals(True)
            self.translate_model.setCurrentText(preferred)
            self.translate_model.blockSignals(blocked)
        self.provider_changed.emit("translate", *self.translate_configuration())

    def _clean_page(self) -> QWidget:
        page, layout = self._page_layout()
        page_layout = layout
        self.clean_settings = ActionCard("Motor de limpieza", "Modelo local y rendimiento")
        # Do not expose the old remote selector: it never had an implementation.
        self.clean_provider = self._combo(["Local (AI)"])
        self.clean_model = self._combo([
            "Automático · según el fondo", "MI-GAN · migan_pipeline_v2.onnx", "LaMa · lama.onnx",
        ])
        self.clean_model.setToolTip(
            "Automático usa MI-GAN, más rápido, en fondos lisos y LaMa en texturas y degradados"
        )
        self.clean_provider.currentTextChanged.connect(lambda: self.provider_changed.emit("clean", *self.clean_configuration()))
        self.clean_model.currentTextChanged.connect(lambda: self.provider_changed.emit("clean", *self.clean_configuration()))
        self.clean_provider.setParent(page)
        self.clean_provider.hide()
        self.clean_settings.body_layout.addWidget(QLabel("Modelo local"))
        self.clean_settings.body_layout.addWidget(self.clean_model)
        self.ai_text_mask = Switch("Máscara de texto con IA")
        self.ai_text_mask.setChecked(True)
        self.ai_text_mask.setToolTip(
            "Usa comictextdetector_seg.onnx para encontrar cada letra, con su contorno "
            "y brillo, y no pintar nunca el borde del globo"
        )
        self.ai_text_mask.toggled.connect(self.ai_text_mask_changed.emit)
        self.clean_settings.body_layout.addWidget(self.ai_text_mask)
        self.training_status = QLabel("")
        self.training_status.setObjectName("Muted")
        self.training_status.setWordWrap(True)
        self.clean_settings.body_layout.addWidget(self.training_status)
        self.train_mask_button = ModernButton("Reentrenar con mis máscaras", icon_name="sparkles")
        self.train_mask_button.setToolTip(
            "Ajusta la última capa de la IA con las máscaras que corregiste. Se hace en este equipo "
            "y solo se activa si mejora en cajas que no usó para aprender."
        )
        self.train_mask_button.clicked.connect(lambda: self.action_requested.emit("train_mask"))
        self.restore_mask_button = ModernButton("Volver a la IA original", icon_name="undo")
        self.restore_mask_button.clicked.connect(lambda: self.action_requested.emit("restore_mask_model"))
        for button in (self.train_mask_button, self.restore_mask_button):
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            self.clean_settings.body_layout.addWidget(button)
        self.set_training_state(0, 30, None)
        layout.addWidget(self._status("clean", "El modelo se cargará al primer uso", self.STATUS_NEUTRAL))
        self.clean_scope = self._scope_action(layout, "clean", "Preparar limpieza", ("run_clean_one", "run_clean", "run_clean_all"))
        self.mask_preview_hint = QLabel("Lo rojo se va a borrar.")
        self.mask_preview_hint.setObjectName("Muted")
        self.mask_preview_hint.setWordWrap(True)
        self.mask_preview_hint.setMinimumWidth(0)
        self.mask_preview_hint.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self.mask_preview_hint)
        mask_tools = QHBoxLayout()
        mask_tools.setSpacing(8)
        self.mask_add_button = ModernButton("Añadir", icon_name="plus")
        self.mask_add_button.setToolTip("Pinta lo que falta por borrar (M). Alt quita; Shift + mover cambia el tamaño")
        self.mask_erase_button = ModernButton("Quitar", icon_name="minus")
        self.mask_erase_button.setToolTip("Pinta lo que la limpieza no debe tocar (N). Alt añade; Shift + mover cambia el tamaño")
        for button, action in ((self.mask_add_button, "mask_brush"), (self.mask_erase_button, "mask_preview_erase")):
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            button.setCheckable(True)
            button.toggled.connect(
                lambda checked, name=action: self.action_requested.emit(f"{name}_on" if checked else f"{name}_off")
            )
            mask_tools.addWidget(button, 1)
        layout.addLayout(mask_tools)
        preview_actions = QHBoxLayout()
        preview_actions.setSpacing(8)
        self.apply_mask_button = ModernButton("Aplicar limpieza", "Primary")
        self.apply_mask_button.setToolTip("Borra lo marcado en rojo (Intro)")
        self.apply_mask_button.setMinimumWidth(0)
        self.apply_mask_button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.apply_mask_button.clicked.connect(lambda: self.action_requested.emit("apply_clean_mask"))
        self.cancel_mask_button = ModernButton("Descartar")
        self.cancel_mask_button.setToolTip("Descartar máscara (Esc)")
        self.cancel_mask_button.setMinimumWidth(0)
        self.cancel_mask_button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.cancel_mask_button.clicked.connect(lambda: self.action_requested.emit("cancel_clean_mask"))
        preview_actions.addWidget(self.cancel_mask_button, 2)
        preview_actions.addWidget(self.apply_mask_button, 3)
        layout.addLayout(preview_actions)
        self.quality_button = ModernButton("Control de calidad", icon_name="check")
        self.quality_button.setMinimumWidth(0)
        self.quality_button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.quality_button.setToolTip("Comparar original, máscara protegida y resultado caja por caja")
        self.quality_button.clicked.connect(lambda: self.action_requested.emit("open_clean_quality"))
        self.quality_button.setEnabled(False)
        self.quality_button.hide()
        layout.addWidget(self.quality_button)
        self.set_mask_preview_active(False)
        layout.addWidget(self.clean_settings)
        self.retouch_section = ActionCard("Retoque manual", "Pinceles, restauración y máscara")
        layout.addWidget(self.retouch_section)
        layout = self.retouch_section.body_layout
        brush_row = QHBoxLayout()
        brush_row.setSpacing(6)
        self.retouch_button = ModernButton("", icon_name="brush")
        self.retouch_button.setAccessibleName("Pintar (P)")
        self.retouch_button.setMinimumWidth(0)
        self.retouch_button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.retouch_button.setCheckable(True)
        self.retouch_button.setToolTip("Pincel de color (P). Alt + clic toma un color del lienzo")
        self.retouch_button.toggled.connect(
            lambda checked: self.action_requested.emit("retouch_on" if checked else "retouch_off")
        )
        brush_row.addWidget(self.retouch_button, 1)
        self.clone_button = ModernButton("", icon_name="stamp")
        self.clone_button.setAccessibleName("Tampón de clonar (S)")
        self.clone_button.setMinimumWidth(0)
        self.clone_button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.clone_button.setCheckable(True)
        self.clone_button.setToolTip("Tampón de clonar (S). Alt + clic fija el origen de textura")
        self.clone_button.toggled.connect(
            lambda checked: self.action_requested.emit("clone_on" if checked else "clone_off")
        )
        brush_row.addWidget(self.clone_button, 1)
        self.heal_button = ModernButton("", icon_name="bandage")
        self.heal_button.setAccessibleName("Corrector puntual (H)")
        self.heal_button.setMinimumWidth(0)
        self.heal_button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.heal_button.setCheckable(True)
        self.heal_button.setToolTip("Corrector puntual (H). Pinta para mezclar y fusionar la textura circundante")
        self.heal_button.toggled.connect(
            lambda checked: self.action_requested.emit("heal_on" if checked else "heal_off")
        )
        brush_row.addWidget(self.heal_button, 1)
        self.restore_button = ModernButton("", icon_name="history")
        self.restore_button.setAccessibleName("Restaurar original (R)")
        self.restore_button.setMinimumWidth(0)
        self.restore_button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.restore_button.setCheckable(True)
        self.restore_button.setToolTip(
            "Recupera con el pincel los píxeles exactos de la imagen original, sin quitar otros retoques"
        )
        self.restore_button.toggled.connect(
            lambda checked: self.action_requested.emit("restore_on" if checked else "restore_off")
        )
        brush_row.addWidget(self.restore_button, 1)
        self.mask_brush_button = ModernButton("", icon_name="eraser")
        self.mask_brush_button.setAccessibleName("Crear máscara (M)")
        self.mask_brush_button.setMinimumWidth(0)
        self.mask_brush_button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.mask_brush_button.setCheckable(True)
        self.mask_brush_button.setToolTip("Pincel de máscara (M). Dibuja, revisa en rojo y luego aplica la limpieza")
        self.mask_brush_button.toggled.connect(
            lambda checked: self.action_requested.emit("mask_brush_on" if checked else "mask_brush_off")
        )
        brush_row.addWidget(self.mask_brush_button, 1)
        layout.addLayout(brush_row)
        # The name and the use of the brush in hand; each tooltip has its own.
        self.brush_hint = QLabel(self.BRUSH_HINTS[None])
        self.brush_hint.setObjectName("Muted")
        self.brush_hint.setWordWrap(True)
        layout.addWidget(self.brush_hint)
        self._add_text_options(layout, mode="clean", include_mask=False, include_manga=False)
        picker_row = QHBoxLayout()
        picker_row.setSpacing(8)
        self.picker_button = ModernButton("Cuentagotas", icon_name="pipette")
        self.picker_button.setToolTip("Cuentagotas: toma un color del lienzo (también Alt + clic)")
        self.picker_button.clicked.connect(lambda: self.action_requested.emit("retouch_pick"))
        self.color_swatch = QLabel()
        self.color_swatch.setFixedSize(24, 24)
        self.set_retouch_color(QColor("#FFFFFF"))
        picker_row.addWidget(self.picker_button, 1)
        picker_row.addWidget(self.color_swatch)
        layout.addLayout(picker_row)
        remove_retouch = ModernButton("Quitar último retoque", icon_name="undo")
        remove_retouch.setMinimumWidth(0)
        remove_retouch.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        remove_retouch.setToolTip("Elimina el último parche del pincel, incluso si venía guardado en el proyecto")
        remove_retouch.clicked.connect(lambda: self.action_requested.emit("remove_last_retouch"))
        layout.addWidget(remove_retouch)
        remove_artifacts = ModernButton("Reparar trazos antiguos", icon_name="refresh")
        remove_artifacts.setMinimumWidth(0)
        remove_artifacts.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        remove_artifacts.setToolTip("Elimina los trazos largos creados por el antiguo error de desplazamiento")
        remove_artifacts.clicked.connect(lambda: self.action_requested.emit("remove_broken_retouches"))
        self.clean_settings.body_layout.addWidget(remove_artifacts)
        page_layout.addStretch()
        return page

    def set_retouch_color(self, value: QColor) -> None:
        self.color_swatch.setToolTip(value.name().upper())
        self.color_swatch.setStyleSheet(
            f"background:{value.name()}; border:1px solid {color('control')}; border-radius:5px;"
        )

    def sync_brush_mode(self, mode: str | None) -> None:
        """Reflect the active canvas tool without causing recursive actions."""
        # The mask tools are above, next to «Aplicar limpieza», while there is
        # a mask to review: opening this section would push them around.
        if mode is not None and not (mode in {"mask", "mask_erase"} and self.mask_add_button.isEnabled()):
            self.retouch_section.set_expanded(True)
        for button, active in (
            (self.retouch_button, mode == "paint"),
            (self.clone_button, mode == "clone"),
            (self.heal_button, mode == "heal"),
            (self.restore_button, mode == "restore"),
            (self.mask_brush_button, mode == "mask"),
            (self.mask_add_button, mode == "mask"),
            (self.mask_erase_button, mode == "mask_erase"),
        ):
            button.blockSignals(True)
            button.setChecked(active)
            button.blockSignals(False)
        self.brush_hint.setText(self.BRUSH_HINTS.get(mode, self.BRUSH_HINTS[None]))

    def set_mask_preview_active(self, active: bool) -> None:
        self.mask_preview_hint.setVisible(bool(active))
        if hasattr(self, "retouch_section") and bool(active) != self._mask_preview_active:
            # Reviewing the mask is the only task: the settings step aside meanwhile.
            sections = (self.clean_settings, self.retouch_section)
            if active:
                self._open_before_mask = [section for section in sections if section.is_expanded()]
            for section in self._open_before_mask:
                section.set_expanded(not active)
        self._mask_preview_active = bool(active)
        if hasattr(self, "mask_brush_button"):
            # «Añadir» is this same brush while there is a mask.
            self.mask_brush_button.setVisible(not active)
        self._sync_footer()
        for widget in (
            getattr(self, "mask_add_button", None),
            getattr(self, "mask_erase_button", None),
            getattr(self, "apply_mask_button", None),
            getattr(self, "cancel_mask_button", None),
        ):
            if widget is not None:
                widget.setEnabled(bool(active))
                widget.setVisible(bool(active))
        if not active:
            for button in (self.mask_add_button, self.mask_erase_button):
                button.blockSignals(True)
                button.setChecked(False)
                button.blockSignals(False)

    def _sync_footer(self) -> None:
        """Preparing again would drop the mask: only «Aplicar» while it waits."""
        if not hasattr(self, "action_footer"):
            return  # still being built
        shown = not (self._mask_preview_active and self.current_mode == "clean")
        self.action_footer.setVisible(shown)
        self.setViewportMargins(0, 0, 0, self.action_footer.height() if shown else 0)

    def set_training_state(self, samples: int, needed: int, report: dict | None) -> None:
        """How many corrected masks there are, and whether a user model is in use."""
        text = f"{samples} máscara(s) corregidas" + (f" de {needed} necesarias." if samples < needed else ".")
        if report is not None:
            text = f"Usando la IA ajustada con {report.get('samples', 0)} máscaras ({report.get('date', '')}). " + text
        self.training_status.setText(text)
        self.training_status.setVisible(bool(samples) or report is not None)
        self.train_mask_button.setEnabled(samples >= needed)
        self.train_mask_button.setVisible(samples >= needed)
        self.restore_mask_button.setVisible(report is not None)

    def set_quality_available(self, available: bool, attention: int = 0) -> None:
        self.quality_button.setEnabled(bool(available))
        self.quality_button.setVisible(bool(available))
        self.quality_button.setText(
            f"Control de calidad · {int(attention)} por revisar"
            if attention else "Control de calidad"
        )

    def set_brush_size(self, size: int) -> None:
        field = self._style_widgets.get("clean", {}).get("thickness")
        if field is not None:
            field.blockSignals(True)
            field.setValue(int(size))
            field.blockSignals(False)

    # ------------------------------------------------------------------ #
    # Only expose controls with a real consumer. Brush opacity belongs to the
    # retouch layer; OCR has no independent mask thickness or margin.
    # ------------------------------------------------------------------ #
    def _add_text_options(self, layout: QVBoxLayout, mode: str, include_mask: bool, include_manga: bool,
                          extra: QWidget | None = None) -> None:
        if mode != "clean":
            section = ActionCard("Más opciones", "Sentido de lectura, copiar y pegar")
            layout.addWidget(section)
            layout = section.body_layout
            if extra is not None:
                layout.addWidget(extra)
        if include_mask:
            brush = ModernButton("Pincel máscara", icon_name="eraser")
            brush.setMinimumWidth(0)
            brush.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            brush.setToolTip("Dibuja manualmente la m\u00e1scara de limpieza")
            brush.clicked.connect(lambda: self.action_requested.emit("mask"))
            layout.addWidget(brush)

        widgets: dict = {}
        if mode == "clean":
            widgets["thickness"] = self._add_numeric(layout, "Grosor del pincel", 15, mode)
        if include_manga:
            manga_toggle = Switch("Lectura manga · derecha → izquierda")
            manga_toggle.setToolTip(
                "Aplica la lectura de derecha a izquierda a todas las páginas del capítulo."
            )
            manga_toggle.toggled.connect(
                lambda checked, source=mode: self._manga_mode_changed(source, checked)
            )
            layout.addWidget(manga_toggle)
            widgets["manga"] = manga_toggle
        self._style_widgets[mode] = widgets

        if mode != "clean":
            layout.addWidget(self._divider())
            self._add_clipboard(layout, mode)

    def _manga_mode_changed(self, source_mode: str, checked: bool) -> None:
        """Keep OCR and translation on one unambiguous reading direction."""
        for mode in ("ocr", "translation"):
            toggle = self._style_widgets.get(mode, {}).get("manga")
            if toggle is None or mode == source_mode:
                continue
            toggle.blockSignals(True)
            toggle.setChecked(bool(checked))
            toggle.blockSignals(False)
        self._emit_style_changed(source_mode)

    def _add_numeric(self, layout: QVBoxLayout, label: str, value: int, mode: str) -> QSpinBox:
        row = QHBoxLayout()
        row.setSpacing(6)
        caption = QLabel(label)
        caption.setObjectName("Caption")
        row.addWidget(caption)
        row.addStretch()
        field = QSpinBox()
        field.setObjectName("NumericField")
        field.setRange(0, 999)
        field.setValue(value)
        field.setSuffix(" px")
        field.setFixedWidth(self._SPIN_WIDTH)
        field.setMinimumHeight(self._SPIN_HEIGHT)
        field.valueChanged.connect(lambda _: self._emit_style_changed(mode))
        row.addWidget(field)
        layout.addLayout(row)
        return field

    def _add_opacity(self, layout: QVBoxLayout, mode: str) -> QSlider:
        label = QLabel("Opacidad limpieza")
        label.setObjectName("Caption")
        layout.addWidget(label)
        row = QHBoxLayout()
        row.setSpacing(8)
        slider = ValueSlider(100)
        slider.setRange(0, 100)
        slider.setValue(100)
        value_label = QLabel("100%")
        slider.valueChanged.connect(lambda value: (value_label.setText(f"{value}%"), self._emit_style_changed(mode)))
        row.addWidget(slider, 1)
        row.addWidget(value_label)
        layout.addLayout(row)
        return slider

    def _add_clipboard(self, layout: QVBoxLayout, mode: str) -> None:
        for text, action in (("Copiar página", "copy_current"), ("Copiar capítulo", "copy_all")):
            button = ModernButton(text, icon_name="clipboard")
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            button.clicked.connect(lambda _, value=action: self.action_requested.emit(value))
            layout.addWidget(button)
        row = QHBoxLayout()
        row.setSpacing(8)
        for text, action in (("Copiar", "copy_ai"), ("Pegar", "paste_ocr" if mode == "ocr" else "paste_translation")):
            button = ModernButton(text)
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            button.clicked.connect(lambda _, value=action: self.action_requested.emit(value))
            row.addWidget(button)
        layout.addLayout(row)

    def _emit_style_changed(self, mode: str) -> None:
        self.style_options_changed.emit(mode, self.style_options(mode))

    def _set_mode(self, mode: str) -> None:
        self.current_mode = mode
        self.mode_selector.set_current(self.mode_buttons[mode])
        self.pages.setCurrentIndex(self._mode_index[mode])
        if hasattr(self, "action_footer"):
            self.action_footer.setCurrentIndex(self._mode_index[mode])
            self._sync_footer()
        for index in range(self.pages.count()):
            self.pages.widget(index).setSizePolicy(
                QSizePolicy.Ignored,
                QSizePolicy.Preferred if index == self._mode_index[mode] else QSizePolicy.Ignored,
            )
        # A mode change should always reveal its controls from the beginning;
        # retaining the previous page's scroll offset made tools look missing.
        self.verticalScrollBar().setValue(0)
        self.mode_changed.emit(mode)
