# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\gui\\confirm_dialog.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Hộp xác nhận trước khi chạy — chốt chặn cuối cùng do người bấm."""
from __future__ import annotations
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QPushButton, QVBoxLayout, QWidget
from ..core.models import DeviceSnapshot
from .widgets import BulletRow, FactRow, label
DIALOG_WIDTH = 520
CONSEQUENCES = ('Máy sẽ khởi động lại và hiện màn hình thiết lập ban đầu — đó là bình thường.', 'Chỉ gỡ phần quản lý; ảnh, ứng dụng, mật khẩu, cài đặt giữ nguyên.', 'Giữ iPhone mở khoá và màn hình sáng cho tới khi xong.')
UNVERIFIED_IOS = 'Phiên bản iOS này chưa nằm trong ma trận đã kiểm chứng (18/26/27).'
class ConfirmUnmanageDialog(QDialog):
    """Nhắc lại thiết bị và hệ quả trước khi bắt đầu gỡ MDM."""
    def __init__(self, snapshot: DeviceSnapshot, parent: QWidget | None=None):
        super().__init__(parent)
        self.setWindowTitle('Xác nhận gỡ MDM')
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(DIALOG_WIDTH)
        shell = QVBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        body = QFrame()
        body.setObjectName('modalBody')
        shell.addWidget(body)
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        content = QVBoxLayout()
        content.setContentsMargins(32, 30, 32, 24)
        content.setSpacing(18)
        title = label('Xác nhận gỡ MDM', 'h2', wrap=True)
        title.setStyleSheet('font-size: 22px; font-weight: 700;')
        content.addWidget(title)
        content.addWidget(self._facts(snapshot))
        bullets = QVBoxLayout()
        bullets.setContentsMargins(0, 0, 0, 0)
        bullets.setSpacing(11)
        for line in CONSEQUENCES:
            bullets.addWidget(BulletRow(line))
        content.addLayout(bullets)
        if not snapshot.verified_ios:
            content.addWidget(label(UNVERIFIED_IOS, 'warning', wrap=True))
        column.addLayout(content)
        column.addWidget(self._footer())
    @staticmethod
    def _facts(snapshot: DeviceSnapshot) -> QFrame:
        panel = QFrame()
        panel.setObjectName('modalInset')
        rows = QVBoxLayout(panel)
        rows.setContentsMargins(18, 16, 18, 16)
        rows.setSpacing(9)
        name = ' · '.join((part for part in (snapshot.name, snapshot.model) if part))
        rows.addWidget(FactRow('Thiết bị', name or 'Không đọc được tên'))
        rows.addWidget(FactRow('iOS', snapshot.ios_version or '?'))
        rows.addWidget(FactRow('Serial', snapshot.serial_number or '?'))
        return panel
    def _footer(self) -> QFrame:
        footer = QFrame()
        footer.setObjectName('modalFoot')
        row = QHBoxLayout(footer)
        row.setContentsMargins(32, 18, 32, 18)
        row.setSpacing(12)
        row.addStretch(1)
        self.cancel_button = QPushButton('Huỷ')
        self.cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_button.clicked.connect(self.reject)
        row.addWidget(self.cancel_button)
        self.confirm_button = QPushButton('Gỡ MDM')
        self.confirm_button.setObjectName('modalPrimary')
        self.confirm_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.confirm_button.setDefault(True)
        self.confirm_button.clicked.connect(self.accept)
        row.addWidget(self.confirm_button)
        return footer