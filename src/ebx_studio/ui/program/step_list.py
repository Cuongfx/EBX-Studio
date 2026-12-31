"""The steps of a program, reordered by dragging."""

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
)

from ebx_studio.core.program import Step
from ebx_studio.ui.describe import step_detail, step_name
from ebx_studio.ui.i18n.texts import Texts
from ebx_studio.ui.step_colors import step_color, tint
from ebx_studio.ui.theme import NUMBER_FONT, Palette

_ROW_HEIGHT = 50
_STEP = Qt.ItemDataRole.UserRole


class _StepDelegate(QStyledItemDelegate):
    def __init__(self, palette: Palette, t: Texts, parent: QListWidget) -> None:
        super().__init__(parent)
        self._palette = palette
        self._t = t

    def sizeHint(  # noqa: N802
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> QSize:
        return QSize(120, _ROW_HEIGHT)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        step, broken = index.data(_STEP)
        colors, area = self._palette, option.rect
        painter.save()
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(area, QColor(colors.sunken))
        color = step_color(step, colors)
        painter.fillRect(QRect(area.left(), area.top() + 6, 4, area.height() - 12), QColor(color))
        painter.setPen(QColor(colors.line))
        painter.drawLine(area.bottomLeft(), area.bottomRight())
        number = QRect(area.left() + 12, area.top() + 10, 36, area.height() - 20)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(tint(color))
        painter.drawRoundedRect(number, 6, 6)
        painter.setPen(QColor(color))
        painter.setFont(QFont(NUMBER_FONT, 13))
        painter.drawText(number, Qt.AlignmentFlag.AlignCenter, str(index.row() + 1))
        left, width = area.left() + 58, area.width() - 66
        name = QFont(option.font)
        name.setBold(True)
        painter.setFont(name)
        painter.setPen(QColor(colors.danger if broken else color))
        upper = QRect(left, area.top() + 6, width, 19)
        painter.drawText(upper, Qt.AlignmentFlag.AlignVCenter, step_name(step, self._t))
        painter.setFont(option.font)
        painter.setPen(QColor(colors.muted))
        detail = option.fontMetrics.elidedText(
            step_detail(step, self._t), Qt.TextElideMode.ElideRight, width
        )
        lower = QRect(left, area.top() + 25, width, 19)
        painter.drawText(lower, Qt.AlignmentFlag.AlignVCenter, detail)
        painter.restore()


class StepList(QListWidget):
    picked = Signal(int)
    moved = Signal(int, int)

    def __init__(self, palette: Palette, t: Texts) -> None:
        super().__init__()
        self._t = t
        self.setItemDelegate(_StepDelegate(palette, t, self))
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setMouseTracking(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.currentRowChanged.connect(self.picked)
        self.model().rowsMoved.connect(self._rows_moved)

    def show_steps(self, steps: tuple[Step, ...], broken: set[int], selected: int) -> None:
        self.blockSignals(True)
        while self.count() > len(steps):
            self.takeItem(self.count() - 1)
        while self.count() < len(steps):
            self.addItem(QListWidgetItem())
        for index, step in enumerate(steps):
            item = self.item(index)
            item.setData(_STEP, (step, index in broken))
            item.setToolTip(step_detail(step, self._t))
        self.setCurrentRow(selected)
        self.blockSignals(False)
        self.viewport().update()

    def _rows_moved(
        self, _: QModelIndex, start: int, end: int, target_parent: QModelIndex, target: int
    ) -> None:
        # Later, because the list is still in the middle of the move.
        final = target - 1 if target > start else target
        QTimer.singleShot(0, self, lambda: self.moved.emit(start, final))
