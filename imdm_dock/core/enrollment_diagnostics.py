# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\enrollment_diagnostics.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Capture enrollment checkpoints over USB without changing device configuration.\n\nRun from app/: python diagnose_enrollment.py after-scan --note \"Erase button visible\"\nUses existing pairing only. Does not activate, restore, enroll, erase, or set flags.\n"""
from __future__ import annotations
import argparse
import asyncio
import base64
import json
import re
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from imdm_dock.core import device as dev
DEVICE_KEYS = ('UniqueDeviceID', 'SerialNumber', 'ProductType', 'ProductVersion', 'BuildVersion', 'DeviceName', 'ActivationState', 'ActivationStateAcknowledged', 'IsSupervised', 'PasswordProtected')
async def read_result(operation, timeout):
    try:
        return {'status': 'ok', 'value': await asyncio.wait_for(operation(), timeout)}
    except Exception as exc:
        return {'status': 'error', 'type': type(exc).__name__, 'message': str(exc)}
async def read_config(lockdown, request, factory):
    if factory is None:
        from pymobiledevice3.services.mobile_config import MobileConfigService
        factory = MobileConfigService
    async with factory(lockdown) as service:
        return await getattr(service, request)()
async def collect_snapshot(label, *, note='', udid=None, timeout=10, list_devices=dev.list_devices, connect=dev.connect_existing, config_factory=None):
    # irreducible cflow, using cdg fallback
    try:
        library_version = version('pymobiledevice3')
    except PackageNotFoundError:
        library_version = None
    snapshot = {'schema_version': 1, 'started_at': datetime.now(timezone.utc).isoformat(), 'label': label, 'note': note, 'pymobiledevice3_version': library_version, 'requested_udid': udid, 'readings': {}}
    lockdown = None
    try:
        devices = await asyncio.wait_for(list_devices(), timeout)
        usb = [d for d in devices if dev.is_usb_connection(d.connection_type)]
        candidates = [d for d in usb if udid is None or d.serial == udid]
        if len(candidates) != 1:
            raise ValueError('Cần đúng một iPhone USB phù hợp; rút máy khác hoặc chọn --udid.')
        else:
            snapshot['selected_udid'] = candidates[0].serial
            lockdown = await asyncio.wait_for(connect(candidates[0].serial), timeout)
            for key in DEVICE_KEYS:
                snapshot['readings'][key] = await read_result(lambda key=key: lockdown.get_value(key=key), timeout)
            for name, request in [('cloud_configuration', 'get_cloud_configuration'), ('profiles', 'get_profile_list')]:
                snapshot['readings'][name] = await read_result(lambda request=request: read_config(lockdown, request, config_factory), timeout)
    except Exception as exc:
        snapshot['connection_error'] = {'type': type(exc).__name__, 'message': str(exc)}
    else:
        pass
    finally:
        if lockdown is not None:
            snapshot['connection_close'] = await read_result(lockdown.close, timeout)
        snapshot['finished_at'] = datetime.now(timezone.utc).isoformat()
    return snapshot
def json_value(value):
    if isinstance(value, bytes):
        return {'encoding': 'base64', 'data': base64.b64encode(value).decode('ascii')}
    else:
        if isinstance(value, datetime):
            return value.isoformat()
        else:
            raise TypeError(f'Unsupported snapshot value: {type(value).__name__}')
def save_snapshot(snapshot, path):
    content = json.dumps(snapshot, ensure_ascii=False, indent=2, default=json_value) + '\n'
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as stream:
        stream.write(content)
def main():
    # irreducible cflow, using cdg fallback
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('label', help='Mốc: after-scan, after-continue, normal-before-register…')
    parser.add_argument('--note', default='', help='Màn hình hiện tại và trạng thái gán server/ADE')
    parser.add_argument('--udid', help='Chọn đúng máy nếu cắm nhiều iPhone')
    parser.add_argument('--out', type=Path, help='File JSON mới; không ghi đè file cũ')
    parser.add_argument('--timeout', type=float, default=10, help='Timeout mỗi lần đọc, giây')
    args = parser.parse_args()
    if not 0 < args.timeout <= 60:
            parser.error('--timeout phải > 0 và <= 60 giây')
    label = re.sub('[^a-zA-Z0-9_-]', '_', args.label)[:80] or 'checkpoint'
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path = args.out or Path('enrollment-diagnostics') / f'{stamp}-{label}.json'
    if path.exists():
        parser.error(f'File đã tồn tại: {path}')
    snapshot = asyncio.run(collect_snapshot(args.label, note=args.note, udid=args.udid, timeout=args.timeout))
    save_snapshot(snapshot, path)
    errors = [k for k, v in snapshot['readings'].items() if v['status'] == 'error']
    print(f'Đã lưu snapshot: {path.resolve()}')
    if 'connection_error' in snapshot:
        print(f"Không kết nối được: {snapshot['connection_error']}")
        return 2
    else:
        if errors:
            print('Một số mục không đọc được (đã ghi nguyên lỗi): ' + ', '.join(errors))
            return 1
        else:
            print('Đã đọc các mục; kết quả này KHÔNG tự kết luận enrollment thành công.')
            return 0
if __name__ == '__main__':
    raise SystemExit(main())
