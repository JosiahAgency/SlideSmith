"""Small GUI-only helpers with no business logic."""
import os
import subprocess
import sys

from PySide6.QtCore import QMetaObject, QObject, Qt, QThread, Slot
from PySide6.QtWidgets import QApplication


def show_modal_on_gui_thread(builder):
    """Run `builder()` (which must construct and .exec()/.show() a dialog) on
    the main GUI thread, even if called from a background thread. A dialog
    built off the main thread paints but never receives input, since only
    the main thread pumps QApplication's event loop -- this guards against
    that class of bug regardless of how the caller's signal was connected."""
    app = QApplication.instance()
    if app is None or QThread.currentThread() is app.thread():
        builder()
        return
    receiver = _BuilderInvoker(builder)
    QMetaObject.invokeMethod(receiver, "invoke", Qt.QueuedConnection)


class _BuilderInvoker(QObject):
    def __init__(self, builder):
        app = QApplication.instance()
        super().__init__(app)
        self._builder = builder

    @Slot()
    def invoke(self):
        self._builder()
        self.deleteLater()


def reveal_in_file_manager(path):
    """Best-effort: open the OS file manager pointed at `path`. Convenience
    only -- never raises, since a failure here shouldn't block the user
    from knowing their file was generated successfully."""
    path = os.path.abspath(path)
    try:
        if sys.platform == "win32":
            subprocess.run(["explorer", "/select,", path])
        elif sys.platform == "darwin":
            subprocess.run(["open", "-R", path])
        else:
            subprocess.run(["xdg-open", os.path.dirname(path)])
    except Exception:
        pass
