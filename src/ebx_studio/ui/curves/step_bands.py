"""A pale background behind each step. Only what is in view is painted."""

from dataclasses import dataclass

import pyqtgraph as pg
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget


@dataclass(frozen=True)
class Band:
    start: float
    end: float
    color: QColor


class StepBands(pg.GraphicsObject):
    def __init__(self) -> None:
        super().__init__()
        self._bands: list[Band] = []
        self.setZValue(-100)

    def show_bands(self, bands: list[Band]) -> None:
        self._bands = bands
        self.update()

    def boundingRect(self) -> QRectF:  # noqa: N802
        view = self.getViewBox()
        return QRectF() if view is None else view.viewRect()

    def viewTransformChanged(self) -> None:  # noqa: N802
        self.prepareGeometryChange()
        super().viewTransformChanged()
        self.update()

    def paint(
        self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget | None = None
    ) -> None:
        area = self.boundingRect()
        for band in self._bands:
            left, right = max(band.start, area.left()), min(band.end, area.right())
            if left < right:
                painter.fillRect(QRectF(left, area.top(), right - left, area.height()), band.color)
