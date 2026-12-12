# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\backup.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Backup/restore qua mobilebackup2 (async) — bọc Mobilebackup2Service.\n\nCấu trúc: mobilebackup2 tạo/đọc backup tại <backup_directory>/<UDID>/.\n→ Truyền backup_directory là THƯ MỤC CHA; lib tự thêm <UDID>.\n\nRestore options (đã verify pymobiledevice3 10.x):\n  system  -> RestoreSystemFiles     (để False: không chạm system domain)\n  remove  -> RemoveItemsNotRestored  (True: prune file có trên máy nhưng không có trong backup → cơ chế xoá)\n  reboot  -> RestoreShouldReboot\n  copy    -> (not) RestoreDontCopyBackup\n  settings-> RestorePreserveSettings\n"""
from __future__ import annotations
from pathlib import Path
import asyncio
from typing import Callable
ProgressCb = Callable[[object], None]
class BackupServiceStartError(RuntimeError):
    """Backup service failed to open; no backup request has been sent yet."""
def _service(lockdown):
    """Mở Mobilebackup2Service.\n\n    QUAN TRỌNG — luôn dùng trong `async with` để đóng service sau khi xong.\n    iOS chỉ cho MỘT session `com.apple.mobilebackup2` tại một thời điểm; nếu để\n    session rò rỉ (tạo rồi vứt, không close), thao tác mobilebackup2 kế tiếp sẽ\n    bị từ chối bắt tay. Trên macOS restore chạy bằng idevicebackup2 (tiến trình\n    RIÊNG): một session mã hoá còn treo ở đây khiến idevicebackup2 fail ngay\n    version exchange (`error code -1` → exit 255). Backup thường trên cùng máy\n    vẫn chạy, nên triệu chứng dễ bị đổ nhầm cho iOS/tool/cáp.\n    """
    from .backup_service import ManagedMobilebackup2Service
    return ManagedMobilebackup2Service(lockdown)
async def will_encrypt(lockdown) -> bool:
    return await _service(lockdown).get_will_encrypt()
async def probe_backup_service(lockdown, *, timeout: float=30) -> bool:
    """Negotiate both backup protocol versions, then send DeviceLink disconnect.\n\n    No backup/restore request or file-transfer loop is started. Opening the SSL\n    socket alone does not demonstrate that the backup protocol is ready.\n    """
    svc = _service(lockdown)
    async def handshake():
        try:
            await svc.connect()
            async with svc.device_link(Path('.')):
                pass
        finally:
            await svc.close()
    await asyncio.wait_for(handshake(), timeout)
    return True
async def disable_encryption(lockdown, password: str) -> bool:
    # irreducible cflow, using cdg fallback
    """Tắt mã hoá backup (change_password old=password new=\'\'). True nếu có thao tác."""
    async with _service(lockdown) as svc:
        if not await svc.get_will_encrypt():
            return False
        await svc.change_password(old=password, new='')
        return True
async def enable_encryption(lockdown, password: str) -> bool:
    # irreducible cflow, using cdg fallback
    """Bật mã hoá backup với password (cho cơ chế encrypted iOS 26+).\n\n    change_password(old=\'\', new=password). True nếu vừa bật (đang tắt trước đó).\n    """
    async with _service(lockdown) as svc:
        if await svc.get_will_encrypt():
            return False
        await svc.change_password(old='', new=password)
        return True
async def change_encryption_password(lockdown, old_password: str, new_password: str) -> None:
    """Đổi backup encryption password đang bật."""
    async with _service(lockdown) as svc:
        await svc.change_password(old=old_password, new=new_password)
ENCRYPTION_ENABLED = 'enabled'
ENCRYPTION_CONFIRMED = 'confirmed'
ENCRYPTION_MIGRATED = 'migrated'
ENCRYPTION_UNKNOWN = 'unknown'
LEGACY_PASSWORDS = ('a',)
async def ensure_encryption(lockdown, password: str, *, legacy: tuple[str, ...]=LEGACY_PASSWORDS) -> str:
    # irreducible cflow, using cdg fallback
    """Đưa mã hoá sao lưu của máy về đúng `password`. Chỉ mở MỘT session.\n\n    Gộp hỏi-và-đổi vào một session là có chủ đích: iOS chỉ cho một session\n    `com.apple.mobilebackup2` cùng lúc (xem `_service`), nên hỏi ở session này rồi\n    đổi ở session kế tiếp là tự tạo ra một cuộc đua — đóng session xong iOS chưa\n    chắc đã nhả kịp cho lần mở sau.\n\n    Máy đã bật sẵn thì KHÔNG có API nào đọc ra password. Cách duy nhất để biết là\n    thử đổi: `change_password(old=X, new=password)` chỉ thành công khi X đúng. Thử\n    chính `password` trước (đổi về chính nó = no-op, xác nhận máy đã đúng) rồi mới\n    tới các password cũ. Nếu iOS từ chối cả no-op này thì hàm chỉ trả về\n    ENCRYPTION_UNKNOWN — đúng bằng hành vi trước đây, không tệ hơn.\n    """
    async with _service(lockdown) as svc:
        if not await svc.get_will_encrypt():
            await svc.change_password(old='', new=password)
            return ENCRYPTION_ENABLED
        for candidate in (password, *legacy):
            try:
                await svc.change_password(old=candidate, new=password)
            except Exception:
                continue
            return ENCRYPTION_CONFIRMED if candidate == password else ENCRYPTION_MIGRATED
        return ENCRYPTION_UNKNOWN
async def make_backup(lockdown, parent_dir: str | Path, *, progress: ProgressCb | None=None) -> Path:
    # irreducible cflow, using cdg fallback
    """Full backup using device encryption settings, at <parent_dir>/<UDID>/."""
    parent = Path(parent_dir)
    parent.mkdir(parents=True, exist_ok=True)
    svc = _service(lockdown)
    try:
        try:
            await svc.connect()
        except Exception as exc:
            raise BackupServiceStartError(f"{type(exc).__name__}: {str(exc) or 'không mở được mobilebackup2'}") from exc
        await svc.backup(full=True, backup_directory=str(parent), progress_callback=progress or (lambda _x: None))
    finally:
        await svc.close()
    udid = await lockdown.get_value(key='UniqueDeviceID')
    return parent / udid
async def restore_backup(lockdown, parent_dir: str | Path, *, system: bool=False, remove: bool=True, reboot: bool=True, copy: bool=True, settings: bool=True, password: str='', progress: ProgressCb | None=None) -> None:
    # irreducible cflow, using cdg fallback
    """Restore backup tại <parent_dir>/<UDID>/ với options (mặc định theo recipe injector)."""
    async with _service(lockdown) as svc:
        await svc.restore(backup_directory=str(parent_dir), system=system, remove=remove, reboot=reboot, copy=copy, settings=settings, password=password, progress_callback=progress or (lambda _x: None))
