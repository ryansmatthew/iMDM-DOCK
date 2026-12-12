# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\enrollment.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Desktop enrollment session. USB operations never imply ABM assignment or data verification."""
from __future__ import annotations
import asyncio
import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from . import device as dev
from .backup_base import identity_from_snapshot
from .enrollment_diagnostics import collect_snapshot, save_snapshot
from .enrollment_metadata_trial import build_metadata_synth, validate_metadata_trial, _synth_mcmeta
from .enrollment_prepare import LabWorkflow, TEST_SERVER, validate_baseline
from .enrollment_reactivation import ReactivationTrial, activate_device, activation_state, deactivate, restart
from .models import ErrorCode, ResultStatus, UnmanageOptions, WorkflowError, WorkflowEvent, WorkflowStage
from .runtime import DEFAULT_PASSWORD, DEFAULT_TEMPLATE, create_run_directory
ABM_WAIT_SECONDS = 60
ACTIVATION_POLL_ATTEMPTS = 8
ACTIVATION_POLL_SECONDS = 2
ACTIVATE_TIMEOUT_SECONDS = 180
ABM_TICK_SECONDS = 1
async def wait_for_abm(*, seconds=ABM_WAIT_SECONDS, on_event=None, should_stop=None, sleep=asyncio.sleep, tick=ABM_TICK_SECONDS):
    """Chờ mù ABM/DEP (LEGACY) — chỉ còn nhánh Android dùng; desktop đã chuyển sang\n    `wait_for_dep_ready` (poll DEP syncer qua backend). Giữ lại để không gãy Android\n    cho tới khi nhánh đó migrate. Trả True nếu chờ đủ, False nếu bị huỷ.\n    """
    if on_event is not None:
        on_event('Đang chuẩn bị đăng ký — giữ cáp kết nối. Bấm lại để huỷ.')
    remaining = int(seconds)
    while remaining > 0:
        if should_stop is not None and should_stop():
            return False
        await sleep(tick)
        remaining -= tick
    return should_stop is None or not should_stop()
DEP_POLL_INTERVAL_SECONDS = 10
DEP_POLL_TIMEOUT_SECONDS = 360
async def _default_dep_check(code, serial, ios_version):
    """Gọi backend đọc trạng thái DEP (đồng bộ urllib → chạy trong thread)."""
    from .licensing import LicenseClient
    return await asyncio.to_thread(LicenseClient().check_dep_status, code, serial_number=serial, ios_version=ios_version)
async def _default_dep_assign(code, serial):
    """Gọi backend gán hồ sơ DEP cho serial (đồng bộ urllib → chạy trong thread)."""
    from .licensing import LicenseClient
    return await asyncio.to_thread(LicenseClient().dep_assign, code, serial_number=serial)
def _emit(telemetry, event, data, *, level='info'):
    """Gọi callback telemetry nếu có; nuốt mọi lỗi (telemetry không được làm vỡ enroll).\n\n    Truyền `level` xuống nếu callback nhận (session.emit có); callback cũ chỉ nhận\n    (event, data) thì lùi về gọi không level — giữ tương thích ngược."""
    if telemetry is None:
        return
    try:
        try:
            telemetry(event, data, level=level)
        except TypeError:
            telemetry(event, data)
    except Exception:
        return None
async def wait_for_dep_ready(code, serial, *, ios_version='', on_event=None, should_stop=None, check=None, sleep=asyncio.sleep, telemetry=None, interval=DEP_POLL_INTERVAL_SECONDS, timeout=DEP_POLL_TIMEOUT_SECONDS):
    """Poll DEP syncer (qua backend) tới khi serial được gán profile, rồi mới cho restart.\n\n    Máy chỉ nhận Remote Management nếu lúc activate lại (trong `reenroll`) serial đã\n    có DEP profile trên Apple; restart sớm thì Apple ghi DeviceConfigurationFlags=0,\n    máy không hỏi DEP và chạy hết Setup không có pane đăng ký. Hàm này thay cho chờ\n    mù: chỉ trả \'ready\' khi backend xác nhận đã gán.\n\n    Trả dict {status, profile_status, message}: status = \'ready\' | \'timed_out\' |\n    \'cancelled\'. KHÔNG ném lỗi — lỗi mạng/backend tạm thời bị coi là \"chưa sẵn sàng\"\n    và poll tiếp tới khi hết giờ (giữ cáp, thanh loading vẫn chạy). Hết giờ mà chưa\n    gán thì CHẶN (không restart) và trả thông điệp để thợ chờ syncer rồi bấm lại.\n    """
    from .licensing import LicenseError
    if not serial:
        return {'status': 'timed_out', 'profile_status': '', 'message': 'Chưa đọc được số sê-ri iPhone. Bấm “Kiểm tra lại” rồi thử lại.'}
    if check is None:
        check = _default_dep_check
    if on_event is not None:
        on_event('Đang kiểm tra DEP đã đồng bộ chưa — giữ cáp kết nối. Bấm lại để huỷ.')
    deadline = max(int(interval), int(timeout))
    elapsed = 0
    attempt = 0
    last_status = ''
    last_error = ''
    while elapsed < deadline:
        if should_stop is not None and should_stop():
            return {'status': 'cancelled', 'profile_status': last_status, 'message': ''}
        attempt += 1
        try:
            result = await check(code, serial, ios_version)
            last_status = result.profile_status or last_status
            _emit(telemetry, 'dep_status_poll', {'attempt': attempt, 'elapsed_s': elapsed, 'outcome': 'ok', 'ready': result.ready, 'profile_status': result.profile_status, 'last_sync_at': result.last_sync_at})
            if result.ready:
                return {'status': 'ready', 'profile_status': result.profile_status, 'message': result.message}
        except LicenseError as exc:
            last_error = f'{exc.code}: {exc.message}'
            _emit(telemetry, 'dep_status_poll', {'attempt': attempt, 'elapsed_s': elapsed, 'outcome': 'error', 'error_code': exc.code, 'request_id': exc.request_id}, level='error')
        if should_stop is not None and should_stop():
            return {'status': 'cancelled', 'profile_status': last_status, 'message': ''}
        await sleep(interval)
        elapsed += interval
    if last_status:
            detail = f' (trạng thái DEP hiện tại: {last_status})'
    elif last_error:
        detail = f' ({last_error})'
    else:
        detail = ''
    return {'status': 'timed_out', 'profile_status': last_status, 'message': f'DEP chưa đồng bộ xong nên CHƯA khởi động lại: serial chưa được gán profile trên Apple{detail}. Chờ DEP syncer thêm một nhịp rồi bấm “Đăng ký iPhone” lại.'}
async def assign_and_wait_for_dep_ready(code, serial, *, ios_version='', on_event=None, should_stop=None, assign=None, check=None, sleep=asyncio.sleep, telemetry=None, interval=DEP_POLL_INTERVAL_SECONDS, timeout=DEP_POLL_TIMEOUT_SECONDS):
    """Bước ②+③: gán hồ sơ DEP cho serial NGAY rồi poll tới khi Apple xác nhận.\n\n    Gán một lần (dep-assign). Lỗi gán (APP_DEP_*) là lỗi có mã → CHẶN, trả message\n    của server để thợ đọc rồi thử lại (status \'timed_out\', GUI xử lý như chưa sẵn\n    sàng). Gán xong mà đã sẵn sàng thì khỏi poll; chưa thì chuyển sang\n    `wait_for_dep_ready` poll dep-status (chỉ đọc cache) tới khi ready/hết giờ.\n    """
    from .licensing import LicenseError
    if not serial:
        return {'status': 'timed_out', 'profile_status': '', 'message': 'Chưa đọc được số sê-ri iPhone. Bấm “Kiểm tra lại” rồi thử lại.'}
    if assign is None:
        assign = _default_dep_assign
    if should_stop is not None and should_stop():
        return {'status': 'cancelled', 'profile_status': '', 'message': ''}
    if on_event is not None:
        on_event('Đang gán hồ sơ DEP cho máy — giữ cáp kết nối. Bấm lại để huỷ.')
    started = time.monotonic()
    try:
        assigned = await assign(code, serial)
    except LicenseError as exc:
        _emit(telemetry, 'dep_assign', {'outcome': 'error', 'error_code': exc.code, 'request_id': exc.request_id, 'retry_after_s': exc.retry_after, 'duration_ms': int((time.monotonic() - started) * 1000)}, level='error')
        return {'status': 'timed_out', 'profile_status': '', 'message': exc.message}
    _emit(telemetry, 'dep_assign', {'outcome': 'ok', 'profile_status': assigned.profile_status, 'ready': assigned.ready, 'duration_ms': int((time.monotonic() - started) * 1000)})
    if assigned.ready:
        return {'status': 'ready', 'profile_status': assigned.profile_status, 'message': ''}
    return await wait_for_dep_ready(code, serial, ios_version=ios_version, on_event=on_event, should_stop=should_stop, check=check, sleep=sleep, telemetry=telemetry, interval=interval, timeout=timeout)
ENROLLED_POLL_INTERVAL_SECONDS = 10
ENROLLED_POLL_TIMEOUT_SECONDS = 900
async def wait_for_enrolled(code, serial, *, ios_version='', on_event=None, should_stop=None, check=None, sleep=asyncio.sleep, telemetry=None, interval=ENROLLED_POLL_INTERVAL_SECONDS, timeout=ENROLLED_POLL_TIMEOUT_SECONDS):
    """Poll dep-status tới khi `enrolled`=True (máy đã vào tổ chức) = PASS.\n\n    Trả dict {status, enrolled, message}: status = \'enrolled\' | \'timed_out\' |\n    \'cancelled\'. Lỗi mạng/backend tạm thời KHÔNG bỏ cuộc (poll tiếp). Hết giờ chưa\n    thấy enrolled thì không kết luận hỏng — thợ vẫn đang thao tác trên máy — chỉ\n    báo chưa xác nhận để kiểm tra.\n    """
    from .licensing import LicenseError
    if not serial:
        return {'status': 'timed_out', 'enrolled': False, 'message': 'Chưa đọc được số sê-ri iPhone để xác nhận enroll.'}
    if check is None:
        check = _default_dep_check
    if on_event is not None:
        on_event('Đang chờ máy enroll vào iMDM — bấm qua Remote Management trên iPhone.')
    deadline = max(int(interval), int(timeout))
    elapsed = 0
    attempt = 0
    while elapsed < deadline:
        if should_stop is not None and should_stop():
            return {'status': 'cancelled', 'enrolled': False, 'message': ''}
        attempt += 1
        try:
            result = await check(code, serial, ios_version)
            _emit(telemetry, 'enrolled_poll', {'attempt': attempt, 'elapsed_s': elapsed, 'outcome': 'ok', 'enrolled': result.enrolled, 'profile_status': result.profile_status})
            if result.enrolled:
                return {'status': 'enrolled', 'enrolled': True, 'message': ''}
        except LicenseError as exc:
            _emit(telemetry, 'enrolled_poll', {'attempt': attempt, 'elapsed_s': elapsed, 'outcome': 'error', 'error_code': exc.code, 'request_id': exc.request_id}, level='error')
        if should_stop is not None and should_stop():
            return {'status': 'cancelled', 'enrolled': False, 'message': ''}
        await sleep(interval)
        elapsed += interval
    return {'status': 'timed_out', 'enrolled': False, 'message': 'Chưa xác nhận được máy đã enroll vào iMDM. Kiểm tra iPhone đã qua Remote Management chưa, rồi bấm “Kiểm tra lại”.'}
class _MetadataV3Workflow(LabWorkflow):
    """Restore a pre-built v3 preview (MCMeta only, cloud absent) via LabWorkflow."""
    snapshot_label = 'desktop-before-metadata-v3'
    snapshot_note = 'Desktop enroll v3: MCMeta preserved, cloud absent; Base5/trial2 PKCS7'
    def __init__(self, preview_root, source_summary, **kwargs):
        kwargs.pop('create_backup', None)
        super().__init__(template_variant='enroll-base', create_backup=False, preserve_settings=False, **kwargs)
        self.preview_root = Path(preview_root)
        self.source_summary = source_summary
    def _v3_validate(self, root, identity, password):
        if self.source_summary is None:
            return validate_metadata_trial(root, identity, password, include_cloud=False, expected_mcmeta=_synth_mcmeta(identity['BuildVersion']))
        else:
            return validate_metadata_trial(root, identity, password, self.source_summary, include_cloud=False)
    def _prepare_template(self, options, identity, apply_path):
        try:
            reviewed = self._v3_validate(self.preview_root, identity, options.password)
            if (reviewed.get('base_version'), reviewed.get('trial_version'), reviewed.get('payload_padding'), reviewed.get('contains_cloud_payload')) != (5, 2, 'pkcs7', False):
                raise ValueError('Recipe v3 không đúng (cần Base5/trial2 PKCS7, cloud vắng).')
            else:
                if apply_path.exists():
                    raise ValueError('Thư mục APPLY đã tồn tại.')
                else:
                    apply_path.mkdir()
                    target = apply_path / str(identity['UniqueDeviceID'])
                    shutil.copytree(self.preview_root, target)
                    self._v3_validate(target, identity, options.password)
                    save_snapshot(reviewed, options.run_dir / 'enrollment-template.json')
        except Exception as exc:
            raise WorkflowError(ErrorCode.TEMPLATE_INVALID, f'Chưa chuẩn bị được dữ liệu cho iPhone, máy chưa bị thay đổi: {exc}') from exc
    async def _wait_and_verify(self, options, emit):
        await emit(WorkflowStage.VERIFY, None, 'iPhone đang khởi động lại vào màn thiết lập. Giữ nguyên màn hình đó để quét.')
def enrollment_evidence(snapshot, udid, expected_host):
    readings = snapshot.get('readings', {})
    def read(key):
        item = readings.get(key, {})
        return item.get('value') if item.get('status') == 'ok' else None
    cloud, profiles = (read('cloud_configuration'), read('profiles'))
    cloud = cloud if isinstance(cloud, dict) else {}
    profiles = profiles if isinstance(profiles, dict) else {}
    verified = bool(snapshot.get('selected_udid') == udid and (not snapshot.get('connection_error')) and (read('UniqueDeviceID') == udid) and (read('ActivationState') == 'Activated') and (cloud.get('ConfigurationSource') == 1) and (cloud.get('IsSupervised') is True) and (cloud.get('PostSetupProfileWasInstalled') is True) and (urlparse(cloud.get('ConfigurationURL') or cloud.get('CloudConfigurationURL') or '').hostname == expected_host) and (profiles.get('Status') == 'Acknowledged') and ('com.imdm.mdm' in profiles.get('OrderedIdentifiers', [])))
    return {'local_enrollment_verified': verified, 'server_checkin_verified': False, 'data_preservation_verified': False, 'expected_enrollment_host': expected_host}
SESSION_FILE = 'enrollment-session.json'
SESSION_STATES = frozenset({'awaiting_scan', 'new', 'awaiting_enrollment', 'reactivation_failed', 'verified', 'reactivating', 'prepare_failed', 'preparing'})
RESUMABLE_STATES = frozenset({'awaiting_scan', 'reactivation_failed', 'awaiting_enrollment', 'verified', 'reactivating'})
DEFAULT_MDM_HOST = 'mdmservice.imdm.vn'
class EnrollmentSession:
    def __init__(self, root, udid, expected_host=DEFAULT_MDM_HOST, *, workflow_factory=_MetadataV3Workflow, trial_factory=ReactivationTrial, snapshot=collect_snapshot, preview_builder=build_metadata_synth):
        self.root, self.udid = (Path(root), udid)
        self.expected_host = expected_host
        self.workflow_factory, self.trial_factory, self.snapshot = (workflow_factory, trial_factory, snapshot)
        self.preview_builder = preview_builder
        self.state = 'new'
        self.create_backup = False
        self.prepared_externally = False
        self.updated_at = None
    def persist(self, **detail):
        path = self.root / SESSION_FILE
        self.root.mkdir(parents=True, exist_ok=True)
        self.updated_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
        payload = {'schema_version': 1, 'udid': self.udid, 'state': self.state, 'expected_host': self.expected_host, 'create_backup': self.create_backup, 'prepared_externally': self.prepared_externally, 'updated_at': self.updated_at, **detail}
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        temp.replace(path)
    @classmethod
    def load(cls, root):
        data = json.loads((Path(root) / SESSION_FILE).read_text(encoding='utf-8'))
        if data.get('schema_version') != 1 or data.get('state') not in SESSION_STATES:
            raise ValueError('Không đọc được phiên enrollment này.')
        else:
            session = cls(root, data['udid'], data['expected_host'])
            session.state = data['state']
            session.create_backup = data.get('create_backup', True)
            session.prepared_externally = bool(data.get('prepared_externally', False))
            session.updated_at = data.get('updated_at')
            return session
    @classmethod
    def adopt_prepared(cls, root, udid, expected_host=DEFAULT_MDM_HOST, **factories):
        """Start at \'awaiting_scan\' for a device the operator says is already prepared.\n\n        Skips Chuẩn bị (the restore) entirely: the device was restored by an earlier\n        run whose session file is gone or crashed mid-restore, or by another host.\n        Nothing here checks the device screen; the operator\'s confirmation is the\n        evidence, and it is recorded as such.\n        """
        session = cls(root, udid, expected_host, **factories)
        session.state = 'awaiting_scan'
        session.prepared_externally = True
        session.persist(message='Người vận hành xác nhận máy đã được chuẩn bị trước đó; bỏ qua bước Chuẩn bị.')
        return session
    @property
    def resumable(self) -> bool:
        return self.state in RESUMABLE_STATES
    async def prepare(self, on_event):
        """v3 recipe (no sysdiagnose): preserve migration state by constructing the\n        deterministic clean-baseline MCMeta from the running build, and leave the cloud\n        config ABSENT (no cloud payload) so re-activation stores the real DEP config.\n\n        No operator sysdiagnose is required. The MCMeta value ({both keys} = current\n        build) is the true nothing-to-migrate state of a clean personal device; the\n        clean-baseline gate below (validate_baseline) is what makes it correct, and the\n        restore overwrites any donor-corrupted device MCMeta with this clean value.\n        """
        if self.state != 'new':
            raise ValueError('Phiên đã bắt đầu; không áp template lại.')
        else:
            def note(message):
                if on_event is not None:
                    on_event(WorkflowEvent(WorkflowStage.PREPARE, None, message))
            self.state = 'preparing'
            self.persist()
            try:
                note('Đang kiểm tra iPhone…')
                snap = await self.snapshot('desktop-baseline-before-v3', udid=self.udid)
                save_snapshot(snap, self.root / 'S0-usb.json')
                validate_baseline(snap, self.udid)
                identity = identity_from_snapshot(snap)
                note('Đang chuẩn bị cho iPhone…')
                preview_root = self.root / 'preview' / self.udid
                if preview_root.exists():
                    shutil.rmtree(preview_root)
                self.preview_builder(preview_root, identity, DEFAULT_PASSWORD, include_cloud=False)
                save_snapshot({'mode': 'desktop-metadata-v3', 'udid': self.udid, 'test_server': TEST_SERVER, 'template_variant': 'enroll-metadata-trial-v3', 'contains_cloud_payload': False, 'mcmeta_source': 'synthesized-clean-baseline', 'backend_requests': False}, self.root / 'lab.json')
                workflow = self.workflow_factory(preview_root, None, create_backup=self.create_backup)
            except Exception:
                self.state = 'prepare_failed'
                self.persist()
                raise
            result = await workflow.run(UnmanageOptions(self.udid, self.root, self.root / 'generated-metadata-v3'), on_event=on_event)
            restored = result.restore_return_code == 0 and result.status == ResultStatus.INCONCLUSIVE and (result.error_code == ErrorCode.VERIFY_FAILED)
            save_snapshot({'status': 'awaiting_manual_setup_check' if restored else 'failed', 'restore_return_code': result.restore_return_code}, self.root / 'lab-result.json')
            self.state = 'awaiting_scan' if restored else 'prepare_failed'
            self.persist(message=result.message)
            if not restored:
                raise RuntimeError(result.message)
            else:
                return {'state': self.state}
    async def restart_for_scan(self, on_event=None):
        if self.state != 'awaiting_scan':
            raise ValueError('Chỉ khởi động lại để quét sau khi chuẩn bị máy thành công.')
        else:
            devices = await asyncio.wait_for(dev.list_devices(), 15)
            usb = [d for d in devices if dev.is_usb_connection(d.connection_type)]
            if len(usb) != 1 or usb[0].serial != self.udid:
                raise ValueError('Cắm đúng iPhone của phiên này qua USB.')
            else:
                await self.trial_factory().with_device(self.udid, restart)
                self.persist(scan_restart_requested=True)
                return {'state': self.state}
    async def reenroll(self, ade_assigned, on_event, *, sleep=asyncio.sleep):
        """Làm mới bản ghi activation rồi mới khởi động lại vào Setup.\n\n        Máy CHỈ hỏi DEP khi bản ghi activation của nó có cờ cloud-config; đo trên iOS 27\n        ngày 24/09: các lượt vào được Remote Management đều có\n        `Fetched activation record: DeviceConfigurationFlags = 9` kèm\n        `[DMC] Activation record indicates cloud configuration is available, will fetch...`,\n        còn lượt hỏng buổi chiều có `DeviceConfigurationFlags = 0` ở cả ba boot đăng ký và\n        teslad không hỏi DEP lần nào. Cờ đó chỉ do một lần activation ghi ra — restart\n        không ghi, restore \"Chuẩn bị\" cũng không ghi. Nên máy nào đã activate TRƯỚC khi\n        serial vào ABM thì chỉ gửi restart là chắc chắn hỏng.\n\n        Thứ tự ba pha là phần quan trọng: deactivate → tự activate lại qua cáp → xác nhận\n        Activated → mới restart. Bản cũ (deactivate rồi reboot luôn) để việc activate rơi\n        vào giữa lúc Setup Assistant đang chạy, Setup thấy activation state đổi là tự thoát\n        về Home (\"Terminating due to activation state change\", 10:57:25 và 13:06:44).\n        """
        if self.state not in {'awaiting_scan', 'reactivation_failed', 'reactivating'}:
            raise ValueError('Không thể restart enrollment tại bước này.')
        else:
            if not ade_assigned:
                raise ValueError('Cần xác nhận serial đã có trên ABM, gán server và profile ADE.')
            else:
                devices = await asyncio.wait_for(dev.list_devices(), 15)
                usb = [d for d in devices if dev.is_usb_connection(d.connection_type)]
                if len(usb) != 1 or usb[0].serial != self.udid:
                    raise ValueError('Cắm đúng iPhone của phiên này qua USB.')
                else:
                    self.state = 'reactivating'
                    self.persist(ade_assignment_operator_report='assigned')
                    parent = create_run_directory(self.udid[(-6):], self.root / 'reactivation')
                    result = {'mode': 'refresh-activation-record', 'deactivation_requested': False, 'deactivation_confirmed': False, 'activation_requested': False, 'activation_confirmed': False, 'restart_requested': False, 'restart_acknowledged': False, 'activation_states': [], 'status': 'not_sent'}
                    trial = self.trial_factory()
                    def emit(phase, message):
                        if on_event is not None:
                            on_event(phase, message)
                    async def reach_state(target):
                        """Đọc lại activation state tới khi đúng mong đợi; lỗi đọc không tính là sai."""
                        last = None
                        for attempt in range(ACTIVATION_POLL_ATTEMPTS):
                            if attempt:
                                await sleep(ACTIVATION_POLL_SECONDS)
                            try:
                                last = await trial.with_device(self.udid, activation_state)
                            except Exception as exc:
                                last = f'{type(exc).__name__}: {exc}'
                            else:
                                if last == target:
                                    result['activation_states'].append({'target': target, 'reached': True})
                                    return True
                        result['activation_states'].append({'target': target, 'reached': False, 'last': last})
                        return False
        try:
            emit('deactivate', 'Đang làm mới đăng ký kích hoạt của iPhone…')
            current = await trial.with_device(self.udid, activation_state)
            result['initial_activation_state'] = current
            if current != 'Unactivated':
                await trial.with_device(self.udid, deactivate)
                result['deactivation_requested'] = True
                if not await reach_state('Unactivated'):
                    raise RuntimeError('Chưa huỷ được kích hoạt để làm mới; iPhone giữ nguyên, chưa khởi động lại. Kiểm tra cáp rồi bấm lại.')
            result['deactivation_confirmed'] = True
            emit('activate', 'Đang kích hoạt lại iPhone — giữ cáp và mạng của máy tính…')
            await trial.with_device(self.udid, activate_device, timeout=ACTIVATE_TIMEOUT_SECONDS)
            result['activation_requested'] = True
            if not await reach_state('Activated'):
                raise RuntimeError('iPhone chưa kích hoạt lại xong nên CHƯA khởi động lại. Kiểm tra mạng của máy tính và cáp, rồi bấm lại nút này.')
            else:
                result['activation_confirmed'] = True
                emit('restart', 'Đang khởi động lại iPhone vào màn thiết lập…')
                await trial.with_device(self.udid, restart)
                result['restart_requested'] = True
                result.update(restart_acknowledged=True, status='awaiting_on_device_activation')
        except Exception as exc:
            result['error'] = {'type': type(exc).__name__, 'message': str(exc) or repr(exc)}
            if exc.__cause__ is not None:
                result['error']['cause'] = f'{type(exc.__cause__).__name__}: {exc.__cause__}'
            if result['status'] == 'not_sent':
                result['status'] = 'reactivation_failed'
        save_snapshot(result, parent / 'result.json')
        self.state = 'awaiting_enrollment' if result['status'] == 'awaiting_on_device_activation' else 'reactivation_failed'
        self.persist(reactivation=result)
        if self.state == 'reactivation_failed':
            raise RuntimeError(result.get('error', {}).get('message') or 'Chưa hoàn tất bước đăng ký. Kiểm tra cáp và máy.')
        else:
            return {'state': self.state}
    async def verify(self):
        if self.state not in {'reactivation_failed', 'verified', 'awaiting_enrollment', 'awaiting_scan', 'reactivating'}:
            raise ValueError('Chưa đến bước kiểm tra đăng ký.')
        else:
            snapshot = await self.snapshot('desktop-after-enrollment', udid=self.udid)
            evidence = enrollment_evidence(snapshot, self.udid, self.expected_host)
            target = create_run_directory(self.udid[(-6):], self.root / 'verification')
            save_snapshot(snapshot, target / 'snapshot.json')
            save_snapshot(evidence, target / 'result.json')
            if evidence['local_enrollment_verified']:
                self.state = 'verified'
            else:
                if self.state == 'verified':
                    self.state = 'awaiting_enrollment'
            self.persist(evidence=evidence)
            return evidence
def find_resumable_session(udid, runs_root):
    """Most recent persisted session of this device that can continue without Chuẩn bị.\n\n    Scans the run directories under `runs_root` (one per enroll attempt). Unreadable\n    or foreign files are skipped, never raised: a stale run must not block a new one.\n    The newest attempt for the device decides: if that one is not resumable (a later\n    Chuẩn bị failed or was started over), an older resumable attempt is NOT revived.\n    Returns None when the caller should start a fresh session.\n    """
    root = Path(runs_root)
    if not udid or not root.is_dir():
        return None
    else:
        best = None
        for candidate in root.iterdir():
            path = candidate / SESSION_FILE
            try:
                if not path.is_file():
                    continue
                else:
                    data = json.loads(path.read_text(encoding='utf-8'))
                    modified = path.stat().st_mtime
            except (OSError, ValueError):
                pass
            else:
                if not isinstance(data, dict) or data.get('udid') != udid or data.get('state') not in SESSION_STATES:
                    continue
                else:
                    if best is None or modified > best[0]:
                        best = (modified, candidate, data['state'])
        if best is None or best[2] not in RESUMABLE_STATES:
            return None
        else:
            try:
                return EnrollmentSession.load(best[1])
            except (OSError, ValueError, KeyError):
                return None
