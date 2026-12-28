"""Entry point for DownMeni desktop GUI."""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from downmeni.ui.main_window import MainWindow
from downmeni.ui.theme import DARK_STYLESHEET


def _resolve_icon_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / "app_icon.ico"


def main() -> int:
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DownMeni.App.1")
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName("DownMeni")
    app.setStyleSheet(DARK_STYLESHEET)

    icon_path = _resolve_icon_path()
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
