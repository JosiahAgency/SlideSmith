"""Per-document state and background worker orchestration, decoupled from
any widget. Each open tab owns one BulletinSession, and each session owns
its own extract/generate QThread pair, so N documents can run extraction
or generation concurrently without sharing mutable state.
"""
from PySide6.QtCore import QObject, QThread, Signal

from .workers import ExtractWorker, GenerateWorker

STAGE_IMPORT = "import"
STAGE_REVIEW = "review"
STAGE_PREVIEW = "preview"
STAGE_EXPORT = "export"


class BulletinSession(QObject):
    extractFinished = Signal(str, object)  # date_title, sections
    extractFailed = Signal(str)
    generateFinished = Signal(str)  # out_path
    generateFailed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pdf_path = None
        self.template_path = None
        self.date_title = ""
        self.sections = []
        self.out_path = ""
        self.stage = STAGE_IMPORT
        self.extract_running = False
        self.generate_running = False
        self._extract_thread = None
        self._extract_worker = None
        self._gen_thread = None
        self._gen_worker = None
        self._pending_generate_count = 0

    def is_busy(self):
        return self.extract_running or self.generate_running

    def is_dirty(self):
        return bool(self.pdf_path) or bool(self.sections)

    def pending_generate_count(self):
        return self._pending_generate_count

    # -- Extraction -------------------------------------------------------

    def start_extract(self):
        self.extract_running = True
        self._extract_thread = QThread()
        self._extract_worker = ExtractWorker()
        self._extract_worker.moveToThread(self._extract_thread)
        self._extract_thread.started.connect(lambda: self._extract_worker.run(self.pdf_path))
        self._extract_worker.finished.connect(self._on_extract_worker_finished)
        self._extract_worker.error.connect(self._on_extract_worker_error)
        self._extract_worker.finished.connect(self._extract_thread.quit)
        self._extract_worker.error.connect(self._extract_thread.quit)
        self._extract_thread.finished.connect(self._extract_thread.deleteLater)
        self._extract_thread.start()

    def _on_extract_worker_finished(self, date_title, sections):
        self.extract_running = False
        self.date_title = date_title
        self.sections = sections
        self.extractFinished.emit(date_title, sections)

    def _on_extract_worker_error(self, message):
        self.extract_running = False
        self.extractFailed.emit(message)

    # -- Generation ---------------------------------------------------------

    def start_generate(self, sections, out_path, options):
        self.generate_running = True
        self.out_path = out_path
        self._pending_generate_count = len(sections)
        self._gen_thread = QThread()
        self._gen_worker = GenerateWorker()
        self._gen_worker.moveToThread(self._gen_thread)
        self._gen_thread.started.connect(
            lambda: self._gen_worker.run(
                self.template_path, sections, self.date_title, out_path, options=options
            )
        )
        self._gen_worker.finished.connect(self._on_generate_worker_finished)
        self._gen_worker.error.connect(self._on_generate_worker_error)
        self._gen_worker.finished.connect(self._gen_thread.quit)
        self._gen_worker.error.connect(self._gen_thread.quit)
        self._gen_thread.finished.connect(self._gen_thread.deleteLater)
        self._gen_thread.start()

    def _on_generate_worker_finished(self, out_path):
        self.generate_running = False
        self.generateFinished.emit(out_path)

    def _on_generate_worker_error(self, message):
        self.generate_running = False
        self.generateFailed.emit(message)

    def reset(self):
        self.pdf_path = None
        self.template_path = None
        self.date_title = ""
        self.sections = []
        self.out_path = ""
        self.stage = STAGE_IMPORT
