"""The window that shows all channels at once while tests run."""

import time
from functools import partial
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QMainWindow,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ebx_studio.app.events import LinkState
from ebx_studio.app.live_feed import TesterNow
from ebx_studio.liveview.channel_tile import ChannelTile
from ebx_studio.liveview.overview_reader import Key, Overview, look_at_all
from ebx_studio.liveview.test_status import TestLine, TestState
from ebx_studio.liveview.window import LOOK_EVERY_MS, LiveWindow
from ebx_studio.ui.background import Background
from ebx_studio.ui.describe import duration
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.theme import Palette
from ebx_studio.ui.widgets import button, clear, label, panel, row

CHANNELS = 8
COLUMNS = 4
SILENT_S = 4.0  # a tester is read twice a second; the slowest honest gap was about 1.3 s

_MARKS = {
    TestState.WAITING: "☐",
    TestState.RUNNING: "▶",
    TestState.PASSED: "☑",
    TestState.FAILED: "✗",
}


class OverviewWindow(QMainWindow):
    def __init__(self, folder: Path, t: Texts, palette: Palette) -> None:
        super().__init__()
        self._folder = folder
        self._t = t
        self._palette = palette
        self._seen = Overview()
        self._looking = False
        self._tiles: dict[Key, ChannelTile] = {}
        self._links = {}
        self._names: tuple[str, ...] = ()
        self._tests: tuple[TestLine, ...] | None = None
        self._details: list[LiveWindow] = []
        self._background = Background(self._failed)
        self.setWindowTitle(f"EBX Studio – {t('live.all')}")
        self.resize(1500, 860)

        self._warning = label("", "problem", wrap=True)
        self._watchdog = label("", "muted", wrap=True)
        self._testers = QVBoxLayout()
        self._testers.setSpacing(12)
        content, area = QWidget(), QScrollArea()
        content.setLayout(self._testers)
        area.setWidgetResizable(True)
        area.setWidget(content)
        lines, inner = QWidget(), QScrollArea()
        self._lines = QVBoxLayout(lines)
        self._lines.setContentsMargins(0, 0, 0, 0)
        inner.setWidgetResizable(True)
        inner.setWidget(lines)
        side = QVBoxLayout()
        side.addWidget(label(t("live.tests"), "section"))
        side.addWidget(inner)
        self._side = panel(side)
        self._side.setFixedWidth(270)
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(area, 1)
        body.addWidget(self._side)
        page = QWidget()
        page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(10)
        latest = button(t("live.latest"), lambda: self._open(None))
        layout.addLayout(row(label(t("live.all"), "title"), None, latest))
        layout.addWidget(self._warning)
        layout.addWidget(self._watchdog)
        layout.addLayout(body, 1)
        self.setCentralWidget(page)
        self._show(self._seen)

        self._timer = QTimer(self, interval=LOOK_EVERY_MS)
        self._timer.timeout.connect(self._look)
        self._timer.start()
        self._look()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self._timer.stop()
        super().closeEvent(event)

    def _look(self) -> None:
        if self._looking or self.isMinimized():
            return
        self._looking = True
        self._background.run(partial(look_at_all, self._folder, self._seen), self._looked)

    def _looked(self, found: Overview) -> None:
        self._looking = False
        self._seen = found
        self._show(found)

    def _failed(self, error: Exception) -> None:
        self._looking = False  # the app may be replacing the file just now
        self._show(self._seen)
        if self._seen.now is None:
            self._warn(self._t("live.unread", error=error))

    def _open(self, run_id: int | None) -> None:
        window = LiveWindow(self._folder, self._t, self._palette, run_id)
        self._details = [it for it in self._details if it.isVisible()]
        self._details.append(window)
        window.show()

    # Showing

    def _show(self, seen: Overview) -> None:
        t, now = self._t, seen.now
        problems = []
        if now is None:
            problems.append(t("live.no_app", folder=self._folder))
        elif not now.open:
            problems.append(t("live.closed"))
        testers = now.testers if now else ()
        names = tuple(tester.name for tester in testers)
        if names != self._names:
            self._build(testers)
        silent = False
        for tester in testers:
            quiet_s = _quiet_s(tester)
            silent = silent or quiet_s > 0
            if quiet_s:
                problems.append(t("live.silent", name=tester.name, time=duration(round(quiet_s))))
            self._links[tester.name].setText(
                f"{tester.port}  ·  {t(f'link.{tester.link or "none"}')}"
            )
            contact = tester.link == LinkState.CONNECTED.value and not quiet_s
            for channel in range(CHANNELS):
                key = tester.name, channel
                self._tiles[key].show_channel(
                    tester.channels.get(channel), seen.runs.get(key), contact
                )
        self._warn("\n".join(problems))
        self._watchdog.setText(t("live.watchdog", line=seen.watchdog))
        self._watchdog.setVisible(silent and bool(seen.watchdog))
        self._show_tests(seen.tests)

    def _build(self, testers: tuple[TesterNow, ...]) -> None:
        self._names = tuple(tester.name for tester in testers)
        clear(self._testers)
        self._tiles.clear()
        self._links.clear()
        for tester in testers:
            self._links[tester.name] = link = label("", "muted")
            self._testers.addLayout(row(label(tester.name, "section"), link, None))
            grid = QGridLayout()
            grid.setSpacing(12)
            for column in range(COLUMNS):
                grid.setColumnStretch(column, 1)
            for channel in range(CHANNELS):
                tile = ChannelTile(self._t, self._palette, channel)
                tile.opened.connect(self._open)
                self._tiles[tester.name, channel] = tile
                grid.addWidget(tile, channel // COLUMNS, channel % COLUMNS)
            self._testers.addLayout(grid, 1)
        if not testers:
            self._testers.addStretch()

    def _show_tests(self, tests: tuple[TestLine, ...]) -> None:
        if tests == self._tests:
            return
        self._tests = tests
        self._side.setVisible(bool(tests))
        clear(self._lines)
        for test in tests:
            runs = test.state is TestState.RUNNING
            self._lines.addWidget(
                label(f"{_MARKS[test.state]}  {test.name}", "section" if runs else "")
            )
            if test.text:
                failed = test.state is TestState.FAILED
                self._lines.addWidget(label(test.text, "problem" if failed else "muted", wrap=True))
        self._lines.addStretch()

    def _warn(self, text: str) -> None:
        self._warning.setText(text)
        self._warning.setVisible(bool(text))


def _quiet_s(tester: TesterNow) -> float:
    """How long a connected tester has not been read; 0 if all is well."""
    if tester.link != LinkState.CONNECTED.value or not tester.channels:
        return 0.0
    quiet_s = time.time() - max(channel.at for channel in tester.channels.values())
    return quiet_s if quiet_s > SILENT_S else 0.0
