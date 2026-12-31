"""The surface under the channel cards: a click or a drag selects, a double click
opens a card."""

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QRubberBand, QWidget


class SelectionArea(QWidget):
    """The cards pass their mouse events on to here, so a drag may start on one."""

    clicked = Signal(QPoint, bool)  # where, and whether Ctrl is held
    double_clicked = Signal(QPoint)
    swept = Signal(QRect, bool)

    def __init__(self) -> None:
        super().__init__()
        self._start: QPoint | None = None
        self._band = QRubberBand(QRubberBand.Shape.Rectangle, self)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() is Qt.MouseButton.LeftButton:
            self._start = event.position().toPoint()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() is Qt.MouseButton.LeftButton:
            self.double_clicked.emit(event.position().toPoint())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._start is None:
            return
        here = event.position().toPoint()
        far = (here - self._start).manhattanLength() >= QApplication.startDragDistance()
        if far or self._band.isVisible():
            self._band.setGeometry(QRect(self._start, here).normalized())
            self._band.show()
            self._band.raise_()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() is not Qt.MouseButton.LeftButton or self._start is None:
            return
        start, self._start = self._start, None
        ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if self._band.isVisible():
            self._band.hide()
            self.swept.emit(QRect(start, event.position().toPoint()).normalized(), ctrl)
        else:
            self.clicked.emit(start, ctrl)
