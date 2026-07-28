"""One tab's worth of the app: the Import/Review/Preview/Export workspace
for a single document. MainWindow hosts N of these inside a QTabWidget so
multiple bulletins can be worked on concurrently, each with its own
BulletinSession (and therefore its own independent extract/generate
background threads).
"""
import os
from datetime import datetime

from PySide6.QtCore import QSize, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from run_automate import default_out_path

from .preview_widget import PreviewWidget
from .review_widget import ReviewWidget
from .session import STAGE_EXPORT, STAGE_IMPORT, STAGE_PREVIEW, STAGE_REVIEW, BulletinSession
from .template_options_widget import TemplateOptionsWidget
from .theme import render_icon_badge, tokens_for
from .utils import reveal_in_file_manager, show_modal_on_gui_thread

STAGE_HUES = {
    STAGE_IMPORT: "blue",
    STAGE_REVIEW: "violet",
    STAGE_PREVIEW: "teal",
    STAGE_EXPORT: "amber",
}

NAV_ITEMS = [
    (STAGE_IMPORT, "📥", "Import"),
    (STAGE_REVIEW, "📝", "Review"),
    (STAGE_PREVIEW, "👁️", "Preview"),
    (STAGE_EXPORT, "🚀", "Export"),
]


def _greeting():
    hour = datetime.now().hour
    if hour < 12:
        part = "morning"
    elif hour < 18:
        part = "afternoon"
    else:
        part = "evening"
    return f"Good {part}! Let's get this week's bulletin ready."


class SessionTabWidget(QWidget):
    titleChanged = Signal(str)
    presetsChanged = Signal()

    def __init__(self, preset_store, theme_mode="light", parent=None):
        super().__init__(parent)
        self.preset_store = preset_store
        self._theme_mode = theme_mode
        self.session = BulletinSession(self)

        self._build_ui()
        self._wire_nav()
        self._wire_session_signals()
        self._load_template_presets()
        self._set_stage(STAGE_IMPORT)
        self._update_control_states()
        self._set_status("Ready")

    # -- App shell (per tab) ----------------------------------------------

    def _build_ui(self):
        root_layout = QHBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(14)

        self.side_nav = QFrame()
        self.side_nav.setObjectName("sideNav")
        self.side_nav.setFixedWidth(220)
        nav_layout = QVBoxLayout(self.side_nav)
        nav_layout.setContentsMargins(14, 14, 14, 14)
        nav_layout.setSpacing(10)

        self._nav_buttons = {}
        for stage, emoji, label in NAV_ITEMS:
            button = self._make_nav_button(label)
            self._nav_buttons[stage] = (button, emoji)
            nav_layout.addWidget(button)
        self.nav_import, _ = self._nav_buttons[STAGE_IMPORT]
        self.nav_review, _ = self._nav_buttons[STAGE_REVIEW]
        self.nav_preview, _ = self._nav_buttons[STAGE_PREVIEW]
        self.nav_export, _ = self._nav_buttons[STAGE_EXPORT]
        self._refresh_nav_icons()
        nav_layout.addStretch(1)

        tip = QLabel("Jump between stages any time -- nothing is locked.")
        tip.setWordWrap(True)
        tip.setObjectName("tinyMuted")
        nav_layout.addWidget(tip)

        content_wrap = QVBoxLayout()
        content_wrap.setSpacing(12)
        self.top_bar = self._build_top_bar()
        self.page_stack = QStackedWidget()
        self.status_bar = self._build_status_bar()
        content_wrap.addWidget(self.top_bar)
        content_wrap.addWidget(self.page_stack, 1)
        content_wrap.addWidget(self.status_bar)

        self.import_page = self._build_import_page()
        self.review_page = self._build_review_page()
        self.preview_page = self._build_preview_page()
        self.export_page = self._build_export_page()
        self.page_stack.addWidget(self.import_page)
        self.page_stack.addWidget(self.review_page)
        self.page_stack.addWidget(self.preview_page)
        self.page_stack.addWidget(self.export_page)

        root_layout.addWidget(self.side_nav)
        root_layout.addLayout(content_wrap, 1)

    def _refresh_nav_icons(self):
        tokens = tokens_for(self._theme_mode)
        for stage, (button, emoji) in self._nav_buttons.items():
            icon = render_icon_badge(emoji, tokens, STAGE_HUES[stage])
            button.setIcon(icon)
            button.setIconSize(QSize(22, 22))

    def update_theme_mode(self, mode):
        self._theme_mode = mode
        self._refresh_nav_icons()
        self.review_widget.update_theme(tokens_for(mode))
        self.template_options_widget.update_theme(tokens_for(mode))

    def _build_top_bar(self):
        frame = QFrame()
        frame.setObjectName("topBar")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(14, 10, 14, 10)
        self.stage_badge = QLabel("Stage")
        self.stage_badge.setObjectName("stageBadge")
        self.stage_title = QLabel()
        self.stage_title.setObjectName("titleLG")
        self.stage_subtitle = QLabel()
        self.stage_subtitle.setObjectName("muted")
        layout.addWidget(self.stage_badge)
        layout.addSpacing(8)
        layout.addWidget(self.stage_title)
        layout.addStretch(1)
        layout.addWidget(self.stage_subtitle)
        return frame

    def _build_status_bar(self):
        frame = QFrame()
        frame.setObjectName("statusBar")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(12, 8, 12, 8)
        self.status_label = QLabel()
        self.status_label.setObjectName("muted")
        self.status_progress = QProgressBar()
        self.status_progress.setRange(0, 0)
        self.status_progress.setFixedWidth(180)
        self.status_progress.hide()
        layout.addWidget(self.status_label, 1)
        layout.addWidget(self.status_progress)
        return frame

    def _make_nav_button(self, text):
        button = QPushButton(text)
        button.setObjectName("navButton")
        button.setProperty("active", False)
        return button

    def _wire_nav(self):
        # Free navigation: every stage is reachable at any time, regardless
        # of whether extraction has run yet -- pages simply render empty
        # until there's data.
        self.nav_import.clicked.connect(lambda: self._set_stage(STAGE_IMPORT))
        self.nav_review.clicked.connect(lambda: self._set_stage(STAGE_REVIEW))
        self.nav_preview.clicked.connect(lambda: self._set_stage(STAGE_PREVIEW))
        self.nav_export.clicked.connect(lambda: self._set_stage(STAGE_EXPORT))

    def _wire_session_signals(self):
        self.session.extractFinished.connect(self._on_extract_finished)
        self.session.extractFailed.connect(self._on_extract_error)
        self.session.generateFinished.connect(self._on_generate_finished)
        self.session.generateFailed.connect(self._on_generate_error)

    # -- Import page -----------------------------------------------------

    def _build_import_page(self):
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        page_layout.addWidget(scroll)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(12)
        scroll.setWidget(content)

        intro = QFrame()
        intro.setObjectName("card")
        intro_layout = QVBoxLayout(intro)
        greeting = QLabel(_greeting())
        greeting.setObjectName("greeting")
        intro_layout.addWidget(greeting)
        title = QLabel("Import source files")
        title.setObjectName("titleXL")
        intro_layout.addWidget(title)
        desc = QLabel(
            "Select a bulletin PDF and a PowerPoint template. "
            "Then extract announcement sections for editing."
        )
        desc.setWordWrap(True)
        desc.setObjectName("muted")
        intro_layout.addWidget(desc)
        helper = QLabel("Tip: save frequently-used template paths as presets for one-click reuse.")
        helper.setWordWrap(True)
        helper.setObjectName("tinyMuted")
        intro_layout.addWidget(helper)
        layout.addWidget(intro)

        controls = QFrame()
        controls.setObjectName("card")
        form = QVBoxLayout(controls)
        form.setSpacing(10)

        pdf_row = QHBoxLayout()
        self.pdf_display = QLineEdit()
        self.pdf_display.setReadOnly(True)
        self.pdf_display.setPlaceholderText("No PDF selected")
        self.pdf_display.setMinimumWidth(220)
        pdf_browse = QPushButton("Browse PDF")
        pdf_browse.setObjectName("ghostButton")
        pdf_browse.clicked.connect(self._browse_pdf)
        pdf_row.addWidget(QLabel("Bulletin PDF:"))
        pdf_row.addWidget(self.pdf_display, 1)
        pdf_row.addWidget(pdf_browse)
        form.addLayout(pdf_row)

        template_row = QHBoxLayout()
        self.template_display = QLineEdit()
        self.template_display.setReadOnly(True)
        self.template_display.setPlaceholderText("No template selected")
        self.template_display.setMinimumWidth(220)
        template_browse = QPushButton("Browse Template")
        template_browse.setObjectName("ghostButton")
        template_browse.clicked.connect(self._browse_template)
        template_row.addWidget(QLabel("PowerPoint Template:"))
        template_row.addWidget(self.template_display, 1)
        template_row.addWidget(template_browse)
        form.addLayout(template_row)

        presets_row = QHBoxLayout()
        presets_row.addWidget(QLabel("Template Presets:"))
        self.preset_combo = QComboBox()
        self.preset_combo.setMinimumContentsLength(45)
        presets_row.addWidget(self.preset_combo, 1)
        self.use_preset_button = QPushButton("Use")
        self.use_preset_button.setObjectName("ghostButton")
        self.use_preset_button.clicked.connect(self._on_use_preset_clicked)
        self.save_preset_button = QPushButton("Save Current")
        self.save_preset_button.setObjectName("ghostButton")
        self.save_preset_button.clicked.connect(self._on_save_preset_clicked)
        self.remove_preset_button = QPushButton("Remove")
        self.remove_preset_button.setObjectName("ghostButton")
        self.remove_preset_button.clicked.connect(self._on_remove_preset_clicked)
        presets_row.addWidget(self.use_preset_button)
        presets_row.addWidget(self.save_preset_button)
        presets_row.addWidget(self.remove_preset_button)
        form.addLayout(presets_row)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.extract_button = QPushButton("Extract Sections")
        self.extract_button.setObjectName("accentButton")
        self.extract_button.clicked.connect(self._on_extract_clicked)
        buttons.addWidget(self.extract_button)
        form.addLayout(buttons)
        layout.addWidget(controls)

        self.template_options_widget = TemplateOptionsWidget()
        layout.addWidget(self.template_options_widget)

        layout.addStretch(1)
        return page

    def open_pdf(self, path):
        self.session.pdf_path = path
        self.pdf_display.setText(path)
        if not self.session.date_title:
            self.titleChanged.emit(os.path.splitext(os.path.basename(path))[0])
        self._update_input_actions()

    def open_template(self, path):
        self._set_template_path(path)

    def _browse_pdf(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select Bulletin PDF", "", "PDF Files (*.pdf)")
        if path:
            self.open_pdf(path)

    def _browse_template(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select PowerPoint Template", "", "PowerPoint Files (*.pptx)")
        if path:
            self._set_template_path(path)

    def _set_template_path(self, path):
        self.session.template_path = path
        self.template_display.setText(path)
        try:
            self.template_options_widget.load_template(path)
        except Exception as e:
            QMessageBox.warning(self, "Template", f"Could not read template: {e}")
        self._update_input_actions()
        self._update_export_summary()

    def _load_template_presets(self, selected_path=None):
        presets = self.preset_store.load()
        self.preset_combo.clear()
        self.preset_combo.addItem("Select a saved template preset")
        for preset in presets:
            self.preset_combo.addItem(preset)
        if selected_path:
            index = self.preset_combo.findText(selected_path)
            self.preset_combo.setCurrentIndex(index if index >= 0 else 0)
        self.remove_preset_button.setEnabled(len(presets) > 0)

    def refresh_presets(self):
        """Called by MainWindow after any tab changes the shared preset
        store, so every open tab's combo box stays in sync."""
        self._load_template_presets()

    def _on_use_preset_clicked(self):
        path = self.preset_combo.currentText().strip()
        if not path or path == "Select a saved template preset":
            QMessageBox.warning(self, "Preset", "Select a saved template preset first.")
            return
        if not path.lower().endswith(".pptx"):
            QMessageBox.warning(self, "Preset", "Preset path is not a .pptx file.")
            return
        if not os.path.isfile(path):
            QMessageBox.warning(self, "Preset", f"Preset path not found: {path}")
            return
        self._set_template_path(path)
        self._set_status("Applied template preset path.")

    def _on_save_preset_clicked(self):
        if not self.session.template_path:
            QMessageBox.warning(self, "Preset", "Choose a template path first, then save it as a preset.")
            return
        self.preset_store.add(self.session.template_path)
        self._load_template_presets(selected_path=self.session.template_path)
        self._set_status("Saved current template preset.")
        self.presetsChanged.emit()

    def _on_remove_preset_clicked(self):
        path = self.preset_combo.currentText().strip()
        if not path or path == "Select a saved template preset":
            QMessageBox.warning(self, "Preset", "Select a preset to remove.")
            return
        self.preset_store.remove(path)
        self._load_template_presets()
        self._set_status("Removed template preset.")
        self.presetsChanged.emit()

    def _update_input_actions(self):
        busy = self.session.is_busy()
        self.extract_button.setEnabled(bool(self.session.pdf_path) and bool(self.session.template_path) and not busy)
        self.save_preset_button.setEnabled(bool(self.session.template_path) and not busy)
        self.use_preset_button.setEnabled(not busy)
        self.remove_preset_button.setEnabled(self.preset_combo.count() > 1 and not busy)

    # -- Review page -----------------------------------------------------

    def _build_review_page(self):
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        page_layout.addWidget(scroll)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(10)
        scroll.setWidget(content)

        self.review_widget = ReviewWidget()
        self.review_widget.sectionsChanged.connect(self._on_review_sections_changed)
        self.review_widget.currentSectionChanged.connect(self._on_review_current_section_changed)
        layout.addWidget(self.review_widget, 1)

        footer = QHBoxLayout()
        back_button = QPushButton("Back to Import")
        back_button.setObjectName("ghostButton")
        back_button.clicked.connect(lambda: self._set_stage(STAGE_IMPORT))
        footer.addWidget(back_button)
        self.clear_tab_button = QPushButton("Clear This Tab")
        self.clear_tab_button.setObjectName("ghostButton")
        self.clear_tab_button.clicked.connect(self._on_clear_tab)
        footer.addWidget(self.clear_tab_button)
        footer.addStretch(1)
        self.to_preview_button = QPushButton("Go to Preview")
        self.to_preview_button.setObjectName("accentButton")
        self.to_preview_button.clicked.connect(self._go_preview)
        footer.addWidget(self.to_preview_button)
        layout.addLayout(footer)
        return page

    def _on_clear_tab(self):
        if self.session.is_busy():
            QMessageBox.warning(
                self, "Tab Busy", "Wait for the current extraction/generation to finish before clearing this tab."
            )
            return
        if self.session.is_dirty():
            resp = QMessageBox.question(
                self, "Clear This Tab", "Discard the current PDF/template selection and extracted content?"
            )
            if resp != QMessageBox.Yes:
                return
        self._reset_state()

    def _reset_state(self):
        self.session.reset()
        self.review_widget.clear()
        self.preview_widget.set_sections([])
        self.pdf_display.clear()
        self.template_display.clear()
        self.out_path_edit.clear()
        self.template_options_widget.setEnabled(False)
        self._update_control_states()
        self._update_export_summary()
        self._set_stage(STAGE_IMPORT)
        self._set_status("Tab cleared.")
        self.titleChanged.emit("Untitled")

    def _on_review_sections_changed(self):
        self._refresh_preview(select_current=True)
        self._update_export_summary()
        self._update_control_states()

    def _on_review_current_section_changed(self, section):
        self.preview_widget.select_matching_section(section)

    # -- Preview page ----------------------------------------------------

    def _build_preview_page(self):
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        page_layout.addWidget(scroll)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(12)
        scroll.setWidget(content)

        self.preview_widget = PreviewWidget()
        layout.addWidget(self.preview_widget, 1)

        nav = QHBoxLayout()
        back_button = QPushButton("Back to Review")
        back_button.setObjectName("ghostButton")
        back_button.clicked.connect(lambda: self._set_stage(STAGE_REVIEW))
        nav.addWidget(back_button)
        nav.addStretch(1)
        self.to_export_button = QPushButton("Go to Export")
        self.to_export_button.setObjectName("accentButton")
        self.to_export_button.clicked.connect(lambda: self._set_stage(STAGE_EXPORT))
        nav.addWidget(self.to_export_button)
        layout.addLayout(nav)
        return page

    def _go_preview(self):
        self._refresh_preview(select_current=True)
        self._set_stage(STAGE_PREVIEW)

    def _refresh_preview(self, select_current=False):
        included = self.review_widget.get_included_sections()
        self.preview_widget.set_sections(included)
        if select_current:
            self.preview_widget.select_matching_section(self.review_widget.get_current_section())

    # -- Export page -----------------------------------------------------

    def _build_export_page(self):
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        page_layout.addWidget(scroll)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(12)
        scroll.setWidget(content)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        title = QLabel("Export PowerPoint")
        title.setObjectName("titleLG")
        card_layout.addWidget(title)

        self.export_summary = QLabel("No extracted data loaded.")
        self.export_summary.setObjectName("muted")
        self.export_summary.setWordWrap(True)
        card_layout.addWidget(self.export_summary)

        out_row = QHBoxLayout()
        out_row.addWidget(QLabel("Output file:"))
        self.out_path_edit = QLineEdit()
        self.out_path_edit.setPlaceholderText("Choose where to save the generated PPTX")
        self.out_path_edit.setMinimumWidth(220)
        out_row.addWidget(self.out_path_edit, 1)
        browse = QPushButton("Browse")
        browse.setObjectName("ghostButton")
        browse.clicked.connect(self._browse_out_path)
        out_row.addWidget(browse)
        card_layout.addLayout(out_row)

        actions = QHBoxLayout()
        back_button = QPushButton("Back to Preview")
        back_button.setObjectName("ghostButton")
        back_button.clicked.connect(lambda: self._set_stage(STAGE_PREVIEW))
        actions.addWidget(back_button)
        actions.addStretch(1)
        self.generate_button = QPushButton("Generate PowerPoint")
        self.generate_button.setObjectName("accentButton")
        self.generate_button.clicked.connect(self._on_generate_clicked)
        actions.addWidget(self.generate_button)
        card_layout.addLayout(actions)

        layout.addWidget(card)
        layout.addStretch(1)
        return page

    def current_out_path(self):
        return self.out_path_edit.text().strip()

    def set_out_path(self, path):
        self.out_path_edit.setText(path)

    def _browse_out_path(self):
        base = self.review_widget.date_title or "Announcements"
        default_path = self.out_path_edit.text().strip() or default_out_path(base)
        out_path, _ = QFileDialog.getSaveFileName(
            self, "Save PowerPoint As", default_path, "PowerPoint Files (*.pptx)"
        )
        if out_path:
            self.out_path_edit.setText(out_path)

    def _update_export_summary(self):
        included = self.review_widget.get_included_sections()
        total = len(self.review_widget.sections)
        self.export_summary.setText(
            f"Ready to generate with {len(included)} included section(s) out of {total} total."
        )
        self.generate_button.setEnabled(
            bool(included) and bool(self.session.template_path) and not self.session.is_busy()
        )

    # -- Stage management ------------------------------------------------

    def _set_stage(self, stage):
        self.session.stage = stage
        stage_to_index = {
            STAGE_IMPORT: 0,
            STAGE_REVIEW: 1,
            STAGE_PREVIEW: 2,
            STAGE_EXPORT: 3,
        }
        self.page_stack.setCurrentIndex(stage_to_index[stage])

        for key, button in (
            (STAGE_IMPORT, self.nav_import),
            (STAGE_REVIEW, self.nav_review),
            (STAGE_PREVIEW, self.nav_preview),
            (STAGE_EXPORT, self.nav_export),
        ):
            button.setProperty("active", key == stage)
            button.style().unpolish(button)
            button.style().polish(button)

        self.stage_badge.setProperty("hue", STAGE_HUES[stage])
        self.stage_badge.style().unpolish(self.stage_badge)
        self.stage_badge.style().polish(self.stage_badge)

        if stage == STAGE_IMPORT:
            self.stage_badge.setText("01")
            self.stage_title.setText("Import")
            self.stage_subtitle.setText("Select source PDF and template")
        elif stage == STAGE_REVIEW:
            self.stage_badge.setText("02")
            self.stage_title.setText("Review")
            self.stage_subtitle.setText(self.review_widget.date_title or "Edit extracted entries")
        elif stage == STAGE_PREVIEW:
            self.stage_badge.setText("03")
            self.stage_title.setText("Preview")
            self.stage_subtitle.setText("Live text preview for included slide content")
        else:
            self.stage_badge.setText("04")
            self.stage_title.setText("Export")
            self.stage_subtitle.setText("Generate your final PowerPoint deck")

    def _set_status(self, message, busy=False):
        self.status_label.setText(message)
        self.status_progress.setVisible(busy)

    def _update_control_states(self):
        self._update_input_actions()
        self._update_export_summary()

    # -- Extraction orchestration ---------------------------------------

    def _on_extract_clicked(self):
        self.session.start_extract()
        self._update_control_states()
        self._set_status("Extracting sections from PDF...", busy=True)

    def _on_extract_finished(self, date_title, sections):
        self.review_widget.load(date_title, sections)
        self.out_path_edit.setText(default_out_path(date_title))
        self._refresh_preview(select_current=True)
        self._update_control_states()
        self._set_status(f"Extracted {len(sections)} section(s).")
        self._set_stage(STAGE_REVIEW)
        self.titleChanged.emit(date_title)

    def _on_extract_error(self, message):
        self._update_control_states()
        self._set_status("Extraction failed.")
        QMessageBox.critical(self, "Extraction Failed", message)

    # -- Generation orchestration ---------------------------------------

    def _on_generate_clicked(self):
        sections = self.review_widget.get_included_sections()
        out_path = self.out_path_edit.text().strip()
        if not out_path:
            self._browse_out_path()
            out_path = self.out_path_edit.text().strip()
            if not out_path:
                return
        if not out_path.lower().endswith(".pptx"):
            out_path += ".pptx"
            self.out_path_edit.setText(out_path)

        if not self.template_options_widget.has_resolved_background():
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle("No Background Image Found")
            box.setText(
                "No background image was found on the template's title/reference "
                "slides. Choose one, or continue without a background."
            )
            choose_button = box.addButton("Choose Image...", QMessageBox.ActionRole)
            skip_button = box.addButton("Continue Without Background", QMessageBox.ActionRole)
            box.addButton(QMessageBox.Cancel)
            box.exec()
            clicked = box.clickedButton()
            if clicked is choose_button:
                self.template_options_widget.prompt_background_file()
            elif clicked is skip_button:
                self.template_options_widget.set_skip_background(True)
            else:
                return
            if not self.template_options_widget.has_resolved_background():
                return

        options = self.template_options_widget.build_options()

        self.session.start_generate(sections, out_path, options)
        self._update_control_states()
        self._set_status("Generating PowerPoint...", busy=True)

    def _on_generate_finished(self, out_path):
        count = self.session.pending_generate_count()
        self._update_control_states()
        self._set_status(f"Generated {out_path}.")

        def _show():
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Information)
            box.setWindowTitle("Success")
            box.setText(f"Generated {out_path} ({count} content slide(s) + 1 title slide).")
            reveal_button = box.addButton("Reveal in Folder", QMessageBox.ActionRole)
            box.addButton(QMessageBox.Ok)
            box.exec()
            if box.clickedButton() is reveal_button:
                reveal_in_file_manager(out_path)

        show_modal_on_gui_thread(_show)

    def _on_generate_error(self, message):
        self._update_control_states()
        self._set_status("Generation failed.")
        QMessageBox.critical(self, "Generation Failed", message)

    # -- Tab lifecycle -----------------------------------------------------

    def tab_label(self):
        return self.session.date_title or "Untitled"

    def trigger_generate(self):
        if self.generate_button.isEnabled():
            self._on_generate_clicked()
