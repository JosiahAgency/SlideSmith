"""Review workspace for editing extracted bulletin sections."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from extract_and_review import Section

from .theme import tokens_for
from .widgets import RingProgress

STAT_HUES = {
    "total": "violet",
    "included": "teal",
    "skipped": "amber",
    "empty": "rose",
}

COL_INCLUDE = 0
COL_POS = 1
COL_NUMBER = 2
COL_TITLE = 3
COL_CHARS = 4
COL_FLAGS = 5
COLUMN_HEADERS = ["✓", "#", "Number", "Title", "Chars", "Flags"]


def _readonly_item(text):
    item = QTableWidgetItem(text)
    item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
    return item


class ReviewWidget(QWidget):
    sectionsChanged = Signal()
    currentSectionChanged = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.date_title = ""
        self.sections = []
        self._next_id = 1
        self._loading_detail = False
        self._build_ui()

    # -- UI construction -------------------------------------------------

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        heading_card = QFrame()
        heading_card.setObjectName("card")
        heading_layout = QVBoxLayout(heading_card)
        self.header_label = QLabel("Review Workspace")
        self.header_label.setObjectName("titleLG")
        heading_layout.addWidget(self.header_label)
        self.summary_label = QLabel("No sections loaded.")
        self.summary_label.setObjectName("muted")
        heading_layout.addWidget(self.summary_label)
        helper = QLabel("Curate slide content by including, reordering, merging, and editing sections.")
        helper.setObjectName("tinyMuted")
        helper.setWordWrap(True)
        heading_layout.addWidget(helper)
        layout.addWidget(heading_card)

        stats_row = QHBoxLayout()
        stats_row.setSpacing(12)

        self._theme_tokens = tokens_for("light")
        self.ring = RingProgress(
            QColor(self._theme_tokens["border"]),
            QColor(self._theme_tokens["hues"]["teal"]["ink"]),
            QColor(self._theme_tokens["fg_primary"]),
        )
        stats_row.addWidget(self.ring)

        self.total_value, total_tile = self._make_stat_tile("Total", STAT_HUES["total"])
        self.included_value, included_tile = self._make_stat_tile("Included", STAT_HUES["included"])
        self.skipped_value, skipped_tile = self._make_stat_tile("Skipped", STAT_HUES["skipped"])
        self.empty_value, empty_tile = self._make_stat_tile("Empty Body", STAT_HUES["empty"])
        for tile in (total_tile, included_tile, skipped_tile, empty_tile):
            stats_row.addWidget(tile, 1)
        layout.addLayout(stats_row)

        toolbar = QHBoxLayout()
        self.add_button = QPushButton("Add")
        self.add_button.setObjectName("ghostButton")
        self.delete_button = QPushButton("Delete")
        self.delete_button.setObjectName("ghostButton")
        self.move_up_button = QPushButton("Move Up")
        self.move_up_button.setObjectName("ghostButton")
        self.move_down_button = QPushButton("Move Down")
        self.move_down_button.setObjectName("ghostButton")
        self.merge_button = QPushButton("Merge Selected")
        self.merge_button.setObjectName("ghostButton")
        for button in (
            self.add_button,
            self.delete_button,
            self.move_up_button,
            self.move_down_button,
            self.merge_button,
        ):
            toolbar.addWidget(button)
        toolbar.addStretch(1)
        layout.addLayout(toolbar)

        self.add_button.clicked.connect(self._on_add)
        self.delete_button.clicked.connect(self._on_delete)
        self.move_up_button.clicked.connect(self._on_move_up)
        self.move_down_button.clicked.connect(self._on_move_down)
        self.merge_button.clicked.connect(self._on_merge)

        splitter = QSplitter(Qt.Horizontal)
        layout.addWidget(splitter, 1)

        self.table = QTableWidget(0, len(COLUMN_HEADERS))
        self.table.setHorizontalHeaderLabels(COLUMN_HEADERS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(COL_TITLE, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.itemChanged.connect(self._on_item_changed)
        splitter.addWidget(self.table)

        self.detail_box = QGroupBox("Section editor")
        detail_layout = QVBoxLayout(self.detail_box)

        self.info_label = QLabel()
        self.info_label.setObjectName("tinyMuted")
        detail_layout.addWidget(self.info_label)

        detail_layout.addWidget(QLabel("Title"))
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Section title")
        self.title_edit.editingFinished.connect(self._on_title_edited)
        detail_layout.addWidget(self.title_edit)

        detail_layout.addWidget(QLabel("Body"))
        self.body_edit = QPlainTextEdit()
        self.body_edit.setPlaceholderText("Section content that will be used for the slide body.")
        self.body_edit.textChanged.connect(self._on_body_edited)
        detail_layout.addWidget(self.body_edit, 1)

        row = QHBoxLayout()
        self.toggle_include_button = QPushButton("Toggle Include")
        self.toggle_include_button.setObjectName("accentButton")
        self.toggle_include_button.clicked.connect(self._on_toggle_include)
        row.addWidget(self.toggle_include_button)
        row.addStretch(1)
        detail_layout.addLayout(row)

        splitter.addWidget(self.detail_box)
        splitter.setSizes([740, 500])
        splitter.setChildrenCollapsible(False)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        self.table.setMinimumWidth(360)
        self.detail_box.setMinimumWidth(320)
        self.title_edit.setMinimumWidth(240)
        self.body_edit.setMinimumHeight(120)
        self.detail_box.setEnabled(False)

    def _make_stat_tile(self, label_text, hue):
        tile = QFrame()
        tile.setObjectName("statTile")
        tile.setProperty("hue", hue)
        tile_layout = QVBoxLayout(tile)
        value_label = QLabel("0")
        value_label.setObjectName("statNumber")
        tile_layout.addWidget(value_label)
        caption = QLabel(label_text)
        caption.setObjectName("statLabel")
        tile_layout.addWidget(caption)
        return value_label, tile

    def update_theme(self, tokens):
        """Re-color the progress ring for the new theme -- its colors are
        baked QColor values (not QSS), so they must be refreshed explicitly
        when the app's light/dark mode is toggled."""
        self._theme_tokens = tokens
        self.ring.set_colors(
            QColor(tokens["border"]),
            QColor(tokens["hues"]["teal"]["ink"]),
            QColor(tokens["fg_primary"]),
        )

    # -- Loading and public API -----------------------------------------

    def load(self, date_title, sections):
        self.date_title = date_title
        self.sections = sections
        self._next_id = max((s.id for s in sections), default=0) + 1
        self.header_label.setText(f"Review Workspace — {date_title}")
        self._refresh_table()
        if self.sections:
            self.table.selectRow(0)
        self.sectionsChanged.emit()

    def clear(self):
        self.date_title = ""
        self.sections = []
        self.table.clearSelection()
        self._refresh_table()
        self.header_label.setText("Review Workspace")
        self.detail_box.setEnabled(False)
        self.title_edit.clear()
        self.body_edit.clear()
        self.info_label.setText("")
        self.sectionsChanged.emit()
        self.currentSectionChanged.emit(None)

    def get_included_sections(self):
        return [s for s in self.sections if s.include]

    def get_current_section(self):
        row = self.table.currentRow()
        if row < 0 or row >= len(self.sections):
            return None
        return self.sections[row]

    # -- Rendering -------------------------------------------------------

    def _flags_for(self, section):
        flags = []
        if not section.body.strip():
            flags.append("EMPTY")
        if not section.include:
            flags.append("SKIPPED")
        return " ".join(flags)

    def _style_flags_item(self, item, section):
        """Color the flags text instead of leaving it plain -- danger for an
        empty body, warning for skipped, bold in both cases. A real pill
        shape would need a custom item delegate; this is the pragmatic
        equivalent within a plain QTableWidgetItem."""
        hues = self._theme_tokens["hues"]
        if not section.body.strip():
            color = hues["rose"]["ink"]
        elif not section.include:
            color = hues["amber"]["ink"]
        else:
            item.setData(Qt.ForegroundRole, None)
            return
        item.setForeground(QColor(color))
        font = item.font()
        font.setBold(True)
        item.setFont(font)

    def _refresh_table(self):
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.sections))
        for row, section in enumerate(self.sections):
            include_item = QTableWidgetItem()
            include_item.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            include_item.setCheckState(Qt.Checked if section.include else Qt.Unchecked)
            self.table.setItem(row, COL_INCLUDE, include_item)
            self.table.setItem(row, COL_POS, _readonly_item(str(row + 1)))
            self.table.setItem(row, COL_NUMBER, _readonly_item(section.number))
            self.table.setItem(row, COL_TITLE, _readonly_item(section.title))
            self.table.setItem(row, COL_CHARS, _readonly_item(str(len(section.body))))
            flags_item = _readonly_item(self._flags_for(section))
            self._style_flags_item(flags_item, section)
            self.table.setItem(row, COL_FLAGS, flags_item)
        self.table.blockSignals(False)
        self._refresh_summary()

    def _refresh_row(self, row):
        section = self.sections[row]
        self.table.item(row, COL_TITLE).setText(section.title)
        self.table.item(row, COL_CHARS).setText(str(len(section.body)))
        flags_item = self.table.item(row, COL_FLAGS)
        flags_item.setText(self._flags_for(section))
        self._style_flags_item(flags_item, section)
        self._refresh_summary()

    def _refresh_summary(self):
        total = len(self.sections)
        included = sum(1 for s in self.sections if s.include)
        skipped = total - included
        empty = sum(1 for s in self.sections if not s.body.strip())
        self.summary_label.setText(
            f"{total} section(s) | {included} included | {skipped} skipped | {empty} with empty body"
        )
        self.total_value.setText(str(total))
        self.included_value.setText(str(included))
        self.skipped_value.setText(str(skipped))
        self.empty_value.setText(str(empty))
        self.ring.set_value(included, total)

    def _select_row_clamped(self, row):
        if not self.sections:
            self.detail_box.setEnabled(False)
            self.currentSectionChanged.emit(None)
            return
        row = max(0, min(row, len(self.sections) - 1))
        self.table.selectRow(row)

    # -- Selection/detail sync ------------------------------------------

    def _on_selection_changed(self):
        row = self.table.currentRow()
        self._loading_detail = True
        try:
            if row < 0 or row >= len(self.sections):
                self.title_edit.clear()
                self.body_edit.clear()
                self.info_label.setText("")
                self.detail_box.setEnabled(False)
                self.currentSectionChanged.emit(None)
                return

            self.detail_box.setEnabled(True)
            section = self.sections[row]
            self.title_edit.setText(section.title)
            self.body_edit.setPlainText(section.body)
            self.info_label.setText(
                f"id={section.id} | number={section.number or '(none)'} | source={section.source}"
            )
            self.currentSectionChanged.emit(section)
        finally:
            self._loading_detail = False

    def _notify_changed(self):
        self.sectionsChanged.emit()
        current = self.get_current_section()
        self.currentSectionChanged.emit(current)

    def _on_title_edited(self):
        if self._loading_detail:
            return
        row = self.table.currentRow()
        if row < 0:
            return
        self.sections[row].title = self.title_edit.text()
        self._refresh_row(row)
        self._notify_changed()

    def _on_body_edited(self):
        if self._loading_detail:
            return
        row = self.table.currentRow()
        if row < 0:
            return
        self.sections[row].body = self.body_edit.toPlainText()
        self._refresh_row(row)
        self._notify_changed()

    def _on_item_changed(self, item):
        if item.column() != COL_INCLUDE:
            return
        row = item.row()
        self.sections[row].include = item.checkState() == Qt.Checked
        self._refresh_row(row)
        self._notify_changed()

    # -- Actions ---------------------------------------------------------

    def _on_toggle_include(self):
        row = self.table.currentRow()
        if row < 0:
            return
        section = self.sections[row]
        section.include = not section.include
        self.table.blockSignals(True)
        self.table.item(row, COL_INCLUDE).setCheckState(Qt.Checked if section.include else Qt.Unchecked)
        self.table.blockSignals(False)
        self._refresh_row(row)
        self._notify_changed()

    def _on_add(self):
        section = Section(id=self._next_id, number="", title="New Section", body="", source="manual")
        self._next_id += 1
        self.sections.append(section)
        self._refresh_table()
        row = len(self.sections) - 1
        self.table.selectRow(row)
        self.title_edit.setFocus()
        self.title_edit.selectAll()
        self._notify_changed()

    def _on_delete(self):
        row = self.table.currentRow()
        if row < 0:
            return
        section = self.sections[row]
        resp = QMessageBox.question(
            self,
            "Delete Entry",
            f"Delete entry {row + 1} ({section.title!r})?",
        )
        if resp != QMessageBox.Yes:
            return
        self.sections.pop(row)
        self._refresh_table()
        self._select_row_clamped(row)
        self._notify_changed()

    def _on_move_up(self):
        row = self.table.currentRow()
        if row <= 0:
            return
        self.sections[row - 1], self.sections[row] = self.sections[row], self.sections[row - 1]
        self._refresh_table()
        self.table.selectRow(row - 1)
        self._notify_changed()

    def _on_move_down(self):
        row = self.table.currentRow()
        if row < 0 or row >= len(self.sections) - 1:
            return
        self.sections[row + 1], self.sections[row] = self.sections[row], self.sections[row + 1]
        self._refresh_table()
        self.table.selectRow(row + 1)
        self._notify_changed()

    def _on_merge(self):
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        if len(rows) != 2:
            QMessageBox.warning(self, "Merge", "Select exactly two entries to merge.")
            return
        n, m = rows
        target = self.sections[n]
        other = self.sections[m]
        target.title = f"{target.title} / {other.title}"
        target.body = "\n\n".join(text for text in (target.body, other.body) if text.strip())
        self.sections.pop(m)
        self._refresh_table()
        self.table.selectRow(n)
        self._notify_changed()
