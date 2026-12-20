#!/usr/bin/env python3
"""Launch the PyQt6 desktop pet companion."""

from __future__ import annotations

import sys
import traceback

from PyQt6.QtCore import QSettings, Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QApplication

from petapp.controller import APP_DIR, PetController
from petapp.theme import apply_theme
from petapp.widgets import alert


def main() -> int:
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setOrganizationName("MochiPet")
    app.setApplicationName("DesktopPet")
    app.setApplicationDisplayName("Desktop Pet")
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app)

    try:
        controller = PetController(app, QSettings(), APP_DIR)
    except Exception as exc:  # noqa: BLE001 - surface launch failures to the user
        traceback.print_exc()
        alert(None, "Desktop Pet", str(exc), critical=True)
        return 1

    controller.start()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
