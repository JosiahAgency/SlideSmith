"""In-app live preview for included slide sections."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)


class PreviewWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._sections = []
        self._build_ui()

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setSpacing(14)

        list_card = QFrame()
        list_card.setObjectName("card")
        list_layout = QVBoxLayout(list_card)
        list_title = QLabel("Included slides")
        list_title.setObjectName("titleLG")
        list_layout.addWidget(list_title)
        list_hint = QLabel("Only included sections appear here.")
        list_hint.setObjectName("tinyMuted")
        list_layout.addWidget(list_hint)
        self.section_list = QListWidget()
        self.section_list.currentRowChanged.connect(self._render_current)
        list_layout.addWidget(self.section_list, 1)
        list_card.setMinimumWidth(260)
        layout.addWidget(list_card, 2)

        preview_card = QFrame()
        preview_card.setObjectName("card")
        preview_layout = QVBoxLayout(preview_card)

        hero = QLabel("Live Slide Preview")
        hero.setObjectName("titleLG")
        preview_layout.addWidget(hero)

        self.meta_label = QLabel("No section selected")
        self.meta_label.setObjectName("tinyMuted")
        preview_layout.addWidget(self.meta_label)

        self.title_label = QLabel("(No title)")
        self.title_label.setObjectName("titleLG")
        self.title_label.setWordWrap(True)
        preview_layout.addWidget(self.title_label)

        self.body = QPlainTextEdit()
        self.body.setReadOnly(True)
        self.body.setPlaceholderText("Section body preview")
        self.body.setMinimumHeight(160)
        preview_layout.addWidget(self.body, 1)

        footer = QLabel("Preview is an in-app approximation of final slide text composition.")
        footer.setWordWrap(True)
        footer.setObjectName("tinyMuted")
        preview_layout.addWidget(footer)
        preview_card.setMinimumWidth(360)
        layout.addWidget(preview_card, 3)

    def set_sections(self, sections):
        self._sections = list(sections)
        self.section_list.blockSignals(True)
        self.section_list.clear()
        for section in self._sections:
            prefix = f"{section.number} " if section.number else ""
            label = f"{prefix}{section.title}".strip() or "(untitled)"
            self.section_list.addItem(QListWidgetItem(label))
        self.section_list.blockSignals(False)
        if self._sections:
            self.section_list.setCurrentRow(0)
            self._render_current(0)
        else:
            self._render_empty()

    def select_matching_section(self, section):
        if section is None:
            return
        for row, item in enumerate(self._sections):
            if item.id == section.id:
                self.section_list.setCurrentRow(row)
                return

    def _render_current(self, row):
        if row < 0 or row >= len(self._sections):
            self._render_empty()
            return
        section = self._sections[row]
        number = f"{section.number} " if section.number else ""
        self.title_label.setText(f"{number}{section.title}".strip() or "(untitled)")
        self.meta_label.setText(
            f"id={section.id} | source={section.source} | chars={len(section.body)}"
        )
        self.body.setPlainText(section.body.strip() or "(empty body)")

    def _render_empty(self):
        self.meta_label.setText("No included sections")
        self.title_label.setText("(No title)")
        self.body.setPlainText(
            "Include at least one section in Review to see a live preview here."
        )
