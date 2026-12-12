# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\gui\\enrollment_page.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Luồng Đưa iPhone vào quản lý: Stepper 3 bước trong workspace của AppShell.\n\nChuẩn bị iPhone → Quét bằng iPhone khác → Gán máy lên iMDM. Mỗi bước là một\nmàn hình với đúng một nút primary trong ActionBar dính đáy; dòng trạng thái\nbên trái nói lý do khi nút còn khoá.\n\nMáy trạng thái của phiên enroll (EnrollmentSession) giữ nguyên: màn hình mặc\nđịnh được suy từ `session.state`, còn điều kiện bật/tắt các nút không đổi.\nCác bước độc lập với nhau ở ba điểm:\n\n- Phiên đã lưu (enrollment-session.json) của đúng máy đang cắm được nối lại\n  khi mở app, nên tắt app giữa chừng không phải chạy lại Chuẩn bị.\n- Bước Chuẩn bị có thể bỏ qua khi máy đã ở Setup Assistant từ lượt trước.\n- Trong một phiên, bấm vào Stepper để xem lại bước trước hoặc tới bước đã mở.\n"""
from __future__ import annotations
import asyncio
import platform
import sys
import uuid
from datetime import datetime
from PySide6.QtCore import QThread, QTimer, Signal, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget
from .. import __version__
from ..core import applog, device as dev, telemetry
from ..core.enrollment import DEFAULT_MDM_HOST, EnrollmentSession, assign_and_wait_for_dep_ready, find_resumable_session, wait_for_enrolled
from ..core.licensing import ACTION_ENROLL, ERR_UPDATE_REQUIRED, LicenseClient, LicenseError, run_startup_gate
from ..core.models import DeviceState
from ..core.runtime import create_run_directory, default_runs_root
from .theme import COLORS, mono_font
from .workers import ActivityReportThread
from .widgets import ActionBar, Checklist, PageHeading, Stepper, label
EYEBROW = 'ĐƯA IPHONE VÀO QUẢN LÝ'
STEPS = ['Chuẩn bị iPhone', 'Quét bằng iPhone khác', 'Gán máy lên iMDM']
PREPARE_LABEL = 'Thêm vào MDM'
PREPARE_BUSY_LABEL = 'Đang thêm…'
REENROLL_LABEL = 'Đăng ký iPhone'
RESTART_LABEL = 'Khởi động lại thiết bị'
DISCARD_LABEL = 'Làm lại từ đầu'
FINISH_LABEL = 'Hoàn tất'
READY_STATUS = 'iPhone đã sẵn sàng.'
PREPARING_STATUS = 'Đang ghi lên iPhone…'
SCAN_STATUS = 'Chưa hiện hình xoáy thì bấm Khởi động lại thiết bị.'
RESTARTING_STATUS = 'Đang khởi động lại iPhone…'
REGISTERED_STATUS = 'Đã đăng ký iPhone.'
ENROLLED_PASS_STATUS = '✓ Máy đã enroll vào iMDM. Hoàn tất.'
_STATE_SCREENS = {'new': (0,), 'preparing': (0,), 'prepare_failed': (0,), 'awaiting_scan': (1, 0), 'reactivating': (1, 0), 'reactivation_failed': (1, 0), 'awaiting_enrollment': (2, 0, 1), 'verified': (2, 0, 1)}
LICENSED_ACTIONS = frozenset({'restart', 'prepare', 'reenroll'})
PRECLAIM_ACTIONS = frozenset({'prepare', 'reenroll'})
def _probe_network_env():
    """(wifi_on, proxy) best-effort cho env telemetry. macOS; nơi khác trả (None, None).\n\n    wifi_on: True/False/None. proxy: chuỗi ngắn mô tả proxy đang bật, hay None."""
    # ***<module>._probe_network_env: Failure: Different control flow
    import os
    import subprocess
    wifi_on = None
    proxy = None
    for var in ['https_proxy', 'HTTPS_PROXY', 'http_proxy', 'HTTP_PROXY', 'all_proxy']:
        if os.environ.get(var):
            proxy = os.environ[var]
            break
    if sys.platform != 'darwin':
        return (wifi_on, proxy)
    else:
        try:
            out = subprocess.run(['networksetup', '-getairportpower', 'en0'], capture_output=True, text=True, timeout=2).stdout
            if ': On' in out:
                wifi_on = True
            else:
                if ': Off' in out:
                    wifi_on = False
        except Exception:
            pass
        if proxy is None:
            try:
                out = subprocess.run(['scutil', '--proxy'], capture_output=True, text=True, timeout=2).stdout
                if 'HTTPEnable : 1' in out or 'HTTPSEnable : 1' in out:
                    proxy = 'system'
            except Exception:
                pass
        return (wifi_on, proxy)
def _reenroll_telemetry(outcome) -> dict:
    """Rút gọn result dict của reenroll() thành data cho event telemetry \'reenroll\'.\n\n    LUÔN phát đủ các khoá lõi (status + mode + các cặp requested/confirmed của\n    deactivation/activation/restart + activation_states) — key thiếu ⇒ None, chứ\n    KHÔNG bỏ qua. Nhờ đó Log Viewer luôn thấy schema đầy đủ, không bao giờ data:{}\n    kể cả khi outcome không phải dict (reenroll chưa chạy/hỏng)."""
    result = outcome if isinstance(outcome, dict) else {}
    keys = ('mode', 'status', 'deactivation_requested', 'deactivation_confirmed', 'activation_requested', 'activation_confirmed', 'restart_requested', 'restart_acknowledged', 'activation_states')
    data = {key: result.get(key) for key in keys}
    if result.get('error'):
        data['error'] = result['error']
    return data
class EnrollmentTask(QThread):
    progress = Signal(str)
    def __init__(self, action, session=None, udid=None, ade=False, parent=None, *, code='', serial='', ios_version='', telemetry_session=None):
        super().__init__(parent)
        self.action, self.session, self.udid, self.ade = (action, session, udid, ade)
        self.code = code
        self.serial = serial
        self.ios_version = ios_version
        self.telemetry_session = telemetry_session
        self.telemetry = telemetry_session.emit if telemetry_session is not None else None
        self.outcome = None
        self.error = None
        self.checked = False
        self.preclaim = None
        self.update = None
        self._cancelled = False
    def cancel(self):
        """Huỷ hợp tác: chỉ vòng chờ ABM đọc cờ này, không giết thread giữa chừng."""
        self._cancelled = True
    def _emit(self, event, data, *, level='info'):
        # irreducible cflow, using cdg fallback
        """Phát một event telemetry nếu lượt này có phiên; nuốt mọi lỗi."""
        # ***<module>.EnrollmentTask._emit: Failure: Compilation Error
        if self.telemetry is None:
            return
        try:
            try:
                self.telemetry(event, data, level=level)
            except TypeError:
                self.telemetry(event, data)
        except Exception:
            return None
    def _check_license(self):
        gate = run_startup_gate(__version__, self.code or None)
        if not gate.ok:
            if gate.error is not None and gate.error.code == ERR_UPDATE_REQUIRED:
                    self.update = gate.version
            self._emit('gate_activate', {'outcome': 'error', 'error_code': getattr(gate.error, 'code', None)}, level='error')
            raise RuntimeError(gate.error.message if gate.error else 'Chưa xác thực được ứng dụng.')
        else:
            self._emit('gate_version', {'outcome': 'ok', 'current': __version__, 'published': getattr(getattr(gate, 'version', None), 'version', '') or ''})
            act = getattr(gate, 'activation', None)
            self._emit('gate_activate', {'outcome': 'ok', 'tenant_name': getattr(act, 'tenant_name', '') or '', 'code_kind': getattr(act, 'code_kind', '') or ''})
            if self.action not in PRECLAIM_ACTIONS:
                return
            else:
                if not self.serial:
                    raise RuntimeError('Chưa đọc được số sê-ri iPhone. Bấm “Kiểm tra lại” rồi thử lại.')
                else:
                    try:
                        self.preclaim = LicenseClient().check_preclaim(self.code, serial_number=self.serial, ios_version=self.ios_version)
                        self._emit('preclaim_check', {'outcome': 'ok', 'found': self.preclaim.found, 'preclaim_id': self.preclaim.preclaim_id or None})
                    except LicenseError as exc:
                        applog.get('enroll').warning('kiểm tra đăng ký trước FAIL — %s: %s (request_id=%s)', exc.code, exc.message, exc.request_id or '-')
                        self._emit('preclaim_check', {'outcome': 'error', 'error_code': exc.code, 'request_id': exc.request_id or None}, level='error')
                        raise RuntimeError(exc.message) from exc
    def run(self):
        try:
            if self.action in LICENSED_ACTIONS:
                self._check_license()
                self.checked = True
            self.outcome = asyncio.run(self.execute())
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
            applog.get('enroll').exception('Thao tác %s lỗi', self.action)
            return None
    async def execute(self):
        if self.action == 'inspect':
            return await dev.inspect_devices()
        else:
            if self.action == 'trust':
                lockdown = await dev.connect(self.udid, autopair=True)
                await lockdown.close()
                return await dev.inspect_devices()
            else:
                if self.action == 'prepare':
                    return await self.session.prepare(lambda event: self.progress.emit(event.message))
                else:
                    if self.action == 'restart':
                        return await self.session.restart_for_scan()
                    else:
                        if self.action == 'await_abm':
                            return await assign_and_wait_for_dep_ready(self.code, self.serial, ios_version=self.ios_version, on_event=self.progress.emit, should_stop=lambda *_cancelled: self._cancelled, telemetry=self.telemetry)
                        else:
                            if self.action == 'reenroll':
                                return await self.session.reenroll(self.ade, lambda phase, message: self.progress.emit(message))
                            else:
                                if self.action == 'await_enrolled':
                                    return await wait_for_enrolled(self.code, self.serial, ios_version=self.ios_version, on_event=self.progress.emit, should_stop=lambda *_cancelled: self._cancelled, telemetry=self.telemetry)
                                else:
                                    raise ValueError('Thao tác không hợp lệ.')
class _StatusLabel(QLabel):
    """Nguồn duy nhất của dòng trạng thái; mọi setText được phát lại ra ActionBar.\n\n    Giữ được `page.status.setText(...)` mà các nơi gọi vẫn dùng.\n    """
    changed = Signal(str)
    def setText(self, text):
        super().setText(text)
        self.changed.emit(text)
def _screen(spacing: int=20) -> tuple[QWidget, QVBoxLayout, ActionBar]:
    """Một màn hình bước: thân cuộn canh giữa 880px + ActionBar dính đáy."""
    page = QWidget()
    shell = QVBoxLayout(page)
    shell.setContentsMargins(0, 0, 0, 0)
    shell.setSpacing(0)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    holder = QWidget()
    center = QHBoxLayout(holder)
    center.setContentsMargins(0, 0, 0, 0)
    inner = QWidget()
    inner.setMaximumWidth(880)
    column = QVBoxLayout(inner)
    column.setContentsMargins(40, 24, 40, 24)
    column.setSpacing(spacing)
    center.addStretch(1)
    center.addWidget(inner, 10)
    center.addStretch(1)
    scroll.setWidget(holder)
    shell.addWidget(scroll, 1)
    bar = ActionBar()
    shell.addWidget(bar)
    return (page, column, bar)
class EnrollmentPage(QWidget):
    busy_changed = Signal(bool)
    snapshot_changed = Signal(object)
    interactive_changed = Signal(bool)
    def __init__(self, parent=None):
        super().__init__(parent)
        self.activation_code = ''
        self.master = False
        self.report_thread = None
        self.session = None
        self.snapshot = None
        self.task = None
        self._dismissed_udid = None
        self.runs_root = None
        self._screen_index = 0
        self._synced_state = None
        self._telemetry = None
        self._correlation_id = None
        self._device_identity = {}
        self._syslog_capture = None
        self._syslog_flags = None
        self._enroll_preclaim = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 28, 0, 0)
        outer.setSpacing(0)
        stepper_holder = QWidget()
        stepper_holder.setMaximumWidth(880)
        holder = QVBoxLayout(stepper_holder)
        holder.setContentsMargins(40, 0, 40, 0)
        self.stepper = Stepper(STEPS, current=0)
        self.stepper.step_clicked.connect(self._goto_step)
        holder.addWidget(self.stepper)
        centered = QHBoxLayout()
        centered.setContentsMargins(0, 0, 0, 12)
        centered.addStretch(1)
        centered.addWidget(stepper_holder, 10)
        centered.addStretch(1)
        outer.addLayout(centered)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(16)
        self.progress.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.progress.hide()
        outer.addWidget(self.progress)
        self._progress_timer = QTimer(self)
        self._progress_timer.timeout.connect(self._progress_creep)
        self._progress_cap = 0
        self.stack = QStackedWidget()
        self._bars = []
        for build in [self._build_prepare, self._build_scan, self._build_assign]:
            page, bar = build()
            self._bars.append(bar)
            self.stack.addWidget(page)
        outer.addWidget(self.stack, 1)
        self.status = _StatusLabel()
        self.status.hide()
        self.status.changed.connect(self._paint_status)
        self.status.setText('Cắm iPhone bằng cáp và mở khoá máy.')
        self.sync_controls()
    def _build_prepare(self):
        """Bước 1: tắt Tìm iPhone, đặt lại cài đặt mạng và Chuẩn bị gộp làm một màn.\n\n        Hai việc trên iPhone là điều kiện tiên quyết, không phải gợi ý: Tìm iPhone\n        còn bật thì iOS chặn restore; còn Wi-Fi đã lưu thì khi vào màn thiết lập\n        iPhone tự nối lại, bỏ qua luôn màn hình quét và chạy thẳng về màn hình\n        chính — phải làm lại từ đầu. Đặt lại cài đặt mạng xoá mọi Wi-Fi đã lưu\n        một lần, thay cho việc quên từng mạng.\n        """
        page, column, bar = _screen()
        column.addWidget(label(EYEBROW, 'eyebrow'))
        column.addWidget(PageHeading('Chuẩn bị iPhone', 'Tắt Tìm iPhone và đặt lại cài đặt mạng trước. Nếu iPhone tự kết nối được Wi-Fi đã lưu, máy sẽ bỏ qua màn quét và phải làm lại từ đầu. Giữ cáp và mở khoá iPhone.'))
        column.addWidget(Checklist([{'text': 'Tắt Tìm iPhone: Cài đặt → chạm tên ở trên cùng → Tìm → Tìm iPhone → Tắt', 'checkable': False}, {'text': 'Đặt lại cài đặt mạng: Cài đặt → Cài đặt chung → Chuyển hoặc đặt lại iPhone → Đặt lại → Đặt lại cài đặt mạng', 'checkable': False, 'hint': 'Xoá mọi Wi-Fi đã lưu để iPhone không tự kết nối và bỏ qua màn quét.'}, {'text': 'Bấm Thêm vào MDM, iPhone sẽ tiến hành quá trình thêm máy', 'checkable': False}]))
        self.host_row = QWidget()
        host = QHBoxLayout(self.host_row)
        host.setContentsMargins(0, 0, 0, 0)
        host.setSpacing(12)
        self.host_label = label('Máy chủ MDM để kiểm tra kết quả', 'muted')
        self.host_input = QLineEdit(DEFAULT_MDM_HOST)
        self.host_input.setPlaceholderText('Tên miền trong URL đăng ký của tổ chức')
        host.addWidget(self.host_label)
        host.addWidget(self.host_input, 1)
        column.addWidget(self.host_row)
        for widget in [self.host_row, self.host_label, self.host_input]:
            widget.hide()
        skip_row = QHBoxLayout()
        skip_row.setContentsMargins(0, 4, 0, 0)
        self.skip_prepare = QPushButton('iPhone đã ở màn thiết lập từ lượt trước? Bỏ qua bước này')
        self.skip_prepare.setObjectName('ghostButton')
        self.skip_prepare.setCursor(Qt.CursorShape.PointingHandCursor)
        self.skip_prepare.clicked.connect(self._skip_prepare)
        skip_row.addWidget(self.skip_prepare)
        skip_row.addStretch(1)
        column.addLayout(skip_row)
        column.addStretch(1)
        self.prepare = bar.primary
        bar.set_primary(PREPARE_LABEL)
        bar.primary.clicked.connect(self.start_prepare)
        self.discard = bar.secondary
        bar.set_secondary(DISCARD_LABEL)
        bar.secondary.clicked.connect(self._discard_session)
        bar.secondary.hide()
        return (page, bar)
    def _build_scan(self):
        # ***<module>.EnrollmentPage._build_scan: Failure: Compilation Error
        page, column, bar = _screen()
        column.addWidget(label(EYEBROW, 'eyebrow'))
        column.addWidget(PageHeading('Quét iPhone này bằng iPhone khác', 'iPhone đã về màn hình cài đặt ban đầu.'))
        column.addWidget(Checklist([{'text': 'Trên iPhone này: bấm tới màn chọn Wi-Fi thì dừng', 'hint': 'Không kết nối Wi-Fi. Phải quét ở đúng màn này.', 'checkable': False}, {'text': 'Trên iPhone khác: mở Apple Configurator, quét hình xoáy trên màn hình iPhone này', 'checkable': False}, {'text': 'Không bấm “Xoá iPhone” trên iPhone này', 'hint': 'Nút đó xoá sạch iPhone, mất toàn bộ dữ liệu.', 'checkable': False, 'danger': True}]))
        shortcuts = QHBoxLayout()
        shortcuts.setContentsMargins(0, 4, 0, 0)
        shortcuts.setSpacing(8)
        self.restart = QPushButton(RESTART_LABEL)
        self.restart.setObjectName('ghostButton')
        self.restart.setCursor(Qt.CursorShape.PointingHandCursor)
        self.restart.clicked.connect(lambda: self.launch('restart'))
        shortcuts.addWidget(self.restart)
        self.discard_scan = QPushButton(DISCARD_LABEL)
        self.discard_scan.setObjectName('ghostButton')
        self.discard_scan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.discard_scan.clicked.connect(self._discard_session)
        shortcuts.addWidget(self.discard_scan)
        shortcuts.addStretch(1)
        column.addLayout(shortcuts)
        column.addStretch(1)
        bar.secondary.hide()
        self.reenroll = bar.primary
        bar.set_primary(REENROLL_LABEL)
        bar.primary.clicked.connect(self.on_reenroll_clicked)
        return (page, bar)
    def _build_assign(self):
        page, column, bar = _screen()
        column.addWidget(label(EYEBROW, 'eyebrow'))
        column.addWidget(PageHeading('Gán máy lên iMDM', 'Trên Apple Business Manager, tìm số sê-ri này và gán máy cho iMDM.'))
        column.addWidget(self._build_serial_card())
        column.addStretch(1)
        self.finish = bar.primary
        bar.set_primary(FINISH_LABEL)
        bar.primary.clicked.connect(self.reset)
        return (page, bar)
    def _build_serial_card(self) -> QFrame:
        """Số sê-ri cỡ lớn + nút Sao chép: thứ duy nhất phải mang sang ABM."""
        # ***<module>.EnrollmentPage._build_serial_card: Failure: Different bytecode
        card = QFrame()
        card.setObjectName('serialCard')
        card.setStyleSheet(f"QFrame#serialCard {{ background: {COLORS['surface_sunken']};border: 1px solid {COLORS['line_subtle']}; border-radius: 12px; }}")
        row = QHBoxLayout(card)
        row.setContentsMargins(20, 16, 20, 16)
        row.setSpacing(16)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        text.addWidget(label('SỐ SÊ-RI', 'eyebrow'))
        self.serial_value = QLabel('—')
        self.serial_value.setFont(mono_font(19))
        self.serial_value.setStyleSheet(f"color: {COLORS['ink']}; letter-spacing: 1px;")
        self.serial_value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text.addWidget(self.serial_value)
        row.addLayout(text, 1)
        self.copy_serial = QPushButton('Sao chép')
        self.copy_serial.setObjectName('ghostButton')
        self.copy_serial.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_serial.clicked.connect(self._copy_serial)
        row.addWidget(self.copy_serial)
        return card
    def _copy_serial(self) -> None:
        serial = self.serial_value.text().strip()
        if not serial or serial == '—':
            return None
        else:
            QGuiApplication.clipboard().setText(serial)
            self.status.setText(f'Đã sao chép số sê-ri {serial}.')
    def _goto_prepare(self):
        self._screen_index = 0
        self.sync_controls()
    def _goto_scan(self):
        self._screen_index = 1
        self.sync_controls()
    def _goto_assign(self):
        self._screen_index = 2
        self.sync_controls()
    def _goto_step(self, index: int) -> None:
        """Bấm vào Stepper: chỉ đi tới màn mà state hiện tại cho phép."""
        if self.busy:
            return
        else:
            state = self.session.state if self.session else 'new'
            if index in _STATE_SCREENS.get(state, (0,)):
                self._screen_index = index
                self.sync_controls()
    def _paint_status(self, text: str) -> None:
        for bar in self._bars:
            bar.set_status(text)
    def _enrollment_root(self):
        return self.runs_root or default_runs_root() / 'enrollment'
    def _validated_host(self) -> str:
        from urllib.parse import urlparse
        host = self.host_input.text().strip().lower()
        parsed = urlparse('https://' + host)
        if not host or parsed.hostname != host or parsed.path or ('.' not in host):
            raise ValueError('Nhập tên miền máy chủ MDM, không kèm đường dẫn.')
        else:
            return host
    def _resume_previous_session(self) -> bool:
        """Nối lại phiên đã lưu của đúng máy đang cắm, nếu phiên đó đã qua Chuẩn bị.\n\n        Tắt app ở bước 2 rồi mở lại thì máy vẫn đang ở Setup Assistant; bắt\n        Chuẩn bị (restore) lần nữa là thừa và thêm rủi ro. Phiên chết giữa lúc\n        restore (\'preparing\') không được nối lại tự động: người vận hành nhìn\n        màn hình máy rồi dùng \"Bỏ qua bước này\" nếu máy đã vào Setup.\n        """
        if self.busy or self.session is not None or (not self.snapshot) or (not self.snapshot.udid):
            return False
        else:
            if self.snapshot.udid == self._dismissed_udid:
                return False
            else:
                session = find_resumable_session(self.snapshot.udid, self._enrollment_root())
                if session is None:
                    return False
                else:
                    self.session = session
                    self.host_input.setText(session.expected_host)
                    self._screen_index = _STATE_SCREENS[session.state][0]
                    step = STEPS[self._screen_index]
                    self.status.setText(f'Tiếp tục lần làm trước ({self._describe_session_time(session)}) ở bước {self._screen_index + 1} · {step}. Muốn bắt đầu lại, bấm \"Làm lại từ đầu\" ở bước 1.')
                    return True
    @staticmethod
    def _describe_session_time(session) -> str:
        stamp = session.updated_at
        if stamp:
            try:
                return datetime.fromisoformat(stamp).astimezone().strftime('%d/%m %H:%M')
            except ValueError:
                return 'lần gần nhất'
        else:
            return 'lần gần nhất'
    def _skip_prepare(self) -> None:
        if not self.skip_prepare.isEnabled():
            return
        else:
            try:
                host = self._validated_host()
                root = create_run_directory(self.snapshot.udid[(-6):], self._enrollment_root())
                self.session = EnrollmentSession.adopt_prepared(root, self.snapshot.udid, expected_host=host)
                self._screen_index = 1
                self.status.setText('Đã nhận máy ở Setup Assistant, bỏ qua Chuẩn bị. Dừng ở màn Wi-Fi rồi quét Configurator.')
            except Exception as exc:
                self.status.setText(str(exc))
            self.sync_controls()
    def _discard_session(self) -> None:
        """Quên phiên đang giữ (file phiên vẫn còn trên đĩa) và về bước 1."""
        if self.busy or self.session is None:
            return None
        else:
            if self._telemetry is not None:
                self._telemetry_end('cancelled')
            self.session = None
            self._correlation_id = None
            self._screen_index = 0
            self.status.setText('Đã bỏ phiên trước. Bấm \"Thêm vào MDM\" để chuẩn bị máy lại từ đầu.')
            self.sync_controls()
    def adopt_snapshot(self, snapshot) -> None:
        """Nhận máy mà màn trước (device monitor) vừa đọc được.\n\n        Bắt bấm \"Kiểm tra lại\" cho đúng cái máy vừa hiện đủ Model/iOS/Serial ở\n        rail là thừa. Chỉ nhận khi chưa có phiên enroll: phiên đã chạy thì\n        snapshot của chính nó mới là cái đang được các bước dựa vào.\n        """
        if self.busy or self.session is not None or snapshot is None:
            return None
        else:
            if snapshot.udid and snapshot.udid != self._dismissed_udid:
                    self._dismissed_udid = None
            self.snapshot = snapshot
            self._remember_device(snapshot)
            self.snapshot_changed.emit(snapshot)
            if not self._resume_previous_session():
                self.status.setText(READY_STATUS if snapshot.state == DeviceState.READY else snapshot.message or 'Chưa dùng được máy này.')
            self.sync_controls()
    def set_license(self, code: str, *, master: bool=False) -> None:
        """Code master mở ô máy chủ MDM để đối chiếu đúng server của tổ chức.\n\n        Code tổ chức giữ máy chủ mặc định: enroll của họ luôn về iMDM.\n        """
        self.activation_code = code
        self.master = master
        for widget in [self.host_row, self.host_label, self.host_input]:
            widget.setVisible(master)
    @property
    def busy(self):
        return self.task is not None
    def sync_controls(self, *_):
        action = getattr(self.task, 'action', None)
        waiting_dep = action in {'await_enrolled', 'await_abm'}
        state = self.session.state if self.session else 'new'
        ready = self.snapshot and self.snapshot.state == DeviceState.READY and self.snapshot.trusted
        self.prepare.setEnabled(not self.busy and state == 'new' and bool(ready))
        self.prepare.setText(PREPARE_BUSY_LABEL if action == 'prepare' else PREPARE_LABEL)
        self.skip_prepare.setEnabled(not self.busy and self.session is None and bool(ready))
        self.discard.setVisible(self.session is not None)
        self.discard.setEnabled(not self.busy)
        self.discard_scan.setVisible(self.session is not None)
        self.discard_scan.setEnabled(not self.busy)
        self.restart.setEnabled(not self.busy and state == 'awaiting_scan')
        self.reenroll.setEnabled(waiting_dep or (not self.busy and state in {'awaiting_scan', 'reactivation_failed', 'reactivating'}))
        interactive = not self.busy
        self.finish.setEnabled(interactive)
        self.copy_serial.setEnabled(interactive)
        self.interactive_changed.emit(interactive)
        self.host_input.setReadOnly(self.busy or self.session is not None)
        serial = (self.snapshot.serial_number if self.snapshot else None) or '—'
        self.serial_value.setText(serial)
        self._sync_screen(state)
    def _sync_screen(self, state: str) -> None:
        """Màn hình hiện ra phải hợp với state; trong một state cho đi lại tự do.\n\n        Stepper đánh dấu ✓ theo mốc của state (màn mặc định), không theo màn\n        đang xem, nên quay lại đọc bước 1 không làm mất dấu bước 2 đã xong.\n        """
        allowed = _STATE_SCREENS.get(state, (0,))
        if state != self._synced_state:
            self._synced_state = state
            self._screen_index = allowed[0]
        else:
            if self._screen_index not in allowed:
                self._screen_index = allowed[0]
        self.stack.setCurrentIndex(self._screen_index)
        self.stepper.set_current(self._screen_index, completed=allowed[0])
        navigable = () if self.busy else allowed
        self.stepper.set_navigable(navigable)
    def on_reenroll_clicked(self):
        if self.busy:
            if self.task is not None and self.task.action in {'await_abm', 'await_enrolled'}:
                    self.task.cancel()
                    self.status.setText('Đang huỷ…')
            return None
        else:
            if not (self.session and self.session.state in {'reactivating', 'awaiting_scan', 'reactivation_failed'}):
                return None
            else:
                if not self._confirm_master('Đăng ký'):
                    return
                else:
                    self._telemetry_start()
                    self._start_syslog_capture()
                    self.launch('await_abm')
    def _confirm_master(self, action: str) -> bool:
        """Mã master bỏ qua kiểm tra đăng ký trước: hỏi lại trước MỖI thao tác."""
        if not self.master:
            return True
        else:
            serial = (self.snapshot.serial_number if self.snapshot else None) or '?'
            answer = QMessageBox.warning(self, 'Đang dùng mã master', f'iMDM bỏ qua kiểm tra đăng ký trước với mã master.\n\n{action} iPhone có số serial {serial}?', QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            return answer == QMessageBox.StandardButton.Yes
    def start_prepare(self):
        if not self.prepare.isEnabled():
            return
        else:
            if not self._confirm_master('Thêm vào MDM'):
                return
            else:
                try:
                    host = self._validated_host()
                    root = create_run_directory(self.snapshot.udid[(-6):], self._enrollment_root())
                    self.session = EnrollmentSession(root, self.snapshot.udid, expected_host=host)
                    self.session.persist()
                    self._correlation_id = None
                    self._telemetry_start('prepare')
                    self._start_syslog_capture()
                    self.launch('prepare')
                except Exception as exc:
                    self.status.setText(str(exc))
    _ENROLL_PROGRESS = {'await_abm': (25, 48, 15000), 'reenroll': (60, 0, 0), 'await_enrolled': (85, 98, 60000)}
    def _progress_busy(self) -> None:
        """Chế độ không xác định (prepare/restart/kiểm tra…)."""
        self._progress_timer.stop()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
    def _progress_pct(self, value: int, *, cap: int=0, step_ms: int=0) -> None:
        """Chế độ phần trăm. cap+step_ms>0 thì bò nhẹ từ value tới cap theo nhịp."""
        self._progress_timer.stop()
        self.progress.setRange(0, 100)
        self.progress.setFormat('%p%')
        self.progress.setTextVisible(True)
        self.progress.setValue(value)
        if cap and step_ms:
                self._progress_cap = cap
                self._progress_timer.start(step_ms)
    def _progress_creep(self) -> None:
        value = self.progress.value()
        if value < self._progress_cap:
            self.progress.setValue(value + 1)
        else:
            self._progress_timer.stop()
    def launch(self, action):
        if self.busy:
            return
        else:
            if action not in {'trust', 'inspect'} and self.session is None:
                return
            else:
                if action == 'trust' and (not self.snapshot or not self.snapshot.udid):
                    return None
                else:
                    self.task = EnrollmentTask(action, self.session, self.snapshot.udid if self.snapshot else None, True, self, code=self.activation_code, serial=self.snapshot.serial_number or '' if self.snapshot else '', ios_version=self.snapshot.ios_version or '' if self.snapshot else '', telemetry_session=self._telemetry)
                    self.task.progress.connect(self.status.setText)
                    self.task.finished.connect(self.task_finished)
                    self.progress.show()
                    milestone = self._ENROLL_PROGRESS.get(action)
                    if milestone is not None:
                        pct, cap, step = milestone
                        self._progress_pct(pct, cap=cap, step_ms=step)
                    else:
                        self._progress_busy()
                    self.status.setText({'inspect': 'Đang kiểm tra iPhone…', 'trust': 'Đang kiểm tra iPhone…', 'prepare': PREPARING_STATUS, 'restart': RESTARTING_STATUS, 'reenroll': RESTARTING_STATUS, 'await_enrolled': 'Đang chờ máy enroll vào iMDM…'}.get(action, RESTARTING_STATUS))
                    self.busy_changed.emit(True)
                    self.sync_controls()
                    self.task.start()
    def task_finished(self):
        task, self.task = (self.task, None)
        self._progress_timer.stop()
        self.progress.hide()
        self.busy_changed.emit(False)
        self._report(task)
        if task.error:
            self.status.setText(f'Chưa hoàn tất: {task.error}')
            if getattr(task, 'update', None) is not None:
                self._show_update_required(task.error, task.update)
            self._telemetry_emit('client_error', {'where': task.action, 'exc_type': 'RuntimeError', 'message': task.error}, level='error')
            self._telemetry_end('fail', fail_reason=task.error)
        else:
            if task.action in {'trust', 'inspect'}:
                self.snapshot = task.outcome
                self._remember_device(task.outcome)
                s = self.snapshot
                self.snapshot_changed.emit(s)
                if not self._resume_previous_session():
                    self.status.setText(READY_STATUS if s.state == DeviceState.READY else s.message)
            else:
                if task.action == 'prepare':
                    self.status.setText(SCAN_STATUS)
                else:
                    if task.action == 'restart':
                        self.status.setText(SCAN_STATUS)
                    else:
                        if task.action == 'await_abm':
                            outcome = task.outcome if isinstance(task.outcome, dict) else {}
                            status = outcome.get('status')
                            if status == 'ready':
                                task.deleteLater()
                                self.launch('reenroll')
                                return
                            else:
                                if status == 'timed_out':
                                    msg = outcome.get('message') or SCAN_STATUS
                                    self.status.setText(msg)
                                    self._send_report(task, status='fail', message=msg)
                                    self._telemetry_end('fail', fail_reason=msg)
                                else:
                                    self.status.setText(SCAN_STATUS)
                                    self._telemetry_end('cancelled')
                        else:
                            if task.action == 'reenroll':
                                self.status.setText(REGISTERED_STATUS)
                                self._enroll_preclaim = task.preclaim
                                self._telemetry_emit('reenroll', _reenroll_telemetry(task.outcome))
                                task.deleteLater()
                                self.launch('await_enrolled')
                                return
                            else:
                                if task.action == 'await_enrolled':
                                    outcome = task.outcome if isinstance(task.outcome, dict) else {}
                                    status = outcome.get('status')
                                    preclaim = getattr(self, '_enroll_preclaim', None)
                                    if status == 'enrolled':
                                        self.status.setText(ENROLLED_PASS_STATUS)
                                        self._send_report(task, status='pass', message=ENROLLED_PASS_STATUS, preclaim=preclaim)
                                        self._telemetry_end('pass')
                                    else:
                                        if status == 'timed_out':
                                            msg = outcome.get('message') or REGISTERED_STATUS
                                            self.status.setText(msg)
                                            self._send_report(task, status='fail', message=msg, preclaim=preclaim)
                                            self._telemetry_end('fail', fail_reason=msg)
                                        else:
                                            self.status.setText(REGISTERED_STATUS)
                                            self._telemetry_end('cancelled')
        task.deleteLater()
        self.sync_controls()
    def _show_update_required(self, message, version) -> None:
        """Lần chạy này đã bị chặn vì app cũ: nói rõ và đưa link tải bản mới."""
        detail = message
        if version.download_url:
            detail += f'\n\nTải bản v{version.version}: {version.download_url}'
        QMessageBox.critical(self, 'Cần cập nhật app', detail)
    def _remember_device(self, snap) -> None:
        """Ghi nhớ danh tính máy mỗi khi đọc được (cho telemetry lúc snapshot rỗng)."""
        if snap and getattr(snap, 'udid', ''):
                self._device_identity = {'serial_number': snap.serial_number or '', 'udid': snap.udid or '', 'device_model': snap.model or '', 'ios_version': snap.ios_version or ''}
    def _telemetry_identity(self) -> dict:
        from ..core.licensing import load_activation_code, load_config, machine_id, machine_name, mask_code
        snap = self.snapshot
        if snap and getattr(snap, 'udid', ''):
                self._remember_device(snap)
        dev = dict(self._device_identity)
        if not dev.get('udid') and self.session is not None:
                dev['udid'] = getattr(self.session, 'udid', '') or ''
        try:
            tenant_id = load_config().get('tenant_id') or None
        except Exception:
            tenant_id = None
        code = self.activation_code or load_activation_code() or ''
        return {'serial_number': dev.get('serial_number', ''), 'udid': dev.get('udid', ''), 'device_model': dev.get('device_model', ''), 'ios_version': dev.get('ios_version', ''), 'machine_id': machine_id(), 'machine_name': machine_name(), 'app_version': __version__, 'code_masked': mask_code(code), 'tenant_id': tenant_id}
    def _telemetry_env(self) -> dict:
        wifi_on, proxy = _probe_network_env()
        return {'os_name': sys.platform, 'os_version': platform.mac_ver()[0] or platform.version(), 'master': self.master, 'pmd3_version': telemetry.pymobiledevice3_version() or None, 'clock_skew_s': None, 'wifi_on': wifi_on, 'proxy': proxy}
    def _telemetry_start(self, trigger: str='reenroll') -> None:
        """Mở phiên telemetry cho một lượt enroll. Idempotent: đã mở từ bước trước\n        (vd \"Thêm vào MDM\") thì GIỮ NGUYÊN run, không mở run mới — nhờ đó lỗi ở\n        bước Chuẩn bị cũng nằm chung một run và được đẩy lên log viewer."""
        if self._telemetry is not None:
            return
        else:
            try:
                if not self._correlation_id:
                    self._correlation_id = str(uuid.uuid4())
                self._telemetry = telemetry.TelemetrySession(str(uuid.uuid4()), self._telemetry_identity(), correlation_id=self._correlation_id)
                self._telemetry.emit('run_start', {'trigger': trigger, 'master': self.master})
                self._telemetry.emit('env', self._telemetry_env())
            except Exception:
                self._telemetry = None
    def _telemetry_emit(self, event, data, *, level='info') -> None:
        sess = self._telemetry
        if sess is None:
            return
        else:
            try:
                sess.emit(event, data, level=level)
            except Exception:
                return None
    def _start_syslog_capture(self) -> None:
        """Bật thu os_trace LUỒNG NỀN cho cả lượt enroll — từ lúc bấm \"Thêm vào MDM\"\n        (bước 1) tới run_end — để bắt cả dòng Apple ghi DeviceConfigurationFlags lúc\n        reenroll re-activation. Idempotent (gọi ở prepare lẫn register, chỉ chạy một\n        lần). Best-effort tuyệt đối."""
        # ***<module>.EnrollmentPage._start_syslog_capture: Failure: Different control flow
        if self._syslog_capture is not None:
            return
        else:
            import asyncio
            import threading as _th
            from ..core.syslog_capture import capture
            session = self._telemetry
            udid = ((self.snapshot.udid if self.snapshot else '') or (getattr(self.session, 'udid', '') if self.session else '')) or ''
            self._syslog_flags = None
            if session is None or not udid:
                self._syslog_capture = None
                return
            else:
                stop = _th.Event()
                def run():
                    # ***<module>.EnrollmentPage._start_syslog_capture.run: Failure: Different control flow
                    try:
                        result = asyncio.run(capture(udid, session, phase='enroll', should_stop=stop.is_set))
                        self._syslog_flags = (result or {}).get('flags')
                    except Exception:
                        return None
                thread = _th.Thread(target=run, daemon=True)
                self._syslog_capture = (thread, stop)
                thread.start()
    def _stop_syslog_capture(self):
        """Dừng luồng thu syslog, chờ nó ghi blob xong; trả flags cuối (hoặc None)."""
        cap = self._syslog_capture
        self._syslog_capture = None
        if cap is not None:
            thread, stop = cap
            stop.set()
            thread.join(timeout=8)
        return self._syslog_flags
    def _telemetry_end(self, result, *, fail_reason=None) -> None:
        """Đóng phiên: dừng syslog (lấy flags → verdict), ghi run_end, đẩy spool, xoá phiên."""
        flags = self._stop_syslog_capture()
        sess, self._telemetry = (self._telemetry, None)
        self._enroll_preclaim = None
        if sess is None:
            return
        else:
            if result in ['pass', 'fail']:
                from ..core.syslog_capture import compute_verdict
                verdict = compute_verdict(flags=flags, enrolled=result == 'pass')
            else:
                verdict = 'unknown'
            try:
                sess.emit('run_end', {'result': result, 'fail_reason': fail_reason, 'verdict': verdict, 'duration_ms': sess.elapsed_ms()})
                sess.finish()
            except Exception:
                return None
    def _report(self, task) -> None:
        """Gửi lượt enroll HỎNG ở bước đụng vào máy (Chuẩn bị/Đăng ký lỗi).\n\n        Chuẩn bị/Đăng ký THÀNH CÔNG chưa phải kết quả — máy chưa chắc vào quản lý —\n        nên KHÔNG gửi ở đây. Kết quả pass/fail thật gửi từ nhánh await_enrolled\n        (enrolled=true → pass) và await_abm/await_enrolled hết giờ (→ fail), để báo\n        cáo phản ánh đúng trạng thái cuối chứ không báo pass quá sớm.\n        """
        if task.action not in PRECLAIM_ACTIONS or not task.error:
            return None
        else:
            if not task.checked:
                return
            else:
                self._send_report(task, status='fail', message=task.error, preclaim=getattr(task, 'preclaim', None))
    def _send_report(self, task, *, status: str, message: str, preclaim=None) -> None:
        """Gửi một dòng activity-report. Backend đếm attempt theo mọi dòng, bất kể\n        status, nên gửi trễ (lúc có kết quả thật) vẫn là một lượt, không đếm trùng."""
        # ***<module>.EnrollmentPage._send_report: Failure: Different control flow
        if not self.activation_code or not task.serial:
            return None
        else:
            snapshot = self.snapshot
            metadata = {'step': task.action, 'master': self.master, 'expected_host': getattr(self.session, 'expected_host', '') or ''}
            if preclaim is not None and getattr(preclaim, 'preclaim_id', ''):
                    metadata['preclaim_id'] = preclaim.preclaim_id
            self.report_thread = ActivityReportThread(self.activation_code, ACTION_ENROLL, {'serial_number': task.serial, 'udid': getattr(task, 'udid', '') or '', 'device_name': (snapshot.name if snapshot else '') or '', 'device_model': (snapshot.model if snapshot else '') or '', 'ios_version': (snapshot.ios_version if snapshot else '') or '', 'app_version': __version__, 'status': status, 'message': message, 'metadata': metadata}, self)
            self.report_thread.report_finished.connect(self._on_report_finished)
            self.report_thread.start()
    def _on_report_finished(self, outcome) -> None:
        self.report_thread = None
        log = applog.get('enroll')
        if isinstance(outcome, LicenseError):
            log.warning('gửi lịch sử enroll FAIL — %s: %s (request_id=%s)', outcome.code, outcome.message, outcome.request_id or '-')
            self.status.setText(f'{self.status.text()}\n⚠ Chưa gửi được lịch sử về iMDM: {outcome.message}')
        else:
            log.info('đã gửi lịch sử enroll — lần thứ %s của tổ chức %s', outcome.attempt_number, outcome.tenant_name)
    def reset(self):
        if self.busy:
            return
        else:
            if self._telemetry is not None:
                self._telemetry_end('cancelled')
            self._dismissed_udid = self.snapshot.udid if self.snapshot else None
            self.session = None
            self.snapshot = None
            self.snapshot_changed.emit(None)
            self._screen_index = 0
            self.status.setText('Sẵn sàng cho máy tiếp theo. Bấm “Kiểm tra lại” để bắt đầu.')
            self.sync_controls()
