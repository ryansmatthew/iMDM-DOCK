# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\workflow.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

# ***<module>: Failure: Different bytecode
"""Workflow unmanage dùng chung cho CLI và desktop GUI."""
from __future__ import annotations
import asyncio
import inspect
import json
import os
import plistlib
import re
import shutil
import sys
import time
import traceback
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from threading import Event
from typing import Any
from . import backup as bk
from . import device as dev
from .models import ErrorCode, ResultStatus, UnmanageOptions, UnmanageResult, WorkflowCancelled, WorkflowError, WorkflowEvent, WorkflowStage
from .runtime import DEFAULT_PASSWORD, DEFAULT_TEMPLATE, resolve_idevicebackup2
from .setup_assistant import verify_clean_template
EventCallback = Callable[[WorkflowEvent], Any]
IDENT_KEYS = ('UniqueDeviceID', 'SerialNumber', 'ProductType', 'ProductVersion', 'BuildVersion', 'DeviceName')
INFO_MAP = {'Target Identifier': 'UniqueDeviceID', 'Unique Identifier': 'UniqueDeviceID', 'Serial Number': 'SerialNumber', 'Product Type': 'ProductType', 'Product Version': 'ProductVersion', 'Build Version': 'BuildVersion', 'Device Name': 'DeviceName', 'Display Name': 'DeviceName'}
REQUIRED_TEMPLATE_FILES = ('Info.plist', 'Manifest.plist', 'Manifest.db', 'Status.plist')
PERCENT_RE = re.compile('(?<!\\d)(100|[1-9]?\\d)(?:\\.\\d+)?\\s*%')
GIB = 1073741824
def parse_restore_progress(text: str) -> float | None:
    matches = PERCENT_RE.findall(text)
    if not matches:
        return
    else:
        return min(100.0, max(0.0, float(matches[(-1)])))
class JsonlRunLogger:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
    def write(self, kind: str, payload: dict[str, Any]) -> None:
        record = {'timestamp': datetime.now(timezone.utc).isoformat(), 'kind': kind, **payload}
        with self.path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(record, ensure_ascii=False, default=str) + '\n')
def _safe_child(parent: Path, child: Path, expected_name: str) -> Path:
    parent_resolved = parent.resolve()
    child_resolved = child.resolve()
    if child_resolved.parent != parent_resolved or child_resolved.name != expected_name:
        raise WorkflowError(ErrorCode.INTERNAL_ERROR, f'Đường dẫn cleanup không an toàn: {child}')
    else:
        return child_resolved
_IOS_RESTORE_MESSAGES = {2: 'iPhone thiếu dữ liệu cần thiết để hoàn tất. Giữ log và báo bộ phận kỹ thuật trước khi chạy lại.', 211: 'iPhone đang bật Find My. Vào Cài đặt → chạm tên bạn ở trên cùng → Tìm (Find My) → tắt “Tìm iPhone”, rồi chạy lại.', 205: 'Dữ liệu áp dụng không hợp lệ. Hãy báo bộ phận kỹ thuật cập nhật lại công cụ.', 212: 'iPhone chưa thiết lập xong. Hãy hoàn tất thiết lập tới màn hình chính rồi chạy lại.'}
_EXIT_TO_IOS_ERROR = {256 - code: code for code in _IOS_RESTORE_MESSAGES}
_IOS_ERROR_CODE_RE = re.compile('\\bErrorCode[\"\']?\\s*(?:[:=]\\s*)?(-?\\d+)\\b|\\bRestore Failed\\s*\\(\\s*Error Code\\s+(-?\\d+)\\s*\\)', re.IGNORECASE)
_TRANSPORT_EXC = ('ConnectionResetError', 'ConnectionTerminatedError', 'IncompleteReadError', 'MuxError')
_UNVERIFIED_RESTORE_STATE = ' Chưa xác minh trạng thái thiết bị và dữ liệu sau bước này.'
_CONNECTION_MSG = 'Mất kết nối với iPhone. Kiểm tra cáp và giữ máy mở khoá.'
_GENERIC_MSG = 'Chưa hoàn tất. Giữ log và kiểm tra trạng thái iPhone trước khi thử lại.'
_DEVICE_REJECT_MSG = 'iPhone đã dừng nhận hoặc từ chối áp dụng. Giữ log và kiểm tra trạng thái máy trước khi thử lại.'
_DEVICE_REJECT_MARKERS = ('could not receive from mobilebackup2', 'restore aborted')
_TRANSPORT_MARKERS = ('version exchange', 'could not connect to lockdownd')
def _output_has(output: list[str] | None, markers: tuple[str, ...]) -> bool:
    if not output:
        return False
    else:
        joined = '\n'.join(output).casefold()
        return any((marker in joined for marker in markers))
# return {'exit_code': None, 'output': None, 'exc': None}
def _restore_device_error(*, exit_code: int | None=None, output: list[str] | None=None, exc: BaseException | None=None) -> int | None:
    """Read native/device-link status, excluding lockdownd and handshake codes."""
    messages = list(output or [])
    if exc is not None:
        messages.append(str(exc))
    for message in messages:
        for match in _IOS_ERROR_CODE_RE.finditer(message):
            code = int(next((group for group in match.groups() if group is not None)))
            if code != 0:
                return code
    return _EXIT_TO_IOS_ERROR.get(exit_code)
def _restore_has_started(output: list[str] | None) -> bool:
    return _output_has(output, ('starting restore', 'sending \'', 'đang restore')) or any((parse_restore_progress(line) is not None for line in output or []))
# return {'exit_code': None, 'exc': None, 'output': None}
def _restore_failure_message(*, exit_code: int | None=None, exc: BaseException | None=None, output: list[str] | None=None) -> str:
    """Preserve the device error; failed restore does not prove data preservation."""
    ios_error = _restore_device_error(exit_code=exit_code, output=output, exc=exc)
    if ios_error is not None:
        message = _IOS_RESTORE_MESSAGES.get(ios_error, _GENERIC_MSG)
        return f'{message} (mã lỗi {ios_error})' + _UNVERIFIED_RESTORE_STATE
    else:
        if _output_has(output, _DEVICE_REJECT_MARKERS):
            suffix = f' (mã {exit_code})' if exit_code else ''
            return _DEVICE_REJECT_MSG + suffix + _UNVERIFIED_RESTORE_STATE
        else:
            if exc is not None:
                return _CONNECTION_MSG + _UNVERIFIED_RESTORE_STATE if type(exc).__name__ in _TRANSPORT_EXC else _GENERIC_MSG + _UNVERIFIED_RESTORE_STATE
            else:
                suffix = f' (mã {exit_code})' if exit_code else ''
                return _CONNECTION_MSG + suffix + _UNVERIFIED_RESTORE_STATE if _output_has(output, _TRANSPORT_MARKERS) else _GENERIC_MSG + suffix + _UNVERIFIED_RESTORE_STATE
RESTORE_MAX_ATTEMPTS = 3
# return {'exit_code': None, 'exc': None, 'output': None}
def _restore_is_retryable(*, exit_code: int | None=None, exc: BaseException | None=None, output: list[str] | None=None) -> bool:
    """Retry recognized transport failures before restore starts, never device errors."""
    if _restore_device_error(exit_code=exit_code, output=output, exc=exc) is not None or _output_has(output, _DEVICE_REJECT_MARKERS) or _restore_has_started(output):
        return False
    else:
        if exc is not None:
            return type(exc).__name__ in _TRANSPORT_EXC
        else:
            if not exit_code:
                return False
            else:
                return _output_has(output, _TRANSPORT_MARKERS)
ENCRYPTION_MAX_ATTEMPTS = 2
ENCRYPTION_RETRY_SECONDS = 5
BACKUP_SERVICE_MAX_PROBES = 20
BACKUP_SERVICE_PROBE_SECONDS = 3
BACKUP_SERVICE_PROBE_TIMEOUT = 15
_ENCRYPTION_MESSAGES = {bk.ENCRYPTION_ENABLED: 'Đã bật mã hoá sao lưu `imdm`.', bk.ENCRYPTION_CONFIRMED: 'Máy đã bật sẵn mã hoá sao lưu `imdm`.', bk.ENCRYPTION_MIGRATED: 'Đã chuyển mã hoá sao lưu từ mật khẩu cũ sang `imdm`.'}
_ENCRYPTION_UNKNOWN_MSG = 'iPhone đang đặt mã hoá sao lưu bằng mật khẩu riêng — có thể làm việc gỡ thất bại. Nếu gặp lỗi, hãy tắt mã hoá sao lưu trong Finder/iTunes rồi chạy lại.'
def _encryption_failure_message(exc: BaseException | None) -> str:
    """Câu báo lỗi cho bước bật mã hoá.\n\n    Nhiều exception của pymobiledevice3 có `str()` RỖNG; câu cũ nối thẳng `{e}` nên\n    kỹ thuật viên chỉ thấy \"Không bật được bảo mật sao lưu:\" cụt lủn, và log cũng không\n    giữ lại gì để tra. Luôn rơi về tên class để còn có cái mà lần.\n    """
    detail = ''
    if exc is not None:
        detail = str(exc).strip() or type(exc).__name__
    suffix = f' (chi tiết kỹ thuật: {detail})' if detail else ''
    return 'Không bật được mã hoá sao lưu trên iPhone. Hãy mở khoá máy — nếu iPhone hiện hộp yêu cầu nhập mật mã thì nhập rồi chạy lại.' + suffix
class UnmanageWorkflow:
    # ***<module>.UnmanageWorkflow: Failure: Compilation Error
    """Orchestrate preflight → encryption → template → restore → verify → cleanup."""
    def __init__(self, *, connect: Callable[..., Any]=dev.connect, connect_existing: Callable[..., Any]=dev.connect_existing, list_devices: Callable[..., Any]=dev.list_devices, will_encrypt: Callable[..., Any]=bk.probe_backup_service, read_will_encrypt: Callable[..., Any]=bk.will_encrypt, ensure_encryption: Callable[..., Any]=bk.ensure_encryption, restore_backup: Callable[..., Any]=bk.restore_backup, supervised_reader: Callable[..., Any]=dev.is_supervised, sleep: Callable[[float], Any]=asyncio.sleep, restore_runner: Callable[..., Any] | None=None, platform: str=sys.platform):
        self.connect = connect
        self.connect_existing = connect_existing
        self.list_devices = list_devices
        self.will_encrypt = will_encrypt
        self.read_will_encrypt = read_will_encrypt
        self.ensure_encryption = ensure_encryption
        self.restore_backup = restore_backup
        self.supervised_reader = supervised_reader
        self.sleep = sleep
        self.restore_runner = restore_runner
        self.platform = platform
    # return {'on_event': None, 'cancel_event': None}
    async def run(self, options: UnmanageOptions, *, on_event: EventCallback | None=None, cancel_event: Event | None=None) -> UnmanageResult:
        # ***<module>.UnmanageWorkflow.run: Failure: Compilation Error
        options.run_dir.mkdir(parents=True, exist_ok=True)
        log_path = options.run_dir / 'run.jsonl'
        logger = JsonlRunLogger(log_path)
        apply_path = options.run_dir / 'APPLY'
        restore_rc = None
        supervised = None
        async def emit(stage: WorkflowStage, progress: float | None, message: str, severity: str='info', **detail: Any) -> None:
            # ***<module>.UnmanageWorkflow.run.emit: Failure detected at line number 145 and instruction offset 20: Different bytecode
            event = WorkflowEvent(stage, progress, message, severity, detail)
            logger.write('event', event.to_dict())
            if on_event is not None:
                returned = on_event(event)
                if inspect.isawaitable(returned):
                    await returned
        def check_cancelled() -> None:
            # ***<module>.UnmanageWorkflow.run.check_cancelled: Failure: Different control flow
            if cancel_event is not None and cancel_event.is_set():
                    raise WorkflowCancelled()
        try:
            logger.write('run_started', {'udid': options.udid, 'template': str(options.template)})
            check_cancelled()
            await emit(WorkflowStage.PREFLIGHT, 0, 'Đang kiểm tra thiết bị…')
            identity = await self._preflight(options)
            await self._check_disk(options)
            version = identity['ProductVersion']
            major = int(version.split('.')[0])
            if major not in {18, 26, 27}:
                await emit(WorkflowStage.PREFLIGHT, 4, f'iOS {version} chưa nằm trong ma trận đã kiểm chứng; tiếp tục theo xác nhận của người dùng.', 'warning', unverified_ios=True)
            await emit(WorkflowStage.PREFLIGHT, 5, f"Đã nhận diện {identity.get('DeviceName') or 'iPhone'} — iOS {version}.", product_type=identity.get('ProductType'), ios_version=version)
            check_cancelled()
            await emit(WorkflowStage.ENCRYPTION, 6, 'Đang chuẩn bị bảo mật…')
            encryption_confirmed = True
            if await self._encryption_already_on(options):
                encryption_confirmed = False
                await emit(WorkflowStage.ENCRYPTION, 10, 'Mã hoá sao lưu đã bật — xác minh khi khôi phục.')
            else:
                state = await self._normalise_encryption(options, emit, logger)
                if state != bk.ENCRYPTION_UNKNOWN:
                    await self._wait_backup_service_free(options, emit)
            check_cancelled()
            await emit(WorkflowStage.PREPARE, 66, 'Đang chuẩn bị dữ liệu…')
            await asyncio.to_thread(self._prepare_template, options, identity, apply_path)
            await emit(WorkflowStage.PREPARE, 70, 'Đã chuẩn bị xong, sẵn sàng áp dụng.')
            check_cancelled()
            use_pymobiledevice_restore = self.restore_runner is None and self.platform == 'win32'
            tool = None
            restore_backend = 'pymobiledevice3' if use_pymobiledevice_restore else 'idevicebackup2'
            if not use_pymobiledevice_restore:
                tool = resolve_idevicebackup2(options.idevicebackup2_path)
                if tool is None:
                    raise WorkflowError(ErrorCode.RESTORE_TOOL_MISSING, 'Thiếu thành phần cần thiết của ứng dụng. Hãy cài lại bản mới nhất.')
            await emit(WorkflowStage.RESTORE, 70, 'Đang áp dụng lên iPhone. Không rút cáp hoặc đóng ứng dụng.', restore_non_cancellable=True, restore_backend=restore_backend)
            attempt_output = []
            async def restore_output(line: str, percent: float | None) -> None:
                # ***<module>.UnmanageWorkflow.run.restore_output, None: Failure: Missing bytecode
                if line:
                    attempt_output.append(line)
                progress = None if percent is None else 70 + percent * 0.25
                await emit(WorkflowStage.RESTORE, progress, line or 'Đang áp dụng…', raw_progress=percent)
            restore_exc = None
            for attempt in range(1, RESTORE_MAX_ATTEMPTS + 1):
                restore_exc = None
                restore_rc = None
                attempt_output.clear()
                try:
                    if use_pymobiledevice_restore:
                        restore_rc = await self._run_restore_pymobiledevice(options.udid, apply_path, options.password, restore_output)
                    else:
                        assert tool is not None
                        runner = self.restore_runner or self._run_restore_subprocess
                        restore_rc = await runner(tool, options.udid, apply_path, options.password, restore_output)
                except Exception as e:
                    restore_exc = e
                    logger.write('restore_exception', {'backend': restore_backend, 'attempt': attempt, 'type': type(e).__name__, 'message': str(e), 'traceback': traceback.format_exc()})
                if restore_exc is None and restore_rc == 0:
                        break
                device_error = _restore_device_error(exit_code=None if restore_exc else restore_rc, exc=restore_exc, output=attempt_output)
                if not encryption_confirmed and attempt < RESTORE_MAX_ATTEMPTS and (device_error is None) and (not _output_has(attempt_output, _DEVICE_REJECT_MARKERS)) and (not _restore_has_started(attempt_output)):
                    encryption_confirmed = True
                    logger.write('encryption_confirm_fallback', {'after_attempt': attempt})
                    await emit(WorkflowStage.RESTORE, None, 'Đang xác minh mã hoá sao lưu…')
                    state = await self._normalise_encryption(options, emit, logger)
                    if state != bk.ENCRYPTION_UNKNOWN:
                        await self._wait_backup_service_free(options, emit)
                    continue
                else:
                    retryable = _restore_is_retryable(exit_code=None if restore_exc else restore_rc, exc=restore_exc, output=attempt_output)
                    logger.write('restore_attempt_failed', {'attempt': attempt, 'exit_code': None if restore_exc else restore_rc, 'device_error_code': _restore_device_error(exit_code=None if restore_exc else restore_rc, exc=restore_exc, output=attempt_output), 'retryable': retryable, 'output_tail': attempt_output[(-12):]})
                    if attempt < RESTORE_MAX_ATTEMPTS and retryable:
                        await emit(WorkflowStage.RESTORE, None, 'Đang đồng bộ với iPhone, giữ máy mở khoá và kết nối…')
                        await self.sleep(3)
                    else:
                        if restore_exc is not None:
                            raise WorkflowError(ErrorCode.RESTORE_FAILED, _restore_failure_message(exc=restore_exc, output=attempt_output)) from restore_exc
                        else:
                            raise WorkflowError(ErrorCode.RESTORE_FAILED, _restore_failure_message(exit_code=restore_rc, output=attempt_output))
            await emit(WorkflowStage.RESTORE, 95, 'Áp dụng xong; đang chờ iPhone khởi động lại.')
            supervised = await self._wait_and_verify(options, emit)
            if supervised is False or supervised == dev.MISSING:
                await emit(WorkflowStage.COMPLETE, 100, 'PASS — iPhone không còn supervised.')
                result = UnmanageResult(ResultStatus.PASS, 'Unmanage và verify thành công.', options.run_dir, log_path, restore_return_code=restore_rc, supervised=supervised)
            else:
                if supervised is True:
                    await emit(WorkflowStage.COMPLETE, 100, 'FAIL — thiết bị vẫn còn supervised.', 'error')
                    result = UnmanageResult(ResultStatus.FAIL, 'Thiết bị vẫn còn supervised.', options.run_dir, log_path, error_code=ErrorCode.VERIFY_FAILED, restore_return_code=restore_rc, supervised=supervised)
                else:
                    await emit(WorkflowStage.COMPLETE, 100, 'Đã áp dụng xong, chưa xác minh được trạng thái iPhone.', 'warning')
                    result = UnmanageResult(ResultStatus.INCONCLUSIVE, 'Đã áp dụng xong nhưng chưa xác minh được trạng thái.', options.run_dir, log_path, error_code=ErrorCode.VERIFY_FAILED, restore_return_code=restore_rc, supervised=supervised)
        except WorkflowCancelled as e:
            await emit(WorkflowStage.COMPLETE, None, str(e), 'warning')
            result = UnmanageResult(ResultStatus.CANCELLED, str(e), options.run_dir, log_path, error_code=e.code, restore_return_code=restore_rc, supervised=supervised)
        except WorkflowError as e:
            await emit(WorkflowStage.COMPLETE, None, str(e), 'error', error_code=e.code.value)
            result = UnmanageResult(ResultStatus.FAIL, str(e), options.run_dir, log_path, error_code=e.code, restore_return_code=restore_rc, supervised=supervised)
        except Exception as e:
            logger.write('unhandled_exception', {'type': type(e).__name__, 'message': str(e), 'traceback': traceback.format_exc()})
            await emit(WorkflowStage.COMPLETE, None, f'Lỗi nội bộ: {e}', 'error')
            result = UnmanageResult(ResultStatus.FAIL, f'Lỗi nội bộ: {e}', options.run_dir, log_path, error_code=ErrorCode.INTERNAL_ERROR, restore_return_code=restore_rc, supervised=supervised)
        finally:
            if apply_path.exists():
                try:
                    target = _safe_child(options.run_dir, apply_path, 'APPLY')
                    await asyncio.to_thread(shutil.rmtree, target)
                except Exception as e:
                    logger.write('apply_cleanup_failed', {'message': str(e)})
        logger.write('run_finished', {'status': result.status.value, 'message': result.message, 'error_code': result.error_code.value if result.error_code else None})
        return result
    async def _validate_template_source(self, options: UnmanageOptions) -> None:
        if options.template.resolve() == DEFAULT_TEMPLATE.resolve() and options.password != DEFAULT_PASSWORD:
            raise WorkflowError(ErrorCode.TEMPLATE_INVALID, 'Bundled template dùng password cố định `imdm`.')
        else:
            missing = [name for name in REQUIRED_TEMPLATE_FILES if not (options.template / name).is_file()]
            if missing:
                raise WorkflowError(ErrorCode.TEMPLATE_INVALID, f"Template thiếu file: {', '.join(missing)}")
            else:
                await self._verify_template(options)
    async def _preflight(self, options: UnmanageOptions) -> dict[str, Any]:
        # irreducible cflow, using cdg fallback
        # ***<module>.UnmanageWorkflow._preflight: Failure: Different control flow
        await self._validate_template_source(options)
        devices = await self.list_devices()
        usb_devices = [device for device in devices if dev.is_usb_connection(device.connection_type)]
        if not usb_devices:
            raise WorkflowError(ErrorCode.NO_DEVICE, 'Không tìm thấy iPhone kết nối bằng cáp USB.')
        else:
            if len(usb_devices) > 1:
                raise WorkflowError(ErrorCode.MULTIPLE_DEVICES, 'Chỉ được cắm một iPhone bằng USB.')
            else:
                if usb_devices[0].serial != options.udid:
                    raise WorkflowError(ErrorCode.DEVICE_CHANGED, 'Thiết bị đã thay đổi sau khi xác nhận.')
                else:
                    try:
                        lockdown = await self.connect_existing(options.udid)
                    except dev.PairingRequired as e:
                        raise WorkflowError(ErrorCode.NOT_TRUSTED, str(e)) from e
                    except Exception as e:
                        raise WorkflowError(ErrorCode.DEVICE_LOCKED, f'Không kết nối được; hãy mở khoá iPhone: {e}') from e
            try:
                identity = {}
                for key in IDENT_KEYS:
                    try:
                        identity[key] = await lockdown.get_value(key=key)
                    except Exception:
                        identity[key] = None
                if identity.get('UniqueDeviceID') != options.udid:
                    raise WorkflowError(ErrorCode.DEVICE_CHANGED, 'UDID thiết bị không khớp.')
                version = str(identity.get('ProductVersion') or '')
                try:
                    major = int(version.split('.')[0])
                except ValueError as e:
                    raise WorkflowError(ErrorCode.DEVICE_LOCKED, 'Không đọc được phiên bản iOS.') from e
                if major < 17:
                    raise WorkflowError(ErrorCode.UNSUPPORTED_IOS, f'iOS {version} chưa được hỗ trợ; cần iOS 17+.')
                else:
                    try:
                        fmip = await lockdown.get_value(domain='com.apple.fmip', key='IsAssociated')
                    except Exception:
                        fmip = None
                    if fmip is True:
                        raise WorkflowError(ErrorCode.FIND_MY_ENABLED, 'iPhone đang bật Find My nên chưa gỡ được. Vào Cài đặt → chạm tên bạn ở trên cùng → Tìm (Find My) → tắt “Tìm iPhone”, rồi chạy lại.')
            finally:
                await self._close_lockdown(lockdown)
            return identity
    async def _encryption_already_on(self, options: UnmanageOptions) -> bool:
        # irreducible cflow, using cdg fallback
        """Đọc trạng thái mã hoá sao lưu bằng một lệnh lockdown nhẹ (get_will_encrypt).\n\n        Không mở/nắm giữ mobilebackup2 nên không kích hoạt vụ iOS giữ service ~36s.\n        Đọc không được thì trả False để đi theo đường cũ (change_password xác nhận).\n        """
        # ***<module>.UnmanageWorkflow._encryption_already_on: Failure: Compilation Error
        try:
            lockdown = await self.connect(options.udid)
        except Exception:
            return False
        try:
            return bool(await self.read_will_encrypt(lockdown))
        except Exception:
            return False
        finally:
            await self._close_lockdown(lockdown)
    async def _normalise_encryption(self, options: UnmanageOptions, emit: Callable[..., Any], logger: JsonlRunLogger) -> str:
        # irreducible cflow, using cdg fallback
        """Đưa mã hoá sao lưu của máy về `imdm`; hỏng thì tự thử lại một lần.\n\n        Trả về một trong các hằng `ENCRYPTION_*` của backup.py.\n        """
        # ***<module>.UnmanageWorkflow._normalise_encryption: Failure: Compilation Error
        last_exc = None
        for attempt in range(1, ENCRYPTION_MAX_ATTEMPTS + 1):
            try:
                lockdown = await self.connect(options.udid)
            except dev.PairingRequired as e:
                raise WorkflowError(ErrorCode.NOT_TRUSTED, str(e)) from e
            try:
                state = await self.ensure_encryption(lockdown, options.password)
            except Exception as e:
                last_exc = e
                logger.write('encryption_exception', {'attempt': attempt, 'type': type(e).__name__, 'message': str(e), 'traceback': traceback.format_exc()})
            else:
                if state == bk.ENCRYPTION_UNKNOWN:
                    await emit(WorkflowStage.ENCRYPTION, 10, _ENCRYPTION_UNKNOWN_MSG, 'warning', backup_password_unverified=True)
                else:
                    await emit(WorkflowStage.ENCRYPTION, 10, _ENCRYPTION_MESSAGES[state])
                return state
            finally:
                await self._close_lockdown(lockdown)
            if attempt < ENCRYPTION_MAX_ATTEMPTS:
                await emit(WorkflowStage.ENCRYPTION, None, 'Chưa bật được mã hoá sao lưu; giữ máy mở khoá, thử lại…', 'warning')
                await self.sleep(ENCRYPTION_RETRY_SECONDS)
        raise WorkflowError(ErrorCode.ENCRYPTION_FAILED, _encryption_failure_message(last_exc))
    async def _wait_backup_service_free(self, options: UnmanageOptions, emit: Callable[..., Any]) -> bool:
        # irreducible cflow, using cdg fallback
        """Chờ iOS nhả `com.apple.mobilebackup2` sau khi vừa đổi mật khẩu mã hoá.\n\n        Thăm dò bằng handshake DeviceLink + mobilebackup2 rồi disconnect.\n        Chỉ mở SSL và đọc WillEncrypt qua lockdown không chứng minh giao thức\n        backup đã sẵn sàng, còn bỏ dở handshake của phiên vừa mở.\n\n        Hết lượt thăm dò vẫn chưa rảnh thì đi tiếp chứ không chặn: restore còn vòng\n        retry của nó, và chặn ở đây sẽ biến một ca chậm thành một ca hỏng.\n        """
        # ***<module>.UnmanageWorkflow._wait_backup_service_free: Failure: Compilation Error
        for probe in range(1, BACKUP_SERVICE_MAX_PROBES + 1):
            try:
                lockdown = await self.connect_existing(options.udid)
            except Exception:
                lockdown = None
            if lockdown is not None:
                try:
                    await asyncio.wait_for(self.will_encrypt(lockdown), BACKUP_SERVICE_PROBE_TIMEOUT)
                    return True
                except Exception as exc:
                    await emit(WorkflowStage.ENCRYPTION, None, f'Backup chưa sẵn sàng (lần {probe}/{BACKUP_SERVICE_MAX_PROBES}); đang chờ…', 'warning', probe=probe, error_type=type(exc).__name__, error_message=str(exc) or repr(exc))
                finally:
                    await self._close_lockdown(lockdown)
            if probe == 1:
                await emit(WorkflowStage.ENCRYPTION, None, 'Đang chờ iPhone sẵn sàng cho bước restore…')
            if probe < BACKUP_SERVICE_MAX_PROBES:
                await self.sleep(BACKUP_SERVICE_PROBE_SECONDS)
        return False
    async def _verify_template(self, options: UnmanageOptions) -> None:
        # irreducible cflow, using cdg fallback
        """Chặn nếu template không sạch (IsSupervised=True hoặc thiếu PurpleBuddy reset)."""
        try:
            await asyncio.to_thread(verify_clean_template, options.template, options.password)
        except Exception as e:
            raise WorkflowError(ErrorCode.TEMPLATE_INVALID, f'Template không hợp lệ: {e}') from e
    async def _check_disk(self, options: UnmanageOptions) -> None:
        free = shutil.disk_usage(options.run_dir).free
        required = 1 * GIB
        if free < required:
            raise WorkflowError(ErrorCode.LOW_DISK, f'Không đủ dung lượng: cần {required / GIB:.0f} GB, còn {free / GIB:.1f} GB.')
    def _prepare_template(self, options: UnmanageOptions, identity: dict[str, Any], apply_path: Path) -> None:
        if apply_path.exists():
            raise WorkflowError(ErrorCode.INTERNAL_ERROR, 'Thư mục APPLY đã tồn tại.')
        else:
            udid = str(identity['UniqueDeviceID'])
            apply_device = apply_path / udid
            shutil.copytree(options.template, apply_device)
            info_path = apply_device / 'Info.plist'
            info = plistlib.loads(info_path.read_bytes())
            for field, device_key in INFO_MAP.items():
                if identity.get(device_key) is not None:
                    info[field] = identity[device_key]
            info_path.write_bytes(plistlib.dumps(info))
            manifest_path = apply_device / 'Manifest.plist'
            manifest = plistlib.loads(manifest_path.read_bytes())
            lockdown = manifest.get('Lockdown', {})
            for key in ['ProductVersion', 'BuildVersion', 'ProductType', 'SerialNumber', 'UniqueDeviceID']:
                if identity.get(key) is not None:
                    lockdown[key] = identity[key]
            manifest['Lockdown'] = lockdown
            manifest_path.write_bytes(plistlib.dumps(manifest))
    async def _wait_and_verify(self, options: UnmanageOptions, emit: Callable[..., Any]) -> bool | str | None:
        # irreducible cflow, using cdg fallback
        # ***<module>.UnmanageWorkflow._wait_and_verify: Failure: Compilation Error
        deadline = time.monotonic() + options.verify_timeout_seconds
        last_state = None
        while time.monotonic() < deadline:
            elapsed = options.verify_timeout_seconds - max(0, deadline - time.monotonic())
            progress = 95 + min(4.0, elapsed / max(1, options.verify_timeout_seconds) * 4)
            try:
                lockdown = await self.connect_existing(options.udid)
                try:
                    state = await self.supervised_reader(lockdown)
                finally:
                        await self._close_lockdown(lockdown)
                last_state = state
                if state is False or state == dev.MISSING or state is True:
                    await emit(WorkflowStage.VERIFY, 99, f'Đã đọc trạng thái supervision: {state}')
                    return state
                await emit(WorkflowStage.VERIFY, progress, 'iPhone đã kết nối nhưng cần mở khoá để verify…', 'warning')
            except Exception:
                await emit(WorkflowStage.VERIFY, progress, 'Đang chờ iPhone khởi động lại và kết nối…')
            await self.sleep(2)
        return last_state
    @staticmethod
    async def _close_lockdown(lockdown: Any) -> None:
        close = getattr(lockdown, 'close', None)
        if close is not None:
            returned = close()
            if inspect.isawaitable(returned):
                await returned
    async def _run_restore_pymobiledevice(self, udid: str, apply_path: Path, password: str, on_output: Callable[[str, float | None], Any]) -> int:
        """Restore Windows bằng cùng pymobiledevice3 stack đang dùng để backup."""
        # ***<module>.UnmanageWorkflow._run_restore_pymobiledevice: Failure: Different control flow
        lockdown = None
        last_connect_error = None
        for attempt in range(1, 4):
            try:
                lockdown = await self.connect_existing(udid)
            except Exception as e:
                last_connect_error = e
                if attempt >= 3:
                    raise
                else:
                    returned = on_output(f'Kết nối restore lần {attempt} chưa thành công; thử lại…', None)
                    if inspect.isawaitable(returned):
                        await returned
                    await self.sleep(1)
            else:
                break
        if lockdown is None:
            assert last_connect_error is not None
            raise last_connect_error
        else:
            progress_tasks = []
            def progress_callback(value: object) -> None:
                try:
                    percent = max(0.0, min(100.0, float(value)))
                except (TypeError, ValueError):
                    return None
                returned = on_output(f'Đang áp dụng lên iPhone — {percent:.0f}%', percent)
                if inspect.isawaitable(returned):
                    progress_tasks.append(asyncio.create_task(returned))
        try:
            await self.restore_backup(lockdown, apply_path, system=False, reboot=True, copy=False, settings=True, remove=False, password=password, progress=progress_callback)
        finally:
            if progress_tasks:
                await asyncio.gather(*progress_tasks, return_exceptions=True)
            await self._close_lockdown(lockdown)
        return 0
    @staticmethod
    async def _run_restore_subprocess(executable: Path, udid: str, apply_path: Path, password: str, on_output: Callable[[str, float | None], Any], *, preserve_settings: bool=False, reboot: bool=True) -> int:
        command = [str(executable), '-u', udid, 'restore', str(apply_path)]
        if not preserve_settings:
            command.append('--settings')
        if not reboot:
            command.append('--no-reboot')
        command.extend(['--password', password])
        env = os.environ.copy()
        env['LC_ALL'] = 'C'
        process = await asyncio.create_subprocess_exec(*command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=env)
        assert process.stdout is not None
        buffer = ''
        while True:
            chunk = await process.stdout.read(1024)
            if not chunk:
                break
            else:
                buffer += chunk.decode('utf-8', errors='replace')
                parts = re.split('[\\r\\n]+', buffer)
                buffer = parts.pop()
                for line in parts:
                    clean = line.strip()
                    if clean:
                        returned = on_output(clean, parse_restore_progress(clean))
                        if inspect.isawaitable(returned):
                            await returned
        if buffer.strip():
            returned = on_output(buffer.strip(), parse_restore_progress(buffer))
            if inspect.isawaitable(returned):
                await returned
        return await process.wait()
async def verify_device_once(udid: str) -> bool | str | None:
    # ***<module>.verify_device_once: Failure: Different control flow
    lockdown = await dev.connect_existing(udid)
    try:
        return await dev.is_supervised(lockdown)
    finally:
        await lockdown.close()
