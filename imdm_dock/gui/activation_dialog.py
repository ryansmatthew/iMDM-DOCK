# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\gui\\activation_dialog.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Dialog khởi động: cập nhật bắt buộc và nhập activation code."""
from __future__ import annotations
from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton, QVBoxLayout
from ..core import update
from ..core.licensing import ERR_CODE_INVALID, ERR_UPDATE_REQUIRED, LicenseClient, LicenseError, StartupGate, VersionInfo, load_activation_code, mask_code, run_startup_gate, save_activation_code, server_url
from ..core.runtime import APP_NAME
from .theme import COLORS
FATAL_ERRORS = frozenset({ERR_UPDATE_REQUIRED})
class StartupGateThread(QThread):
    """Chạy cổng version + activation code ngoài UI thread."""
    gate_finished = Signal(object)
    def __init__(self, app_version: str, code: str | None=None, parent=None):
        super().__init__(parent)
        self.app_version = app_version
        self.code = code
    def run(self) -> None:
        self.gate_finished.emit(run_startup_gate(self.app_version, self.code))
class LegacyUpdateRequiredDialog(QDialog):
    """Chặn cứng khi bản cài đặt không phải bản hiện hành.\n\n    Không có đường \"bỏ qua\": yêu cầu là app cũ thì không được chạy.\n    """
    def __init__(self, current_version: str, version: VersionInfo, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Cần cập nhật')
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)
        title = QLabel('Phiên bản app đã cũ')
        title.setStyleSheet('font-size: 18px; font-weight: 700;')
        layout.addWidget(title)
        detail = QLabel(f"Bạn đang dùng {APP_NAME} {current_version}, bản hiện hành là {version.version or 'mới hơn'}.\nHãy tải và cài bản mới rồi mở lại app.")
        detail.setWordWrap(True)
        layout.addWidget(detail)
        if version.release_notes:
            notes = QLabel(version.release_notes)
            notes.setWordWrap(True)
            notes.setStyleSheet(f"color: {COLORS['muted']};")
            layout.addWidget(notes)
        buttons = QHBoxLayout()
        buttons.addStretch()
        if version.download_url:
            download = QPushButton('Tải bản mới')
            download.setDefault(True)
            download.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(version.download_url)))
            buttons.addWidget(download)
        close = QPushButton('Đóng app')
        close.clicked.connect(self.reject)
        buttons.addWidget(close)
        layout.addLayout(buttons)
class RequiredUpdateThread(QThread):
    """Download and verify a mandatory GitHub update without blocking the UI."""

    progress = Signal(int, int)
    completed = Signal(object)

    def __init__(self, current_version: str, parent=None):
        super().__init__(parent)
        self.current_version = current_version

    def run(self) -> None:
        try:
            info = update.check_for_update(self.current_version)
            if info is None:
                raise update.UpdateError('GitHub chưa có bản cập nhật mới hơn.')
            self.completed.emit(update.download_update(info, progress=self.progress.emit))
        except update.UpdateError as error:
            self.completed.emit(error)


class UpdateRequiredDialog(QDialog):
    """One click downloads, verifies, and starts the mandatory MSI update."""

    def __init__(self, current_version: str, version: VersionInfo, parent=None):
        super().__init__(parent)
        self.current_version = current_version
        self.thread = None
        self.setWindowTitle('Cần cập nhật')
        self.setMinimumWidth(500)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)
        title = QLabel('Phiên bản app đã cũ')
        title.setStyleSheet('font-size: 18px; font-weight: 700;')
        layout.addWidget(title)
        detail = QLabel(
            f"Bạn đang dùng {APP_NAME} {current_version}, bản hiện hành là "
            f"{version.version or 'mới hơn'}. Bấm nút bên dưới để app tự tải, "
            'xác minh và mở trình cài đặt.'
        )
        detail.setWordWrap(True)
        layout.addWidget(detail)
        if version.release_notes:
            notes = QLabel(version.release_notes)
            notes.setWordWrap(True)
            notes.setStyleSheet(f"color: {COLORS['muted']};")
            layout.addWidget(notes)
        self.status = QLabel('')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        layout.addWidget(self.progress)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.download = QPushButton('Tải và cài bản mới')
        self.download.setDefault(True)
        self.download.clicked.connect(self._update)
        buttons.addWidget(self.download)
        self.close_button = QPushButton('Đóng app')
        self.close_button.clicked.connect(self.reject)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)

    def _update(self) -> None:
        if self.thread is not None:
            return
        self.download.setEnabled(False)
        self.close_button.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.status.setText('Đang kiểm tra, tải và xác minh bản cập nhật…')
        self.status.setStyleSheet('')
        self.thread = RequiredUpdateThread(self.current_version, self)
        self.thread.progress.connect(self._progress)
        self.thread.completed.connect(self._completed)
        self.thread.start()

    def _progress(self, received: int, total: int) -> None:
        self.progress.setRange(0, total)
        self.progress.setValue(received)

    def _completed(self, result: object) -> None:
        self.thread = None
        if isinstance(result, update.UpdateError):
            self.status.setText(str(result))
            self.status.setStyleSheet(f"color: {COLORS['danger']};")
            self.download.setEnabled(True)
            self.close_button.setEnabled(True)
            return
        self.status.setText('Đã xác minh MSI. Windows Installer sẽ tự mở sau khi app đóng.')
        self.status.setStyleSheet(f"color: {COLORS['success']};")
        try:
            update.launch_msi_after_exit(result)
        except update.UpdateError as error:
            self.status.setText(str(error))
            self.status.setStyleSheet(f"color: {COLORS['danger']};")
            self.download.setEnabled(True)
            self.close_button.setEnabled(True)
            return
        self.accept()

    def reject(self) -> None:
        if self.thread is not None and self.thread.isRunning():
            self.status.setText('Đang tải bản cập nhật; vui lòng chờ hoàn tất.')
            return
        super().reject()


class ActivationDialog(QDialog):
    """Nhập activation code và xác thực online.\n\n    Chỉ accept() khi server xác nhận code hợp lệ; `gate` giữ kết quả để\n    MainWindow dùng lại mà không phải gọi lại server.\n\n    Không bao giờ điền lại mã đã lưu vào ô nhập: ai ngồi trước máy cũng không\n    đọc được mã đầy đủ, chỉ thấy dạng IMDM-***-XXXX. `change=True` là hộp thoại\n    đổi mã mở từ nút bánh răng: bắt buộc nhập mã mới, Huỷ thì giữ mã cũ.\n    """
    def __init__(self, app_version: str, initial_error: LicenseError | None=None, parent=None, *, change: bool=False):
        super().__init__(parent)
        self.setWindowTitle('Đổi activation code' if change else 'Kích hoạt')
        self.setMinimumWidth(460)
        self.app_version = app_version
        self.change = change
        self.saved_code = load_activation_code()
        self.gate = None
        self.thread = None
        self._submitted_code = ''
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(11)
        title = QLabel('Nhập activation code mới' if change else 'Nhập activation code')
        title.setStyleSheet('font-size: 18px; font-weight: 700;')
        layout.addWidget(title)
        hint = QLabel('Mã do quản trị viên iMDM của tổ chức cấp, dạng IMDM-XXXX-XXXX-XXXX. Mỗi mã chỉ kích hoạt được trên một máy tính.')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        server = QLabel(f'Máy chủ: {server_url()}')
        server.setObjectName('subtitle')
        server.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(server)
        if self.saved_code:
            current = QLabel(f'Mã đang dùng: {mask_code(self.saved_code)}')
            current.setObjectName('subtitle')
            layout.addWidget(current)
        self.code_input = QLineEdit()
        self.code_input.setPlaceholderText('IMDM-XXXX-XXXX-XXXX' if change or not self.saved_code else 'Để trống để thử lại mã đang dùng')
        self.code_input.setClearButtonEnabled(True)
        self.code_input.returnPressed.connect(self._submit)
        layout.addWidget(self.code_input)
        self.status = QLabel('')
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.status)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText('Đổi mã' if change else 'Kích hoạt')
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('Huỷ' if change else 'Thoát')
        self.buttons.accepted.connect(self._submit)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        if initial_error is not None:
            self._show_error(initial_error)
    def _show_error(self, error: LicenseError) -> None:
        text = error.message
        if error.detail:
            text = f'{text}\n{error.detail}'
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {COLORS['danger']};")
    def _set_busy(self, busy: bool) -> None:
        self.code_input.setEnabled(not busy)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not busy)
        if busy:
            self.status.setText('Đang xác thực với máy chủ iMDM…')
            self.status.setStyleSheet('')
    def _submit(self) -> None:
        code = self.code_input.text().strip()
        if not code and (not self.change):
                code = self.saved_code
        if not code:
            self._show_error(LicenseError(ERR_CODE_INVALID, 'Hãy nhập activation code.'))
            return
        else:
            if self.thread is not None and self.thread.isRunning():
                return
            else:
                self._submitted_code = code
                self._set_busy(True)
                self.thread = StartupGateThread(self.app_version, code, self)
                self.thread.gate_finished.connect(self._on_gate)
                self.thread.start()
    def _on_gate(self, gate: StartupGate) -> None:
        self._set_busy(False)
        self.thread = None
        self.gate = gate
        if gate.ok:
            save_activation_code(self._submitted_code)
            self.accept()
        else:
            self._show_error(gate.error or LicenseError(ERR_CODE_INVALID))
class DeviceCheckThread(QThread):
    """Cổng 3: iPhone đang cắm có thuộc tổ chức cấp code không."""
    check_finished = Signal(object)
    def __init__(self, code: str, serial_number: str, imei: str, udid: str, parent=None, *, ios_version: str=''):
        super().__init__(parent)
        self.code = code
        self.serial_number = serial_number
        self.imei = imei
        self.udid = udid
        self.ios_version = ios_version
    def run(self) -> None:
        try:
            self.check_finished.emit(LicenseClient().check_device(self.code, serial_number=self.serial_number, imei=self.imei, udid=self.udid, ios_version=self.ios_version))
        except LicenseError as exc:
            self.check_finished.emit(exc)
