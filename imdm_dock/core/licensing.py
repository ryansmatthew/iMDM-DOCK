# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\licensing.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

# ***<module>: Failure: Different bytecode
"""Cổng kiểm tra online (licensing) — app chỉ chạy khi qua đủ 3 điều kiện.\n\n  1. Phiên bản app đúng bản hiện hành iMDM công bố (nếu cũ → chặn + link tải).\n  2. Activation code do iMDM cấp còn hiệu lực và đúng máy đã kích hoạt.\n  3. iPhone đang cắm được phép cho thao tác sắp chạy:\n     - Gỡ MDM (`/app/devices/check`): máy nằm trong danh sách ĐÃ XOÁ của tổ chức\n       và chưa bị tổ chức khác nhận lại.\n     - Enroll (`/app/preclaims/check`): serial đã được tổ chức đăng ký trước và\n       chưa dùng.\n\nCode master (chỉ master cấp, dùng nội bộ) vẫn phải qua cổng 1 và 2; ở cổng 3\nserver luôn cho phép và trả `master_override`. Đây là thứ thay cho bản Admin\nriêng trước kia: một app duy nhất, quyền do activation code quyết định.\n\nMọi kiểm tra đều gọi server ở mỗi lần chạy, không cache kết quả PASS: thu hồi\ncode hoặc phát hành bản mới có hiệu lực ngay mà không cần đụng vào máy khách.\n\nHTTP đi bằng stdlib (urllib). Ngoại lệ dependency duy nhất là `certifi`: xem\n`_ssl_context()` — app đóng gói trên macOS không có trust store nào để dùng nếu\nthiếu nó.\n"""
from __future__ import annotations
import functools
import hashlib
import hmac
import json
import os
import platform
import re
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from .. import __version__
from . import platform_env
from .runtime import APP_NAME
try:
    from ._server import SERVER_URL as DEFAULT_SERVER_URL
except ImportError:
    DEFAULT_SERVER_URL = 'https://api.imdm.vn'
SERVER_URL_ENV = 'IMDM_SERVER_URL'
try:
    from ._server import APP_SIGNING_KEY as _APP_SIGNING_KEY
except ImportError:
    _APP_SIGNING_KEY = ''
SIGNING_KEY_ENV = 'IMDM_APP_SIGNING_KEY'
REQUEST_TIMEOUT_SECONDS = 15
CONFIG_FILENAME = 'license.json'
def _platform_label() -> str:
    """Nhãn nền tảng trong User-Agent, để đọc log server — không phải để kiểm tra."""
    if platform_env.is_android():
        return 'Android'
    else:
        if sys.platform == 'win32':
            return 'Windows'
        else:
            if sys.platform == 'darwin':
                return f'macOS; {platform.machine()}'
            else:
                return sys.platform
USER_AGENT = f'iMDM-Dock/{__version__} ({_platform_label()})'
ERR_CODE_INVALID = 'ACTIVATION_CODE_INVALID'
ERR_CODE_REVOKED = 'ACTIVATION_CODE_REVOKED'
ERR_CODE_EXPIRED = 'ACTIVATION_CODE_EXPIRED'
ERR_CODE_BOUND = 'ACTIVATION_CODE_BOUND'
ERR_UPDATE_REQUIRED = 'APP_UPDATE_REQUIRED'
ERR_NO_RELEASE = 'APP_RELEASE_NOT_PUBLISHED'
ERR_DEVICE_NOT_REGISTERED = 'APP_DEVICE_NOT_REGISTERED'
ERR_DEVICE_STILL_MANAGED = 'APP_DEVICE_STILL_MANAGED'
ERR_DEVICE_RECLAIMED = 'APP_DEVICE_RECLAIMED'
ERR_PRECLAIM_NOT_FOUND = 'APP_PRECLAIM_NOT_FOUND'
ERR_PRECLAIM_OTHER_TENANT = 'APP_PRECLAIM_OTHER_TENANT'
ERR_PRECLAIM_USED = 'APP_PRECLAIM_USED'
ERR_PRECLAIM_CANCELLED = 'APP_PRECLAIM_CANCELLED'
ERR_DEVICE_ALREADY_IN_TENANT = 'APP_DEVICE_ALREADY_IN_TENANT'
ERR_DEP_NOT_ACCESSIBLE = 'APP_DEP_NOT_ACCESSIBLE'
ERR_DEP_PROFILE_NOT_SET = 'APP_DEP_PROFILE_NOT_SET'
ERR_DEP_ASSIGN_FAILED = 'APP_DEP_ASSIGN_FAILED'
ERR_RATE_LIMITED = 'RATE_LIMITED'
ERR_INTERNAL = 'INTERNAL_ERROR'
ERR_NETWORK = 'NETWORK_UNAVAILABLE'
ERR_SERVER = 'SERVER_ERROR'
_MESSAGES = {ERR_CODE_INVALID: 'Activation code không đúng. Kiểm tra lại mã iMDM đã cấp.', ERR_CODE_REVOKED: 'Activation code đã bị thu hồi. Liên hệ quản trị viên iMDM.', ERR_CODE_EXPIRED: 'Activation code đã hết hạn. Liên hệ quản trị viên iMDM.', ERR_CODE_BOUND: 'Activation code đã kích hoạt trên máy tính khác. Nhờ quản trị viên iMDM reset ràng buộc máy trước khi dùng ở đây.', ERR_UPDATE_REQUIRED: 'Phiên bản app đã cũ. Cập nhật bản mới nhất để tiếp tục.', ERR_NO_RELEASE: 'iMDM chưa công bố bản phát hành nào nên app chưa được phép chạy. Liên hệ quản trị viên iMDM.', ERR_DEVICE_NOT_REGISTERED: 'iPhone này không có trong hệ thống iMDM của tổ chức cấp activation code.', ERR_DEP_NOT_ACCESSIBLE: 'Apple chưa thấy máy này trong ABM của tổ chức (kể cả ABM dùng chung). Nhờ admin tổ chức kiểm tra iPhone đã được gán về MDM server iMDM trong Apple Business Manager chưa.', ERR_DEP_PROFILE_NOT_SET: 'ABM của tổ chức chưa cấu hình hồ sơ enroll. Liên hệ quản trị viên iMDM.', ERR_DEP_ASSIGN_FAILED: 'Apple tạm thời chưa gán được hồ sơ DEP cho máy. Chờ một lát rồi bấm thử lại.', ERR_RATE_LIMITED: 'Máy chủ iMDM đang giới hạn truy cập. Chờ một lát rồi thử lại.', ERR_NETWORK: 'Không kết nối được máy chủ iMDM. Kiểm tra mạng rồi thử lại.', ERR_SERVER: 'Máy chủ iMDM trả về lỗi. Thử lại sau.'}
class LicenseError(Exception):
    # ***<module>.LicenseError: Failure: Different bytecode
    """Một cổng kiểm tra không qua. `code` cho phép GUI/CLI xử lý riêng từng loại.\n\n    `message` là thứ hiển thị cho kỹ thuật viên: ưu tiên `error.message` của\n    server (tool-api.md mục 2.2), chỉ dùng câu của app khi server không gửi.\n    """
    if (None, '', 0, ''):
        pass
    def __init__(self, code: str, message: str | None=None, detail: str='', retry_after: int=0, request_id: str=''):
        self.code = code
        self.message = message or _MESSAGES.get(code, 'Không thể xác thực với máy chủ iMDM.')
        self.detail = detail
        self.retry_after = retry_after
        self.request_id = request_id
        super().__init__(self.message)
@dataclass(slots=True)
class VersionInfo:
    version: str = ''
    download_url: str = ''
    release_notes: str = ''
    published: bool = False
    update_required: bool = False
CODE_KIND_MASTER = 'master'
ACTION_UNMANAGE = 'unmanage_mdm'
ACTION_ENROLL = 'enroll_mdm'
@dataclass(slots=True)
class Activation:
    tenant_id: str = ''
    tenant_name: str = ''
    code_name: str = ''
    expires_at: str | None = None
    version: str = ''
    code_kind: str = 'tenant'
    telemetry_enabled: bool = True
    @property
    def is_master(self) -> bool:
        """Code master: server bỏ qua cổng 3, app hiện cảnh báo rõ ràng."""
        return self.code_kind == CODE_KIND_MASTER
@dataclass(slots=True)
class ActivityReport:
    tenant_name: str = ''
    action: str = ''
    attempt_number: int = 0
@dataclass(slots=True)
class DeviceCheck:
    found: bool = False
    device_id: str = ''
    name: str = ''
    model: str = ''
    serial_number: str = ''
    imei: str = ''
    status: str = ''
    is_deleted: bool = False
    deleted_at: str | None = None
    master_override: bool = False
    @property
    def allowed(self) -> bool:
        return self.found and (self.is_deleted or self.master_override)
@dataclass(slots=True)
class PreclaimCheck:
    found: bool = False
    serial_number: str = ''
    preclaim_id: str = ''
    created_at: str | None = None
    created_by_name: str = ''
    master_override: bool = False
@dataclass(slots=True)
class DepStatus:
    """Trạng thái gán DEP profile của serial, do backend đọc hộ từ DEP syncer.\n\n    App KHÔNG bao giờ giữ credential của depservice: backend (api.imdm.vn) giữ\n    user/pass phía server, tự gọi depservice.imdm.vn/proxy/{name}/devices bằng\n    Basic auth rồi trả về bản đã lọc này. `ready` = Apple DEP đã gán profile cho\n    serial (profile_status = assigned/pushed) → máy sẽ nhận Remote Management khi\n    hỏi DEP ở Setup. App poll trường này thay cho chờ mù, chỉ restart khi ready.\n    """
    ready: bool = False
    profile_status: str = ''
    serial_number: str = ''
    last_sync_at: str | None = None
    enrolled: bool = False
    message: str = ''
@dataclass(slots=True)
class DepAssign:
    """Kết quả gán hồ sơ DEP cho serial ngay (POST /app/preclaims/dep-assign).\n\n    Backend tự chọn ABM theo tenant của activation code (ABM riêng trước, không có\n    thì sang ABM dùng chung) và gán hồ sơ enroll đang cấu hình của ABM đó, qua\n    NanoDEP phía server — app KHÔNG gửi dep_name/profile_uuid và không giữ credential\n    nào. `ready` = đã gán xong (profile_status assigned/pushed) → poll dep-status/restart.\n    """
    serial_number: str = ''
    profile_status: str = ''
    ready: bool = False
def config_dir() -> Path:
    """Thư mục lưu cấu hình, cạnh thư mục Runs của app.\n\n    Trên Android là thư mục dữ liệu riêng của app (Toga ``App.paths.data``) do\n    `platform_env.set_data_dir` bơm lúc khởi động; desktop giữ quy ước cũ.\n    """
    return platform_env.data_root(APP_NAME)
def config_path() -> Path:
    return config_dir() / CONFIG_FILENAME
def server_override_allowed() -> bool:
    """Chỉ máy dev mới được đổi địa chỉ máy chủ bằng biến môi trường.\n\n    Bản đóng gói bằng PyInstaller (sys.frozen) là bản giao cho kỹ thuật viên —\n    ở đó địa chỉ bị khoá cứng. Chạy từ source thì đang là máy phát triển.\n\n    Android: APK phát hành KHÔNG dựa vào sys.frozen (Chaquopy không đặt cờ này),\n    nên khoá cứng địa chỉ ở đây. Build dev trỏ server khác bằng core/_server.py.\n    """
    if platform_env.is_android():
        return False
    else:
        return not getattr(sys, 'frozen', False)
def server_url() -> str:
    """Địa chỉ backend iMDM app sẽ gọi.\n\n    Bản phát hành luôn trả về hằng đã nung lúc build; không có đường nào để\n    người dùng cuối trỏ app sang máy chủ khác.\n    """
    if server_override_allowed():
        from_env = os.environ.get(SERVER_URL_ENV, '').strip()
        if from_env:
            return from_env.rstrip('/')
    return DEFAULT_SERVER_URL.rstrip('/')
def signing_key() -> bytes:
    """Khoá HMAC để ký request, dạng bytes. Rỗng = không ký.\n\n    Chỉ máy dev (chạy từ source) mới được nạp khoá qua biến môi trường để thử với\n    backend local; bản đóng gói luôn dùng khoá đã nung lúc build (_server.py).\n\n    Backend cấp khoá dưới dạng CHUỖI và dùng chính các byte UTF-8 của chuỗi đó làm\n    khoá HMAC (khớp `key.encode()`). Nếu backend đổi sang hex-decode thì sửa ở đây.\n    """
    raw = _APP_SIGNING_KEY
    if server_override_allowed():
        from_env = os.environ.get(SIGNING_KEY_ENV, '')
        if from_env:
            raw = from_env
    if isinstance(raw, str):
        return raw.encode('utf-8')
    else:
        return bytes(raw)
def _signature_headers(method: str, request_uri: str, body: bytes | None) -> dict:
    """X-Timestamp + X-Signature cho một request, hoặc {} nếu chưa có khoá.\n\n    Chữ ký = hex(HMAC-SHA256(key, METHOD\\nREQUEST_URI\\nTS\\nhex(sha256(BODY)))).\n    GET không body → sha256 của chuỗi rỗng. Khớp contract mục 1.1.\n    """
    key = signing_key()
    if not key:
        return {}
    else:
        ts = str(int(time.time()))
        body_hash = hashlib.sha256(body if body is not None else b'').hexdigest()
        message = f'{method}\n{request_uri}\n{ts}\n{body_hash}'.encode('utf-8')
        signature = hmac.new(key, message, hashlib.sha256).hexdigest()
        return {'X-Timestamp': ts, 'X-Signature': signature}
def load_config() -> dict:
    """Đọc cấu hình đã lưu; file hỏng/thiếu đều coi như chưa cấu hình."""
    try:
        raw = config_path().read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if isinstance(data, dict):
        return data
    else:
        return {}
def save_config(**fields) -> None:
    """Ghi đè các khoá được truyền, giữ nguyên phần còn lại."""
    data = load_config()
    data.update({k: v for k, v in fields.items() if v is not None})
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
def load_activation_code() -> str:
    return str(load_config().get('activation_code', '')).strip()
def save_activation_code(code: str) -> None:
    save_config(activation_code=normalize_code(code))
def clear_activation_code() -> None:
    """Xoá code đã lưu — dùng khi code bị thu hồi/hết hạn để bắt nhập lại."""
    data = load_config()
    data.pop('activation_code', None)
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
def mask_code(raw: str) -> str:
    """Dạng hiển thị của code: IMDM-***-<4 ký tự cuối>. Không bao giờ hiện đủ mã."""
    compact = normalize_code(raw).replace('-', '')
    if not compact:
        return ''
    else:
        return f'IMDM-***-{compact[(-4):]}'
def normalize_code(raw: str) -> str:
    """Chuẩn hoá code người dùng gõ/dán về đúng dạng IMDM-XXXX-XXXX-XXXX.\n\n    Server cũng chuẩn hoá y hệt, nên \"imdm ab12 cd34ef56\" và \"IMDM-AB12-CD34-EF56\"\n    tra ra cùng một bản ghi.\n    """
    compact = ''.join((c for c in raw.upper() if c.isascii() and c.isalnum()))
    if not compact.startswith('IMDM'):
        return compact
    else:
        body = compact[4:]
        groups = [body[i:i + 4] for i in range(0, len(body), 4)]
        return '-'.join(['IMDM', *groups]) if groups else 'IMDM'
def machine_id() -> str:
    """Vân tay workstation để ràng buộc activation code vào đúng một máy.\n\n    Windows dùng MachineGuid, macOS dùng IOPlatformUUID — cả hai đều ổn định qua\n    reboot và nâng cấp phần cứng nhẹ. Nền tảng khác lùi về MAC + hostname. Chuỗi\n    này chỉ để so khớp, không bí mật.\n\n    Bản lùi KHÔNG dùng được cho macOS: hostname ở đó đổi theo mạng đang cắm\n    (DHCP đặt lại tên máy), nên mỗi lần đổi Wi-Fi là code coi như sang máy khác\n    và kỹ thuật viên phải nhờ admin bỏ ràng buộc.\n\n    Android cũng KHÔNG dùng được bản lùi: `uuid.getnode()` trên Chaquopy hay trả\n    số ngẫu nhiên đổi mỗi lần chạy. Nhánh Android sinh và lưu một ID riêng.\n    """
    if platform_env.is_android():
        return _android_machine_id()
    else:
        if sys.platform == 'win32':
            guid = _windows_machine_guid()
            if guid:
                return f'win-{guid}'
        if sys.platform == 'darwin':
            guid = _macos_platform_uuid()
            if guid:
                return f'mac-{guid}'
        return f'{sys.platform}-{uuid.getnode():012x}-{platform.node()}'[:128]
def _android_machine_id() -> str:
    """ID ổn định cho mỗi lần cài trên Android, để ràng buộc activation code.\n\n    Sinh MỘT uuid4 lần đầu rồi lưu vào license.json (khoá ``machine_id``);\n    `clear_activation_code` giữ lại các khoá khác nên ID sống qua lần reset code.\n    Chỉ gỡ app / xoá dữ liệu app mới mất ID, khi đó admin phải bỏ ràng buộc.\n    Không bao giờ lùi về `uuid.getnode()` (số này đổi mỗi lần chạy trên Chaquopy).\n    """
    stored = str(load_config().get('machine_id', '')).strip()
    if stored:
        return stored
    else:
        generated = f'android-{uuid.uuid4()}'
        try:
            save_config(machine_id=generated)
        except OSError:
            pass
        return generated
def _windows_machine_guid() -> str:
    # irreducible cflow, using cdg fallback
    # ***<module>._windows_machine_guid: Failure: Compilation Error
    try:
        import winreg
    except ImportError:
        return ''
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, 'SOFTWARE\\Microsoft\\Cryptography', 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            value, _ = winreg.QueryValueEx(key, 'MachineGuid')
            return str(value).strip()
    except OSError:
        return ''
def _macos_platform_uuid() -> str:
    """IOPlatformUUID — định danh phần cứng của máy Mac.\n\n    Đọc qua ioreg vì stdlib không có đường nào tới IOKit. Lỗi gì cũng trả \"\"\n    để machine_id() lùi về bản chung: không lấy được vân tay là chuyện phiền,\n    không phải lý do để app không chạy.\n    """
    import re
    import subprocess
    try:
        output = subprocess.run(['/usr/sbin/ioreg', '-rd1', '-c', 'IOPlatformExpertDevice'], capture_output=True, text=True, timeout=5, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return ''
    match = re.search('\"IOPlatformUUID\"\\s*=\\s*\"([^\"]+)\"', output)
    return match.group(1).strip() if match else ''
def machine_name() -> str:
    """Tên máy hiển thị cho quản trị viên trong danh sách code trên iMDM.\n\n    Android bơm tên thiết bị (Build.MANUFACTURER + MODEL) qua\n    `platform_env.set_machine_name`, vì `platform.node()` ở đó thường là\n    ``\"localhost\"``. Giữ lời gọi Java ở tầng app, core không import ``java``.\n    """
    override = platform_env.machine_name_override()
    if override:
        return override
    else:
        macos = _computer_name_macos()
        if macos:
            return macos
        else:
            return platform.node() or 'unknown'
@functools.lru_cache(maxsize=1)
def _computer_name_macos() -> str:
    """ComputerName trên macOS (cache: machine_name() bị gọi ở nhiều request, không\n    spawn scutil mỗi lần). Rỗng nếu không phải macOS / scutil thiếu / timeout."""
    if sys.platform != 'darwin':
        return ''
    else:
        try:
            return subprocess.run(['scutil', '--get', 'ComputerName'], capture_output=True, text=True, timeout=3).stdout.strip()
        except Exception:
            return ''
def _ca_bundle_path() -> str:
    """Đường dẫn bundle CA đi kèm app (certifi). \"\" nếu không có."""
    try:
        import certifi
    except ImportError:
        return ''
    return certifi.where()
def _ssl_context() -> ssl.SSLContext:
    """Trust store cho mọi request: HỢP của kho hệ thống và bundle certifi.\n\n    Bắt buộc phải có bundle riêng vì `create_default_context()` một mình không\n    đủ trên máy khách:\n\n    - macOS: Python KHÔNG đọc Keychain. Nó dùng đường dẫn OpenSSL nung lúc\n      biên dịch, trỏ vào bản Python của MÁY BUILD — đường dẫn đó không tồn tại\n      trên máy khách, nên app đóng gói nạp được 0 anchor và mọi HTTPS chết với\n      \"unable to get local issuer certificate\". Lỗi này tất định, không phải ca\n      hiếm. Lưu ý: certifi nằm sẵn trong bundle vẫn vô ích nếu không trỏ tay\n      vào đây — module `ssl` không bao giờ tự hỏi certifi.\n    - Windows: kho ROOT hệ thống hoạt động, nhưng máy chưa cập nhật có thể\n      thiếu root mới và dựng nhầm đường dẫn qua cross-cert đã hết hạn.\n\n    HỢP chứ không THAY THẾ: antivirus và CA nội bộ cài root riêng vào kho hệ\n    thống: bỏ kho đó đi là chặn đúng những máy hôm nay đang chạy được.\n    """
    # ***<module>._ssl_context: Failure: Different control flow
    context = ssl.create_default_context()
    bundle = _ca_bundle_path()
    if bundle:
        try:
            context.load_verify_locations(cafile=bundle)
        except (OSError, ssl.SSLError):
            pass
        return context
    return context
def trust_store_report() -> dict:
    """Mô tả trust store bản build này thực sự có — để self-test soi được.\n\n    Bản macOS thiếu bundle vẫn chạy được mọi thứ TRỪ HTTPS, và OpenSSL chỉ nói\n    \"unable to get local issuer certificate\" nên không ai lần ra nguyên nhân.\n    Không có hàm này thì một bản build hỏng vẫn qua được self-test và tới tay\n    khách — đã xảy ra một lần rồi.\n    """
    bundle = _ca_bundle_path()
    bundle_certs = 0
    if bundle:
        try:
            probe = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            probe.load_verify_locations(cafile=bundle)
            bundle_certs = probe.cert_store_stats()['x509_ca']
        except (OSError, ssl.SSLError):
            bundle_certs = 0
    return {'ca_bundle': bundle, 'ca_bundle_ok': bundle_certs > 0, 'ca_bundle_cert_count': bundle_certs, 'trust_anchor_count': _ssl_context().cert_store_stats()['x509_ca']}
def _trust_store_detail() -> str:
    """Một dòng chẩn đoán gắn vào lỗi verify chứng chỉ."""
    report = trust_store_report()
    where = report['ca_bundle'] or 'KHÔNG CÓ (certifi không nằm trong bản build)'
    return f"Trust store: {report['trust_anchor_count']} chứng chỉ gốc đang dùng; bundle kèm app = {where} ({report['ca_bundle_cert_count']} chứng chỉ)"
class LicenseClient:
    # ***<module>.LicenseClient: Failure: Different bytecode
    """Gọi các endpoint /api/v1/app/* của iMDM."""
    def __init__(self, base_url: str | None=None, timeout: int=REQUEST_TIMEOUT_SECONDS):
        self.base_url = (base_url or server_url()).rstrip('/')
        self.timeout = timeout
    # return {'payload': None, 'params': None, 'headers': None}
    def _request(self, method: str, path: str, *, payload: dict | None=None, params: dict | None=None, headers: dict | None=None) -> dict:
        # irreducible cflow, using cdg fallback
        # ***<module>.LicenseClient._request: Failure: Compilation Error
        request_uri = f'/api/v1{path}'
        if params:
            request_uri = f'{request_uri}?{urllib.parse.urlencode(params)}'
        url = f'{self.base_url}{request_uri}'
        body = json.dumps(payload).encode('utf-8') if payload is not None else None
        request = urllib.request.Request(url, data=body, method=method)
        request.add_header('Accept', 'application/json')
        request.add_header('User-Agent', USER_AGENT)
        if body is not None:
            request.add_header('Content-Type', 'application/json')
        for key, value in _signature_headers(method, request_uri, body).items():
            request.add_header(key, value)
        for key, value in (headers or {}).items():
            request.add_header(key, value)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout, context=_ssl_context()) as response:
                return _parse_envelope(response.read())
        except urllib.error.HTTPError as exc:
            raise _error_from_http(exc, self.base_url) from exc
        except (urllib.error.URLError, TimeoutError, ssl.SSLError, OSError) as exc:
            detail = f'{self.base_url} — {exc}'
            if 'CERTIFICATE_VERIFY_FAILED' in str(exc):
                detail = f'{detail}\n{_trust_store_detail()}'
            raise LicenseError(ERR_NETWORK, detail=detail) from exc
    def check_version(self, current_version: str) -> VersionInfo:
        """Bản hiện hành iMDM công bố cho nền tảng này.\n\n        Cổng đóng: chưa công bố bản nào thì không có cách nào trả lời \"bản này có\n        phải bản mới nhất không\", nên app không được chạy (published=False).\n        """
        data = self._request('GET', '/app/version', params={'version': current_version})
        return VersionInfo(version=str(data.get('version') or ''), download_url=str(data.get('download_url') or ''), release_notes=str(data.get('release_notes') or ''), published=bool(data.get('published')), update_required=bool(data.get('update_required')))
    def activate(self, code: str, app_version: str) -> Activation:
        """Xác thực code, ràng buộc vào máy này ở lần dùng đầu tiên."""
        data = self._request('POST', '/app/activate', payload={'code': normalize_code(code), 'machine_id': machine_id(), 'machine_name': machine_name(), 'app_version': app_version})
        return Activation(tenant_id=str(data.get('tenant_id') or ''), tenant_name=str(data.get('tenant_name') or ''), code_name=str(data.get('code_name') or ''), expires_at=data.get('expires_at'), version=str(data.get('version') or ''), code_kind=str(data.get('code_kind') or 'tenant'), telemetry_enabled=bool(data.get('telemetry_enabled', True)))
    @staticmethod
    def _code_headers(code: str) -> dict:
        return {'X-Activation-Code': normalize_code(code), 'X-Machine-ID': machine_id()}
    def check_device(self, code: str, *, serial_number: str='', imei: str='', udid: str='', ios_version: str='') -> DeviceCheck:
        """Gỡ MDM: máy phải nằm trong danh sách đã xoá của tổ chức cấp code.\n\n        Máy tổ chức còn quản lý, máy tổ chức khác đã nhận lại, máy không thuộc\n        tổ chức đều bị từ chối bằng lỗi (APP_DEVICE_*), không phải found=False.\n        """
        # ***<module>.LicenseClient.check_device: Failure: Different control flow
        data = self._request('POST', '/app/devices/check', payload={'serial_number': serial_number, 'imei': imei, 'udid': udid, 'ios_version': ios_version, 'machine_name': machine_name(), 'app_version': __version__}, headers=self._code_headers(code))
        return DeviceCheck(found=bool(data.get('found')), device_id=str(data.get('device_id') or ''), name=str(data.get('name') or ''), model=str(data.get('model') or ''), serial_number=str(data.get('serial_number') or ''), imei=str(data.get('imei') or ''), status=str(data.get('status') or ''), is_deleted=bool(data.get('is_deleted')), deleted_at=data.get('deleted_at'), master_override=bool(data.get('master_override')))
    def check_preclaim(self, code: str, *, serial_number: str, ios_version: str='') -> PreclaimCheck:
        """Enroll: serial phải được tổ chức đăng ký trước và chưa dùng.\n\n        Chỉ gửi serial — máy chưa enroll chưa có IMEI trong hệ thống. Server tự\n        đánh dấu \"đã dùng\" khi máy enroll thành công, app không phải báo.\n        """
        # ***<module>.LicenseClient.check_preclaim: Failure: Different control flow
        data = self._request('POST', '/app/preclaims/check', payload={'serial_number': serial_number, 'ios_version': ios_version, 'machine_name': machine_name(), 'app_version': __version__}, headers=self._code_headers(code))
        preclaim_block = data.get('preclaim') if isinstance(data.get('preclaim'), dict) else {}
        return PreclaimCheck(found=bool(data.get('found')), serial_number=str(data.get('serial_number') or ''), preclaim_id=str(data.get('preclaim_id') or data.get('id') or preclaim_block.get('id') or ''), created_at=data.get('created_at'), created_by_name=str(data.get('created_by_name') or ''), master_override=bool(data.get('master_override')))
    def dep_assign(self, code: str, *, serial_number: str) -> DepAssign:
        """Gán hồ sơ DEP cho serial NGAY, không đợi vòng đồng bộ định kỳ.\n\n        Gọi một lần khi thợ bấm \"Khởi động lại\" (bước ②). Backend chọn ABM theo\n        tenant của code và gán hồ sơ enroll qua NanoDEP phía server. Lỗi gán\n        (APP_DEP_*) là lỗi CÓ MÃ → ném LicenseError, GUI chặn + hiện lý do + cho\n        thử lại. Endpoint này gọi Apple nên bị giới hạn 10 lần/phút/IP: chỉ gọi\n        lại khi thợ bấm thử lại, đừng lặp tự động.\n        """
        data = self._request('POST', '/app/preclaims/dep-assign', payload={'serial_number': serial_number, 'machine_name': machine_name(), 'app_version': __version__}, headers=self._code_headers(code))
        return DepAssign(serial_number=str(data.get('serial_number') or serial_number), profile_status=str(data.get('profile_status') or ''), ready=bool(data.get('ready')))
    def check_dep_status(self, code: str, *, serial_number: str, ios_version: str='') -> DepStatus:
        """Đọc trạng thái gán DEP + enroll của serial (chỉ đọc cache, không gọi Apple).\n\n        Dùng để poll sau bước gán: chỉ cho khởi động lại vào Setup khi ready=True\n        (profile_status assigned/pushed), để lúc activate lại Apple ghi\n        DeviceConfigurationFlags=9 và máy hỏi DEP trong Setup (hiện Remote\n        Management). Sau khi máy enroll xong, `enrolled`=True là kết quả PASS (⑥).\n\n        Backend trả trạng thái ĐÃ CACHE từ vòng đồng bộ DEP gần nhất (không gọi\n        Apple đồng bộ mỗi request → app poll dày mà không đụng rate-limit Apple).\n        `ios_version` giữ cho tương thích chữ ký cũ, KHÔNG gửi lên (contract bỏ).\n        """
        data = self._request('POST', '/app/preclaims/dep-status', payload={'serial_number': serial_number, 'machine_name': machine_name(), 'app_version': __version__}, headers=self._code_headers(code))
        return DepStatus(ready=bool(data.get('ready')), profile_status=str(data.get('profile_status') or ''), serial_number=str(data.get('serial_number') or serial_number), last_sync_at=data.get('last_sync_at'), enrolled=bool(data.get('enrolled')), message=str(data.get('message') or ''))
    # return {'serial_number': '', 'imei': '', 'udid': '', 'device_name': '', 'device_model': '', 'ios_version': '', 'app_version': '', 'status': '', 'message': '', 'metadata': None}
    def report_activity(self, code: str, action: str, *, serial_number: str='', imei: str='', udid: str='', device_name: str='', device_model: str='', ios_version: str='', app_version: str='', status: str='', message: str='', metadata: dict | None=None) -> ActivityReport:
        """Gửi kết quả một lần chạy (gỡ hoặc enroll) về iMDM, kể cả lần hỏng/huỷ.\n\n        Tổ chức do server suy ra từ activation code, không lấy từ payload — app\n        không thể ghi lịch sử cho một tổ chức mà nó không có licence.\n        """
        payload = {'action': action, 'status': status, 'serial_number': serial_number, 'imei': imei, 'udid': udid, 'device_name': device_name, 'device_model': device_model, 'ios_version': ios_version, 'machine_name': machine_name(), 'app_version': app_version or __version__, 'message': message}
        if metadata:
            payload['metadata'] = metadata
        data = self._request('POST', '/app/activity-report', payload=payload, headers=self._code_headers(code))
        return ActivityReport(tenant_name=str(data.get('tenant_name') or ''), action=str(data.get('action') or action), attempt_number=int(data.get('attempt_number') or 0))
def _parse_envelope(raw: bytes) -> dict:
    """Bóc envelope {success, data, error} của backend."""
    try:
        body = json.loads(raw.decode('utf-8'))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise LicenseError(ERR_SERVER, detail='Phản hồi không phải JSON hợp lệ') from exc
    if not isinstance(body, dict):
        raise LicenseError(ERR_SERVER, detail='Phản hồi không đúng định dạng')
    else:
        data = body.get('data')
        return data if isinstance(data, dict) else {}
def _retry_after_seconds(exc: urllib.error.HTTPError) -> int:
    """Đọc header Retry-After (dạng số giây). Không đọc được thì trả 0."""
    try:
        return max(0, int(str(exc.headers.get('Retry-After', '')).strip()))
    except (AttributeError, ValueError):
        return 0
def _error_from_http(exc: urllib.error.HTTPError, base_url: str='') -> LicenseError:
    """Đổi lỗi HTTP thành LicenseError, giữ nguyên mã lỗi backend nếu có.\n\n    Khi phản hồi KHÔNG phải envelope của backend thì lỗi đến từ tầng khác (WAF,\n    reverse proxy, sai URL). Những trường hợp đó phải nói rõ đang gọi máy chủ\n    nào — nếu không người dùng chỉ thấy \"HTTP 403\" mà không biết tra ở đâu.\n    """
    retry_after = _retry_after_seconds(exc)
    try:
        body = json.loads(exc.read().decode('utf-8'))
        error = body.get('error') or {}
        code = str(error.get('code') or '')
        message = str(error.get('message') or '').strip()
        request_id = str(body.get('request_id') or '')
    except Exception:
        code, message, request_id = ('', '', '')
    lookup = f'Mã tra cứu: {request_id}' if request_id else ''
    if code == ERR_RATE_LIMITED:
        return LicenseError(code, detail=lookup, retry_after=retry_after, request_id=request_id)
    else:
        if code == ERR_INTERNAL:
            return LicenseError(ERR_SERVER, detail=lookup or f'HTTP {exc.code}', request_id=request_id)
        else:
            if code:
                return LicenseError(code, message or None, detail=lookup, retry_after=retry_after, request_id=request_id)
            else:
                where = base_url or 'máy chủ iMDM'
                if exc.code == 429:
                    return LicenseError(ERR_RATE_LIMITED, detail=where, retry_after=retry_after)
                else:
                    if exc.code == 404:
                        return LicenseError(ERR_SERVER, 'Máy chủ iMDM không có API dành cho app. Kiểm tra lại địa chỉ máy chủ, hoặc máy chủ cần được cập nhật.', detail=f'HTTP 404 — {where}')
                    else:
                        if exc.code in [401, 403]:
                            return LicenseError(ERR_SERVER, 'Bị chặn khi kết nối máy chủ iMDM. Có thể do tường lửa/proxy của mạng, hoặc địa chỉ máy chủ không đúng.', detail=f'HTTP {exc.code} — {where}')
                        else:
                            return LicenseError(ERR_SERVER, detail=f'HTTP {exc.code} — {where}')
@dataclass(slots=True)
class StartupGate:
    """Kết quả kiểm tra lúc khởi động: version + activation code."""
    ok: bool
    version: VersionInfo
    activation: Activation | None = None
    error: LicenseError | None = None
def _version_key(value: str) -> tuple[int, ...]:
    """\"v2.0.10\" → (2, 0, 10); chuỗi không có số → ()."""
    return tuple((int(part) for part in re.findall('\\d+', value or '')))
def is_newer_version(published: str, current: str) -> bool:
    """Bản iMDM công bố có mới hơn bản đang chạy không. Không đọc được số thì coi là không."""
    latest, running = (_version_key(published), _version_key(current))
    if not latest or not running:
        return False
    else:
        width = max(len(latest), len(running))
        return latest + (0,) * (width - len(latest)) > running + (0,) * (width - len(running))
def update_required_message(current: str, published: str) -> str:
    if not published:
        return _MESSAGES[ERR_UPDATE_REQUIRED]
    else:
        return f'Phiên bản app đã cũ: đang dùng bản {current}, đã có bản {published}. Cập nhật bản mới nhất để tiếp tục.'
pass
def run_startup_gate(app_version: str, code: str | None=None, client: LicenseClient | None=None) -> StartupGate:
    """Chạy cổng 1 và 2. Không ném lỗi — trả về kết quả để UI tự quyết định.\n\n    Cổng version chạy trước để bản cũ luôn nhận đúng link tải, kể cả khi code\n    cũng đã hỏng: người dùng cần cập nhật trước rồi mới nói chuyện licence.\n    """
    client = client or LicenseClient()
    try:
        version = client.check_version(app_version)
    except LicenseError as exc:
        return StartupGate(ok=False, version=VersionInfo(), error=exc)
    if not version.published:
        return StartupGate(ok=False, version=version, error=LicenseError(ERR_NO_RELEASE))
    else:
        if version.update_required or is_newer_version(version.version, app_version):
            return StartupGate(ok=False, version=version, error=LicenseError(ERR_UPDATE_REQUIRED, update_required_message(app_version, version.version)))
        else:
            activation_code = code if code is not None else load_activation_code()
            if not activation_code:
                return StartupGate(ok=False, version=version, error=LicenseError(ERR_CODE_INVALID, 'Chưa có activation code.'))
            else:
                try:
                    activation = client.activate(activation_code, app_version)
                except LicenseError as exc:
                    return StartupGate(ok=False, version=version, error=exc)
                try:
                    save_config(telemetry_enabled=activation.telemetry_enabled, tenant_id=activation.tenant_id)
                except OSError:
                    pass
                return StartupGate(ok=True, version=version, activation=activation)
