"""The app's icon, drawn so that no image file is needed."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

from ebx_studio.ui.theme import LIGHT


def app_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(LIGHT.action))
    painter.drawRoundedRect(QRectF(2, 2, 60, 60), 14, 14)
    painter.setBrush(QColor("#ffffff"))
    painter.drawRoundedRect(QRectF(26, 10, 12, 7), 2, 2)
    painter.drawRoundedRect(QRectF(18, 15, 28, 39), 5, 5)
    painter.setBrush(QColor(LIGHT.charge))
    painter.drawRoundedRect(QRectF(22, 30, 20, 20), 3, 3)
    painter.end()
    return QIcon(pixmap)
