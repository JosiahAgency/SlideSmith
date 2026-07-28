"""Desktop GUI entry point.

Usage:
    python gui_app.py
"""
import sys

from PySide6.QtWidgets import QApplication

from gui.main_window import MainWindow
from gui.theme import apply_theme, load_fonts


def main():
    app = QApplication(sys.argv)
    load_fonts()
    apply_theme(app, mode="light")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
