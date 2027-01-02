"""Start EBX Studio."""

import argparse
import logging
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from ebx_studio.app.crash_log import record_crashes

DEFAULT_FOLDER = Path.home() / "EBX-Studio-Data"


def main() -> int:
    parser = argparse.ArgumentParser(prog="ebx_studio")
    parser.add_argument("--data", type=Path, default=DEFAULT_FOLDER, help="where data is kept")
    folder: Path = parser.parse_args().data
    folder.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(threadName)s %(name)s: %(message)s",
        handlers=[
            RotatingFileHandler(
                folder / "app.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
            )
        ],
    )
    record_crashes(folder)
    # An error in the window must not end the tests that are running.
    sys.excepthook = lambda *error: logging.getLogger("ui").error("unhandled", exc_info=error)

    # Without a console, an error that ends a thread would leave no trace.
    threading.excepthook = lambda error: logging.getLogger("thread").error(
        "%s ended", error.thread, exc_info=(error.exc_type, error.exc_value, error.exc_traceback)
    )

    from PySide6.QtWidgets import QApplication

    from ebx_studio.ui.application import run

    return run(QApplication(sys.argv[:1]), folder)


if __name__ == "__main__":
    sys.exit(main())
