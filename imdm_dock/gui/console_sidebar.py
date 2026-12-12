# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\gui\\console_sidebar.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Device rail: thiết bị đang cắm + kết quả đối chiếu iMDM + nút phụ trợ.\n\nTheo design system là DevicePanel cố định bên trái (rail-width 320px, nền\nbg-000). Giữ nguyên API công khai mà controller và test dựa vào: `badge`,\n`title`, `subtitle`, `gate`, `set_facts`/`facts_text`, `set_gate`,\n`set_identity`, `set_status`, `set_phase`, và các nút trust/refresh/cancel/log.\n"""
from __future__ import annotations
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QScrollArea, QVBoxLayout, QWidget
from .theme import COLORS, LAYOUT
from .widgets import FactGrid, IconTile, divider, label
SIDEBAR_WIDTH = LAYOUT['rail_width']
LOG_NOTE = 'Diễn biến chi tiết được ghi vào file log của lần chạy.'
MONO_FACT_KEYS = frozenset({'Serial', 'iOS', 'Model'})
COPY_FACT_KEYS = frozenset({'Serial'})
_GATE_TONES = {'neutral': (COLORS['surface_100'], COLORS['ink_muted']), 'success': (COLORS['success_soft'], COLORS['success']), 'warning': (COLORS['warning_soft'], COLORS['warning']), 'danger': (COLORS['danger_soft'], COLORS['danger'])}
_MARK_ICONS = {'✓': ('check', COLORS['success_soft'], COLORS['success']), '×': ('x', COLORS['danger_soft'], COLORS['danger']), '!': ('alert', COLORS['warning_soft'], COLORS['warning']), '↻': ('refresh', COLORS['accent_soft'], COLORS['accent']), '–': ('device', COLORS['surface_200'], COLORS['ink_muted'])}
class _StateBadge:
    """Bộ chuyển tiếp giữ API set_state(mark, bg, color) cũ, vẽ bằng IconTile."""
    def __init__(self, tile: IconTile):
        self._tile = tile
    def set_state(self, mark: str, background: str, color: str) -> None:
        icon, bg, fg = _MARK_ICONS.get(mark, ('device', background, color))
        self._tile.set_icon(icon, bg, fg)
class ConsoleSidebar(QFrame):
    """DevicePanel: danh tính thiết bị + đối chiếu iMDM + nút theo giai đoạn."""
    def __init__(self, parent: QWidget | None=None):
        super().__init__(parent)
        self.setObjectName('rail')
        self.setFixedWidth(SIDEBAR_WIDTH)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        host = QWidget()
        column = QVBoxLayout(host)
        column.setContentsMargins(24, 24, 24, 24)
        column.setSpacing(24)
        scroll.setWidget(host)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(12)
        self._tile = IconTile('device', 44, 22, COLORS['surface_200'], COLORS['ink_muted'])
        self.badge = _StateBadge(self._tile)
        head.addWidget(self._tile, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(4)
        self.title = label('Đang tìm iPhone…', 'deviceName', wrap=True)
        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(6)
        self._dot = QFrame()
        self._dot.setFixedSize(8, 8)
        self._dot_holder = QWidget()
        self._dot_holder.setFixedWidth(8)
        dot_box = QVBoxLayout(self._dot_holder)
        dot_box.setContentsMargins(0, 0, 0, 0)
        dot_box.setSpacing(0)
        dot_box.addWidget(self._dot, 0, Qt.AlignmentFlag.AlignVCenter)
        self.subtitle = label('Cắm một iPhone bằng cáp USB.', 'small', wrap=True)
        self.subtitle.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        status_row.addWidget(self._dot_holder, 0, Qt.AlignmentFlag.AlignTop)
        status_row.addWidget(self.subtitle, 1)
        text.addWidget(self.title)
        text.addLayout(status_row)
        head.addLayout(text, 1)
        column.addLayout(head)
        self._facts_divider = divider()
        column.addWidget(self._facts_divider)
        self._facts = FactGrid()
        column.addWidget(self._facts)
        self.gate = label('', 'small', wrap=True)
        self.gate.setObjectName('gate')
        column.addWidget(self.gate)
        self._gate_tone = None
        self._phase = 'prep'
        self.trust_button = QPushButton('Yêu cầu tin cậy')
        self.trust_button.hide()
        column.addWidget(self.trust_button)
        column.addStretch(1)
        self.log_note = label(LOG_NOTE, 'subtle', wrap=True)
        self.log_note.hide()
        column.addWidget(self.log_note)
        self.refresh_button = QPushButton('Kiểm tra lại')
        column.addWidget(self.refresh_button)
        self.cancel_button = QPushButton('Huỷ')
        self.cancel_button.hide()
        column.addWidget(self.cancel_button)
        self.open_log_button = QPushButton('Mở file log')
        self.open_log_button.hide()
        column.addWidget(self.open_log_button)
        self._set_dot(COLORS['ink_muted'])
        self.set_gate(None, '')
    def _set_dot(self, color: str) -> None:
        self._dot.setStyleSheet(f'background: {color}; border-radius: 4px;')
        self._dot_holder.setFixedHeight(max(self.subtitle.fontMetrics().lineSpacing(), self._dot.height()))
    def set_identity(self, title: str, subtitle: str, color: str) -> None:
        self.title.setText(title)
        self.subtitle.setText(subtitle)
        self.subtitle.setStyleSheet(f'color: {color}; font-size: 13px;')
        self._set_dot(color)
    def set_facts(self, facts: list[tuple[str, str]]) -> None:
        self._facts.set_facts(facts, MONO_FACT_KEYS, COPY_FACT_KEYS)
        self._facts.setVisible(bool(facts))
        self._facts_divider.setVisible(bool(facts))
    def facts_text(self) -> str:
        """Toàn bộ bảng thông tin dưới dạng chữ — dùng cho log và test."""
        return self._facts.facts_text()
    def set_gate(self, tone: str | None, text: str) -> None:
        """`tone` None = xoá kết quả đối chiếu iMDM."""
        self._gate_tone = tone if text else None
        self.gate.setText(text)
        if self._gate_tone is not None:
            bg, fg = _GATE_TONES[tone]
            self.gate.setStyleSheet(f"background: {bg}; color: {fg}; border: 1px solid {COLORS['line_strong']};border-radius: 10px; padding: 12px 14px; font-size: 12px; font-weight: 500;")
        self._sync_gate()
    def _sync_gate(self) -> None:
        visible = self._gate_tone is not None and self._phase == 'prep'
        self.gate.setVisible(visible)
    def set_status(self, text: str, color: str) -> None:
        self.subtitle.setText(text)
        self.subtitle.setStyleSheet(f'color: {color}; font-size: 13px;')
        self._set_dot(color)
    def set_phase(self, phase: str) -> None:
        self._phase = phase
        running = phase == 'running'
        self.log_note.setVisible(running)
        self.cancel_button.setVisible(running)
        self.refresh_button.setVisible(phase == 'prep')
        self.open_log_button.setVisible(phase == 'result')
        if phase != 'prep':
            self.trust_button.setVisible(False)
        self._sync_gate()