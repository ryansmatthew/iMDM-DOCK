"""User-consented signed MSI updates from GitHub Releases."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton, QProgressBar, QTextBrowser, QVBoxLayout

from ..core import update
from ..core.runtime import APP_NAME
from .theme import COLORS


class UpdateCheckThread(QThread):
    checked = Signal(object)

    def __init__(self, current_version: str, parent=None):
        super().__init__(parent)
        self.current_version = current_version

    def run(self) -> None:
        try:
            self.checked.emit(update.check_for_update(self.current_version))
        except update.UpdateError as error:
            self.checked.emit(error)


class UpdateDownloadThread(QThread):
    progress = Signal(int, int)
    finished = Signal(object)

    def __init__(self, info: update.UpdateInfo, parent=None):
        super().__init__(parent)
        self.info = info

    def run(self) -> None:
        try:
            self.finished.emit(update.download_update(self.info, progress=self.progress.emit))
        except update.UpdateError as error:
            self.finished.emit(error)


class UpdateDialog(QDialog):
    """Download only after an explicit click; install only after a second click."""

    def __init__(self, current_version: str, info: update.UpdateInfo, parent=None):
        super().__init__(parent)
        self.current_version = current_version
        self.info = info
        self.downloaded: Path | None = None
        self.thread: UpdateDownloadThread | None = None
        self.setWindowTitle('Cập nhật iMDM Dock')
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)
        title = QLabel(f'Có bản mới: {info.version}')
        title.setStyleSheet('font-size: 18px; font-weight: 700;')
        layout.addWidget(title)
        detail = QLabel(f'Bạn đang dùng {APP_NAME} {current_version}. MSI sẽ được tải từ GitHub Release, xác minh chữ ký manifest và SHA-256 trước khi cài.')
        detail.setWordWrap(True)
        layout.addWidget(detail)
        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        self.notes.setMarkdown(info.notes or 'Không có ghi chú phát hành.')
        self.notes.setMinimumHeight(110)
        layout.addWidget(self.notes)
        self.status = QLabel('Bản cập nhật chưa được tải.')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        layout.addWidget(self.progress)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.download = QPushButton('Tải và xác minh')
        self.download.setDefault(True)
        self.download.clicked.connect(self._download)
        buttons.addWidget(self.download)
        self.install = QPushButton('Cài và thoát app')
        self.install.setEnabled(False)
        self.install.clicked.connect(self._install)
        buttons.addWidget(self.install)
        self.close_button = QPushButton('Để sau')
        self.close_button.clicked.connect(self.reject)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)

    def _download(self) -> None:
        if self.thread is not None:
            return
        self.download.setEnabled(False)
        self.close_button.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, self.info.size)
        self.status.setText('Đang tải và xác minh MSI…')
        self.thread = UpdateDownloadThread(self.info, self)
        self.thread.progress.connect(self._progress)
        self.thread.finished.connect(self._downloaded)
        self.thread.start()

    def _progress(self, received: int, total: int) -> None:
        self.progress.setRange(0, total)
        self.progress.setValue(received)

    def _downloaded(self, result: object) -> None:
        self.thread = None
        self.close_button.setEnabled(True)
        if isinstance(result, update.UpdateError):
            self.status.setText(str(result))
            self.status.setStyleSheet(f"color: {COLORS['danger']};")
            self.download.setEnabled(True)
            return
        self.downloaded = Path(result)
        self.status.setText('MSI đã được xác minh. Bấm “Cài và thoát app” để Windows Installer chạy sau khi app đóng.')
        self.status.setStyleSheet(f"color: {COLORS['success']};")
        self.install.setEnabled(True)

    def _install(self) -> None:
        if self.downloaded is None:
            return
        try:
            update.launch_msi_after_exit(self.downloaded)
        except update.UpdateError as error:
            self.status.setText(str(error))
            self.status.setStyleSheet(f"color: {COLORS['danger']};")
            return
        self.accept()

    def reject(self) -> None:
        if self.thread is not None and self.thread.isRunning():
            self.status.setText('Đang tải bản cập nhật; hãy chờ tải xong hoặc đóng ứng dụng sau khi hoàn tất.')
            return
        super().reject()
