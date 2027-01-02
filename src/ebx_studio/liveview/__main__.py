"""Start the live view: python -m ebx_studio.liveview --data FOLDER"""

import argparse
import sys
from pathlib import Path

from PySide6.QtCore import QLocale
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from ebx_studio.__main__ import DEFAULT_FOLDER
from ebx_studio.liveview.overview import OverviewWindow
from ebx_studio.storage.settings import SettingsStore
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.icon import app_icon
from ebx_studio.ui.theme import DARK, LIGHT, TEXT_FONT, style_sheet


def main() -> int:
    parser = argparse.ArgumentParser(prog="ebx_studio.liveview")
    parser.add_argument("--data", type=Path, default=DEFAULT_FOLDER, help="where the app saves")
    folder: Path = parser.parse_args().data
    look = SettingsStore(folder / "settings.json").current
    palette = DARK if look.dark else LIGHT
    QLocale.setDefault(QLocale.c())
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setWindowIcon(app_icon())
    app.setFont(QFont(TEXT_FONT, 9))
    app.setStyleSheet(style_sheet(palette))
    window = OverviewWindow(folder, Texts(look.language), palette)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
