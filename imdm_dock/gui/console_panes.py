"""Ba màn hình của luồng gỡ MDM: Chuẩn bị · Đang gỡ · Xong.

Mỗi màn là một bước của Stepper: thân cuộn được ở trên, một ActionBar dính đáy
với đúng một nút primary. "Kiểm tra" (đối chiếu iMDM) diễn ra ở device rail
trước khi tới màn Chuẩn bị.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .theme import COLORS
from .widgets import ActionBar, Checklist, IconTile, PageHeading, PercentLabel, StepRow, label


PREP_STEPS = (
    'Đã xoá máy trên hệ thống iMDM',
    'Vào iMDM bật iTunes cho máy (làm trước khi gỡ)',
    'Tắt “Tìm iPhone”: Cài đặt → tên bạn → Tìm → tắt Tìm iPhone',
    'Cắm cáp Apple vào cổng sau máy tính, mở khoá và bấm Tin cậy',
    'Tự động khoá → Không bao giờ. Giữ màn hình sáng suốt lúc chạy',
    'Không rút cáp khi đang chạy. Pin iPhone trên 50%',
)
AUTHORIZATION_TEXT = 'Tôi xác nhận thiết bị thuộc sở hữu tổ chức và được phê duyệt thu hồi.'
FAIL_BANNER = 'Chưa gỡ xong — đừng trả máy cho khách.'
_MARK_ICONS = {'✓': 'check', '×': 'x', '!': 'alert', '–': 'device'}


def _scroll_body(spacing: int=24) -> tuple[QWidget, QVBoxLayout]:
    """Vùng thân cuộn được, canh giữa theo content-max của design system."""
    page = QWidget()
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    outer.addWidget(scroll)
    holder = QWidget()
    center = QHBoxLayout(holder)
    center.setContentsMargins(0, 0, 0, 0)
    inner = QWidget()
    inner.setMaximumWidth(880)
    column = QVBoxLayout(inner)
    column.setContentsMargins(40, 40, 40, 24)
    column.setSpacing(spacing)
    center.addStretch(1)
    center.addWidget(inner, 10)
    center.addStretch(1)
    scroll.setWidget(holder)
    return page, column


class PrepPane(QWidget):
    """Màn Chuẩn bị: checklist + ô xác nhận, ActionBar có nút Bắt đầu."""

    def __init__(self, parent: QWidget | None=None):
        super().__init__(parent)
        shell = QVBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        page, column = _scroll_body()
        column.addWidget(PageHeading('Chuẩn bị trước khi chạy', 'Làm theo thứ tự. Bỏ bước nào cũng làm lần chạy thất bại.'))
        items = [{'text': text, 'checkable': False} for text in PREP_STEPS]
        items.append({'text': AUTHORIZATION_TEXT, 'confirm': True})
        self.checklist = Checklist(items)
        column.addWidget(self.checklist)
        self.authorization = self.checklist._items[-1].checkbox
        self.ios_warning = label('', 'warning', wrap=True)
        self.ios_warning.hide()
        column.addWidget(self.ios_warning)
        column.addStretch(1)
        shell.addWidget(page, 1)
        self.actionbar = ActionBar()
        self.actionbar.set_status('Xác nhận thiết bị để bắt đầu.')
        self.actionbar.set_primary('Bắt đầu gỡ MDM', enabled=False)
        self.start_button = self.actionbar.primary
        shell.addWidget(self.actionbar)

    def show_ios_warning(self, text: str) -> None:
        self.ios_warning.setText(text)
        self.ios_warning.setVisible(bool(text))

    def set_status(self, text: str, tone: str='muted') -> None:
        self.actionbar.set_status(text, tone)


class RunningPane(QWidget):
    """Màn Đang gỡ: bước hiện tại, phần trăm, tiến trình từng bước."""

    def __init__(self, step_labels: dict, parent: QWidget | None=None):
        super().__init__(parent)
        shell = QVBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        page, column = _scroll_body()
        column.addWidget(PageHeading('Đang gỡ MDM', 'Mất khoảng 1 phút. iPhone sẽ khởi động lại.'))
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(16)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(4)
        self.counter = label('', 'eyebrow')
        self.stage_label = label('Đang chuẩn bị…', 'sectionTitle', wrap=True)
        text.addWidget(self.counter)
        text.addWidget(self.stage_label)
        header.addLayout(text, 1)
        self.percent = PercentLabel()
        header.addWidget(self.percent, 0, Qt.AlignmentFlag.AlignBottom)
        column.addLayout(header)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        column.addWidget(self.progress)
        rows = QVBoxLayout()
        rows.setContentsMargins(0, 8, 0, 0)
        rows.setSpacing(0)
        self.step_rows = {}
        for stage, text_label in step_labels.items():
            row = StepRow(text_label)
            self.step_rows[stage] = row
            rows.addWidget(row)
        column.addLayout(rows)
        column.addStretch(1)
        shell.addWidget(page, 1)
        self.actionbar = ActionBar()
        self.actionbar.set_status('Đang xử lý — không rút cáp, giữ màn hình sáng.', 'accent')
        self.actionbar.set_primary('Đang chạy…', enabled=False)
        shell.addWidget(self.actionbar)
        self._total = len(step_labels)

    def set_active_stage(self, stage, index: int, title: str) -> None:
        self.counter.setText(f'BƯỚC {index + 1} / {self._total}')
        self.stage_label.setText(title)
        self.actionbar.set_status(f'{title} — không rút cáp, giữ màn hình sáng.', 'accent')
        for position, (key, row) in enumerate(self.step_rows.items()):
            if key is stage:
                row.set_state(StepRow.ACTIVE)
                continue
            if not position < index:
                continue
            row.set_state(StepRow.DONE)

    def reset(self) -> None:
        self.counter.setText('')
        self.stage_label.setText('Đang chuẩn bị…')
        self.percent.set_percent(0)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        for row in self.step_rows.values():
            row.set_state(StepRow.PENDING)


class VerdictCard(QFrame):
    """Thẻ kết quả: ô icon theo tông + verdict + thông điệp."""

    def __init__(self, parent: QWidget | None=None):
        super().__init__(parent)
        self.setObjectName('resultCard')
        row = QHBoxLayout(self)
        row.setContentsMargins(24, 24, 24, 24)
        row.setSpacing(16)
        self.tile = IconTile('device', 44, 24, COLORS['surface_200'], COLORS['ink_muted'])
        row.addWidget(self.tile, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(4)
        self.text_label = label('', 'sectionTitle', wrap=True)
        self.message = label('', 'body', wrap=True)
        self.message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text.addWidget(self.text_label)
        text.addWidget(self.message)
        row.addLayout(text, 1)

    def set_verdict(self, text: str, mark: str, foreground: str, background: str) -> None:
        icon = _MARK_ICONS.get(mark, 'device')
        self.tile.set_icon(icon, background, foreground)
        border = background if mark == '×' else COLORS['line_strong']
        self.setStyleSheet(f"QFrame#resultCard {{ background: {COLORS['surface_100']};border: 1px solid {border}; border-radius: 14px; }}")
        self.text_label.setText(text)
        self.text_label.setStyleSheet(f'color: {foreground}; font-size: 18px; font-weight: 600;')


class ResultPane(QWidget):
    """Màn Xong: verdict + checklist kiểm tra lại, ActionBar Máy tiếp theo."""

    def __init__(self, parent: QWidget | None=None):
        super().__init__(parent)
        shell = QVBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        page, column = _scroll_body()
        column.addWidget(PageHeading('Xong'))
        self.verdict = VerdictCard()
        self.message = self.verdict.message
        column.addWidget(self.verdict)
        self.banner = label(FAIL_BANNER, 'banner', wrap=True)
        self.banner.hide()
        column.addWidget(self.banner)
        self.checklist_title = label('', 'eyebrow')
        column.addWidget(self.checklist_title)
        self.checklist = Checklist([])
        column.addWidget(self.checklist)
        column.addStretch(1)
        shell.addWidget(page, 1)
        self.actionbar = ActionBar()
        self.actionbar.set_status('Có thể rút cáp.', 'success')
        self.actionbar.set_secondary('Về trang chủ')
        self.actionbar.set_primary('Máy tiếp theo')
        self.next_button = self.actionbar.primary
        self.home_button = self.actionbar.secondary
        shell.addWidget(self.actionbar)

    def set_checklist(self, title: str, lines: tuple[str, ...]) -> None:
        self.checklist_title.setText(title.upper())
        self.checklist.set_items([{'text': line, 'checkable': False} for line in lines])

    def checklist_text(self) -> str:
        return '\n'.join(item.findChild(QLabel).text() for item in self.checklist._items if not item.findChild(QLabel) is None)

    def set_failed(self, failed: bool) -> None:
        self.banner.setVisible(failed)
        self.next_button.setText('Chạy lại' if failed else 'Máy tiếp theo')
        if failed:
            self.actionbar.set_status('Chưa gỡ xong — đừng trả máy.', 'danger')
            return
        self.actionbar.set_status('Có thể rút cáp.', 'success')


VERDICT_TONES = {
    'pass': (COLORS['success'], COLORS['success_soft'], '✓'),
    'fail': (COLORS['danger'], COLORS['danger_soft'], '×'),
    'warn': (COLORS['warning'], COLORS['warning_soft'], '!'),
    'neutral': (COLORS['ink_muted'], COLORS['surface_200'], '–'),
}
