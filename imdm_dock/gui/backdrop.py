# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\gui\\backdrop.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Nền thương hiệu: gradient navy + dải visual identity của iMDM."""
from __future__ import annotations
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QWidget
from .theme import COLORS, asset
ARTWORK_SCALE = 2.3
ARTWORK_ANCHOR_X = 0.3
ARTWORK_ANCHOR_Y = 1.2
ARTWORK_OPACITY = 0.55
class Backdrop(QWidget):
    """Widget nền vẽ tay.\n\n    Dùng paintEvent thay vì QSS vì hai lớp gradient chồng lên một ảnh đặt lệch\n    khung (rộng 230% khung) là thứ stylesheet của Qt không diễn tả được.\n    """
    def __init__(self, parent: QWidget | None=None):
        super().__init__(parent)
        self.setAutoFillBackground(False)
        self._artwork = QPixmap(str(asset('backdrop.png')))
        self._scaled = QPixmap()
        self._scaled_width = (-1)
    def _artwork_for(self, width: int) -> QPixmap:
        target = max(1, round(width * ARTWORK_SCALE))
        if target != self._scaled_width and (not self._artwork.isNull()):
                self._scaled = self._artwork.scaledToWidth(target, Qt.TransformationMode.SmoothTransformation)
                self._scaled_width = target
        return self._scaled
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = self.rect()
        base = QLinearGradient(QPointF(rect.topLeft()), QPointF(rect.bottomRight()))
        base.setColorAt(0.0, QColor(COLORS['brand_900']))
        base.setColorAt(0.45, QColor(COLORS['brand_700']))
        base.setColorAt(1.0, QColor(COLORS['brand']))
        painter.fillRect(rect, base)
        artwork = self._artwork_for(rect.width())
        if not artwork.isNull():
            x = round((rect.width() - artwork.width()) * ARTWORK_ANCHOR_X)
            y = round((rect.height() - artwork.height()) * ARTWORK_ANCHOR_Y)
            painter.setOpacity(ARTWORK_OPACITY)
            painter.drawPixmap(x, y, artwork)
            painter.setOpacity(1.0)
        veil = QLinearGradient(QPointF(rect.topLeft()), QPointF(rect.bottomRight()))
        veil.setColorAt(0.0, QColor(3, 11, 20, 189))
        veil.setColorAt(0.42, QColor(3, 11, 20, 133))
        veil.setColorAt(1.0, QColor(3, 11, 20, 77))
        painter.fillRect(rect, veil)
        painter.end()