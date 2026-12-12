# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\gui\\main_window.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Main window cho iMDM Dock — AppShell theo design system iMDM.\n\nBố cục: AppHeader trên cùng, DevicePanel (rail) cố định bên trái, workspace bên\nphải đổi giữa Trang chủ / Enroll / Console gỡ MDM. Console gỡ MDM chạy theo\nStepper (Kiểm tra → Chuẩn bị → Gỡ MDM → Xong) với ActionBar dính đáy mỗi màn.\n\nToàn bộ logic điều khiển (device monitor, cổng 3 đối chiếu iMDM, workflow,\nbáo cáo) giữ nguyên; chỉ tầng view đổi sang AppShell.\n"""
from __future__ import annotations
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QCloseEvent, QCursor, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QStackedWidget, QVBoxLayout, QWidget
from .. import VERSION_LABEL, __version__
from ..core import applog
from ..core.device import UNTRUSTED_HINT
from ..core.licensing import ACTION_UNMANAGE, ERR_NETWORK, ERR_RATE_LIMITED, ERR_SERVER, ERR_UPDATE_REQUIRED, DeviceCheck, LicenseError, StartupGate, load_activation_code
from ..core.models import DeviceSnapshot, DeviceState, ResultStatus, UnmanageOptions, WorkflowEvent, WorkflowStage
from ..core.runtime import APP_NAME, DEFAULT_TEMPLATE, create_run_directory, default_runs_root
from .activation_dialog import ActivationDialog, DeviceCheckThread
from .update_dialog import UpdateCheckThread, UpdateDialog
from .backdrop import Backdrop
from .confirm_dialog import ConfirmUnmanageDialog
from .console_page import PREP, RESULT, RUNNING, ConsolePage
from .console_panes import PREP_STEPS, VERDICT_TONES
from .console_sidebar import ConsoleSidebar
from .enrollment_page import EnrollmentPage
from .launcher_page import LauncherPage
from .theme import COLORS, LAYOUT, base_font, load_fonts, stylesheet
from .top_bar import TopBar
from .widgets import label
from .workers import ActivityReportThread, DeviceMonitorThread, PairingThread, PreflightThread, WorkflowThread
log = applog.get('ui')
STEP_LABELS = {WorkflowStage.PREFLIGHT: 'Kiểm tra thiết bị', WorkflowStage.ENCRYPTION: 'Chuẩn bị bảo mật', WorkflowStage.PREPARE: 'Chuẩn bị dữ liệu', WorkflowStage.RESTORE: 'Áp dụng lên iPhone', WorkflowStage.VERIFY: 'Kết nối lại và kiểm tra'}
FEATURE_UNMANAGE = 'Gỡ MDM'
FEATURE_ENROLLMENT = 'Đưa iPhone vào quản lý'
STATE_TITLES = {DeviceState.DISCONNECTED: 'Chưa tìm thấy iPhone', DeviceState.MULTIPLE: 'Đang cắm nhiều iPhone', DeviceState.UNTRUSTED: 'iPhone chưa Trust máy tính', DeviceState.LOCKED: 'iPhone đang khoá', DeviceState.ERROR: 'Không đọc được thiết bị'}
BADGE_STYLES = {DeviceState.DISCONNECTED: ('–', COLORS['neutral_surface'], COLORS['neutral']), DeviceState.MULTIPLE: ('!', COLORS['warning_surface'], COLORS['warning']), DeviceState.UNTRUSTED: ('!', COLORS['warning_surface'], COLORS['warning']), DeviceState.LOCKED: ('!', COLORS['warning_surface'], COLORS['warning']), DeviceState.READY: ('✓', COLORS['success_surface'], COLORS['success']), DeviceState.ERROR: ('×', COLORS['danger_surface'], COLORS['danger'])}
VERDICT_LABELS = {ResultStatus.PASS: ('PASS', 'pass'), ResultStatus.FAIL: ('FAIL', 'fail'), ResultStatus.INCONCLUSIVE: ('INCONCLUSIVE', 'warn'), ResultStatus.CANCELLED: ('ĐÃ HUỶ', 'neutral')}
PASS_CHECKLIST = ('Đầu Cài đặt không còn dòng “được giám sát và quản lý bởi…”', 'Cài đặt → VPN & Quản lý thiết bị: không còn profile MDM', 'Ảnh, ứng dụng, mật khẩu, cài đặt vẫn còn nguyên')
FAIL_CHECKLIST = ('Đã tắt Tìm iPhone (Find My)', 'Máy đã được xoá trên hệ thống iMDM', 'iPhone đang mở khoá, màn hình sáng, cáp không lỏng')
COPYRIGHT_TEXT = 'Bản quyền công cụ thuộc về Công Ty TNHH IMDM.VN | <a href=\"https://imdm.vn\" style=\"color: {link}; text-decoration: none;\">https://imdm.vn</a> | 0386 999 554'
MASTER_BANNER = 'Đang dùng CODE MASTER (nội bộ): iMDM cho phép mọi iPhone, không đối chiếu danh sách đã xoá hay đăng ký trước. Mọi lượt chạy vẫn được ghi lịch sử.'
MASTER_PREP_STEP = 'Kiểm tra gán ABM/ADE: máy còn được gán có thể đăng ký quản lý lại'
DEVICE_CHECK_RETRY_SCHEDULE = (5, 15, 60)
TRANSIENT_CHECK_ERRORS = frozenset({ERR_NETWORK, ERR_SERVER, ERR_RATE_LIMITED})
def _trust_word(trusted: bool | None) -> str:
    """Ba trạng thái khác nhau — None là CHƯA BIẾT, không phải \"chưa tin cậy\".\n\n    Chỉ máy READY mới chắc chắn đã Trust (đọc được lockdown value). Máy đang\n    khoá hoặc lỗi đọc cho `None`: khẳng định \"chưa tin cậy\" ở đó là bịa.\n    """
    if trusted is True:
        return 'đã tin cậy'
    else:
        if trusted is False:
            return 'chưa tin cậy'
        else:
            return 'chưa xác định'
class MainWindow(QMainWindow):
    def __init__(self, gate: StartupGate | None=None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(1040, 680)
        self.resize(1240, 780)
        self._center_on_screen()
        self.snapshot = DeviceSnapshot(DeviceState.DISCONNECTED)
        self.monitor = None
        self.pairing_thread = None
        self.workflow_thread = None
        self.preflight_thread = None
        self.report_thread = None
        self.current_result = None
        self.restore_locked = False
        self.colors = COLORS
        self.gate = gate
        self.activation_code = load_activation_code()
        self.device_check = None
        self.device_check_error = None
        self.device_check_thread = None
        self._checked_identity = None
        self._device_check_attempts = 0
        self._device_check_retry = QTimer(self)
        self._device_check_retry.setSingleShot(True)
        self._device_check_retry.timeout.connect(self._retry_device_check)
        self.update_thread = None
        self._apply_style()
        self._build_ui()
        self._apply_license()
        self._show_launcher()
        # A background check never blocks activation or an iPhone workflow.
        QTimer.singleShot(1500, lambda: self._check_update(silent=True))
    def _center_on_screen(self) -> None:
        """Mở ở giữa màn hình đang có con trỏ; màn nhỏ thì thu cửa sổ cho vừa."""
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        else:
            available = screen.availableGeometry()
            self.resize(max(self.minimumWidth(), min(self.width(), available.width())), max(self.minimumHeight(), min(self.height(), available.height())))
            frame = self.frameGeometry()
            frame.moveCenter(available.center())
            self.move(max(frame.left(), available.left()), max(frame.top(), available.top()))
    def _build_ui(self) -> None:
        root = Backdrop()
        self.setCentralWidget(root)
        column = QVBoxLayout(root)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.top_bar = TopBar()
        self.top_bar.back_requested.connect(self._show_launcher)
        self.top_bar.settings_requested.connect(self._change_activation_code)
        self.top_bar.update_requested.connect(self._check_update)
        column.addWidget(self.top_bar)
        self.master_banner = label(MASTER_BANNER, 'warning')
        self.master_banner.setWordWrap(True)
        self.master_banner.hide()
        column.addWidget(self.master_banner)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.rail = ConsoleSidebar()
        body.addWidget(self.rail)
        edge = QWidget()
        edge.setFixedWidth(1)
        edge.setStyleSheet(f"background: {COLORS['line']};")
        body.addWidget(edge)
        self.stack = QStackedWidget()
        self.launcher_page = LauncherPage()
        self.launcher_page.unmanage_requested.connect(self._open_unmanage)
        self.launcher_page.enrollment_requested.connect(self._open_enrollment)
        self.enrollment_page = EnrollmentPage()
        self.enrollment_page.busy_changed.connect(self._enrollment_busy_changed)
        self.enrollment_page.snapshot_changed.connect(self._on_enrollment_snapshot)
        self.enrollment_page.interactive_changed.connect(self._on_enrollment_interactive)
        self.console = ConsolePage(STEP_LABELS, self.rail)
        for page in [self.launcher_page, self.enrollment_page, self.console]:
            self.stack.addWidget(page)
        body.addWidget(self.stack, 1)
        workspace = QWidget()
        workspace.setObjectName('workspace')
        workspace.setLayout(body)
        column.addWidget(workspace, 1)
        column.addWidget(self._build_footer())
        self.ready_page = self.console.prep
        self.running_page = self.console.running
        self.result_page = self.console.result
        self.start_button = self.console.prep.start_button
        self.authorization = self.console.prep.authorization
        self.progress = self.console.running.progress
        self.step_items = self.console.running.step_rows
        self.device_state = self.rail.title
        self.device_detail = self.rail.subtitle
        self.device_check_label = self.rail.gate
        self.trust_button = self.rail.trust_button
        self.refresh_button = self.rail.refresh_button
        self.cancel_button = self.rail.cancel_button
        self.result_title = self.console.result.verdict.text_label
        self.result_message = self.console.result.message
        self.authorization.stateChanged.connect(self._update_start_enabled)
        self.start_button.clicked.connect(self._start_workflow)
        self.trust_button.clicked.connect(self._request_pairing)
        self.refresh_button.clicked.connect(self._refresh_device)
        self.cancel_button.clicked.connect(self._cancel_workflow)
        self.rail.open_log_button.clicked.connect(self._open_log)
        self.console.result.next_button.clicked.connect(self._reset)
        self.console.result.home_button.clicked.connect(self._show_launcher)
    def _build_footer(self) -> QWidget:
        """Chân cửa sổ: dòng bản quyền bên trái, phiên bản app bên phải."""
        # ***<module>.MainWindow._build_footer: Failure: Different bytecode
        footer = QWidget()
        footer.setObjectName('footer')
        footer.setStyleSheet(f"QWidget#footer {{ border-top: 1px solid {COLORS['line']}; }}")
        row = QHBoxLayout(footer)
        row.setContentsMargins(24, 6, 24, 6)
        self.copyright_label = QLabel(COPYRIGHT_TEXT.format(link=COLORS['accent']))
        self.copyright_label.setTextFormat(Qt.TextFormat.RichText)
        self.copyright_label.setOpenExternalLinks(True)
        self.copyright_label.setStyleSheet(f"color: {COLORS['ink_muted']}; font-size: 12px;")
        row.addWidget(self.copyright_label)
        row.addStretch(1)
        version = QLabel(VERSION_LABEL)
        version.setStyleSheet(f"color: {COLORS['ink_subtle']}; font-size: 12px;")
        row.addWidget(version)
        return footer
    @property
    def is_master(self) -> bool:
        activation = self.gate.activation if self.gate else None
        return bool(activation and activation.is_master)
    def _org_lines(self) -> tuple[str, str]:
        """(tên tổ chức, tenant ID) cho góc phải header."""
        activation = self.gate.activation if self.gate else None
        if activation is None:
            return ('', '')
        else:
            name = activation.tenant_name
            if activation.is_master:
                name = f'{name} · CODE MASTER' if name else 'CODE MASTER'
            return (name, activation.tenant_id)
    def _change_activation_code(self) -> None:
        """Nút bánh răng: nhập code mới; Huỷ hoặc code sai thì giữ nguyên code cũ.\n\n        Không cho đổi khi đang có tác vụ trên iPhone: preflight, báo cáo và\n        cổng của lượt đang chạy phải cùng một code từ đầu tới cuối.\n        """
        busy = self.restore_locked or self.enrollment_page.busy or (self.workflow_thread is not None and self.workflow_thread.isRunning()) or (self.preflight_thread is not None and self.preflight_thread.isRunning())
        if busy:
            QMessageBox.information(self, 'Đang xử lý iPhone', 'Chờ thao tác hiện tại xong rồi mới đổi activation code.')
            return
        else:
            dialog = ActivationDialog(__version__, parent=self, change=True)
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.gate is None:
                return None
            else:
                self.gate = dialog.gate
                self.activation_code = load_activation_code()
                log.info('đổi activation code — tổ chức=%s master=%s', self.gate.activation.tenant_name if self.gate.activation else '?', self.is_master)
                self._apply_license()
                if self.stack.currentWidget() is self.console and self.console.phase == PREP:
                    self._restart_monitor()
                else:
                    self._reset_device_check()
    def _update_busy(self) -> bool:
        return self.restore_locked or self.enrollment_page.busy or any((
            self.workflow_thread is not None and self.workflow_thread.isRunning(),
            self.preflight_thread is not None and self.preflight_thread.isRunning(),
            self.pairing_thread is not None and self.pairing_thread.isRunning(),
        ))
    def _check_update(self, silent: bool=False) -> None:
        """Only check while the app owns no device-changing operation."""
        if self._update_busy():
            if not silent:
                QMessageBox.information(self, 'Đang xử lý iPhone', 'Chờ thao tác hiện tại hoàn tất rồi mới kiểm tra cập nhật.')
            return
        if self.update_thread is not None and self.update_thread.isRunning():
            return
        self.top_bar.update_button.setEnabled(False)
        self.update_thread = UpdateCheckThread(__version__, self)
        self.update_thread.checked.connect(lambda result: self._update_checked(result, silent))
        self.update_thread.start()
    def _update_checked(self, result, silent: bool) -> None:
        self.update_thread = None
        self.top_bar.update_button.setEnabled(not self._update_busy())
        from ..core.update import UpdateError
        if isinstance(result, UpdateError):
            log.warning('kiểm tra cập nhật thất bại: %s', result)
            if not silent:
                QMessageBox.warning(self, 'Không kiểm tra được cập nhật', str(result))
            return
        if result is None:
            if not silent:
                QMessageBox.information(self, 'iMDM Dock', 'Bạn đang dùng bản mới nhất.')
            return
        dialog = UpdateDialog(__version__, result, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            log.info('MSI %s đã xác minh; thoát app để Windows Installer chạy', result.version)
            QApplication.instance().quit()
    def _apply_license(self) -> None:
        """Một app cho mọi người: quyền do loại activation code quyết định.\n\n        Code tổ chức: đối chiếu danh sách đã xoá (gỡ) / đăng ký trước (enroll).\n        Code master: server luôn cho qua; app hiện banner cảnh báo và mở ô máy\n        chủ MDM ở Enroll để đối chiếu với đúng server của tổ chức.\n        """
        master = self.is_master
        self.top_bar.set_org(*self._org_lines())
        self.master_banner.setVisible(master)
        self.enrollment_page.set_license(self.activation_code, master=master)
        for text in self.console.prep.findChildren(QLabel):
            if master and text.text() == PREP_STEPS[0]:
                text.setText(MASTER_PREP_STEP)
            else:
                if not master and text.text() == MASTER_PREP_STEP:
                        text.setText(PREP_STEPS[0])
    def _apply_style(self) -> None:
        """Chủ đề tối theo bộ nhận diện, không đổi theo palette hệ điều hành."""
        load_fonts()
        app = QApplication.instance()
        if app is not None:
            app.setFont(base_font())
            app.setStyleSheet(stylesheet())
        else:
            self.setStyleSheet(stylesheet())
    def _show_launcher(self) -> None:
        if self.restore_locked or self.enrollment_page.busy:
            return None
        else:
            self.snapshot = DeviceSnapshot(DeviceState.DISCONNECTED)
            self._reset_device_check()
            self._reset_rail()
            self.rail.set_phase(PREP)
            self.launcher_page.set_connected(False)
            self.stack.setCurrentWidget(self.launcher_page)
            self.top_bar.show_feature(None)
            self.top_bar.set_running(False)
            self._start_monitor()
    def _open_unmanage(self) -> None:
        self.stack.setCurrentWidget(self.console)
        self.top_bar.show_feature(FEATURE_UNMANAGE)
        self.top_bar.set_back_locked(False)
        self._reset()
    def _open_enrollment(self) -> None:
        self._stop_monitor()
        self._reset_device_check()
        self.rail.set_phase(PREP)
        for button in [self.rail.cancel_button, self.rail.open_log_button, self.rail.log_note]:
            button.hide()
        self.stack.setCurrentWidget(self.enrollment_page)
        if self.snapshot.udid:
            self.enrollment_page.adopt_snapshot(self.snapshot)
        self._on_enrollment_snapshot(self.enrollment_page.snapshot)
        self.enrollment_page.sync_controls()
        self.top_bar.show_feature(FEATURE_ENROLLMENT)
        self.top_bar.set_running(False)
    def _enrollment_busy_changed(self, busy):
        self.top_bar.set_running(busy)
        self.top_bar.set_back_locked(busy)
        if busy:
            self.rail.badge.set_state('↻', COLORS['neutral_surface'], COLORS['accent'])
            self.rail.set_status('Đang xử lý…', COLORS['accent'])
        else:
            self._on_enrollment_snapshot(self.enrollment_page.snapshot)
    def _reset_rail(self, title: str='Đang tìm iPhone…', subtitle: str='Cắm một iPhone bằng cáp USB.') -> None:
        self.rail.badge.set_state('–', COLORS['neutral_surface'], COLORS['neutral'])
        self.rail.set_identity(title, subtitle, COLORS['ink_muted'])
        self.rail.set_facts([])
        self.trust_button.setVisible(False)
        self.rail.refresh_button.setEnabled(True)
        self.trust_button.setEnabled(True)
    def _render_rail(self, snapshot: DeviceSnapshot) -> None:
        """Vẽ device rail từ một snapshot — dùng chung cho mọi màn hình.\n\n        Trang chủ và Gỡ MDM lấy snapshot từ device monitor; Enroll tự lái USB\n        nên monitor phải dừng, và rail được nuôi bằng snapshot của chính phiên\n        enroll (xem `_on_enrollment_snapshot`).\n        """
        self.rail_snapshot = snapshot
        title = STATE_TITLES.get(snapshot.state) or f'Đang cắm {snapshot.device_count} iPhone'
        mark, background, color = BADGE_STYLES[snapshot.state]
        if snapshot.state is DeviceState.MULTIPLE:
            mark = str(snapshot.device_count)
        self.rail.badge.set_state(mark, background, color)
        if snapshot.state is DeviceState.READY:
            self.rail.set_identity(snapshot.name or title, 'Đã sẵn sàng', COLORS['success'])
            self.rail.set_facts(self._ready_facts(snapshot))
        else:
            self.rail.set_identity(title, snapshot.message, COLORS['ink_muted'])
            self.rail.set_facts([('Kết nối', f'USB · {_trust_word(snapshot.trusted)}')] if snapshot.udid else [])
        self.trust_button.setVisible(bool(snapshot.udid) and snapshot.trusted is not True)
    def _on_enrollment_interactive(self, interactive: bool) -> None:
        """Enroll đang giữ USB thì khoá luôn nút thiết bị ở rail."""
        if self.stack.currentWidget() is not self.enrollment_page:
            return
        else:
            self.rail.refresh_button.setEnabled(interactive)
            self.trust_button.setEnabled(interactive)
    def _on_enrollment_snapshot(self, snapshot) -> None:
        """Enroll vừa đọc lại máy — đổ kết quả đó lên rail."""
        if self.stack.currentWidget() is not self.enrollment_page:
            return
        else:
            if snapshot is None:
                self._reset_rail('Chưa kiểm tra iPhone', 'Bấm “Kiểm tra lại” ở bước Kiểm tra.')
                return
            else:
                self._render_rail(snapshot)
    def _start_monitor(self) -> None:
        if self.monitor is not None and self.monitor.isRunning():
            return
        else:
            self.monitor = DeviceMonitorThread(self)
            self.monitor.snapshot_ready.connect(self._on_snapshot)
            self.monitor.start()
    def _stop_monitor(self) -> None:
        if self.monitor is not None and self.monitor.isRunning():
                self.monitor.stop()
                self.monitor.wait(2000)
        self.monitor = None
    def _refresh_device(self) -> None:
        """Nút \"Kiểm tra lại\" của rail — đọc lại máy bằng chủ sở hữu USB hiện tại.\n\n        Ở Enroll, device monitor đang dừng và phiên enroll giữ USB, nên phải\n        nhờ chính nó đọc lại; bật monitor ở đây sẽ thành hai bên cùng giành USB.\n        """
        if self.stack.currentWidget() is self.enrollment_page:
            self.enrollment_page.launch('inspect')
        else:
            self._restart_monitor()
    def _restart_monitor(self) -> None:
        """Kiểm tra lại từ đầu — không giữ lại bất kỳ kết quả cũ nào."""
        self._stop_monitor()
        self._reset_device_check()
        self.snapshot = DeviceSnapshot(DeviceState.DISCONNECTED)
        self.rail.set_identity('Đang kiểm tra lại…', 'Đang đọc lại trạng thái iPhone…', COLORS['ink_muted'])
        self.rail.set_facts([])
        self.console.prep.show_ios_warning('')
        self._update_start_enabled()
        self._start_monitor()
    def _on_snapshot(self, value) -> None:
        if isinstance(value, Exception):
            self.snapshot = DeviceSnapshot(DeviceState.ERROR, message=str(value))
        else:
            self.snapshot = value
        snapshot = self.snapshot
        on_console = self.stack.currentWidget() is self.console
        if on_console and self.console.phase != PREP:
            self._sync_device_check(snapshot)
            self._update_start_enabled()
            return
        else:
            self._render_rail(snapshot)
            self.console.prep.show_ios_warning('' if snapshot.state is not DeviceState.READY or snapshot.verified_ios else f'iOS {snapshot.ios_version} chưa nằm trong ma trận đã kiểm chứng (18/26/27). App vẫn cho phép chạy sau bước xác nhận.')
            if self.stack.currentWidget() is self.launcher_page:
                ready = snapshot.state is DeviceState.READY
                note = ''
                if ready:
                    supervised = snapshot.supervised is True
                    if snapshot.supervised is None:
                        note = 'Chưa đọc được trạng thái supervision — mở khoá iPhone để kiểm tra.'
                    else:
                        note = 'Máy này đang có MDM — gợi ý: Gỡ MDM.' if supervised else 'Máy chưa có MDM — gợi ý: Đưa iPhone vào quản lý.'
                    self.launcher_page.set_tasks(supervised)
                self.launcher_page.set_connected(ready, note)
            if on_console:
                self._sync_device_check(snapshot)
            self._update_start_enabled()
    @staticmethod
    def _ready_facts(snapshot: DeviceSnapshot) -> list[tuple[str, str]]:
        supervised = {True: 'Có MDM', False: 'Chưa có MDM'}.get(snapshot.supervised, 'Chưa xác định')
        trust = _trust_word(snapshot.trusted)
        return [('Model', snapshot.model or '?'), ('iOS', snapshot.ios_version or '?'), ('Serial', snapshot.serial_number or '?'), ('Kết nối', f'USB · {trust}'), ('Supervision', supervised)]
    def _sync_device_check(self, snapshot: DeviceSnapshot) -> None:
        if snapshot.state is not DeviceState.READY:
            self._reset_device_check()
            return
        else:
            identity = (snapshot.serial_number or '', snapshot.imei or '')
            if identity == self._checked_identity:
                return
            else:
                if self.device_check_thread is not None and self.device_check_thread.isRunning():
                    return
                else:
                    self._checked_identity = identity
                    self.device_check = None
                    self.device_check_error = None
                    self._show_device_check('Đang đối chiếu thiết bị với hệ thống iMDM…', 'neutral')
                    self.device_check_thread = DeviceCheckThread(self.activation_code, snapshot.serial_number or '', snapshot.imei or '', snapshot.udid or '', self, ios_version=snapshot.ios_version or '')
                    self.device_check_thread.check_finished.connect(self._on_device_check)
                    self.device_check_thread.start()
    def _on_device_check(self, result) -> None:
        self.device_check_thread = None
        if isinstance(result, LicenseError):
            log.warning('đối chiếu thiết bị FAIL — %s: %s (request_id=%s)', result.code, result.message, result.request_id or '-')
            self.device_check = None
            self.device_check_error = result
            if result.code in TRANSIENT_CHECK_ERRORS:
                delay = self._next_retry_delay(result)
                self._device_check_attempts += 1
                self._device_check_retry.start(delay * 1000)
                self._show_device_check(f'{result.message}\nTự thử lại sau {delay} giây…', 'danger')
            else:
                self._show_device_check(result.message, 'danger')
        else:
            log.info('đối chiếu thiết bị OK — serial=%s imei=%s deleted=%s master=%s', result.serial_number, result.imei, result.is_deleted, result.master_override)
            self.device_check = result
            self.device_check_error = None
            self._device_check_attempts = 0
            self._device_check_retry.stop()
            label_text = result.name or result.model or 'Thiết bị'
            if result.master_override:
                self._show_device_check('⚠ Code master — iMDM cho phép máy này, không đối chiếu danh sách đã xoá. Kiểm tra gán ABM/ADE trước khi gỡ.', 'warning')
            else:
                if result.is_deleted:
                    self._show_device_check(f'✓ {label_text} đã được gỡ khỏi iMDM — sẵn sàng chạy.', 'success')
                else:
                    self._show_device_check(f'⚠ {label_text} VẪN đang trong iMDM. Hãy xoá máy trên hệ thống iMDM trước, rồi bấm \'Kiểm tra lại\'.', 'warning')
        self._update_start_enabled()
    def _reset_device_check(self) -> None:
        self._checked_identity = None
        self.device_check = None
        self.device_check_error = None
        self._device_check_attempts = 0
        self._device_check_retry.stop()
        self.rail.set_gate(None, '')
    def _next_retry_delay(self, error: LicenseError) -> int:
        index = min(self._device_check_attempts, len(DEVICE_CHECK_RETRY_SCHEDULE) - 1)
        base = DEVICE_CHECK_RETRY_SCHEDULE[index]
        if error.retry_after > 0:
            return max(error.retry_after + 1, base)
        else:
            return base
    def _retry_device_check(self) -> None:
        self._checked_identity = None
        self._sync_device_check(self.snapshot)
    def _show_device_check(self, text: str, tone: str) -> None:
        self.rail.set_gate(tone, text)
    def _resolve_runs_root(self) -> Path:
        return default_runs_root()
    def _update_start_enabled(self) -> None:
        enabled = self.snapshot.state is DeviceState.READY and self.snapshot.trusted is True and (self.device_check is not None) and self.device_check.allowed and self.authorization.isChecked()
        self.start_button.setEnabled(enabled)
        self._sync_prep_status(enabled)
    def _sync_prep_status(self, enabled: bool) -> None:
        """Dòng trạng thái ActionBar nói lý do khi nút Bắt đầu còn khoá."""
        if enabled:
            self.console.prep.set_status('Sẵn sàng gỡ MDM.', 'success')
            return
        else:
            snapshot = self.snapshot
            if snapshot.state is not DeviceState.READY:
                self.console.prep.set_status('Cắm iPhone, mở khoá và Tin cậy máy tính.', 'muted')
                return
            else:
                if snapshot.trusted is not True:
                    self.console.prep.set_status('iPhone chưa Tin cậy máy tính này.', 'warning')
                    return
                else:
                    if self.device_check is None or not self.device_check.found:
                        self.console.prep.set_status('Đang đối chiếu thiết bị với iMDM…', 'muted')
                        return
                    else:
                        if not self.device_check.allowed:
                            self.console.prep.set_status('Xoá máy khỏi iMDM trước rồi \'Kiểm tra lại\'.', 'warning')
                            return
                        else:
                            if not self.authorization.isChecked():
                                self.console.prep.set_status('Xác nhận ô cuối để bắt đầu.', 'muted')
                                return
                            else:
                                self.console.prep.set_status('Xác nhận thiết bị để bắt đầu.', 'muted')
    def _request_pairing(self) -> None:
        rail = getattr(self, 'rail_snapshot', None) or self.snapshot
        udid = rail.udid or self.snapshot.udid
        if not udid or (self.pairing_thread and self.pairing_thread.isRunning()):
            return None
        else:
            self.trust_button.setEnabled(False)
            self.device_detail.setText('Mở khoá iPhone và bấm Trust trên màn hình thiết bị…')
            self.pairing_thread = PairingThread(udid, self)
            self.pairing_thread.pairing_finished.connect(self._pairing_finished)
            self.pairing_thread.start()
    def _pairing_finished(self, success: bool, message: str) -> None:
        self.trust_button.setEnabled(True)
        self.device_detail.setText(message)
        if not success:
            return
        else:
            if self.stack.currentWidget() is self.enrollment_page:
                self.enrollment_page.launch('inspect')
                return
            else:
                self._restart_monitor()
    def _start_workflow(self) -> None:
        if self.snapshot.state is not DeviceState.READY or not self.snapshot.udid:
            return None
        else:
            if self.preflight_thread is not None and self.preflight_thread.isRunning():
                return
            else:
                self.start_button.setEnabled(False)
                self.start_button.setText('Đang kiểm tra lại…')
                self.preflight_thread = PreflightThread(__version__, self.activation_code, self)
                self.preflight_thread.preflight_finished.connect(self._on_preflight)
                self.preflight_thread.start()
    def _on_preflight(self, gate, result, check=None) -> None:
        self.preflight_thread = None
        self.start_button.setText('Bắt đầu gỡ MDM')
        if not gate.ok:
            error = gate.error
            log.warning('preflight licence FAIL — %s', error.code if error else '?')
            detail = f'{error.message}\n\n{error.detail}'.strip() if error else ''
            if error is not None and error.code == ERR_UPDATE_REQUIRED and gate.version.download_url:
                        detail += f'\n\nTải bản v{gate.version.version}: {gate.version.download_url}'
            QMessageBox.critical(self, 'Không thể tiếp tục', detail or 'Xác thực thất bại.')
            self._reset_device_check()
            self._update_start_enabled()
            return
        else:
            if isinstance(result, Exception):
                QMessageBox.warning(self, 'Không đọc được thiết bị', str(result))
                self._restart_monitor()
                return
            else:
                self.snapshot = result
                self._on_snapshot(result)
                if result.state is not DeviceState.READY or not result.udid:
                    QMessageBox.warning(self, 'Thiết bị chưa sẵn sàng', result.message or 'Hãy cắm lại iPhone, mở khoá và thử lại.')
                    return
                else:
                    if result.trusted is not True:
                        QMessageBox.warning(self, 'iPhone chưa tin cậy máy tính này', f'{UNTRUSTED_HINT} Sau đó bấm \'Kiểm tra lại\'.')
                        return
                    else:
                        if check is None:
                            QMessageBox.warning(self, 'Chưa đối chiếu được thiết bị', 'Không đọc được serial/IMEI để đối chiếu với iMDM. Bấm \'Kiểm tra lại\' rồi thử lại.')
                            return
                        else:
                            self._checked_identity = (result.serial_number or '', result.imei or '')
                            self._on_device_check(check)
                            if isinstance(check, LicenseError) or not check.allowed:
                                log.warning('preflight đối chiếu thiết bị FAIL — %s', check.code if isinstance(check, LicenseError) else 'not allowed')
                                message = f'{check.message}\n\n{check.detail}'.strip() if isinstance(check, LicenseError) else 'Thiết bị chưa được xoá khỏi iMDM.'
                                QMessageBox.warning(self, 'iMDM không cho phép gỡ MDM máy này', message)
                            else:
                                self._confirm_and_launch()
    def _confirm_master(self, action: str) -> bool:
        """Mã master bỏ qua kiểm tra thiết bị: hỏi lại trước MỖI thao tác (tool-api.md mục 7)."""
        if not self.is_master:
            return True
        else:
            serial = self.snapshot.serial_number or '?'
            answer = QMessageBox.warning(self, 'Đang dùng mã master', f'iMDM bỏ qua kiểm tra thiết bị với mã master.\n\n{action} iPhone có số serial {serial}?', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            return answer == QMessageBox.StandardButton.Yes
    def _confirm_and_launch(self) -> None:
        runs_root = self._resolve_runs_root()
        if ConfirmUnmanageDialog(self.snapshot, self).exec() != QDialog.DialogCode.Accepted:
            return
        else:
            if not self._confirm_master('Gỡ MDM'):
                return
            else:
                try:
                    run_dir = create_run_directory(self.snapshot.serial_suffix, runs_root)
                except OSError as exc:
                    log.warning('không tạo được run dir dưới %s — %s', runs_root, exc)
                    QMessageBox.critical(self, 'Không tạo được thư mục log', f'Không ghi được vào {runs_root}.\nKiểm tra ổ đĩa còn chỗ trống.\n\n{exc}')
                    return None
                self._stop_monitor()
                options = UnmanageOptions(udid=self.snapshot.udid, run_dir=run_dir, template=DEFAULT_TEMPLATE)
                self.restore_locked = False
                self.cancel_button.setEnabled(True)
                self.cancel_button.setText('Huỷ')
                self.console.running.reset()
                self._enter_phase(RUNNING)
                self.workflow_thread = WorkflowThread(options, self)
                self.workflow_thread.event_received.connect(self._on_workflow_event)
                self.workflow_thread.workflow_finished.connect(self._on_workflow_finished)
                self.workflow_thread.start()
    def _enter_phase(self, phase: str) -> None:
        """Đổi giai đoạn của console và đồng bộ header."""
        self.stack.setCurrentWidget(self.console)
        self.top_bar.show_feature(FEATURE_UNMANAGE)
        self.top_bar.set_running(phase == RUNNING)
        self.console.show_phase(phase)
        if phase == RUNNING:
            self.rail.badge.set_state('↻', COLORS['neutral_surface'], COLORS['accent'])
            self.rail.set_status('Đang xử lý…', COLORS['accent'])
    def _on_workflow_event(self, event: WorkflowEvent) -> None:
        log.info('[%s] %s', event.stage.value, event.message)
        running = self.console.running
        running.stage_label.setText(event.message)
        if event.progress is None:
            self.progress.setRange(0, 0)
            running.percent.set_percent(None)
        else:
            if self.progress.maximum() == 0:
                self.progress.setRange(0, 100)
            self.progress.setValue(round(event.progress))
            running.percent.set_percent(round(event.progress))
        if event.stage in STEP_LABELS:
            index = list(STEP_LABELS).index(event.stage)
            running.set_active_stage(event.stage, index, event.message)
        if event.stage is WorkflowStage.RESTORE:
            self.restore_locked = True
            self.top_bar.set_back_locked(True)
            self.cancel_button.setEnabled(False)
            self.cancel_button.setText('Không thể huỷ ở bước này')
    def _cancel_workflow(self) -> None:
        if self.restore_locked or self.workflow_thread is None:
            return None
        else:
            self.workflow_thread.cancel()
            self.cancel_button.setEnabled(False)
            self.cancel_button.setText('Đang huỷ…')
    def _on_workflow_finished(self, result) -> None:
        self.current_result = result
        self.restore_locked = False
        self.workflow_thread = None
        self.top_bar.set_back_locked(False)
        log.info('kết quả workflow: %s — %s (log run: %s)', result.status.value, result.message, result.log_path)
        title, tone = VERDICT_LABELS[result.status]
        foreground, background, mark = VERDICT_TONES[tone]
        self.console.result.verdict.set_verdict(title, mark, foreground, background)
        self.rail.badge.set_state(mark, background, foreground)
        self.rail.set_status('Đã gỡ MDM' if result.status is ResultStatus.PASS else 'Chưa gỡ xong', foreground)
        self.result_message.setText(result.message)
        passed = result.status is ResultStatus.PASS
        self.console.result.set_failed(not passed)
        if passed:
            self.console.result.set_checklist('KIỂM TRA TRÊN IPHONE SAU SETUP ASSISTANT', PASS_CHECKLIST)
        else:
            self.console.result.set_checklist('KIỂM TRA RỒI CHẠY LẠI', FAIL_CHECKLIST)
        self._enter_phase(RESULT)
        self._report_unmanage(result)
        self._start_monitor()
    def _open_log(self) -> None:
        result = self.current_result
        if result is None or not result.log_path:
            return None
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(result.log_path)))
    def _report_unmanage(self, result) -> None:
        # ***<module>.MainWindow._report_unmanage: Failure detected at line number 646 and instruction offset 86: Different bytecode
        if not self.activation_code:
            return
        else:
            snapshot = self.snapshot
            if not snapshot.serial_number and (not snapshot.imei):
                return
            else:
                self.report_thread = ActivityReportThread(self.activation_code, ACTION_UNMANAGE, {'serial_number': snapshot.serial_number or '', 'imei': snapshot.imei or '', 'udid': snapshot.udid or '', 'device_name': snapshot.name or '', 'device_model': snapshot.model or '', 'ios_version': snapshot.ios_version or '', 'app_version': __version__, 'status': result.status.value, 'message': result.message, 'metadata': {'master': self.is_master}}, self)
                self.report_thread.report_finished.connect(self._on_report_finished)
                self.report_thread.start()
    def _on_report_finished(self, outcome) -> None:
        self.report_thread = None
        if isinstance(outcome, LicenseError):
            log.warning('gửi lịch sử FAIL — %s: %s (request_id=%s)', outcome.code, outcome.message, outcome.request_id or '-')
            self.result_message.setText(f'{self.result_message.text()}\n⚠ Chưa gửi được lịch sử về iMDM: {outcome.message}')
        else:
            log.info('đã gửi lịch sử — lần thứ %s của tổ chức %s', outcome.attempt_number, outcome.tenant_name)
            self.result_message.setText(f'{self.result_message.text()}\nĐã ghi vào lịch sử iMDM — lần xoá MDM thứ {outcome.attempt_number} của tổ chức.')
    def _reset(self) -> None:
        self.current_result = None
        self.authorization.setChecked(False)
        self.console.running.reset()
        self._enter_phase(PREP)
        self._restart_monitor()
    def closeEvent(self, event: QCloseEvent) -> None:
        if self.enrollment_page.busy:
            QMessageBox.information(self, 'Đang xử lý iPhone', 'Chờ thao tác trên iPhone hoàn tất trước khi đóng app.')
            event.ignore()
            return
        else:
            if self.workflow_thread is not None and self.workflow_thread.isRunning():
                if self.restore_locked:
                    QMessageBox.critical(self, 'Không thể đóng khi đang áp dụng', 'Hãy chờ áp dụng xong và không rút cáp.')
                    event.ignore()
                    return
                else:
                    answer = QMessageBox.question(self, 'Huỷ tác vụ?', 'Backup chưa hoàn tất. Bạn có muốn yêu cầu huỷ tác vụ?')
                    if answer == QMessageBox.StandardButton.Yes:
                        self.workflow_thread.cancel()
                    event.ignore()
                    return
            else:
                self._stop_monitor()
                event.accept()
