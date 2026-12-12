# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\gui\\console_page.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Workspace của luồng gỡ MDM: Stepper ở đầu, ba màn hình bước ở dưới.\n\nDevice rail (sidebar) là thành phần dùng chung ở cấp AppShell, được truyền vào\nđể show_phase còn đồng bộ trạng thái nút của rail theo từng bước.\n"""
from __future__ import annotations
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget
from .console_panes import PrepPane, ResultPane, RunningPane
from .widgets import Stepper
PREP = 'prep'
RUNNING = 'running'
RESULT = 'result'
STEPS = ['Kiểm tra', 'Chuẩn bị', 'Gỡ MDM', 'Xong']
_PHASE_STEP = {PREP: 1, RUNNING: 2, RESULT: 3}
class ConsolePage(QWidget):
    """Ghép Stepper với ba màn hình bước; không tự quyết định gì về workflow."""
    def __init__(self, step_labels: dict, sidebar, parent: QWidget | None=None):
        super().__init__(parent)
        self.sidebar = sidebar
        from PySide6.QtWidgets import QHBoxLayout
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 28, 0, 0)
        column.setSpacing(0)
        stepper_holder = QWidget()
        stepper_holder.setMaximumWidth(880)
        holder_layout = QVBoxLayout(stepper_holder)
        holder_layout.setContentsMargins(40, 0, 40, 0)
        self.stepper = Stepper(STEPS, current=1)
        holder_layout.addWidget(self.stepper)
        centered = QHBoxLayout()
        centered.setContentsMargins(0, 0, 0, 12)
        centered.addStretch(1)
        centered.addWidget(stepper_holder, 10)
        centered.addStretch(1)
        column.addLayout(centered)
        self.stack = QStackedWidget()
        self.prep = PrepPane()
        self.running = RunningPane(step_labels)
        self.result = ResultPane()
        for widget in [self.prep, self.running, self.result]:
            self.stack.addWidget(widget)
        column.addWidget(self.stack, 1)
        self._panes = {PREP: self.prep, RUNNING: self.running, RESULT: self.result}
        self.show_phase(PREP)
    @property
    def phase(self) -> str:
        current = self.stack.currentWidget()
        for name, widget in self._panes.items():
            if widget is current:
                return name
        return PREP
    def show_phase(self, phase: str) -> None:
        self.stack.setCurrentWidget(self._panes[phase])
        self.stepper.set_current(_PHASE_STEP.get(phase, 1))
        if self.sidebar is not None:
            self.sidebar.set_phase(phase)