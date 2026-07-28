"""Template inspection & override controls: title/reference slide pickers,
background resolution status, and per-role (title/body) font overrides.

Kept deck-wide (not per-section) and free of any thumbnail rendering --
slide previews are the detected title/body text only.
"""
from PySide6.QtGui import QColor
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFontComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from pptx import Presentation

from run_automate import FontStyle, GenerationOptions, describe_template, resolve_background

from .theme import tokens_for

CARD_HUES = {
    "slides": "blue",
    "background": "amber",
    "font": "violet",
}


class _FontStyleRow(QWidget):
    """Family / size / color override controls for one text role (title or
    body). Leaving everything unset means "use the template's own
    formatting" -- exactly today's default behavior."""

    changed = Signal()

    def __init__(self, label, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel(label))

        self.font_combo = QFontComboBox()
        self.font_combo.setEditable(True)
        self.font_combo.setCurrentText("")
        self.font_combo.lineEdit().setPlaceholderText("Template default")
        self.font_combo.currentTextChanged.connect(lambda _: self.changed.emit())
        layout.addWidget(self.font_combo, 1)

        self.size_check = QCheckBox("Size")
        self.size_check.toggled.connect(self._on_size_toggled)
        layout.addWidget(self.size_check)

        self.size_spin = QDoubleSpinBox()
        self.size_spin.setRange(6, 400)
        self.size_spin.setValue(44)
        self.size_spin.setEnabled(False)
        self.size_spin.valueChanged.connect(lambda _: self.changed.emit())
        layout.addWidget(self.size_spin)

        self.color_button = QPushButton("Color...")
        self.color_button.setObjectName("ghostButton")
        self.color_button.clicked.connect(self._pick_color)
        layout.addWidget(self.color_button)

        self.reset_button = QPushButton("Reset")
        self.reset_button.setObjectName("ghostButton")
        self.reset_button.clicked.connect(self.reset)
        layout.addWidget(self.reset_button)

        self._color_rgb = None

    def _on_size_toggled(self, checked):
        self.size_spin.setEnabled(checked)
        self.changed.emit()

    def _pick_color(self):
        initial = QColor(*self._color_rgb) if self._color_rgb else QColor("white")
        color = QColorDialog.getColor(initial, self, "Choose font color")
        if color.isValid():
            self._color_rgb = (color.red(), color.green(), color.blue())
            self.color_button.setStyleSheet(f"background-color: {color.name()};")
            self.changed.emit()

    def reset(self):
        self.font_combo.setCurrentText("")
        self.size_check.setChecked(False)
        self._color_rgb = None
        self.color_button.setStyleSheet("")
        self.changed.emit()

    def build_font_style(self):
        family = self.font_combo.currentText().strip() or None
        size_pt = self.size_spin.value() if self.size_check.isChecked() else None
        if family is None and size_pt is None and self._color_rgb is None:
            return None
        return FontStyle(family=family, size_pt=size_pt, color_rgb=self._color_rgb)


class TemplateOptionsWidget(QWidget):
    """Auto-detects the title/content-reference slides and background image
    in a chosen template, and lets the user override any of it."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._prs = None
        self._info = None
        self._skip_background = False
        self._background_override_path = None
        self._build_ui()
        self.update_theme(tokens_for("light"))
        self.setEnabled(False)

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(15)

        slides_card = QFrame()
        slides_card.setObjectName("card")
        slides_layout = QVBoxLayout(slides_card)
        self.slides_title = QLabel("Slide selection")
        self.slides_title.setObjectName("titleLG")
        slides_layout.addWidget(self.slides_title)
        hint = QLabel(
            "Auto-detected from the template. Override the slide number if the "
            "wrong slide was picked -- useful for large decks that mix several "
            "kinds of content."
        )
        hint.setWordWrap(True)
        hint.setObjectName("tinyMuted")
        slides_layout.addWidget(hint)

        self.title_spin, self.title_preview, self.title_auto_label = self._build_slide_row(
            slides_layout, "Title slide:"
        )
        self.title_spin.valueChanged.connect(self._on_title_slide_changed)

        self.reference_spin, self.reference_preview, self.reference_auto_label = self._build_slide_row(
            slides_layout, "Reference slide:"
        )
        self.reference_spin.valueChanged.connect(self._on_reference_slide_changed)
        layout.addWidget(slides_card)

        bg_card = QFrame()
        bg_card.setObjectName("card")
        bg_layout = QVBoxLayout(bg_card)
        self.bg_title = QLabel("Background image")
        self.bg_title.setObjectName("titleLG")
        bg_layout.addWidget(self.bg_title)
        self.bg_status_label = QLabel("No template loaded")
        self.bg_status_label.setObjectName("muted")
        self.bg_status_label.setWordWrap(True)
        bg_layout.addWidget(self.bg_status_label)

        bg_row = QHBoxLayout()
        self.choose_bg_button = QPushButton("Choose Background Image...")
        self.choose_bg_button.setObjectName("ghostButton")
        self.choose_bg_button.clicked.connect(self.prompt_background_file)
        bg_row.addWidget(self.choose_bg_button)
        self.skip_bg_check = QCheckBox("Proceed without a background image")
        self.skip_bg_check.toggled.connect(self._on_skip_background_toggled)
        bg_row.addWidget(self.skip_bg_check)
        bg_row.addStretch(1)
        bg_layout.addLayout(bg_row)
        layout.addWidget(bg_card)

        font_card = QFrame()
        font_card.setObjectName("card")
        font_layout = QVBoxLayout(font_card)
        self.font_title = QLabel("Font overrides")
        self.font_title.setObjectName("titleLG")
        font_layout.addWidget(self.font_title)
        font_hint = QLabel("Leave blank to use the template's own font, size, and color.")
        font_hint.setWordWrap(True)
        font_hint.setObjectName("tinyMuted")
        font_layout.addWidget(font_hint)

        self.title_font_row = _FontStyleRow("Title text:")
        font_layout.addWidget(self.title_font_row)
        self.body_font_row = _FontStyleRow("Body text:")
        font_layout.addWidget(self.body_font_row)
        layout.addWidget(font_card)

        layout.addStretch(1)

    def update_theme(self, tokens):
        """Recolor the three card titles for the given theme -- these are
        plain inline colors (not QSS class selectors), so they need
        refreshing explicitly when the app's light/dark mode is toggled."""
        self.slides_title.setStyleSheet(f"color: {tokens['hues'][CARD_HUES['slides']]['ink']};")
        self.bg_title.setStyleSheet(f"color: {tokens['hues'][CARD_HUES['background']]['ink']};")
        self.font_title.setStyleSheet(f"color: {tokens['hues'][CARD_HUES['font']]['ink']};")

    def _build_slide_row(self, parent_layout, label_text):
        row = QHBoxLayout()
        row.addWidget(QLabel(label_text))
        spin = QSpinBox()
        spin.setMinimum(1)
        spin.setMaximum(1)
        row.addWidget(spin)
        auto_label = QLabel("")
        auto_label.setObjectName("tinyMuted")
        row.addWidget(auto_label)
        row.addStretch(1)
        parent_layout.addLayout(row)
        preview = QPlainTextEdit()
        preview.setReadOnly(True)
        preview.setMaximumHeight(70)
        parent_layout.addWidget(preview)
        return spin, preview, auto_label

    # -- public API -------------------------------------------------------

    def load_template(self, template_path):
        prs = Presentation(template_path)
        info = describe_template(template_path)
        self._prs = prs
        self._info = info
        self._background_override_path = None
        self._skip_background = False
        self.skip_bg_check.setChecked(False)

        slide_count = info["slide_count"]
        auto_title = info["auto_title_index"]
        auto_ref = info["auto_reference_index"]

        for spin in (self.title_spin, self.reference_spin):
            spin.blockSignals(True)
            spin.setMaximum(max(slide_count, 1))
            spin.blockSignals(False)

        self.title_spin.setValue((auto_title if auto_title is not None else 0) + 1)
        self.reference_spin.setValue((auto_ref if auto_ref is not None else 0) + 1)
        self.title_auto_label.setText(
            "(auto-detected)" if auto_title is not None else "(not found -- pick manually)"
        )
        self.reference_auto_label.setText(
            "(auto-detected)" if auto_ref is not None else "(not found -- pick manually)"
        )

        self._render_slide_preview(self.title_spin, self.title_preview)
        self._render_slide_preview(self.reference_spin, self.reference_preview)
        self._refresh_background_status()
        self.setEnabled(True)
        self.changed.emit()

    def build_options(self):
        return GenerationOptions(
            title_slide_index=self.title_spin.value() - 1,
            reference_slide_index=self.reference_spin.value() - 1,
            background_image_path=self._background_override_path,
            skip_background=self._skip_background,
            title_font=self.title_font_row.build_font_style(),
            body_font=self.body_font_row.build_font_style(),
        )

    def has_resolved_background(self):
        if self._skip_background or self._background_override_path:
            return True
        return self._current_background() is not None

    def prompt_background_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Background Image", "", "Image Files (*.png *.jpg *.jpeg *.bmp)"
        )
        if path:
            self._background_override_path = path
            self.skip_bg_check.setChecked(False)
            self._skip_background = False
            self._refresh_background_status()
            self.changed.emit()

    def set_skip_background(self, skip):
        self.skip_bg_check.setChecked(skip)

    # -- internals ----------------------------------------------------------

    def _on_title_slide_changed(self, _value):
        self._render_slide_preview(self.title_spin, self.title_preview)
        self.title_auto_label.setText("(manual override)")
        self._refresh_background_status()
        self.changed.emit()

    def _on_reference_slide_changed(self, _value):
        self._render_slide_preview(self.reference_spin, self.reference_preview)
        self.reference_auto_label.setText("(manual override)")
        self._refresh_background_status()
        self.changed.emit()

    def _on_skip_background_toggled(self, checked):
        self._skip_background = checked
        if checked:
            self._background_override_path = None
        self._refresh_background_status()
        self.changed.emit()

    def _render_slide_preview(self, spin, preview_widget):
        if not self._info:
            return
        idx = spin.value() - 1
        slides = self._info["slides"]
        if not (0 <= idx < len(slides)):
            preview_widget.setPlainText("")
            return
        slide_info = slides[idx]
        title = slide_info["title_text"] or "(no title text found)"
        body = slide_info["body_text"] or ""
        text = title if not body else f"{title}\n---\n{body}"
        preview_widget.setPlainText(text)

    def _current_background(self):
        if self._prs is None:
            return None
        title_idx = self.title_spin.value() - 1
        ref_idx = self.reference_spin.value() - 1
        slide_count = len(self._prs.slides)
        if not (0 <= title_idx < slide_count) or not (0 <= ref_idx < slide_count):
            return None
        title_slide = self._prs.slides[title_idx]
        ref_slide = self._prs.slides[ref_idx]
        return resolve_background(title_slide, ref_slide)

    def _refresh_background_status(self):
        if self._skip_background:
            self.bg_status_label.setText("Proceeding without a background image.")
            return
        if self._background_override_path:
            self.bg_status_label.setText(
                f"Using custom background image: {self._background_override_path}"
            )
            return
        bg = self._current_background()
        if bg is not None:
            self.bg_status_label.setText("Background image detected on the template.")
        else:
            self.bg_status_label.setText(
                "No background image found on the selected slides. Choose one, or "
                "proceed without a background."
            )
