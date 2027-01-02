"""Save what the window shows: a picture, or the points in view as CSV."""

import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QFileDialog, QMainWindow

from ebx_studio.analysis.pieces import Axis
from ebx_studio.storage.history import RunSummary
from ebx_studio.ui.context import Context
from ebx_studio.ui.curves.selection import DrawnLine
from ebx_studio.ui.theme import Palette
from ebx_studio.ui.widgets import tell

_START = Path.home() / "Documents"
_MARGIN, _NAME_WIDTH, _NAME_HEIGHT = 16, 240, 20

HEADER = (
    *("curve", "run", "channel", "time", "elapsed_s", "step", "cycle"),
    *("current_a", "voltage_v", "charged_ah", "discharged_ah", "charged_wh", "discharged_wh"),
)


@dataclass(frozen=True)
class Points:
    """The lines from ``low`` to ``high`` on the horizontal axis."""

    lines: list[DrawnLine]
    runs: dict[int, RunSummary]  # by the ``id`` of their curve
    axis: Axis
    low: float
    high: float


def save_points(points: Points, target: Path) -> int:
    """Returns the number of rows. Ah and Wh are counted from the start of the run. The BOM
    lets Excel recognise UTF-8."""
    count = 0
    with target.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow((*HEADER[:1], "x_s" if points.axis is Axis.TIME else "x_ah", *HEADER[1:]))
        for line in points.lines:
            piece, curve, s = line.piece, line.piece.curve, line.piece.curve.samples
            run = points.runs[id(curve)]
            parts, at = curve.parts, 0
            inside = np.flatnonzero((piece.x >= points.low) & (piece.x <= points.high))
            for offset in inside.tolist():
                place = piece.first + offset
                while parts[at].last < place:
                    at += 1
                moment = datetime.fromtimestamp(s.start_s + s.seconds[place])
                writer.writerow(
                    (
                        *(line.name, round(float(piece.x[offset]), 4)),
                        *(run.file_name, run.channel + 1),
                        moment.isoformat(timespec="milliseconds"),
                        round(float(s.seconds[place]), 3),
                        curve.program.number(parts[at].step),
                        " > ".join(map(str, parts[at].cycle)),
                        *(round(float(s.current_a[place]), 4), round(float(s.voltage_v[place]), 4)),
                        *(round(float(total[place]), 6) for total in (
                            curve.charged_ah, curve.discharged_ah,
                            curve.charged_wh, curve.discharged_wh,
                        )),
                    )
                )  # fmt: skip
                count += 1
    return count


def with_names(picture: QPixmap, lines: list[DrawnLine], palette: Palette) -> QPixmap:
    """The names of what is compared below the charts: in the window the list beside them has
    these, but a picture is looked at on its own."""
    names = {line.group: line.color for line in lines if line.group}
    if not names:
        return picture
    ratio, size = picture.devicePixelRatio(), picture.deviceIndependentSize()
    columns = max(1, int((size.width() - 2 * _MARGIN) // _NAME_WIDTH))
    rows = -(-len(names) // columns)
    height = size.height() + rows * _NAME_HEIGHT + _MARGIN
    whole = QPixmap(round(size.width() * ratio), round(height * ratio))
    whole.setDevicePixelRatio(ratio)
    whole.fill(QColor(palette.surface))
    painter = QPainter(whole)
    painter.drawPixmap(QPointF(0, 0), picture)
    for number, (name, color) in enumerate(names.items()):
        left = _MARGIN + number % columns * _NAME_WIDTH
        top = size.height() + number // columns * _NAME_HEIGHT
        painter.fillRect(QRectF(left, top + 5, 10, 10), QColor(color))
        painter.setPen(QColor(palette.ink))
        box = QRectF(left + 16, top, _NAME_WIDTH - 24, _NAME_HEIGHT)
        text = painter.fontMetrics().elidedText(
            name, Qt.TextElideMode.ElideMiddle, int(box.width())
        )
        painter.drawText(box, Qt.AlignmentFlag.AlignVCenter, text)
    painter.end()
    return whole


class Saver:
    def __init__(self, context: Context, window: QMainWindow) -> None:
        self._context, self._window = context, window

    def picture(self, picture: QPixmap, lines: list[DrawnLine], name: str) -> None:
        t, target = self._context.texts, self._ask("picture", name, ".png")
        if target is None:
            return
        if with_names(picture, lines, self._context.palette).save(str(target)):
            self._window.statusBar().showMessage(t("curves.saved", path=target))
        else:
            tell(self._window, t, t("history.file_in_use", path=target), warning=True)

    def points(self, points: Points, name: str) -> None:
        t, target = self._context.texts, self._ask("csv", name, ".csv")
        if target is None:
            return

        def done(count: int) -> None:
            if self._window.isVisible():
                text = t("curves.saved_rows", n=count, path=target)
                self._window.statusBar().showMessage(text)

        def failed(error: Exception) -> None:
            in_use = isinstance(error, PermissionError)
            text = t("history.file_in_use", path=target) if in_use else f"{t('error')}: {error}"
            tell(self._window if self._window.isVisible() else None, t, text, warning=True)

        self._context.background.run(lambda: save_points(points, target), done, failed)

    def _ask(self, kind: str, name: str, ending: str) -> Path | None:
        chosen, _ = QFileDialog.getSaveFileName(
            self._window,
            self._context.texts(f"curves.save_{kind}"),
            str(_START / f"{name}{ending}"),
            f"{ending[1:].upper()} (*{ending})",
        )
        return Path(chosen) if chosen else None
