# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\gui\\top_bar.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Header trên cùng: wordmark + breadcrumb (← Chọn việc › luồng) bên\ntrái; tổ chức đang kích hoạt (tên + tenant ID) và nút bánh răng đổi activation\ncode bên phải. Cao 56px, nền bg-header.\n"""
from __future__ import annotations
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget
from .theme import COLORS, LAYOUT
from .widgets import Icon, IconTile, Logo, label
BACK_LABEL = 'Chọn việc'
BACK_BUTTON_HEIGHT = 30
RUNNING_NOTE = 'Không rút cáp · giữ màn hình sáng'
FEATURE_ICONS = {'Gỡ MDM': 'lock', 'Đưa iPhone vào quản lý': 'download'}
SETTINGS_TOOLTIP = 'Đổi activation code'
SETTINGS_BUTTON_SIZE = 32
class TopBar(QFrame):
    back_requested = Signal()
    settings_requested = Signal()
    update_requested = Signal()
    def __init__(self, parent: QWidget | None=None):
        super().__init__(parent)
        self.setObjectName('header')
        self.setFixedHeight(LAYOUT['header_height'])
        row = QHBoxLayout(self)
        row.setContentsMargins(24, 0, 24, 0)
        row.setSpacing(16)
        row.addWidget(Logo())
        self._separator = QFrame()
        self._separator.setObjectName('railEdge')
        self._separator.setFixedSize(1, 20)
        self._separator.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        row.addWidget(self._separator)
        self.back_button = QPushButton('  ' + BACK_LABEL)
        self.back_button.setObjectName('crumbBack')
        self.back_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_button.setIcon(_arrow_icon())
        self.back_button.setFixedHeight(BACK_BUTTON_HEIGHT)
        self.back_button.clicked.connect(self.back_requested)
        row.addWidget(self.back_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self._chevron = Icon('chevron-right', 16, COLORS['ink_subtle'])
        row.addWidget(self._chevron)
        self._tile = IconTile('lock', 28, 16, COLORS['accent_soft'], COLORS['accent'], radius=6)
        row.addWidget(self._tile)
        self._feature = label('', 'rowTitle')
        row.addWidget(self._feature)
        row.addStretch(1)
        self._chip = label(RUNNING_NOTE, 'chipWarning')
        row.addWidget(self._chip, 0, Qt.AlignmentFlag.AlignVCenter)
        self._org = QWidget()
        org = QVBoxLayout(self._org)
        org.setContentsMargins(0, 0, 0, 0)
        org.setSpacing(0)
        self._tenant_name = label('', 'small')
        self._tenant_name.setStyleSheet(f"color: {COLORS['ink']}; font-size: 12px; font-weight: 600;")
        self._tenant_name.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._tenant_id = label('', 'small')
        self._tenant_id.setStyleSheet(f"color: {COLORS['ink_muted']}; font-size: 11px;")
        self._tenant_id.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._tenant_id.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        org.addWidget(self._tenant_name)
        org.addWidget(self._tenant_id)
        row.addWidget(self._org, 0, Qt.AlignmentFlag.AlignVCenter)
        self.settings_button = QPushButton()
        self.settings_button.setObjectName('crumbBack')
        self.settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_button.setToolTip(SETTINGS_TOOLTIP)
        self.settings_button.setAccessibleName(SETTINGS_TOOLTIP)
        self.settings_button.setIcon(_icon('settings'))
        self.settings_button.setIconSize(QSize(18, 18))
        self.settings_button.setFixedSize(SETTINGS_BUTTON_SIZE, SETTINGS_BUTTON_SIZE)
        self.settings_button.clicked.connect(self.settings_requested)
        row.addWidget(self.settings_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.update_button = QPushButton('Cập nhật')
        self.update_button.setObjectName('crumbBack')
        self.update_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_button.setToolTip('Kiểm tra bản cập nhật đã ký')
        self.update_button.clicked.connect(self.update_requested)
        row.addWidget(self.update_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self._feature_name = None
        self._locked = False
        self._sync()
        self.set_running(False)
    def show_feature(self, name: str | None) -> None:
        """None = đang ở trang chủ, ẩn toàn bộ phần breadcrumb luồng."""
        self._feature_name = name
        if name:
            self._tile.set_icon(FEATURE_ICONS.get(name, 'device'), COLORS['accent_soft'], COLORS['accent'])
            self._feature.setText(name)
        self._sync()
    def set_back_locked(self, locked: bool) -> None:
        """Khoá đường quay ra khi đã bắt đầu bước nguy hiểm."""
        self._locked = locked
        self._sync()
    def _sync(self) -> None:
        in_feature = self._feature_name is not None
        self._separator.setVisible(in_feature)
        self.back_button.setVisible(in_feature)
        self._chevron.setVisible(in_feature)
        self._tile.setVisible(in_feature)
        self._feature.setVisible(in_feature)
        self.back_button.setEnabled(not self._locked)
        self.back_button.setCursor(Qt.CursorShape.ArrowCursor if self._locked else Qt.CursorShape.PointingHandCursor)
    def set_org(self, tenant_name: str, tenant_id: str) -> None:
        self._tenant_name.setText(tenant_name or 'Chưa kích hoạt')
        self._tenant_id.setText(f'Tenant ID: {tenant_id}' if tenant_id else '')
        self._tenant_id.setVisible(bool(tenant_id))
    def set_running(self, running: bool) -> None:
        """Đang chạy: chip cảnh báo thế chỗ tổ chức, và không cho đổi mã giữa chừng."""
        self._chip.setVisible(running)
        self._org.setVisible(not running)
        self.settings_button.setEnabled(not running)
        self.update_button.setEnabled(not running)
def _icon(name: str, size: int=16):
    from PySide6.QtGui import QIcon
    from .widgets import _icon_svg, _render_svg
    return QIcon(_render_svg(_icon_svg(name, COLORS['ink_muted']), size))
def _arrow_icon():
    return _icon('arrow-left')
