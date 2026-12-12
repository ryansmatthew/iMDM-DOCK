# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\gui\\launcher_page.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Trang chủ trong AppShell: chưa cắm máy → WaitingState; đã nhận máy → TaskCard.\n\nDevice rail bên trái luôn hiển thị ở cấp AppShell; trang này chỉ là nội dung\nworkspace bên phải.\n"""
from __future__ import annotations
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget
from PySide6.QtWidgets import QFrame
from .widgets import PageHeading, TaskCard, WaitingState
class LauncherPage(QWidget):
    """Hai lối đi của app: Gỡ MDM và Đưa iPhone vào quản lý."""
    unmanage_requested = Signal()
    enrollment_requested = Signal()
    def __init__(self, parent: QWidget | None=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        holder = QWidget()
        center = QHBoxLayout(holder)
        center.setContentsMargins(40, 40, 40, 40)
        center.addStretch(1)
        content = QWidget()
        content.setMaximumWidth(880)
        content.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.stack = QStackedWidget()
        self.waiting = WaitingState()
        self.stack.addWidget(self.waiting)
        ready = QWidget()
        ready_col = QVBoxLayout(ready)
        ready_col.setContentsMargins(0, 0, 0, 0)
        ready_col.setSpacing(0)
        self.heading = PageHeading('Chọn việc cần làm', 'Cắm iPhone bằng cáp Apple. Chọn việc phù hợp với máy.')
        ready_col.addWidget(self.heading)
        ready_col.addSpacing(28)
        cards = QGridLayout()
        cards.setContentsMargins(0, 0, 0, 0)
        cards.setHorizontalSpacing(20)
        cards.setVerticalSpacing(20)
        cards.setColumnStretch(0, 1)
        cards.setColumnStretch(1, 1)
        self.unmanage_card = TaskCard('lock', 'Gỡ MDM', '', recommended=True)
        self.unmanage_card.clicked.connect(self.unmanage_requested)
        self.enrollment_card = TaskCard('download', 'Thêm vào MDM', '')
        self.enrollment_card.clicked.connect(self.enrollment_requested)
        cards.addWidget(self.unmanage_card, 0, 0)
        cards.addWidget(self.enrollment_card, 0, 1)
        ready_col.addLayout(cards)
        ready_col.addStretch(1)
        self.stack.addWidget(ready)
        column.addWidget(self.stack)
        center.addWidget(content, 10)
        center.addStretch(1)
        scroll.setWidget(holder)
        self.set_connected(False)
    def set_connected(self, ready: bool, subtitle: str='') -> None:
        """Chuyển giữa WaitingState và bảng chọn việc theo máy đang cắm."""
        self.stack.setCurrentIndex(1 if ready else 0)
        if ready and subtitle:
                self.heading.set_text('Chọn việc cần làm', subtitle)
    def set_tasks(self, supervised: bool) -> None:
        """Gợi ý việc hợp với máy; việc không chạy được thì khoá KÈM LÝ DO.\n\n        Chỉ khoá Enroll khi máy đang có MDM — đó là trường hợp duy nhất chắc\n        chắn sai. Không khoá Gỡ MDM khi không đọc thấy supervision: đọc hụt\n        supervision là chuyện thường, khoá ở đây sẽ chặn cả ca hợp lệ.\n        """
        self.unmanage_card.set_state(recommended=supervised, disabled=False)
        if supervised:
            self.enrollment_card.set_state(recommended=False, disabled=True, reason='Máy đang có MDM — gỡ trước rồi thêm lại.')
        else:
            self.enrollment_card.set_state(recommended=True, disabled=False)