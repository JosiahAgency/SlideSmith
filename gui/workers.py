"""Background QObject workers so PDF extraction and PPTX generation never
block the Qt main thread. Each worker only calls a pure function from
extract_and_review.py / run_automate.py and emits a signal -- it never
touches a QWidget directly."""
from PySide6.QtCore import QObject, Signal

from extract_and_review import extract_sections
from run_automate import TemplateShapeError, generate_pptx


class ExtractWorker(QObject):
    finished = Signal(str, object)  # date_title, list[Section]
    error = Signal(str)

    def run(self, pdf_path):
        try:
            date_title, sections = extract_sections(pdf_path)
        except ValueError as e:
            self.error.emit(str(e))
            return
        except Exception as e:
            self.error.emit(f"Unexpected error reading PDF: {e}")
            return
        self.finished.emit(date_title, sections)


class GenerateWorker(QObject):
    finished = Signal(str)  # out_path
    error = Signal(str)

    def run(self, template_path, sections, date_title, out_path, options=None):
        try:
            result = generate_pptx(template_path, sections, date_title, out_path, options=options)
        except TemplateShapeError as e:
            self.error.emit(str(e))
            return
        except Exception as e:
            self.error.emit(f"Unexpected error generating PPTX: {e}")
            return
        self.finished.emit(result)
