# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\syslog_capture.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Thu syslog thiết bị (os_trace) trong cửa sổ Setup sau khi restart (bước ⑥).\n\nNguồn event cho telemetry (Part 2b): lọc các dòng syslog quyết định rồi phát\n`device_syslog_marker`, gom bản đầy đủ (đã redact) thành blob `device_syslog_blob`,\nvà trích `DeviceConfigurationFlags` (9 vs 0) để tự kết luận app/server/máy.\n\nVì máy cắm cáp tới khi xong, `OsTraceService(lockdown).syslog()` stream được xuyên\nreboot (reconnect lại khi rớt). Phần parse/verdict/blob tách khỏi phần stream để\ntest không cần thiết bị; phần stream (pymobiledevice3) nuốt mọi lỗi — telemetry\nKHÔNG BAO GIỜ làm vỡ/chậm enroll.\n"""
from __future__ import annotations
import asyncio
import gzip
import hashlib
import re
from . import applog
from .telemetry import redact
RELEVANT = ('mobileactivationd', 'teslad', 'profiled', 'mdmd', 'mcinstall', 'cloudconfigurationhelper', 'managedconfiguration', 'remotemanagementd', 'setupassistant', 'buddy')
_FLAGS_RE = re.compile('DeviceConfigurationFlags\\s*[=:]\\s*(\\d+)')
_SHOULDSHOW_RE = re.compile('shouldShow\\s*[=:]\\s*(\\d+|YES|NO|true|false)', re.IGNORECASE)
def _text(entry) -> tuple[str, str]:
    return (getattr(entry, 'image_name', '') or '', getattr(entry, 'message', '') or '')
def is_relevant(image_name: str, message: str) -> bool:
    hay = f'{image_name} {message}'.lower()
    return any((token in hay for token in RELEVANT))
def extract_flags(message: str) -> int | None:
    """Giá trị DeviceConfigurationFlags (9 = máy SẼ hỏi DEP; 0 = KHÔNG hỏi)."""
    match = _FLAGS_RE.search(message or '')
    return int(match.group(1)) if match else None
def _parse_should_show(message: str) -> bool | None:
    match = _SHOULDSHOW_RE.search(message or '')
    if not match:
        return
    else:
        token = match.group(1).lower()
        return token in {'true', '1', 'yes'}
def classify(image_name: str, message: str) -> str | None:
    """Phân loại một dòng syslog thành marker, hoặc None nếu không đáng kể."""
    image = image_name.lower()
    text = f'{image} {message}'.lower()
    if 'deviceconfigurationflags' in text:
        return 'device_config_flags'
    else:
        if 'shouldshow' in text or ('buddy' in text and 'enroll' in text):
            return 'buddy_remote_mgmt_shouldshow'
        else:
            if 'teslad' in image and ('dep' in text or 'cloudconfig' in text or 'record' in text):
                return 'teslad_dep_query'
            else:
                if 'cloudconfiguration' in text or 'cloudconfig' in text:
                    return 'cloudconfig'
                else:
                    if 'mcinstall' in text or ('profiled' in image and 'profile' in text):
                        return 'mcinstall_profile'
                    else:
                        return None
def _iso(timestamp) -> str:
    try:
        return timestamp.isoformat()
    except Exception:
        return ''
def marker_event(entry) -> dict | None:
    """Dựng data cho event `device_syslog_marker` từ một SyslogEntry, hoặc None."""
    image, message = _text(entry)
    marker = classify(image, message)
    if marker is None:
        return
    else:
        data = {'marker': marker, 'subsystem': image, 'device_ts': _iso(getattr(entry, 'timestamp', None)), 'raw': redact(f'{image}: {message}')}
        if marker == 'device_config_flags':
            data['flags'] = extract_flags(message)
        if marker == 'buddy_remote_mgmt_shouldshow':
            data['should_show'] = _parse_should_show(message)
        return data
def compute_verdict(*, flags: int | None, enrolled: bool) -> str:
    """Kết luận lượt enroll từ (flags thu được) × (đã enrolled chưa).\n\n    enrolled → ok. flags==0 ⇒ máy KHÔNG hỏi DEP (re-activate khi serial chưa ready\n    = lỗi app/timing). flags!=0 (vd 9) mà chưa enrolled ⇒ máy CÓ hỏi nhưng chưa\n    vào quản lý = phía server/DEP. Không bắt được flags ⇒ chưa kết luận.\n    """
    if enrolled:
        return 'ok'
    else:
        if flags == 0:
            return 'app_timing'
        else:
            if flags is not None:
                return 'server_dep_not_assigned'
            else:
                return 'unknown'
class SyslogCapture:
    """Gom dòng syslog liên quan: phát marker ngay, giữ text cho blob, nhớ flags."""
    def __init__(self, session, *, phase: str='post_reenroll_setup'):
        self._session = session
        self._phase = phase
        self._lines = []
        self._flags = []
    def feed(self, entry) -> None:
        image, message = _text(entry)
        if not is_relevant(image, message):
            return
        else:
            self._lines.append(redact(f"{_iso(getattr(entry, 'timestamp', None))} {image}: {message}"))
            event = marker_event(entry)
            if event is None:
                return
            else:
                if event.get('flags') is not None:
                    self._flags.append(event['flags'])
                try:
                    self._session.emit('device_syslog_marker', event)
                except Exception:
                    return None
    def last_flags(self) -> int | None:
        return self._flags[(-1)] if self._flags else None
    def write_blob(self) -> None:
        """Nén text đã gom thành <run_id>.<phase>.gz + phát device_syslog_blob."""
        if not self._lines:
            return
        else:
            try:
                text = '\n'.join(self._lines) + '\n'
                gz = gzip.compress(text.encode('utf-8'))
                path = self._session.blob_path(self._phase)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(gz)
                self._session.emit('device_syslog_blob', {'phase': self._phase, 'bytes': len(gz), 'sha256': hashlib.sha256(gz).hexdigest(), 'line_count': len(self._lines)})
            except Exception:
                applog.get('telemetry').debug('ghi blob syslog lỗi (bỏ qua)', exc_info=True)
                return None
async def _default_entry_stream(udid):
    # irreducible cflow, using cdg fallback
    """Async-gen các SyslogEntry từ thiết bị qua pymobiledevice3 (một lần kết nối).\n\n    Tham số là UDID — usbmux/connect_existing định danh máy theo UDID, KHÔNG phải\n    số sê-ri phần cứng. Truyền serial vào đây thì usbmux không thấy máy."""
    from pymobiledevice3.services.os_trace import OsTraceService
    from .device import connect_existing
    lockdown = await connect_existing(udid)
    try:
        async for entry in OsTraceService(lockdown).syslog():
            yield entry
    finally:
        try:
            await lockdown.close()
        except Exception:
            pass
async def capture(udid, session, *, phase='post_reenroll_setup', should_stop=None, entry_stream=None, sleep=asyncio.sleep, reconnect_delay=5):
    """Thu syslog tới khi should_stop; reconnect khi stream rớt (máy reboot).\n\n    `udid` (KHÔNG phải serial) — xem `_default_entry_stream`. Best-effort tuyệt đối:\n    mọi lỗi kết nối/stream đều nuốt rồi reconnect. Trả {\'flags\': <giá trị\n    DeviceConfigurationFlags cuối cùng thấy được, hoặc None>}. Lần stream lỗi ĐẦU\n    TIÊN có emit client_error để Log Viewer thấy (các lần sau chỉ log debug).\n    """
    collector = SyslogCapture(session, phase=phase)
    stream = entry_stream if entry_stream is not None else _default_entry_stream
    reported = False
    while should_stop is None or not should_stop():
        try:
            async for entry in stream(udid):
                if should_stop is not None and should_stop():
                        break
                collector.feed(entry)
        except Exception as exc:
            applog.get('telemetry').debug('stream syslog rớt, thử lại', exc_info=True)
            if not reported:
                reported = True
                try:
                    session.emit('client_error', {'where': 'syslog_capture', 'exc_type': type(exc).__name__, 'message': str(exc) or repr(exc)}, level='error')
                except Exception:
                    pass
                else:
                    pass
        if should_stop is not None and should_stop():
            break
        await sleep(reconnect_delay)
    collector.write_blob()
    return {'flags': collector.last_flags()}
async def wait_for_enrolled_with_capture(code, serial, *, udid=None, ios_version='', on_event=None, should_stop=None, session=None, wait=None, capture_fn=None):
    """Chạy poll enrolled (⑥) KÈM thu syslog song song trong cùng cửa sổ Setup.\n\n    Trả outcome của wait_for_enrolled, bổ sung \'flags\' (nếu bắt được) để GUI tính\n    verdict. Thu syslog dừng ngay khi poll enrolled kết thúc. Không có session =\n    chạy poll trần (không thu).\n\n    `serial` dùng cho poll dep-status (backend đối chiếu theo số sê-ri phần cứng);\n    `udid` dùng cho usbmux/os_trace (connect theo UDID, KHÔNG phải serial). Thiếu\n    udid thì lùi về serial (sẽ không bắt được syslog — xem ghi chú ở `capture`).\n    """
    from .enrollment import wait_for_enrolled
    wait = wait or wait_for_enrolled
    if session is None:
        return await wait(code, serial, ios_version=ios_version, on_event=on_event, should_stop=should_stop)
    else:
        capture_fn = capture_fn or capture
        done = {'stopped': False}
        def capture_stop():
            return done['stopped'] or (should_stop is not None and should_stop())
        async def run_wait():
            try:
                return await wait(code, serial, ios_version=ios_version, on_event=on_event, should_stop=should_stop, telemetry=session.emit)
            finally:
                done['stopped'] = True
        wait_task = asyncio.ensure_future(run_wait())
        capture_task = asyncio.ensure_future(capture_fn(udid or serial, session, should_stop=capture_stop))
        outcome = await wait_task
        try:
            capture_result = await capture_task
        except Exception:
            capture_result = {}
        if isinstance(outcome, dict):
            outcome['flags'] = (capture_result or {}).get('flags')
        return outcome
