# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\device.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Tầng thiết bị — bọc pymobiledevice3 (async).\n\npymobiledevice3 10.x async toàn bộ: list_devices/create_using_usbmux/get_value/pair.\nMọi hàm ở đây là coroutine; CLI bọc bằng asyncio.run().\n\nChỉ import pymobiledevice3 khi gọi (lazy) để phần core khác test được không cần lib.\n"""
from __future__ import annotations
import asyncio
import time
from dataclasses import dataclass
INFO_KEYS = ('ProductType', 'ProductVersion', 'BuildVersion', 'DeviceName', 'ActivationState', 'UniqueDeviceID', 'SerialNumber', 'IsSupervised', 'InternationalMobileEquipmentIdentity')
@dataclass
class Device:
    serial: str
    connection_type: str
class PairingRequired(Exception):
    """Máy chưa Trust — cần Trust qua Finder hoặc chấp nhận dialog."""
UNTRUSTED_HINT = 'Mở khoá iPhone và bấm Tin cậy/Trust. Nếu iPhone không hỏi Tin cậy, tải iTunes, Apple Devices hoặc 3uTools về máy tính, cài xong cắm lại.'
def is_usb_connection(connection_type: object) -> bool:
    """True chỉ khi usbmux xác nhận đây là kết nối cáp vật lý."""
    return str(connection_type).strip().casefold() == 'usb'
async def list_devices() -> list[Device]:
    """Chỉ trả iPhone kết nối bằng USB; bỏ hoàn toàn thiết bị Wi‑Fi/Network."""
    from pymobiledevice3 import usbmux
    devs = await usbmux.list_devices()
    return [
        Device(d.serial, str(d.connection_type))
        for d in devs
        if is_usb_connection(d.connection_type)
    ]
async def _close_quietly(client) -> None:
    """Đóng lockdown không để lỗi đóng che mất lỗi thật đang xử lý."""
    try:
        await client.close()
    except Exception:
        return
def _is_paired(client) -> bool:
    """`paired` chỉ True sau khi StartSession (validate_pairing) thành công.\n\n    KHÔNG suy ra từ việc đọc được get_value: lockdownd cho đọc phần lớn giá trị\n    khi CHƯA có session, nên một client chưa pair vẫn trả về ProductVersion,\n    UniqueDeviceID… Mặc định True để các test double không có thuộc tính này\n    giữ nguyên hành vi cũ.\n    """
    return getattr(client, 'paired', True)
async def connect_existing(serial: str | None=None):
    """Kết nối chỉ bằng pairing record có sẵn, không tự bật dialog Trust."""
    from pymobiledevice3.exceptions import InvalidHostIDError, NotPairedError
    from pymobiledevice3.lockdown import create_using_usbmux
    try:
        client = await create_using_usbmux(serial=serial, autopair=False, connection_type='USB')
    except (NotPairedError, InvalidHostIDError) as e:
        raise PairingRequired('iPhone chưa tin cậy máy tính này.') from e
    if not _is_paired(client):
        await _close_quietly(client)
        raise PairingRequired('iPhone chưa tin cậy máy tính này.')
    else:
        return client
PROHIBITED = '<prohibited>'
MISSING = '<missing>'
PROTECTED = PROHIBITED
async def connect(serial: str | None=None, *, autopair: bool=False):
    # irreducible cflow, using cdg fallback
    """Trả về LockdownClient.\n\n    Ưu tiên autopair=False: dùng pairing record SẴN CÓ (Finder tạo). Máy supervised\n    thường chặn pair host mới (MCProtected) nên KHÔNG pair mới trừ khi buộc phải.\n    Nếu chưa có record → thử pair mới; hỏng thì hướng dẫn Trust qua Finder.\n    """
    from pymobiledevice3.exceptions import InvalidHostIDError, LockdownError, NotPairedError, PairingDialogResponsePendingError, UserDeniedPairingError
    from pymobiledevice3.lockdown import create_using_usbmux
    try:
        client = await create_using_usbmux(serial=serial, autopair=autopair, connection_type='USB')
        if _is_paired(client):
            return client
        await _close_quietly(client)
    except (NotPairedError, InvalidHostIDError):
        pass
    try:
        return await create_using_usbmux(serial=serial, autopair=True, connection_type='USB')
    except PairingDialogResponsePendingError as e:
        raise PairingRequired('Dialog Trust đang chờ — bấm Trust trên iPhone rồi thử lại.') from e
    except UserDeniedPairingError as e:
        raise PairingRequired("Đã bấm 'Don't Trust'. Cần Trust để tiếp tục.") from e
    except LockdownError as e:
        raise PairingRequired(
            f'Không pair được ({e}). Máy supervised chặn pair host lạ. '
            'Hãy Trust qua Finder trước (Finder → chọn iPhone → Trust), rồi chạy lại.'
        ) from e
async def inspect_devices() -> 'DeviceSnapshot':
    """Snapshot read-only cho device monitor của GUI."""
    from .models import DeviceSnapshot, DeviceState
    try:
        devices = await list_devices()
    except Exception as e:
        return DeviceSnapshot(DeviceState.ERROR, message=f'Không đọc được USB: {e}')
    if not devices:
        forget_supervision()
        return DeviceSnapshot(DeviceState.DISCONNECTED, message='Cắm iPhone bằng cáp USB.')
    if len(devices) > 1:
        return DeviceSnapshot(
            DeviceState.MULTIPLE,
            message='Chỉ giữ lại một iPhone để tránh chọn nhầm thiết bị.',
            device_count=len(devices),
        )
    raw = devices[0]
    try:
                lockdown = await connect_existing(raw.serial)
    except PairingRequired:
        return DeviceSnapshot(DeviceState.UNTRUSTED, udid=raw.serial, connection_type=raw.connection_type, message=UNTRUSTED_HINT, device_count=1, trusted=False)
    except Exception as e:
        name = type(e).__name__.lower()
        state = DeviceState.LOCKED if 'password' in name or 'locked' in str(e).lower() else DeviceState.ERROR
        return DeviceSnapshot(state, udid=raw.serial, connection_type=raw.connection_type, message='Mở khoá iPhone rồi thử lại.' if state is DeviceState.LOCKED else str(e), device_count=1)
    try:
        info = await device_info(lockdown)
        supervised = await _cached_supervision(lockdown, str(info.get('UniqueDeviceID') or raw.serial))
    finally:
        await lockdown.close()
    if not info.get('ProductVersion') or not info.get('UniqueDeviceID'):
        return DeviceSnapshot(DeviceState.LOCKED, udid=raw.serial, connection_type=raw.connection_type, message='Không đọc được thông tin máy. Hãy mở khoá iPhone.', device_count=1, trusted=True)
    return DeviceSnapshot(
        DeviceState.READY,
        udid=str(info.get('UniqueDeviceID')),
        name=str(info.get('DeviceName') or 'iPhone'),
        model=str(info.get('ProductType') or ''),
        ios_version=str(info.get('ProductVersion') or ''),
        build_version=str(info.get('BuildVersion') or ''),
        serial_number=clean_identifier(info.get('SerialNumber')),
        imei=clean_identifier(info.get('InternationalMobileEquipmentIdentity')),
        supervised=supervised,
        connection_type=raw.connection_type,
        trusted=True,
        message='Thiết bị đã sẵn sàng.',
        device_count=1,
    )
def clean_identifier(value: object) -> str:
    """Chuỗi định danh sạch để gửi lên iMDM.\n\n    device_info() trả về sentinel MISSING/PROHIBITED khi key không đọc được —\n    đó không phải giá trị thật nên phải loại, tránh gửi \"<missing>\" đi tra cứu.\n    iOS báo IMEI có khoảng trắng nhóm (\"35 493425 565902 3\"); server tự chuẩn hoá\n    nhưng bỏ sớm ở đây thì log và UI cũng gọn.\n    """
    if value in (None, MISSING, PROHIBITED):
        return ''
    else:
        return str(value).replace(' ', '').strip()
async def device_info(lockdown) -> dict:
    """Các trường nhận diện + trạng thái quản lý. Đọc TỪNG key, phân biệt loại lỗi."""
    from pymobiledevice3.exceptions import GetProhibitedError, MissingValueError
    info = {}
    for k in INFO_KEYS:
        try:
            info[k] = await lockdown.get_value(key=k)
        except MissingValueError:
            info[k] = MISSING
        except GetProhibitedError:
            info[k] = PROHIBITED
        except Exception:
            info[k] = None
        else:
            pass
    return info
async def get_value(lockdown, domain: str | None=None, key: str | None=None):
    return await lockdown.get_value(domain, key)
SUPERVISION_TIMEOUT_SECONDS = 10
SUPERVISION_CACHE_SECONDS = 15
_supervision_cache: dict[str, tuple[bool, float]] = {}
async def read_supervision(lockdown, *, config_factory=None, timeout: float=SUPERVISION_TIMEOUT_SECONDS) -> bool | None:
    """Máy có đang supervised không: True / False / None = chưa xác định.\n\n    Nguồn chính là CloudConfigurationDetails qua dịch vụ MobileConfiguration —\n    cùng nguồn mà luồng Enroll dùng. KHÔNG dựa vào key IsSupervised ở root\n    lockdown: máy đang supervised (ADE, có profile MDM) vẫn trả MissingValue ở\n    đó (enrollment-diagnostics B3/B4), nên MissingValue không chứng minh gì.\n\n    Dịch vụ không trả lời (máy khoá, đang ở Setup Assistant…) thì mới dùng key\n    root: True hoặc bị chặn đọc (GetProhibited, máy đang managed) = có; False =\n    không; MissingValue = chưa xác định.\n    """
    if config_factory is None:
        from pymobiledevice3.services.mobile_config import MobileConfigService
        config_factory = MobileConfigService
    async def cloud_configuration():
        async with config_factory(lockdown) as service:
            return await service.get_cloud_configuration()
    try:
        cloud = await asyncio.wait_for(cloud_configuration(), timeout)
    except Exception:
        cloud = None
    if isinstance(cloud, dict):
        return cloud.get('IsSupervised') is True
    else:
        root = await is_supervised(lockdown)
        if root is True or root == PROHIBITED:
            return True
        else:
            if root is False:
                return False
async def _cached_supervision(lockdown, udid: str) -> bool | None:
    now = time.monotonic()
    for key in [k for k in _supervision_cache if k != udid]:
        _supervision_cache.pop(key, None)
    cached = _supervision_cache.get(udid)
    if cached is not None and now - cached[1] < SUPERVISION_CACHE_SECONDS:
        return cached[0]
    else:
        value = await read_supervision(lockdown)
        if value is None:
            _supervision_cache.pop(udid, None)
            return value
        else:
            _supervision_cache[udid] = (value, now)
            return value
def forget_supervision() -> None:
    """Bỏ mọi kết quả đã nhớ — gọi khi không còn máy nào trên USB."""
    _supervision_cache.clear()
async def is_supervised(lockdown):
    """Key IsSupervised ở root lockdown, NGUYÊN VĂN — dùng read_supervision để kết luận.\n\n    Trả về:\n      True        — máy đang supervised\n      False       — IsSupervised=False (đọc được, không supervised)\n      MISSING     — key không tồn tại; KHÔNG kết luận được (máy supervised cũng vậy)\n      PROHIBITED  — bị chặn đọc = máy ĐANG managed (không kết luận trực tiếp được)\n    """
    from pymobiledevice3.exceptions import GetProhibitedError, MissingValueError
    try:
        return await lockdown.get_value(key='IsSupervised')
    except MissingValueError:
        return MISSING
    except GetProhibitedError:
        return PROHIBITED
