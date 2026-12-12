# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\gui\\widgets.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Các mảnh giao diện dùng lại theo design system iMDM.\n\nChỉ có phần nhìn — không widget nào ở đây biết gì về thiết bị hay workflow.\nBộ component bám sát design system: Icon nét 24px, PageHeading, TaskCard,\nWaitingState, Stepper, Checklist, ActionBar, Result.\n"""
from __future__ import annotations
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget
from .theme import COLORS, asset, mono_font
LOGO_HEIGHT = 28
LOGO_ASPECT = 4.0
def label(text: str='', role: str='body', wrap: bool=False) -> QLabel:
    """QLabel gắn objectName để stylesheet trong theme.py bắt được."""
    widget = QLabel(text)
    widget.setObjectName(role)
    widget.setWordWrap(wrap)
    widget.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
    if wrap:
        policy = widget.sizePolicy()
        policy.setHeightForWidth(True)
        widget.setSizePolicy(policy)
    return widget
def kicker(text: str='') -> QLabel:
    """Nhãn nhỏ in hoa có giãn chữ — QSS của Qt không có letter-spacing."""
    widget = label(text.upper(), 'eyebrow')
    font = widget.font()
    font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 106)
    widget.setFont(font)
    return widget
def divider(role: str='divider') -> QFrame:
    line = QFrame()
    line.setObjectName(role)
    line.setFixedHeight(1)
    line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return line
_ICON_PATHS = {'lock': '<rect x=\"4.5\" y=\"11\" width=\"15\" height=\"9.5\" rx=\"2.2\"/><path d=\"M8.6 11 V7.6 a3.9 3.9 0 0 1 7.8 0 V9.2\"/>', 'unlock': '<rect x=\"4.5\" y=\"11\" width=\"15\" height=\"9.5\" rx=\"2.2\"/><path d=\"M8.6 11 V7.6 a3.9 3.9 0 0 1 7.5 -1.2\"/>', 'download': '<path d=\"M4 14.4 V18.4 a2 2 0 0 0 2 2 h12 a2 2 0 0 0 2 -2 V14.4\"/><path d=\"M12 3.6 V13.6\"/><path d=\"M8.3 9.9 L12 13.6 L15.7 9.9\"/>', 'check': '<path d=\"M5 12.5 L10 17.5 L19 6.5\"/>', 'arrow-right': '<path d=\"M4.5 12 H19\"/><path d=\"M13 6 L19 12 L13 18\"/>', 'arrow-left': '<path d=\"M19.5 12 H5\"/><path d=\"M11 6 L5 12 L11 18\"/>', 'chevron-right': '<path d=\"M9.5 6 L15.5 12 L9.5 18\"/>', 'device': '<rect x=\"7\" y=\"3\" width=\"10\" height=\"18\" rx=\"2.4\"/><path d=\"M10.5 18.3 h3\"/>', 'usb': '<path d=\"M12 20 V5\"/><path d=\"M12 5 L9.5 8 h5 Z\" fill=\"currentColor\"/><circle cx=\"12\" cy=\"20\" r=\"1.4\" fill=\"currentColor\"/><path d=\"M12 14 L7 11 V8.5\"/><circle cx=\"7\" cy=\"8\" r=\"1.1\"/><path d=\"M12 11 L17 9 V6.5\"/><rect x=\"15.6\" y=\"4.6\" width=\"2.8\" height=\"2.8\" rx=\"0.6\"/>', 'alert': '<path d=\"M12 4.5 L21 19.5 H3 Z\"/><path d=\"M12 10 V14\"/><circle cx=\"12\" cy=\"16.8\" r=\"0.5\" fill=\"currentColor\"/>', 'refresh': '<path d=\"M19 8 a8 8 0 1 0 1.2 5\"/><path d=\"M19 3.5 V8 H14.5\"/>', 'shield': '<path d=\"M12 3.5 L19 6 V11 c0 5 -3.5 8 -7 9.5 C8.5 19 5 16 5 11 V6 Z\"/>', 'clock': '<circle cx=\"12\" cy=\"12\" r=\"8\"/><path d=\"M12 8 V12 L15 14\"/>', 'x': '<path d=\"M6 6 L18 18\"/><path d=\"M18 6 L6 18\"/>', 'plug': '<path d=\"M9 3 V8\"/><path d=\"M15 3 V8\"/><path d=\"M6 8 h12 v3 a6 6 0 0 1 -12 0 Z\"/><path d=\"M12 17 V21\"/>', 'settings': '<path d=\"M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z\"/><circle cx=\"12\" cy=\"12\" r=\"3\"/>'}
def _icon_svg(name: str, color: str, stroke_width: float=1.75) -> str:
    body = _ICON_PATHS.get(name, _ICON_PATHS['device'])
    return f'<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"{color}\" stroke-width=\"{stroke_width}\" stroke-linecap=\"round\" stroke-linejoin=\"round\">{body}</svg>'
def _render_svg(svg: str, size: int) -> QPixmap:
    renderer = QSvgRenderer(svg.encode('utf-8'))
    pixmap = QPixmap(QSize(size, size) * 3)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(3.0)
    return pixmap
class Icon(QLabel):
    # ***<module>.Icon: Failure: Different bytecode
    """Icon nét mảnh tô bằng một màu, vẽ từ SVG nội tuyến."""
    # return (20, None, 1.75, None)
    def __init__(self, name: str, size: int=20, color: str | None=None, stroke_width: float=1.75, parent: QWidget | None=None):
        super().__init__(parent)
        self._size = size
        self._stroke = stroke_width
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.set_icon(name, color or COLORS['accent'])
    def set_icon(self, name: str, color: str) -> None:
        self.setPixmap(_render_svg(_icon_svg(name, color, self._stroke), self._size))
    # return __classcell__
class IconTile(QFrame):
    # ***<module>.IconTile: Failure: Different bytecode
    """Ô nền bo góc chứa một icon — dùng cho device head, result, crumb."""
    # return (44, 22, None, None, 10, None)
    def __init__(self, name: str, size: int=44, icon_size: int=22, background: str | None=None, color: str | None=None, radius: int=10, parent: QWidget | None=None):
        super().__init__(parent)
        self._radius = radius
        self.setFixedSize(size, size)
        self._icon = Icon(name, icon_size, color or COLORS['ink_muted'])
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignCenter)
        self.set_icon(name, background or COLORS['surface_200'], color or COLORS['ink_muted'])
    def set_icon(self, name: str, background: str, color: str) -> None:
        self._icon.set_icon(name, color)
        self.setStyleSheet(f'background: {background}; border-radius: {self._radius}px;')
    # return __classcell__
class Logo(QWidget):
    """Wordmark iMDM. Vẽ SVG ở đúng độ phân giải màn hình để không bị nhoè."""
    def __init__(self, height: int=LOGO_HEIGHT, parent: QWidget | None=None):
        super().__init__(parent)
        self._renderer = QSvgRenderer(str(asset('logo-wordmark-white.svg')))
        self.setFixedSize(round(height * LOGO_ASPECT), height)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    def paintEvent(self, event) -> None:
        if not self._renderer.isValid():
            return
        else:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._renderer.render(painter, self.rect().toRectF())
            painter.end()
class Card(QFrame):
    """Thẻ nền. Bật `clickable` để có hover + con trỏ bàn tay."""
    clicked = Signal()
    def __init__(self, clickable: bool=False, parent: QWidget | None=None):
        super().__init__(parent)
        self.setObjectName('card')
        self._clickable = clickable
        self._enabled_look = True
        self.setProperty('clickable', 'true' if clickable else 'false')
        self.setProperty('enabledLook', 'true')
        if clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(24, 22, 24, 20)
        self.body.setSpacing(10)
    def set_enabled_look(self, enabled: bool) -> None:
        self._enabled_look = enabled
        self.setProperty('enabledLook', 'true' if enabled else 'false')
        self.setCursor(Qt.CursorShape.PointingHandCursor if self._clickable and enabled else Qt.CursorShape.ArrowCursor)
        self.style().unpolish(self)
        self.style().polish(self)
    def mouseReleaseEvent(self, event) -> None:
        if self._clickable and self._enabled_look:
                if event.button() == Qt.MouseButton.LeftButton:
                    if self.rect().contains(event.position().toPoint()):
                        self.clicked.emit()
        super().mouseReleaseEvent(event)
class PageHeading(QWidget):
    # ***<module>.PageHeading: Failure: Compilation Error
    """Eyebrow (tuỳ chọn) + page-title + lede. Một cái mỗi màn hình."""
    def __init__(self, title: str, lede: str='', eyebrow: str='', parent: QWidget | None=None):
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        self.eyebrow = kicker(eyebrow)
        self.eyebrow.setVisible(bool(eyebrow))
        column.addWidget(self.eyebrow)
        self.title = label(title, 'pageTitle', wrap=True)
        column.addWidget(self.title)
        self.lede = label(lede, 'lede', wrap=True)
        self.lede.setVisible(bool(lede))
        column.addWidget(self.lede)
    def set_text(self, title: str, lede: str='', eyebrow: str='') -> None:
        self.title.setText(title)
        self.lede.setText(lede)
        self.lede.setVisible(bool(lede))
        self.eyebrow.setText(eyebrow.upper())
        self.eyebrow.setVisible(bool(eyebrow))
class TaskCard(QFrame):
    # ***<module>.TaskCard: Failure: Compilation Error
    """Thẻ chọn việc ở trang chủ: gợi ý (recommended) / khoá kèm lý do."""
    clicked = Signal()
    # return (False, False, '', None)
    def __init__(self, icon: str, title: str, description: str, recommended: bool=False, disabled: bool=False, reason: str='', parent: QWidget | None=None):
        super().__init__(parent)
        self.setObjectName('taskCard')
        self._icon_name = icon
        self._disabled = disabled
        column = QVBoxLayout(self)
        column.setContentsMargins(24, 24, 24, 24)
        column.setSpacing(8)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        self.icon = Icon(icon, 28, COLORS['accent'])
        head.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignTop)
        head.addStretch(1)
        self.badge = label('Gợi ý', 'accent')
        self.badge.setStyleSheet(f"background: {COLORS['accent_soft']}; color: {COLORS['accent']};border-radius: 6px; padding: 1px 8px; font-size: 12px; font-weight: 600;")
        head.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignTop)
        column.addLayout(head)
        column.addSpacing(4)
        self.title_label = label(title, 'cardTitle', wrap=True)
        column.addWidget(self.title_label)
        self.description = label(description, 'muted', wrap=True)
        self.description.setVisible(bool(description))
        column.addWidget(self.description)
        self.reason = label(reason, 'small', wrap=True)
        column.addWidget(self.reason)
        self.go = QWidget()
        go = QHBoxLayout(self.go)
        go.setContentsMargins(0, 4, 0, 0)
        go.setSpacing(4)
        go.addWidget(label('Bắt đầu', 'accent'))
        go.addWidget(Icon('arrow-right', 16, COLORS['accent']))
        go.addStretch(1)
        column.addWidget(self.go)
        column.addStretch(1)
        self.set_state(recommended=recommended, disabled=disabled, reason=reason)
    def set_state(self, recommended: bool=False, disabled: bool=False, reason: str='') -> None:
        """Đổi gợi ý/khoá sau khi dựng — không đụng vào tiêu đề và mô tả."""
        self._disabled = disabled
        self.setProperty('clickable', 'false' if disabled else 'true')
        self.setProperty('recommended', 'true' if recommended else 'false')
        self.setProperty('enabledLook', 'false' if disabled else 'true')
        self.icon.set_icon(self._icon_name, COLORS['ink_muted'] if disabled else COLORS['accent'])
        self.title_label.setStyleSheet(f"color: {(COLORS['ink_muted'] if disabled else COLORS['ink'])};")
        self.badge.setVisible(recommended and (not disabled))
        if reason:
            self.reason.setText(reason)
        self.reason.setVisible(disabled and bool(self.reason.text()))
        self.go.setVisible(not disabled)
        self.setCursor(Qt.CursorShape.ArrowCursor if disabled else Qt.CursorShape.PointingHandCursor)
        self.style().unpolish(self)
        self.style().polish(self)
    def mouseReleaseEvent(self, event) -> None:
        if not self._disabled and event.button() == Qt.MouseButton.LeftButton:
                if self.rect().contains(event.position().toPoint()):
                    self.clicked.emit()
        super().mouseReleaseEvent(event)
class ConfirmRow(QFrame):
    """Dòng xác nhận cuối một checklist: nền surface-200, checkbox CÓ chữ.\n\n    Dùng QCheckBox mang sẵn text (không tách label) để nơi gọi còn\n    `checkbox.setText(...)` đổi câu xác nhận được.\n    """
    def __init__(self, text: str, parent: QWidget | None=None):
        super().__init__(parent)
        self.setStyleSheet(f"background: {COLORS['surface_200']};border-top-left-radius: 0; border-top-right-radius: 0;border-bottom-left-radius: 14px; border-bottom-right-radius: 14px;")
        row = QHBoxLayout(self)
        row.setContentsMargins(24, 16, 24, 16)
        row.setSpacing(12)
        self.checkbox = QCheckBox(text)
        self.checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
        self.checkbox.setStyleSheet(f"color: {COLORS['ink']}; font-weight: 600;")
        row.addWidget(self.checkbox, 1)
class WaitingState(QWidget):
    # ***<module>.WaitingState: Failure: Compilation Error
    """Trạng thái trống của trang chủ: chưa cắm iPhone."""
    def __init__(self, title: str='Chưa tìm thấy iPhone', text: str='Cắm iPhone bằng cáp Apple, mở khoá và bấm Tin cậy máy tính.', icon: str='usb', parent: QWidget | None=None):
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(24, 48, 24, 48)
        column.setSpacing(0)
        column.addStretch(1)
        column.addWidget(Icon(icon, 48, COLORS['accent'], stroke_width=1.25), 0, Qt.AlignmentFlag.AlignHCenter)
        column.addSpacing(16)
        self.title = label(title, 'h2')
        self.title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        column.addWidget(self.title)
        column.addSpacing(8)
        self.text = label(text, 'muted', wrap=True)
        self.text.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        column.addWidget(self.text)
        column.addStretch(2)
    def set_text(self, title: str, text: str) -> None:
        self.title.setText(title)
        self.text.setText(text)
class _StepNode(QWidget):
    clicked = Signal(int)
    def __init__(self, index: int, text: str, parent: QWidget | None=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self._index = index
        self._navigable = False
        self.node = QLabel(f'{index + 1}')
        self.node.setFixedSize(24, 24)
        self.node.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.node.setFont(mono_font(9))
        self.text = QLabel(text)
        row.addWidget(self.node)
        row.addWidget(self.text)
        self.set_status('pending')
    def set_navigable(self, navigable: bool) -> None:
        """Bước bấm được (nhảy tới) thì đổi con trỏ; bước không bấm được thì bỏ qua click."""
        self._navigable = navigable
        self.setCursor(Qt.CursorShape.PointingHandCursor if navigable else Qt.CursorShape.ArrowCursor)
    def mouseReleaseEvent(self, event) -> None:
        if self._navigable and event.button() == Qt.MouseButton.LeftButton:
                self.clicked.emit(self._index)
        super().mouseReleaseEvent(event)
    def set_status(self, status: str) -> None:
        if status == 'done':
            self.node.setText('✓')
            self.node.setStyleSheet(f"background: {COLORS['success_soft']}; color: {COLORS['success']};border: 1px solid transparent; border-radius: 12px;font-size: 12px; font-weight: 600;")
            self.text.setStyleSheet(f"color: {COLORS['ink_2']}; font-size: 13px;")
        else:
            if status == 'current':
                self.node.setText(f'{self._index + 1}')
                self.node.setStyleSheet(f"background: {COLORS['accent_soft']}; color: {COLORS['accent']};border: 1px solid {COLORS['accent']}; border-radius: 12px;font-size: 12px; font-weight: 600;")
                self.text.setStyleSheet(f"color: {COLORS['ink']}; font-size: 13px; font-weight: 600;")
            else:
                self.node.setText(f'{self._index + 1}')
                self.node.setStyleSheet(f"background: transparent; color: {COLORS['ink_muted']};border: 1px solid {COLORS['line_strong']}; border-radius: 12px;font-size: 12px; font-weight: 600;")
                self.text.setStyleSheet(f"color: {COLORS['ink_muted']}; font-size: 13px;")
class Stepper(QWidget):
    """Dãy bước ngang ở đầu workspace của một luồng.\n\n    `set_current(current, completed)` tách hai ý: `completed` là số bước đã xong\n    (đánh dấu ✓), `current` là bước đang xem. Bước đang xem có thể nằm trước\n    bước đã xong khi người dùng quay lại xem; khi đó ✓ vẫn giữ nguyên.\n    `step_clicked(index)` phát khi bấm một bước đã được `set_navigable`.\n    """
    step_clicked = Signal(int)
    def __init__(self, steps: list[str], current: int=0, parent: QWidget | None=None):
        super().__init__(parent)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(8)
        self._nodes = []
        self._connectors = []
        self._current = 0
        self._completed = 0
        self.set_steps(steps, current)
    def _clear(self) -> None:
        while self._row.count():
            item = self._row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._nodes = []
        self._connectors = []
    def set_steps(self, steps: list[str], current: int=0) -> None:
        self._clear()
        for index, text in enumerate(steps):
            if index > 0:
                connector = QFrame()
                connector.setFixedSize(28, 1)
                connector.setStyleSheet(f"background: {COLORS['line_strong']};")
                self._connectors.append(connector)
                self._row.addWidget(connector, 0, Qt.AlignmentFlag.AlignVCenter)
            node = _StepNode(index, text)
            node.clicked.connect(self.step_clicked)
            self._nodes.append(node)
            self._row.addWidget(node)
        self._row.addStretch(1)
        self.set_current(current)
    def set_current(self, current: int, completed: int | None=None) -> None:
        """`completed` = số bước đã xong; mặc định mọi bước trước `current`."""
        self._current = current
        self._completed = current if completed is None else max(completed, 0)
        for index, node in enumerate(self._nodes):
            if index == current:
                node.set_status('current')
            else:
                if index < self._completed:
                    node.set_status('done')
                else:
                    node.set_status('pending')
        for index, connector in enumerate(self._connectors):
            done = index < max(self._completed, current)
            connector.setStyleSheet(f"background: {(COLORS['accent'] if done else COLORS['line_strong'])};")
    def set_navigable(self, indices) -> None:
        """Chỉ các bước trong `indices` mới bấm được."""
        allowed = set(indices)
        for index, node in enumerate(self._nodes):
            node.set_navigable(index in allowed)
    @property
    def current(self) -> int:
        return self._current
class ChecklistItem(QWidget):
    # ***<module>.ChecklistItem: Failure: Different bytecode
    """Một dòng checklist: checkbox có thể bấm hoặc số thứ tự tĩnh + gợi ý."""
    toggled = Signal()
    # return ('', True, False, False, True, False, None)
    def __init__(self, index: int, text: str, hint: str='', checkable: bool=True, checked: bool=False, confirm: bool=False, ruled: bool=True, danger: bool=False, parent: QWidget | None=None):
        # ***<module>.ChecklistItem.__init__: Failure: Different control flow
        super().__init__(parent)
        self._confirm = confirm
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        row = QWidget()
        row.setObjectName('checkRow')
        if confirm:
            row.setStyleSheet(f"QWidget#checkRow {{ background: {COLORS['surface_200']}; }}")
        if danger:
            corner = '' if ruled else 'border-bottom-left-radius: 14px; border-bottom-right-radius: 14px;'
            row.setStyleSheet(f"QWidget#checkRow {{ background: {COLORS['danger_surface']};border-top: 2px solid {COLORS['danger']}; {corner} }}")
        line = QHBoxLayout(row)
        line.setContentsMargins(24, 18, 24, 18)
        line.setSpacing(14 if danger else 12)
        self.checkbox = None
        if danger:
            badge = QLabel('!')
            badge.setFixedSize(28, 28)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setStyleSheet(f"background: {COLORS['danger']}; color: {COLORS['danger_surface']};border-radius: 14px; font-size: 17px; font-weight: 800;")
            line.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        else:
            if checkable:
                self.checkbox = QCheckBox()
                self.checkbox.setChecked(checked)
                self.checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
                self.checkbox.toggled.connect(lambda *_: self.toggled.emit())
                line.addWidget(self.checkbox, 0, Qt.AlignmentFlag.AlignTop)
            else:
                number = QLabel(f'{index + 1:02d}')
                number.setFont(mono_font(10))
                number.setStyleSheet(f"color: {COLORS['accent']};")
                number.setFixedWidth(24)
                number.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
                line.addWidget(number)
        text_box = QVBoxLayout()
        text_box.setContentsMargins(0, 0, 0, 0)
        text_box.setSpacing(4 if danger else 2)
        main = label(text, 'body', wrap=True)
        if confirm:
            main.setStyleSheet(f"background: transparent; color: {COLORS['ink']}; font-weight: 600;")
        if danger:
            main.setStyleSheet(f"background: transparent; color: {COLORS['danger_ink']};font-weight: 700; font-size: 17px;")
        text_box.addWidget(main)
        if hint:
            note = label(hint, 'small', wrap=True)
            if danger:
                note.setStyleSheet(f"background: transparent; color: {COLORS['danger_ink_2']};font-size: 14px;")
            text_box.addWidget(note)
        line.addLayout(text_box, 1)
        outer.addWidget(row)
        if ruled and not danger:
            outer.addWidget(divider('rowRule'))
    def is_checked(self) -> bool:
        return self.checkbox.isChecked() if self.checkbox else True
    def set_checked(self, value: bool) -> None:
        if self.checkbox is not None:
            self.checkbox.setChecked(value)
class Checklist(QFrame):
    # ***<module>.Checklist: Failure: Compilation Error
    """Danh sách việc cần xác nhận, nền surface-100 bo góc.\n\n    `items`: list dict {text, hint?, checkable?, checked?, confirm?}.\n    """
    changed = Signal()
    def __init__(self, items: list[dict], framed: bool=True, parent: QWidget | None=None):
        super().__init__(parent)
        if framed:
            self.setObjectName('checklist')
        else:
            self.setStyleSheet('background: transparent; border: none;')
        self._column = QVBoxLayout(self)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(0)
        self._items = []
        self.set_items(items)
    def set_items(self, items: list[dict]) -> None:
        while self._column.count():
            it = self._column.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._items = []
        last = len(items) - 1
        for index, spec in enumerate(items):
            item = ChecklistItem(index, spec.get('text', ''), spec.get('hint', ''), checkable=spec.get('checkable', True), checked=spec.get('checked', False), confirm=spec.get('confirm', False), ruled=index < last, danger=spec.get('danger', False))
            item.toggled.connect(self.changed.emit)
            self._items.append(item)
            self._column.addWidget(item)
    def all_checked(self) -> bool:
        return all((item.is_checked() for item in self._items))
class ActionBar(QFrame):
    """Thanh dính đáy workspace: dòng trạng thái + nút phụ + một nút primary."""
    primary_clicked = Signal()
    secondary_clicked = Signal()
    def __init__(self, parent: QWidget | None=None):
        super().__init__(parent)
        self.setObjectName('actionBar')
        self.setMinimumHeight(72)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        inner = QWidget()
        inner.setMaximumWidth(944)
        row = QHBoxLayout(inner)
        row.setContentsMargins(32, 12, 32, 12)
        row.setSpacing(12)
        self.status = label('', 'small')
        self.status.setWordWrap(True)
        row.addWidget(self.status, 1)
        self.secondary = QPushButton('')
        self.secondary.setObjectName('ghostButton')
        self.secondary.setCursor(Qt.CursorShape.PointingHandCursor)
        self.secondary.clicked.connect(self.secondary_clicked)
        self.secondary.hide()
        row.addWidget(self.secondary)
        self.primary = QPushButton('')
        self.primary.setObjectName('primaryButton')
        self.primary.setCursor(Qt.CursorShape.PointingHandCursor)
        self.primary.setMinimumWidth(180)
        self.primary.setMinimumHeight(44)
        self.primary.clicked.connect(self.primary_clicked)
        row.addWidget(self.primary)
        outer.addStretch(1)
        outer.addWidget(inner, 10)
        outer.addStretch(1)
    def set_status(self, text: str, tone: str='muted') -> None:
        colors = {'muted': COLORS['ink_muted'], 'success': COLORS['success'], 'warning': COLORS['warning'], 'danger': COLORS['danger'], 'accent': COLORS['accent']}
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {colors.get(tone, COLORS['ink_muted'])};")
    def set_primary(self, text: str, enabled: bool=True) -> None:
        self.primary.setText(text)
        self.primary.setEnabled(enabled)
        self.primary.setVisible(bool(text))
    def set_secondary(self, text: str) -> None:
        self.secondary.setText(text)
        self.secondary.setVisible(bool(text))
class Result(QFrame):
    """Thẻ kết quả: ô icon theo tông + tiêu đề + meta + nội dung."""
    def __init__(self, parent: QWidget | None=None):
        super().__init__(parent)
        self.setObjectName('resultCard')
        row = QHBoxLayout(self)
        row.setContentsMargins(24, 24, 24, 24)
        row.setSpacing(16)
        self.tile = IconTile('check', 44, 24, COLORS['success_soft'], COLORS['success'])
        row.addWidget(self.tile, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        self.title = label('', 'sectionTitle', wrap=True)
        self.meta = label('', 'small', wrap=True)
        self.meta.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.body = label('', 'body', wrap=True)
        self.body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text.addWidget(self.title)
        text.addWidget(self.meta)
        text.addSpacing(6)
        text.addWidget(self.body)
        row.addLayout(text, 1)
    def set_result(self, tone: str, title: str, meta: str='', body: str='') -> None:
        # ***<module>.Result.set_result: Failure: Different bytecode
        tones = {'success': ('check', COLORS['success_soft'], COLORS['success']), 'danger': ('x', COLORS['danger_soft'], COLORS['danger']), 'warning': ('alert', COLORS['warning_soft'], COLORS['warning']), 'neutral': ('device', COLORS['surface_200'], COLORS['ink_muted'])}
        icon, bg, color = tones.get(tone, tones['neutral'])
        self.tile.set_icon(icon, bg, color)
        border = COLORS['danger_soft'] if tone == 'danger' else COLORS['line_strong']
        self.setStyleSheet(f"QFrame#resultCard {{ background: {COLORS['surface_100']};border: 1px solid {border}; border-radius: 14px; }}")
        self.title.setText(title)
        self.meta.setText(meta)
        self.meta.setVisible(bool(meta))
        self.body.setText(body)
        self.body.setVisible(bool(body))
class FactRow(QWidget):
    """Một dòng nhãn — giá trị trong bảng thông tin thiết bị."""
    def __init__(self, key: str, value: str, parent: QWidget | None=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        self.key = label(key, 'factKey')
        self.value = label(value, 'factValue')
        self.value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(self.key)
        row.addStretch(1)
        row.addWidget(self.value)
class FactGrid(QFrame):
    """Bảng thông tin thiết bị: hàng kẻ trên, cột nhãn/giá trị."""
    def __init__(self, parent: QWidget | None=None):
        super().__init__(parent)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(16)
        self._grid.setVerticalSpacing(12)
        self._grid.setColumnStretch(1, 1)
    def set_facts(self, facts: list[tuple[str, str]], mono_keys=(), copy_keys=()) -> None:
        """`mono_keys`: các nhãn có giá trị là định danh/số — chỉ chúng dùng mono.\n\n        Design chỉ định mono cho serial, model và phiên bản iOS. Đặt mono cho\n        cả câu chữ (\"đã tin cậy\", \"Có MDM\") trông như chữ máy đánh chữ.\n        `copy_keys`: các nhãn có nút Chép cạnh giá trị (serial phải mang sang ABM).\n        """
        while self._grid.count():
            item = self._grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        for row, (key, value) in enumerate(facts):
            k = label(key, 'factKey')
            v = label(value, 'factValue' if key in mono_keys else 'factText')
            v.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self._grid.addWidget(k, row, 0, Qt.AlignmentFlag.AlignLeft)
            if key in copy_keys and value and (value != '?'):
                self._grid.addWidget(self._with_copy_button(v, value), row, 1, Qt.AlignmentFlag.AlignRight)
            else:
                self._grid.addWidget(v, row, 1, Qt.AlignmentFlag.AlignRight)
    @staticmethod
    def _with_copy_button(value_label: QLabel, value: str) -> QWidget:
        # ***<module>.FactGrid._with_copy_button: Failure: Different bytecode
        cell = QWidget()
        row = QHBoxLayout(cell)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(value_label)
        button = QPushButton('Chép')
        button.setObjectName('factCopy')
        button.setToolTip('Sao chép')
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setStyleSheet(f"QPushButton#factCopy {{ color: {COLORS['accent']}; background: transparent; border: none; padding: 0; font-size: 12px; font-weight: 600; }}")
        def copy() -> None:
            # ***<module>.FactGrid._with_copy_button.copy: Failure: Compilation Error
            QGuiApplication.clipboard().setText(value)
            button.setText('Đã chép')
            QTimer.singleShot(1500, button, lambda: button.setText('Chép'))
        button.clicked.connect(copy)
        row.addWidget(button)
        return cell
    def facts_text(self) -> str:
        rows = {}
        for i in range(self._grid.count()):
            pos = self._grid.getItemPosition(i)
            widget = self._grid.itemAt(i).widget()
            if widget is None:
                continue
            else:
                if not isinstance(widget, QLabel):
                    widget = widget.findChild(QLabel)
                rows.setdefault(pos[0], ['', ''])[pos[1]] = widget.text()
        return '\n'.join((f'{v[0]}: {v[1]}' for v in rows.values()))
class DeviceBadge(QLabel):
    """Ô vuông bo góc mang ký hiệu trạng thái thiết bị (dùng ở nơi cũ)."""
    def __init__(self, parent: QWidget | None=None):
        super().__init__(parent)
        self.setFixedSize(40, 40)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_state('–', COLORS['neutral_surface'], COLORS['neutral'])
    def set_state(self, mark: str, background: str, color: str) -> None:
        self.setText(mark)
        self.setStyleSheet(f'background: {background}; color: {color}; border-radius: 11px;font-size: 18px; font-weight: 700;')
class RuledRow(QWidget):
    """Dòng có kẻ mảnh bên dưới."""
    def __init__(self, ruled: bool=True, parent: QWidget | None=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.content = QHBoxLayout()
        self.content.setContentsMargins(0, 12, 0, 12)
        self.content.setSpacing(14)
        outer.addLayout(self.content)
        if ruled:
            outer.addWidget(divider('rowRule'))
class NumberedStep(RuledRow):
    def __init__(self, index: int, text: str, ruled: bool=True, parent=None):
        super().__init__(ruled, parent)
        number = label(f'{index:02d}', 'stepIndex')
        number.setFixedWidth(22)
        number.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        body = label(text, 'body', wrap=True)
        self.content.addWidget(number)
        self.content.addWidget(body, 1)
class BulletRow(QWidget):
    """Dòng gạch đầu dòng dùng trong hộp xác nhận."""
    def __init__(self, text: str, parent: QWidget | None=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(11)
        dot = Icon('check', 16, COLORS['accent'])
        row.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(label(text, 'body', wrap=True), 1)
class ChecklistRow(RuledRow):
    def __init__(self, text: str, parent: QWidget | None=None):
        super().__init__(True, parent)
        dot = Icon('check', 16, COLORS['accent'])
        self.content.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
        self.content.addWidget(label(text, 'body', wrap=True), 1)
class StepRow(RuledRow):
    """Một bước của workflow: ○ chờ · ● đang chạy · ✓ xong."""
    PENDING = 'pending'
    ACTIVE = 'active'
    DONE = 'done'
    _MARKS = {PENDING: '○', ACTIVE: '●', DONE: '✓'}
    _MARK_COLORS = {PENDING: COLORS['ink_subtle'], ACTIVE: COLORS['accent'], DONE: COLORS['success']}
    _TEXT_COLORS = {PENDING: COLORS['ink_subtle'], ACTIVE: COLORS['ink'], DONE: COLORS['ink_muted']}
    def __init__(self, text: str, parent: QWidget | None=None):
        super().__init__(True, parent)
        self._mark = QLabel()
        self._mark.setFixedWidth(16)
        self._mark.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._text = QLabel(text)
        self._text.setWordWrap(True)
        self.content.addWidget(self._mark)
        self.content.addWidget(self._text, 1)
        self.set_state(self.PENDING)
    def set_state(self, state: str) -> None:
        self._mark.setText(self._MARKS[state])
        self._mark.setStyleSheet(f'color: {self._MARK_COLORS[state]}; font-size: 13px;')
        weight = 600 if state == self.ACTIVE else 400
        self._text.setStyleSheet(f'color: {self._TEXT_COLORS[state]}; font-size: 13px; font-weight: {weight};')
class PercentLabel(QLabel):
    """Con số phần trăm bằng font mono của brand."""
    def __init__(self, parent: QWidget | None=None):
        super().__init__('0%', parent)
        self.setObjectName('pct')
        self.setFont(mono_font(24))
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        self.setStyleSheet(f"color: {COLORS['accent']};")
    def set_percent(self, value: int | None) -> None:
        self.setText('…' if value is None else f'{value}%')
class FeatureIcon(QWidget):
    """Icon nét mảnh cho thẻ (giữ lại cho tương thích)."""
    def __init__(self, svg: str, size: int=34, parent: QWidget | None=None):
        super().__init__(parent)
        self._pixmap = _render_svg(svg, size)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(0, 0, self._pixmap)
        painter.end()
