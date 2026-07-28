"""Small custom-painted widgets. Everything here draws itself via QPainter in
paintEvent rather than relying on QGraphicsEffect -- effects on resizable
widgets were the root cause of a "content disappears on resize" bug fixed
earlier, so this module deliberately avoids that whole mechanism.
"""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget


class RingProgress(QWidget):
    """A small circular progress ring with a centered "done/total" label,
    e.g. included vs. total sections on the Review page."""

    def __init__(self, track_color, progress_color, text_color, parent=None):
        super().__init__(parent)
        self._track_color = track_color
        self._progress_color = progress_color
        self._text_color = text_color
        self._done = 0
        self._total = 0
        self.setFixedSize(84, 84)

    def set_value(self, done, total):
        self._done = max(0, done)
        self._total = max(0, total)
        self.update()

    def set_colors(self, track_color, progress_color, text_color):
        self._track_color = track_color
        self._progress_color = progress_color
        self._text_color = text_color
        self.update()

    def paintEvent(self, event):
        pen_width = 9
        rect = QRectF(
            pen_width / 2, pen_width / 2,
            self.width() - pen_width, self.height() - pen_width,
        )

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        track_pen = QPen(self._track_color, pen_width, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(track_pen)
        painter.drawArc(rect, 0, 360 * 16)

        ratio = (self._done / self._total) if self._total else 0.0
        if ratio > 0:
            progress_pen = QPen(self._progress_color, pen_width, Qt.SolidLine, Qt.RoundCap)
            painter.setPen(progress_pen)
            span = int(360 * 16 * min(ratio, 1.0))
            painter.drawArc(rect, 90 * 16, -span)

        painter.setPen(self._text_color)
        font = QFont()
        font.setBold(True)
        font.setPointSizeF(15)
        painter.setFont(font)
        painter.drawText(self.rect(), Qt.AlignCenter, f"{self._done}/{self._total}")
        painter.end()
