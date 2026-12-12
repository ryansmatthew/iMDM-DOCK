# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\telemetry.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Telemetry → iMDM Log Service (v1).\n\nThu thập event của mỗi lượt enroll để debug lỗi \"không hiện Remote Management\".\nBa luật sống còn:\n\n  1. KHÔNG BAO GIỜ làm fail/chậm luồng enroll. Mọi ghi spool bọc try/except nuốt\n     lỗi; mọi lần gửi chạy ở thread nền. Log là công cụ, không phải điều kiện chạy.\n  2. Ghi ra đĩa NGAY khi event phát sinh (spool ndjson, append + flush + fsync),\n     gửi 1 LẦN/lượt lúc run_end. Crash giữa chừng vẫn còn spool để gửi lần sau.\n  3. Redact ở NGUỒN: không để lọt activation code đầy đủ hay chuỗi hex 64 ký tự\n     (khoá ký / sha256) ra ngoài — server còn REJECT thẳng dòng nào dính.\n\nAuth tái dùng APP_SIGNING_KEY + X-Signature như backend iMDM (KHÔNG ký timestamp-\nwindow: server không kiểm, nên gửi được cả khi đồng hồ máy lệch). Transport tách\nriêng (`_do_http`) để test không đụng mạng.\n"""
from __future__ import annotations
import gzip
import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from . import applog
from .licensing import USER_AGENT, _signature_headers, _ssl_context, config_dir, signing_key
SCHEMA_VERSION = 1
try:
    from ._server import TELEMETRY_URL as _TELEMETRY_URL
except ImportError:
    _TELEMETRY_URL = ''
TELEMETRY_URL_ENV = 'IMDM_TELEMETRY_URL'
EVENTS_PATH = '/api/telemetry/events'
BLOB_PATH = '/api/telemetry/runs/{run_id}/blobs/{phase}'
BLOB_PHASES = ('post_reenroll_setup', 'full_run')
EVENTS_TIMEOUT = 30
BLOB_TIMEOUT = 120
EVENTS_MAX_GZIP = 5242880
EVENTS_MAX_RAW = 20971520
BLOB_MAX = 52428800
SPOOL_MAX_BYTES = 209715200
SPOOL_MAX_AGE_SECONDS = 1209600
BACKOFF_SECONDS = (30, 60, 300, 900)
_CODE_RE = re.compile('IMDM-[A-Z0-9]{4}-[A-Z0-9]{4}(?:-[A-Z0-9]{4})?', re.IGNORECASE)
_HEX64_RE = re.compile('(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])')
def redact(text: str) -> str:
    """Xoá activation code đầy đủ và chuỗi hex-64 khỏi một chuỗi văn bản tự do."""
    return _HEX64_RE.sub('[hex64]', _CODE_RE.sub('IMDM-***', text))
_REDACT_FIELDS = frozenset({'error', 'message', 'fail_reason', 'raw', 'traceback'})
def _redact_fields(obj):
    """Đệ quy: redact giá trị string của các key trong _REDACT_FIELDS, giữ phần còn lại."""
    if isinstance(obj, dict):
        out = {}
        for key, value in obj.items():
            if key in _REDACT_FIELDS and isinstance(value, str):
                out[key] = redact(value)
            else:
                out[key] = _redact_fields(value)
        return out
    else:
        if isinstance(obj, list):
            return [_redact_fields(item) for item in obj]
        else:
            return obj
def _now_iso() -> str:
    """ISO8601 UTC có mili-giây, kết thúc bằng \'Z\' (đúng định dạng server đòi)."""
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
def telemetry_url() -> str:
    """Địa chỉ log service. Dev chạy từ source đổi được bằng biến môi trường."""
    from .licensing import server_override_allowed
    raw = _TELEMETRY_URL
    if server_override_allowed():
        from_env = os.environ.get(TELEMETRY_URL_ENV, '').strip()
        if from_env:
            raw = from_env
    raw = raw.rstrip('/')
    if raw.endswith('/api'):
        raw = raw[:-len('/api')]
    return raw
def pymobiledevice3_version() -> str:
    """Phiên bản pymobiledevice3 (cho env.pmd3_version). Rỗng nếu không đọc được."""
    try:
        from importlib.metadata import version
        return version('pymobiledevice3')
    except Exception:
        return ''
def spool_dir() -> Path:
    return config_dir() / 'telemetry' / 'spool'
def send_enabled() -> bool:
    """Cờ remote do backend đặt qua /app/activate (telemetry_enabled, đã lưu config).\n\n    Absent → True (bật). Backend trả false để TẮT gửi từ xa — khi đó vẫn spool ra\n    đĩa (bounded, không rời máy), chỉ không gửi lên log service.\n    """
    try:
        from .licensing import load_config
        return bool(load_config().get('telemetry_enabled', True))
    except Exception:
        return True
LIVE_FLUSH_INTERVAL_SECONDS = 30
class TelemetrySession:
    """Một lượt enroll = một run_id = một file spool. emit() ghi đĩa ngay."""
    def __init__(self, run_id: str, identity: dict, *, correlation_id: str | None=None):
        self.run_id = run_id
        self.correlation_id = correlation_id
        self._seq = 0
        self._start = time.monotonic()
        self._last_live = time.monotonic()
        self._rotate = 0
        self._lock = threading.Lock()
        self._identity = {k: identity.get(k) for k in ['serial_number', 'udid', 'device_model', 'ios_version', 'machine_id', 'machine_name', 'app_version', 'code_masked', 'tenant_id']}
    def elapsed_ms(self) -> int:
        """Thời lượng lượt chạy (ms) tính từ lúc mở phiên — cho run_end.duration_ms."""
        return int((time.monotonic() - self._start) * 1000)
    def _path(self) -> Path:
        return spool_dir() / f'{self.run_id}.ndjson'
    def emit(self, event: str, data: dict | None=None, *, level: str='info') -> None:
        """Ghi một event xuống spool NGAY (append + flush). Nuốt mọi lỗi."""
        try:
            with self._lock:
                envelope = {'schema_version': SCHEMA_VERSION, 'run_id': self.run_id, 'correlation_id': self.correlation_id, 'seq': self._seq, 'ts': _now_iso(), 'event': event, 'level': level, **self._identity}
                if data is not None:
                    envelope['data'] = _redact_fields(data)
                line = json.dumps(envelope, ensure_ascii=False, separators=(',', ':'))
                path = self._path()
                path.parent.mkdir(parents=True, exist_ok=True)
                with open(path, 'a', encoding='utf-8') as handle:
                    handle.write(line + '\n')
                    handle.flush()
                    os.fsync(handle.fileno())
                self._seq += 1
                self._maybe_live_flush()
        except Exception:
            applog.get('telemetry').debug('ghi spool lỗi (bỏ qua)', exc_info=True)
    def _maybe_live_flush(self) -> None:
        """Giữa run dài: cứ LIVE_FLUSH_INTERVAL_SECONDS niêm phong phần đã tích rồi\n        gửi ở thread nền. Chạy TRONG self._lock (emit gọi) nên không có emit chen\n        giữa lúc rename — file niêm phong bất biến, emit kế tạo file mới, seq liên\n        tục nên server ghép đúng. KHÔNG gọi flush() toàn cục ở đây để khỏi đụng\n        chính file đang ghi."""
        now = time.monotonic()
        if now - self._last_live < LIVE_FLUSH_INTERVAL_SECONDS:
            return
        else:
            if not send_enabled() or not telemetry_url():
                return None
            else:
                path = self._path()
                if not path.exists():
                    return
                else:
                    sealed = spool_dir() / f'{self.run_id}__p{self._rotate}.ndjson'
                    try:
                        os.replace(path, sealed)
                    except OSError:
                        return None
                    self._rotate += 1
                    self._last_live = now
                    threading.Thread(target=_send_sealed_file, args=(sealed,), daemon=True).start()
    def blob_path(self, phase: str) -> Path:
        return spool_dir() / f'{self.run_id}.{phase}.gz'
    def finish(self) -> None:
        """Gọi sau event run_end: đẩy mọi file của lượt này lên ở thread nền."""
        flush_async()
def _do_http(method: str, url: str, body: bytes, headers: dict, timeout: int):
    """Gửi một request. Trả (status, resp_bytes, resp_headers). Ném cho lỗi mạng."""
    request = urllib.request.Request(url, data=body, method=method)
    for key, value in headers.items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=_ssl_context()) as resp:
            return (resp.status, resp.read(), dict(resp.headers))
    except urllib.error.HTTPError as exc:
        return (exc.code, exc.read(), dict(exc.headers or {}))
_transport = _do_http
def _auth_headers(method: str, path: str, body: bytes, content_type: str) -> dict:
    """X-Content-SHA256 + chữ ký tái dùng cơ chế của backend iMDM."""
    content_sha = hashlib.sha256(body).hexdigest()
    headers = {'Content-Type': content_type, 'User-Agent': USER_AGENT, 'X-Content-SHA256': content_sha}
    headers.update(_signature_headers(method, path, body))
    return headers
def _retry_after(resp_headers: dict) -> int:
    try:
        return max(0, int(str(resp_headers.get('Retry-After', '')).strip()))
    except (AttributeError, ValueError):
        return 0
_DONE, _DROP, _RETRY, _SPLIT = ('done', 'drop', 'retry', 'split')
def _classify(status: int) -> str:
    if 200 <= status < 300:
            return _DONE
    if status == 413:
        return _SPLIT
    else:
        if status in (400, 422):
            return _DROP
        else:
            return _RETRY
def _parse_envelope(resp_bytes: bytes) -> dict:
    try:
        body = json.loads(resp_bytes.decode('utf-8'))
        if isinstance(body, dict):
            return body
        else:
            return {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}
def _split_events_file(path: Path) -> list[Path]:
    """Chia file ndjson làm đôi theo DÒNG (giữ nguyên seq), trả danh sách file con.\n\n    File gốc bị xoá. Dùng khi body quá cỡ (413 hoặc > giới hạn). seq nằm trong nội\n    dung từng dòng nên server vẫn ghép đúng; gửi trùng là an toàn.\n    """
    lines = path.read_text(encoding='utf-8').splitlines()
    if len(lines) <= 1:
        return [path]
    else:
        mid = len(lines) // 2
        stem = path.name[:-len('.ndjson')]
        parts = []
        for index, chunk in enumerate((lines[:mid], lines[mid:])):
            part = path.parent / f'{stem}__p{index}.ndjson'
            part.write_text('\n'.join(chunk) + '\n', encoding='utf-8')
            parts.append(part)
        path.unlink(missing_ok=True)
        return parts
def send_events_file(path: Path, base_url: str) -> str:
    """Gửi MỘT lần file events. Trả _DONE/_DROP/_RETRY (đã xử lý xoá file khi xong).\n\n    _RETRY = giữ file lại cho lần sau. Không bao giờ ném — lỗi mạng cũng là _RETRY.\n    """
    log = applog.get('telemetry')
    try:
        raw = path.read_bytes()
    except OSError:
        return _DROP
    if len(raw) > EVENTS_MAX_RAW:
        for part in _split_events_file(path):
            send_events_file(part, base_url)
        return _DONE
    else:
        gz = gzip.compress(raw)
        if len(gz) > EVENTS_MAX_GZIP:
            for part in _split_events_file(path):
                send_events_file(part, base_url)
            return _DONE
        else:
            url = base_url + EVENTS_PATH
            headers = _auth_headers('POST', EVENTS_PATH, gz, 'application/x-ndjson')
            headers['Content-Encoding'] = 'gzip'
            try:
                status, resp_bytes, resp_headers = _transport('POST', url, gz, headers, EVENTS_TIMEOUT)
            except (urllib.error.URLError, TimeoutError, OSError):
                return _RETRY
            action = _classify(status)
            body = _parse_envelope(resp_bytes)
            if action == _DONE:
                for item in (body.get('data') or {}).get('rejected') or []:
                    log.warning('telemetry: dòng bị từ chối line=%s reason=%s', item.get('line'), item.get('reason'))
                path.unlink(missing_ok=True)
                return _DONE
            else:
                if action == _SPLIT:
                    for part in _split_events_file(path):
                        send_events_file(part, base_url)
                    return _DONE
                else:
                    if action == _DROP:
                        err = (body.get('error') or {}).get('code') or f'HTTP {status}'
                        log.warning('telemetry: bỏ file events %s — %s', path.name, err)
                        path.unlink(missing_ok=True)
                        return _DROP
                    return _RETRY
def send_blob_file(path: Path, run_id: str, phase: str, base_url: str) -> str:
    """Gửi MỘT lần một file blob .gz. Trả _DONE/_DROP/_RETRY."""
    log = applog.get('telemetry')
    try:
        gz = path.read_bytes()
    except OSError:
        return _DROP
    if len(gz) > BLOB_MAX:
        log.warning('telemetry: blob %s quá cỡ (%d) — bỏ', path.name, len(gz))
        path.unlink(missing_ok=True)
        return _DROP
    else:
        sub = BLOB_PATH.format(run_id=urllib.parse.quote(run_id, safe=''), phase=urllib.parse.quote(phase, safe=''))
        url = base_url + sub
        headers = _auth_headers('PUT', sub, gz, 'application/gzip')
        try:
            status, resp_bytes, _ = _transport('PUT', url, gz, headers, BLOB_TIMEOUT)
        except (urllib.error.URLError, TimeoutError, OSError):
            return _RETRY
        action = _classify(status)
        if action in (_DONE, _SPLIT):
            if 200 <= status < 300:
                path.unlink(missing_ok=True)
                return _DONE
            else:
                return _RETRY
        else:
            if action == _DROP:
                err = (_parse_envelope(resp_bytes).get('error') or {}).get('code') or f'HTTP {status}'
                log.warning('telemetry: bỏ blob %s — %s', path.name, err)
                path.unlink(missing_ok=True)
                return _DROP
            else:
                return _RETRY
def _run_id_of(path: Path) -> str:
    """run_id từ tên file: \'<run_id>.ndjson\', \'<run_id>__pN.ndjson\', \'<run_id>.<phase>.gz\'."""
    name = path.name
    if name.endswith('.ndjson'):
        return name[:-len('.ndjson')].split('__', 1)[0]
    else:
        return name.split('.', 1)[0]
def _enforce_spool_limits(now: float | None=None) -> None:
    """Xoá file quá 14 ngày, rồi xoá file cũ nhất cho tới khi tổng ≤ 200MB."""
    now = time.time() if now is None else now
    try:
        files = [p for p in spool_dir().iterdir() if p.is_file()]
    except OSError:
        return None
    stats = []
    for path in files:
        try:
            st = path.stat()
        except OSError:
            pass
        else:
            if now - st.st_mtime > SPOOL_MAX_AGE_SECONDS:
                path.unlink(missing_ok=True)
            else:
                stats.append((path, st.st_mtime, st.st_size))
    total = sum((size for _, _, size in stats))
    for path, _, size in sorted(stats, key=lambda item: item[1]):
        if total <= SPOOL_MAX_BYTES:
            return
        else:
            path.unlink(missing_ok=True)
            total -= size
def _send_sealed_file(path: Path) -> None:
    """Gửi một file niêm phong của live-flush, best-effort (thread nền).\n\n    send_events_file tự xoá khi xong; _RETRY (mạng/5xx) để file lại cho flush()\n    lúc run_end hoặc lần mở app sau gửi nốt — không mất log."""
    base_url = telemetry_url()
    if not base_url or not send_enabled():
        return None
    else:
        try:
            send_events_file(path, base_url)
        except Exception:
            applog.get('telemetry').debug('live-flush gửi lỗi (bỏ qua)', exc_info=True)
            return None
def flush(base_url: str | None=None) -> dict:
    """Gửi MỘT vòng mọi file trong spool (blob trước, rồi events). Không sleep.\n\n    Trả {\'done\': n, \'dropped\': n, \'retry\': n}. File _RETRY để lại cho vòng sau.\n    """
    base_url = telemetry_url() if base_url is None else base_url
    result = {'done': 0, 'dropped': 0, 'retry': 0}
    if not base_url or not send_enabled():
        return result
    else:
        _enforce_spool_limits()
        try:
            entries = sorted(spool_dir().iterdir())
        except OSError:
            return result
        blobs = [p for p in entries if p.suffix == '.gz']
        events = [p for p in entries if p.name.endswith('.ndjson')]
        for path in blobs:
            phase = path.name[:-len('.gz')].split('.', 1)[(-1)]
            outcome = send_blob_file(path, _run_id_of(path), phase, base_url)
            result[{_DONE: 'done', _DROP: 'dropped', _RETRY: 'retry'}[outcome]] += 1
        for path in events:
            if not path.exists():
                continue
            else:
                outcome = send_events_file(path, base_url)
                key = {_DONE: 'done', _DROP: 'dropped', _RETRY: 'retry', _SPLIT: 'done'}[outcome]
                result[key] += 1
        return result
def _flush_with_backoff(sleep=time.sleep) -> None:
    """Gửi hết spool; còn file _RETRY thì chờ theo backoff rồi thử lại (trần 15′)."""
    base_url = telemetry_url()
    if not base_url:
        return
    else:
        for delay in (0,) + BACKOFF_SECONDS + (BACKOFF_SECONDS[(-1)],) * 4:
            if delay:
                sleep(delay)
            try:
                outcome = flush(base_url)
            except Exception:
                applog.get('telemetry').debug('flush lỗi (bỏ qua)', exc_info=True)
                return
            if outcome['retry'] == 0:
                break
def flush_async() -> None:
    """Chạy _flush_with_backoff ở thread nền daemon — không chặn luồng enroll."""
    thread = threading.Thread(target=_flush_with_backoff, name='telemetry-flush', daemon=True)
    thread.start()
def resend_spool_async() -> None:
    """Gọi lúc app khởi động: gửi lại mọi lượt còn sót (crash / gửi lỗi trước đó)."""
    flush_async()
