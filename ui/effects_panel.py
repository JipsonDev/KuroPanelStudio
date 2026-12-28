from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QScrollArea, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from core.typography_manager import TypographyManager
from ui.widgets.controls import CollapsibleSection, ModernButton, PanelHeading, SectionTitle, Switch, ValueSlider, field_row, reveal
from ui.widgets.icons import swatch_icon


BUILTIN_EFFECT_PRESETS = {
    "Diálogo": {
        "font_family": "Segoe UI", "font_weight": 600, "stroke_width": 2,
        "stroke_color": "#FFFFFF", "gradient_enabled": False, "glow_enabled": False,
    },
    "Grito": {
        "font_family": "Arial", "font_weight": 900, "font_size": 48,
        "stroke_width": 3, "stroke_color": "#111111", "stroke2_enabled": True,
        "stroke2_width": 7, "stroke2_color": "#FFFFFF", "gradient_enabled": True,
        "gradient_start": "#FFD23F", "gradient_end": "#FF4D4D", "gradient_angle": 90,
    },
    "Pensamiento": {
        "font_family": "Georgia", "font_weight": 400, "italic": True,
        "stroke_width": 1, "stroke_color": "#FFFFFF", "gradient_enabled": False,
        "glow_enabled": True, "glow_color": "#FFFFFF", "glow_radius": 6, "glow_opacity": 45,
    },
    "Narrador": {
        "font_family": "Segoe UI", "font_weight": 700, "stroke_width": 0,
        "gradient_enabled": False, "shadow_enabled": True, "shadow_color": "#000000",
        "shadow_blur": 3, "shadow_offset_x": 2, "shadow_offset_y": 3, "shadow_opacity": 45,
    },
    "SFX": {
        "font_family": "Arial", "font_weight": 900, "font_size": 64,
        "stroke_width": 4, "stroke_color": "#111111", "stroke2_enabled": True,
        "stroke2_width": 9, "stroke2_color": "#FFFFFF", "gradient_enabled": True,
        "gradient_start": "#FF6A00", "gradient_end": "#FF1493", "gradient_angle": 0,
        "glow_enabled": True, "glow_color": "#00CFE8", "glow_radius": 12,
        "glow_opacity": 70, "shadow_enabled": True, "shadow_blur": 6,
        "shadow_offset_x": 6, "shadow_offset_y": 8, "shadow_opacity": 65,
    },
}


class EffectSlider(QWidget):
    """Name, colour, slider and value of one effect; at zero it is off."""

    edited = Signal()

    def __init__(self, title: str, swatch: ModernButton, enabled: Switch, value: QSpinBox | QSlider) -> None:
        super().__init__()
        self.enabled, self.value = enabled, value
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.name = QLabel(title)
        self.name.setObjectName("FieldLabel")
        self.name.setFixedWidth(76)
        row.addWidget(self.name)
        swatch.setFixedSize(26, 26)
        self.swatch = swatch
        row.addWidget(swatch)
        self.slider = ValueSlider(0)
        self.slider.setRange(0, value.maximum())
        self.slider.setMinimumWidth(60)
        self.slider.setAccessibleName(title)
        self.slider.valueChanged.connect(lambda _value: self.edited.emit())
        row.addWidget(self.slider, 1)
        self.number = QLabel("0")
        self.number.setFixedWidth(26)
        self.number.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.slider.valueChanged.connect(self.number.setNum)
        row.addWidget(self.number)
        self.setFixedHeight(30)

    def store(self) -> None:
        """From the slider to the values that are saved."""
        amount = self.slider.value()
        self.value.blockSignals(True)
        if amount:
            self.value.setValue(amount)
        self.value.blockSignals(False)
        self.enabled.setChecked(amount > 0)

    def sync(self) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(self.value.value() if self.enabled.isChecked() else 0)
        self.slider.blockSignals(False)
        self.number.setNum(self.slider.value())


class TextEffectsPanel(QScrollArea):
    """Layer effects kept separate from typography and applied live."""

    effects_changed = Signal(dict)
    preset_save_requested = Signal(str)
    preset_apply_requested = Signal(str, object)
    copy_requested = Signal()
    paste_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumWidth(250)
        self.setMaximumWidth(370)
        self._loading = False
        self._layer_index = -1
        self._color_buttons: dict[str, ModernButton] = {}
        self._colors = {
            "stroke_color": "#FFFFFF", "gradient_start": "#FFFFFF",
            "gradient_end": "#00CFE8", "glow_color": "#00CFE8",
            "stroke2_color": "#111111", "shadow_color": "#000000",
        }
        self._presets: dict[str, dict] = {}

        content = QFrame(); content.setObjectName("AIPanel"); self.setWidget(content)
        root = QVBoxLayout(content); root.setContentsMargins(16, 10, 16, 16); root.setSpacing(8)
        self.layer_label = QLabel("Selecciona una capa de texto")
        self.layer_label.setObjectName("Muted"); self.layer_label.setWordWrap(True); root.addWidget(self.layer_label)

        root.insertWidget(0, PanelHeading("Efectos"))
        # One line per effect: at zero it is off, so there is nothing to enable.
        # The switches and numbers behind keep the style as it is saved.
        self.stroke_enabled, self.stroke_width = Switch("Trazo", self), self._spin(1, 20, " px")
        self.glow_enabled, self.glow_radius = Switch("Resplandor", self), self._spin(1, 80, " px")
        self.shadow_enabled = Switch("Sombra paralela", self)
        self.shadow_opacity = QSlider(Qt.Horizontal, self); self.shadow_opacity.setRange(0, 100)
        self.sliders: list[EffectSlider] = []
        for title, key, enabled, value in (
            ("Contorno", "stroke_color", self.stroke_enabled, self.stroke_width),
            ("Sombra", "shadow_color", self.shadow_enabled, self.shadow_opacity),
            ("Resplandor", "glow_color", self.glow_enabled, self.glow_radius),
        ):
            for hidden in (enabled, value):
                hidden.setParent(self)
                hidden.hide()
            swatch = self._color_button(key, {"stroke_color": "Color del trazo", "shadow_color": "Color de la sombra",
                                              "glow_color": "Color del resplandor"}[key], compact=True)
            slider = EffectSlider(title, swatch, enabled, value)
            slider.edited.connect(self._slider_edited)
            root.addWidget(slider)
            self.sliders.append(slider)

        root.addSpacing(4)
        self.more_section = CollapsibleSection("Más efectos", False)
        root.addWidget(self.more_section)
        more = self.more_section.body_layout
        self.preset = QComboBox(); self.preset.addItem("Personalizado")
        self.preset.currentTextChanged.connect(self._preset_selected)
        field_row(more, "Estilo completo", self.preset, 150)
        self.stroke2_enabled, group = self._effect(more, "Segundo trazo exterior")
        self.stroke2_width = self._spin(1, 40, " px")
        self.stroke2_width.setToolTip("Grosor adicional que se extiende fuera del primer trazo")
        field_row(group, "Grosor adicional exterior", self.stroke2_width)
        group.addWidget(self._color_button("stroke2_color", "Color del segundo trazo"))
        self.gradient_enabled, group = self._effect(more, "Degradado")
        group.addWidget(self._color_button("gradient_start", "Color inicial"))
        group.addWidget(self._color_button("gradient_end", "Color final"))
        self.gradient_angle = self._spin(0, 359, "°")
        field_row(group, "Ángulo", self.gradient_angle)

        def details(title: str, enabled: Switch) -> QVBoxLayout:
            """The fine values of a slider above, only while that effect is on."""
            box = QFrame(); box.setObjectName("DisclosureBody")
            layout = QVBoxLayout(box); layout.setContentsMargins(0, 4, 0, 4); layout.setSpacing(8)
            layout.addWidget(SectionTitle(title))
            box.hide()
            enabled.toggled.connect(box.setVisible)
            more.addWidget(box)
            return layout

        group = details("Sombra", self.shadow_enabled)
        self.shadow_blur = self._spin(0, 80, " px")
        self.shadow_x = self._spin(-100, 100, " px")
        self.shadow_y = self._spin(-100, 100, " px")
        field_row(group, "Desenfoque", self.shadow_blur)
        field_row(group, "Desplazamiento X", self.shadow_x)
        field_row(group, "Desplazamiento Y", self.shadow_y)
        group = details("Resplandor", self.glow_enabled)
        self.glow_opacity = self._spin(0, 100, " %")
        field_row(group, "Opacidad", self.glow_opacity)

        self.blend_mode = QComboBox()
        self.blend_mode.addItem("Normal", "normal")
        self.blend_mode.addItem("Multiplicar", "multiply")
        self.blend_mode.addItem("Trama", "screen")
        self.blend_mode.addItem("Superponer", "overlay")
        field_row(more, "Fusión", self.blend_mode, 150)
        transfer_row = QHBoxLayout()
        copy_button = ModernButton("Copiar", icon_name="copy")
        paste_button = ModernButton("Pegar", icon_name="clipboard")
        copy_button.clicked.connect(self.copy_requested.emit); paste_button.clicked.connect(self.paste_requested.emit)
        transfer_row.addWidget(copy_button); transfer_row.addWidget(paste_button)
        more.addLayout(transfer_row)
        preset_row = QHBoxLayout()
        self.preset_name = QLineEdit(); self.preset_name.setPlaceholderText("Nombre del estilo")
        save_preset = ModernButton("Guardar", "Accent")
        save_preset.clicked.connect(self._save_preset)
        preset_row.addWidget(self.preset_name, 1); preset_row.addWidget(save_preset)
        more.addLayout(preset_row)
        reset = ModernButton("Restablecer efectos", icon_name="undo")
        reset.clicked.connect(self._reset); more.addWidget(reset)
        root.addStretch()

        self._controls = [
            self.preset, self.preset_name, save_preset, copy_button, paste_button,
            self.stroke_enabled, self.stroke_width, self.stroke2_enabled, self.stroke2_width,
            self.gradient_enabled, self.gradient_angle,
            self.glow_enabled, self.glow_radius, self.glow_opacity,
            self.shadow_enabled, self.shadow_blur, self.shadow_x, self.shadow_y,
            self.shadow_opacity, self.blend_mode, *self._color_buttons.values(), reset,
        ]
        for control in (
            self.stroke2_enabled, self.stroke2_width, self.gradient_enabled, self.gradient_angle,
            self.glow_opacity, self.shadow_blur, self.shadow_x, self.shadow_y, self.blend_mode,
        ):
            signal = (
                getattr(control, "toggled", None) or getattr(control, "valueChanged", None)
                or getattr(control, "currentIndexChanged", None)
            )
            signal.connect(self._emit)
        self.sync_sliders()
        self.clear_layer()

    def _effect(self, root: QVBoxLayout, title: str) -> tuple[Switch, QVBoxLayout]:
        toggle = Switch(title)
        root.addWidget(toggle)
        body = QFrame()
        body.setObjectName("DisclosureBody")
        layout = QVBoxLayout(body); layout.setContentsMargins(12, 0, 0, 10); layout.setSpacing(8)
        body.hide()
        root.addWidget(body)
        toggle.toggled.connect(
            lambda shown: body.setVisible(shown) if self._loading else reveal(toggle, body, shown))
        return toggle, layout

    @staticmethod
    def _spin(low: int, high: int, suffix: str) -> QSpinBox:
        field = QSpinBox(); field.setRange(low, high); field.setSuffix(suffix); field.setMinimumHeight(30)
        return field

    def _color_button(self, key: str, label: str, compact: bool = False) -> ModernButton:
        button = ModernButton("" if compact else label, "IconButton" if compact else "Swatch")
        button.setProperty("color_name", label)
        button.setAccessibleName(label)
        button.setToolTip(label)
        button.clicked.connect(lambda: self._pick_color(key))
        self._color_buttons[key] = button
        self._refresh_color_button(key)
        return button

    def _pick_color(self, key: str) -> None:
        color = QColorDialog.getColor(QColor(self._colors[key]), self, self._color_buttons[key].property("color_name"))
        if color.isValid():
            self._colors[key] = color.name().upper()
            self._refresh_color_button(key)
            self._emit()

    def _refresh_color_button(self, key: str) -> None:
        button = self._color_buttons[key]
        label = {
            "stroke_color": "Trazo", "gradient_start": "Inicio",
            "gradient_end": "Final", "glow_color": "Resplandor",
            "stroke2_color": "Trazo exterior", "shadow_color": "Sombra",
        }[key]
        button.setIcon(swatch_icon(self._colors[key]))
        if button.objectName() == "Swatch":
            button.setText(f"  {label}  {self._colors[key]}")

    def _slider_edited(self) -> None:
        for slider in self.sliders:
            slider.store()
        self._emit()

    def sync_sliders(self) -> None:
        for slider in self.sliders:
            slider.sync()

    def set_layer(self, index: int, style: dict, selected_count: int = 1) -> None:
        self._loading = True; self._layer_index = index
        normalized = TypographyManager.normalized(style)
        self.layer_label.setText(
            f"Editando {selected_count} capas" if selected_count > 1 else f"Editando capa {index + 1:02}"
        )
        self.layer_label.setVisible(selected_count > 1)
        self.stroke_enabled.setChecked(normalized["stroke_width"] > 0)
        self.stroke_width.setValue(max(1, normalized["stroke_width"] or 2))
        self.stroke2_enabled.setChecked(normalized["stroke2_enabled"])
        self.stroke2_width.setValue(normalized["stroke2_width"])
        self.gradient_enabled.setChecked(normalized["gradient_enabled"])
        self.gradient_angle.setValue(normalized["gradient_angle"])
        self.glow_enabled.setChecked(normalized["glow_enabled"])
        self.glow_radius.setValue(normalized["glow_radius"])
        self.glow_opacity.setValue(normalized["glow_opacity"])
        self.shadow_enabled.setChecked(normalized["shadow_enabled"])
        self.shadow_blur.setValue(normalized["shadow_blur"])
        self.shadow_x.setValue(normalized["shadow_offset_x"])
        self.shadow_y.setValue(normalized["shadow_offset_y"])
        self.shadow_opacity.setValue(normalized["shadow_opacity"])
        self.blend_mode.setCurrentIndex(max(0, self.blend_mode.findData(normalized["blend_mode"])))
        for key in self._colors:
            self._colors[key] = normalized[key]
            self._refresh_color_button(key)
        for control in (*self._controls, *self.sliders): control.setEnabled(True)
        self.sync_sliders()
        self._loading = False

    def clear_layer(self) -> None:
        self._layer_index = -1; self.layer_label.setText("Selecciona una capa de texto"); self.layer_label.show()
        for control in (*self._controls, *self.sliders): control.setEnabled(False)

    def values(self) -> dict:
        return {
            "stroke_width": self.stroke_width.value() if self.stroke_enabled.isChecked() else 0,
            "stroke_color": self._colors["stroke_color"],
            "stroke2_enabled": self.stroke2_enabled.isChecked(),
            "stroke2_width": self.stroke2_width.value(),
            "stroke2_color": self._colors["stroke2_color"],
            "gradient_enabled": self.gradient_enabled.isChecked(),
            "gradient_start": self._colors["gradient_start"],
            "gradient_end": self._colors["gradient_end"],
            "gradient_angle": self.gradient_angle.value(),
            "glow_enabled": self.glow_enabled.isChecked(),
            "glow_color": self._colors["glow_color"],
            "glow_radius": self.glow_radius.value(),
            "glow_opacity": self.glow_opacity.value(),
            "shadow_enabled": self.shadow_enabled.isChecked(),
            "shadow_color": self._colors["shadow_color"],
            "shadow_blur": self.shadow_blur.value(),
            "shadow_offset_x": self.shadow_x.value(),
            "shadow_offset_y": self.shadow_y.value(),
            "shadow_opacity": self.shadow_opacity.value(),
            "blend_mode": str(self.blend_mode.currentData() or "normal"),
        }

    def _emit(self, *_args) -> None:
        if not self._loading and self._layer_index >= 0:
            self.preset.blockSignals(True); self.preset.setCurrentText("Personalizado"); self.preset.blockSignals(False)
            self.effects_changed.emit(self.values())

    def set_presets(self, presets: dict[str, dict]) -> None:
        current = self.preset.currentText()
        self._presets = {name: TypographyManager.normalized(style) for name, style in presets.items()}
        self.preset.blockSignals(True); self.preset.clear(); self.preset.addItem("Personalizado")
        self.preset.addItems(self._presets)
        self.preset.setCurrentText(current if current in self._presets else "Personalizado")
        self.preset.blockSignals(False)

    def _preset_selected(self, name: str) -> None:
        if self._loading or name not in self._presets:
            return
        preset = self._presets[name]
        self.set_layer(max(0, self._layer_index), preset)
        self.preset.blockSignals(True); self.preset.setCurrentText(name); self.preset.blockSignals(False)
        self.preset_apply_requested.emit(name, dict(preset))

    def _save_preset(self) -> None:
        name = self.preset_name.text().strip()
        if name:
            self.preset_save_requested.emit(name)

    def _reset(self) -> None:
        if self._layer_index < 0: return
        self._loading = True
        self.stroke_enabled.setChecked(False); self.stroke_width.setValue(2)
        self.stroke2_enabled.setChecked(False); self.stroke2_width.setValue(6)
        self.gradient_enabled.setChecked(False); self.gradient_angle.setValue(90)
        self.glow_enabled.setChecked(False); self.glow_radius.setValue(10); self.glow_opacity.setValue(65)
        self.shadow_enabled.setChecked(False); self.shadow_blur.setValue(8)
        self.shadow_x.setValue(4); self.shadow_y.setValue(6); self.shadow_opacity.setValue(65)
        self.blend_mode.setCurrentIndex(0)
        self._colors.update({
            "stroke_color": "#FFFFFF", "gradient_start": "#FFFFFF",
            "gradient_end": "#00CFE8", "glow_color": "#00CFE8",
            "stroke2_color": "#111111", "shadow_color": "#000000",
        })
        for key in self._colors: self._refresh_color_button(key)
        self.sync_sliders()
        self._loading = False; self._emit()
