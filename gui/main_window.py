"""Main application shell: a tabbed window where each tab is an independent
Import -> Review -> Preview -> Export workspace (see gui/session_tab.py),
so multiple bulletins can be open and worked on concurrently.
"""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMainWindow,
    QMessageBox,
    QTabWidget,
    QToolButton,
)

from .presets import TemplatePresetStore
from .recent_files import RecentFilesStore
from .session_tab import SessionTabWidget
from .theme import apply_theme


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SlideSmith -- Bulletin to Slides")
        self.setAcceptDrops(True)

        screen = QApplication.primaryScreen()
        available = screen.availableGeometry() if screen else None
        target_w = min(1280, int(available.width() * 0.9)) if available else 1280
        target_h = min(800, int(available.height() * 0.9)) if available else 800
        self.resize(target_w, target_h)
        # A modest floor only -- every page's content now lives inside a
        # QScrollArea (see session_tab.py), so squeezing below a page's
        # natural content size scrolls instead of overlapping text.
        self.setMinimumSize(900, 560)

        self.preset_store = TemplatePresetStore()
        self.recent_files_store = RecentFilesStore()
        self._theme_mode = "light"

        self._build_shell()
        self._build_menu_bar()
        self._on_new_tab_clicked()
        self.statusBar().showMessage("Ready")

    # -- App shell ---------------------------------------------------------

    def _build_shell(self):
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self._on_tab_close_requested)
        self.tabs.currentChanged.connect(self._on_current_tab_changed)

        new_tab_button = QToolButton()
        new_tab_button.setText("+")
        new_tab_button.setToolTip("New tab (Ctrl+T)")
        new_tab_button.clicked.connect(self._on_new_tab_clicked)
        self.tabs.setCornerWidget(new_tab_button, Qt.TopRightCorner)

        self.setCentralWidget(self.tabs)

    def _build_menu_bar(self):
        menu_bar = self.menuBar()

        file_menu = menu_bar.addMenu("&File")

        new_tab_action = QAction("New Tab", self)
        new_tab_action.setShortcut(QKeySequence("Ctrl+T"))
        new_tab_action.triggered.connect(self._on_new_tab_clicked)
        file_menu.addAction(new_tab_action)

        close_tab_action = QAction("Close Tab", self)
        close_tab_action.setShortcut(QKeySequence("Ctrl+W"))
        close_tab_action.triggered.connect(lambda: self._on_tab_close_requested(self.tabs.currentIndex()))
        file_menu.addAction(close_tab_action)

        file_menu.addSeparator()

        open_pdf_action = QAction("Open Bulletin PDF...", self)
        open_pdf_action.setShortcut(QKeySequence("Ctrl+O"))
        open_pdf_action.triggered.connect(self._on_open_pdf_action)
        file_menu.addAction(open_pdf_action)

        open_template_action = QAction("Open Template...", self)
        open_template_action.setShortcut(QKeySequence("Ctrl+Shift+O"))
        open_template_action.triggered.connect(self._on_open_template_action)
        file_menu.addAction(open_template_action)

        self.recent_menu = file_menu.addMenu("Recent Bulletins")
        self.recent_menu.aboutToShow.connect(self._populate_recent_menu)

        file_menu.addSeparator()

        generate_action = QAction("Generate PowerPoint", self)
        generate_action.setShortcut(QKeySequence("Ctrl+G"))
        generate_action.triggered.connect(self._on_generate_action)
        file_menu.addAction(generate_action)

        file_menu.addSeparator()

        exit_action = QAction("Exit", self)
        exit_action.setShortcut(QKeySequence("Ctrl+Q"))
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        view_menu = menu_bar.addMenu("&View")
        self.theme_action = QAction("Dark Mode", self)
        self.theme_action.setCheckable(True)
        self.theme_action.triggered.connect(self._on_toggle_theme)
        view_menu.addAction(self.theme_action)

        help_menu = menu_bar.addMenu("&Help")
        about_action = QAction("About SlideSmith", self)
        about_action.triggered.connect(self._on_about)
        help_menu.addAction(about_action)

    def _populate_recent_menu(self):
        self.recent_menu.clear()
        recent = self.recent_files_store.load()
        if not recent:
            empty_action = QAction("(No recent bulletins)", self)
            empty_action.setEnabled(False)
            self.recent_menu.addAction(empty_action)
            return
        for path in recent:
            action = QAction(path, self)
            action.triggered.connect(lambda checked=False, p=path: self._load_pdf(p))
            self.recent_menu.addAction(action)

    def _on_about(self):
        QMessageBox.information(
            self,
            "About SlideSmith",
            "SlideSmith turns a bulletin PDF into a PowerPoint deck.\n"
            "Open multiple bulletins in separate tabs, edit sections, and export.",
        )

    # -- Tab management ------------------------------------------------

    def _on_new_tab_clicked(self):
        tab = SessionTabWidget(self.preset_store, self._theme_mode, parent=self)
        tab.titleChanged.connect(lambda text, tab=tab: self._on_tab_title_changed(tab, text))
        tab.presetsChanged.connect(self._on_presets_changed)
        index = self.tabs.addTab(tab, "Untitled")
        self.tabs.setCurrentIndex(index)
        return tab

    def _on_tab_title_changed(self, tab, text):
        index = self.tabs.indexOf(tab)
        if index >= 0:
            self.tabs.setTabText(index, text)
        self._dedupe_out_path(tab)

    def _on_presets_changed(self):
        for i in range(self.tabs.count()):
            self.tabs.widget(i).refresh_presets()

    def _on_current_tab_changed(self, _index):
        pass

    def _on_tab_close_requested(self, index):
        if index < 0 or index >= self.tabs.count():
            return
        tab = self.tabs.widget(index)
        if tab.session.is_busy():
            QMessageBox.warning(
                self, "Tab Busy", "This tab is still extracting or generating. Wait for it to finish before closing."
            )
            return
        if tab.session.is_dirty():
            resp = QMessageBox.question(self, "Close Tab", "Discard extracted/edited content in this tab?")
            if resp != QMessageBox.Yes:
                return
        self.tabs.removeTab(index)
        tab.deleteLater()
        if self.tabs.count() == 0:
            self._on_new_tab_clicked()

    def closeEvent(self, event):
        busy_tabs = [self.tabs.widget(i) for i in range(self.tabs.count()) if self.tabs.widget(i).session.is_busy()]
        if busy_tabs:
            QMessageBox.warning(
                self, "Busy", "One or more tabs are still extracting or generating. Wait for them to finish before closing SlideSmith."
            )
            event.ignore()
            return
        dirty_tabs = [self.tabs.widget(i) for i in range(self.tabs.count()) if self.tabs.widget(i).session.is_dirty()]
        if dirty_tabs:
            resp = QMessageBox.question(self, "Quit SlideSmith", "Discard unsaved extracted/edited content in all tabs?")
            if resp != QMessageBox.Yes:
                event.ignore()
                return
        event.accept()

    # -- Theme ---------------------------------------------------------

    def _on_toggle_theme(self):
        self._theme_mode = "dark" if self._theme_mode == "light" else "light"
        apply_theme(QApplication.instance(), mode=self._theme_mode)
        self.theme_action.setChecked(self._theme_mode == "dark")
        for i in range(self.tabs.count()):
            self.tabs.widget(i).update_theme_mode(self._theme_mode)

    # -- File opening (menu + drag-and-drop) ----------------------------

    def _target_tab_for(self, kind):
        """Return the tab to load a newly-opened file into: the current tab
        if its matching slot (pdf/template) is empty, otherwise a fresh tab
        -- mirrors clicking Browse in an empty Import page vs. needing a new
        document."""
        current = self.tabs.currentWidget()
        if current is not None:
            occupied = current.session.pdf_path if kind == "pdf" else current.session.template_path
            if not occupied:
                return current
        return self._on_new_tab_clicked()

    def _load_pdf(self, path):
        if not os.path.isfile(path):
            QMessageBox.warning(self, "Open Bulletin PDF", f"File not found: {path}")
            return
        tab = self._target_tab_for("pdf")
        tab.open_pdf(path)
        self.tabs.setCurrentWidget(tab)
        self.recent_files_store.add(path)

    def _load_template(self, path):
        tab = self._target_tab_for("template")
        tab.open_template(path)
        self.tabs.setCurrentWidget(tab)

    def _on_open_pdf_action(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select Bulletin PDF", "", "PDF Files (*.pdf)")
        if path:
            self._load_pdf(path)

    def _on_open_template_action(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select PowerPoint Template", "", "PowerPoint Files (*.pptx)")
        if path:
            self._load_template(path)

    def _on_generate_action(self):
        tab = self.tabs.currentWidget()
        if tab is not None:
            tab.trigger_generate()

    def _dedupe_out_path(self, tab):
        path = tab.current_out_path()
        if not path:
            return
        used = set()
        for i in range(self.tabs.count()):
            other = self.tabs.widget(i)
            if other is tab:
                continue
            other_path = other.current_out_path()
            if other_path:
                used.add(os.path.abspath(other_path))

        def _conflicts(candidate):
            return os.path.abspath(candidate) in used or os.path.isfile(candidate)

        if not _conflicts(path):
            return
        base, ext = os.path.splitext(path)
        n = 2
        candidate = f"{base} ({n}){ext}"
        while _conflicts(candidate):
            n += 1
            candidate = f"{base} ({n}){ext}"
        tab.set_out_path(candidate)

    # -- Drag and drop ---------------------------------------------------

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                path = url.toLocalFile()
                if path.lower().endswith((".pdf", ".pptx")):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(".pdf"):
                self._load_pdf(path)
            elif path.lower().endswith(".pptx"):
                self._load_template(path)
        event.acceptProposedAction()
