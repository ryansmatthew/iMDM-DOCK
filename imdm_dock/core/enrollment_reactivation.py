# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\enrollment_reactivation.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

# irreducible cflow, using cdg fallback
"""Lab experiment after Configurator scan: deactivate, verify Unactivated, shut down.\n\nActivation/enrollment then happens on the iPhone in Setup Assistant. No erase,\ntemplate restore, profile installation, or automatic activation is performed here.\nOmit --from-run to run independently without creating or validating a B0 backup.\n\nLAB ONLY. The desktop app does NOT reboot a deactivated device: on iOS 27 that lets the\nre-activation land in the middle of Setup Assistant, which then quits on the\nactivation-state change and drops the device to Home (\"Activation (session) requested by\nunknown\" 10:57:25.336 → \"Terminating due to activation state change...\" 10:57:25.734, and\nagain at 13:06:43/13:06:44 on 2026-09-24). EnrollmentSession.reenroll instead deactivates,\nre-activates over the cable itself, confirms Activated, and only then restarts.\n"""
from __future__ import annotations
import argparse
import asyncio
import json
import re
import sys
import traceback
from pathlib import Path
if True:
            if __name__ == '__main__' and (not (3, 10) <= sys.version_info[:2] < (3, 13)):
                raise SystemExit('Cần Python 3.10–3.12. Chạy: uv sync --python 3.12 --locked')
            from imdm_dock.core.enrollment_diagnostics import collect_snapshot, save_snapshot
            from imdm_dock.core import device as dev
            from imdm_dock.core.runtime import create_run_directory
            from imdm_dock.core.workflow import JsonlRunLogger
            from imdm_dock.core.enrollment_prepare import TEST_SERVER, require_supported_python, validate_backup, validate_baseline
            class DeviceMismatch(RuntimeError):
                pass
            class ActivationRefused(RuntimeError):
                """Apple trả trang BuddyML thay cho bản ghi kích hoạt (\"Device is iCloud locked\")."""
            ICLOUD_LOCKED_HINT = 'Kích hoạt lại chưa thành công. Tháo SIM ra, vào Cài đặt → Cài đặt chung → Chuyển hoặc đặt lại iPhone → Đặt lại → Đặt lại cài đặt mạng, rồi thử lại.'
            def check_original_run(path, udid):
                """Require the successful template run and its original encrypted B0."""
                metadata = json.loads((path / 'lab.json').read_text(encoding='utf-8'))
                result = json.loads((path / 'lab-result.json').read_text(encoding='utf-8'))
                if metadata.get('udid') != udid or metadata.get('test_server') != TEST_SERVER:
                    raise ValueError('Lượt lab gốc không khớp UDID/môi trường test.')
                else:
                    if metadata.get('mode') != 'lab-setup-assistant' or result.get('status') != 'awaiting_manual_setup_check' or result.get('restore_return_code') != 0:
                        raise ValueError('Cần lượt lab đã restore template thành công.')
                    else:
                        return validate_backup(path / 'B0' / udid, udid, 'imdm')
            async def activation_state(lockdown):
                from pymobiledevice3.services.mobile_activation import MobileActivationService
                return await MobileActivationService(lockdown).state()
            async def deactivate(lockdown):
                from pymobiledevice3.services.mobile_activation import MobileActivationService
                response = await MobileActivationService(lockdown).deactivate()
                if isinstance(response, dict) and response.get('Error'):
                        raise RuntimeError(f"Deactivate bị từ chối: {response['Error']}")
            async def activate_device(lockdown):
                """Kích hoạt lại máy qua cáp, ngay trước khi restart.\n\n    Máy chỉ hỏi DEP khi bản ghi activation lưu trên máy có cờ cloud-config\n    (`Fetched activation record: DeviceConfigurationFlags = 9`). Cờ đó CHỈ do một lần\n    activation ghi ra — restart không ghi, và bản restore \"Chuẩn bị\" cũng không ghi\n    (đo 24/09: hai lượt restore lúc 16:06:38 và 16:20:08 mà 16:22:43 vẫn `flags = 0`,\n    nên Setup không hỏi DEP lần nào và máy về Home). Vì thế bước đăng ký phải tự\n    activate lại, và phải làm TRƯỚC khi reboot — để activation không rơi vào giữa\n    Setup Assistant (thứ đã giết hai lượt 10:57 và 13:06).\n\n    `skip_apple_id_query=True` là bắt buộc: mặc định pymobiledevice3 sẽ bật prompt\n    inquirer3 hỏi Apple ID và treo cứng bản GUI. Máy dính Activation Lock sẽ ném\n    MobileActivationException — báo lỗi ra cho người dùng, KHÔNG tìm cách đi vòng.\n\n    Chuỗi \"Device is iCloud locked\" của pymobiledevice3 thực ra gắn cho MỌI trang\n    BuddyML Apple trả về, kể cả trang lỗi tạm thời; ngoài thực địa, tháo SIM rồi\n    đặt lại cài đặt mạng là cách thợ đã dùng được. Chỉ đổi lời hướng dẫn — không\n    trả lời hay vòng qua bất kỳ thử thách Activation Lock nào.\n    """
                from pymobiledevice3.exceptions import MobileActivationException
                from pymobiledevice3.services.mobile_activation import MobileActivationService
                try:
                    await MobileActivationService(lockdown).activate(skip_apple_id_query=True)
                except MobileActivationException as exc:
                    if 'iCloud locked' not in str(exc):
                        raise
                    else:
                        raise ActivationRefused(ICLOUD_LOCKED_HINT) from exc
            async def restart(lockdown):
                from pymobiledevice3.services.diagnostics import DiagnosticsService
                async with DiagnosticsService(lockdown) as service:
                    await service.restart()
            async def shutdown(lockdown):
                """Tắt máy (không reboot) qua mobile_diagnostics_relay.\n\n    Dùng cho bước sau deactivate thay cho `restart`: trên iOS 27, lệnh Restart USB\n    ngay sau deactivate làm shutdown treo (routined quay vòng nối aonsensed, vfs\n    shutdown không xong) → watchdog panic → reboot cứng → máy lên Setup, nhập\n    Wi-Fi rồi rơi về Home (panic-full-2026-09-24-110141). Tắt máy bằng thanh\n    trượt rồi bấm nguồn mở lại thì Remote Management hiện bình thường (2 lượt).\n    Shutdown mô phỏng đường đó; operator chỉ cần bấm nút nguồn để mở máy.\n    """
                from pymobiledevice3.services.diagnostics import DiagnosticsService
                async with DiagnosticsService(lockdown) as service:
                    await service.shutdown()
            class ReactivationTrial:
                def __init__(self, *, connect=dev.connect_existing, list_devices=dev.list_devices, snapshot=collect_snapshot, check_backup=check_original_run, read_state=activation_state, deactivate_device=deactivate, restart_device=shutdown, sleep=asyncio.sleep, timeout=15):
                    self.connect = connect
                    self.list_devices = list_devices
                    self.snapshot = snapshot
                    self.check_backup = check_backup
                    self.read_state = read_state
                    self.deactivate_device = deactivate_device
                    self.restart_device = restart_device
                    self.sleep = sleep
                    self.timeout = timeout
                async def with_device(self, udid, operation, *, timeout=None):
                    # irreducible cflow, using cdg fallback
                    from pymobiledevice3.exceptions import GetProhibitedError
                    limit = self.timeout if timeout is None else timeout
                    lockdown = await asyncio.wait_for(self.connect(udid), self.timeout)
                    try:
                        try:
                            actual = await asyncio.wait_for(lockdown.get_value(key='UniqueDeviceID'), self.timeout)
                        except GetProhibitedError:
                            actual = udid
                        if actual != udid:
                            raise DeviceMismatch('UDID kết nối không khớp máy lab; đã dừng.')
                        return await asyncio.wait_for(operation(lockdown), limit)
                    finally:
                        await asyncio.wait_for(lockdown.close(), self.timeout)
                async def run(self, udid, original_run, run_dir, *, ade_status='unverified', note='', on_event=None):
                    # irreducible cflow, using cdg fallback
                    run_dir.mkdir(parents=True, exist_ok=False)
                    logger = JsonlRunLogger(run_dir / 'run.jsonl')
                    result = {'status': 'failed', 'backup_validated': False, 'deactivation_requested': False, 'deactivation_confirmed': False, 'restart_requested': False, 'restart_acknowledged': False, 'enrollment_verified': False, 'data_preservation_verified': False}
                    phase = 'preflight'
                    def log(message, **detail):
                        if on_event is not None:
                            on_event(phase, message)
                        else:
                            print(f'[{phase}] {message}', flush=True)
                        logger.write(phase, {'message': message, **detail})
                    async def snapshot(label):
                        captured = await self.snapshot(label, udid=udid, note=f'{note}; ADE={ade_status}; server={TEST_SERVER}')
                        save_snapshot(captured, run_dir / f'{label}.json')
                        return captured
                    try:
                        save_snapshot({'mode': 'lab-deactivate-restart', 'udid': udid, 'test_server': TEST_SERVER, 'original_run': str(original_run.resolve()) if original_run is not None else None, 'ade_assignment_operator_report': ade_status, 'note': note, 'python_version': sys.version}, run_dir / 'lab.json')
                        if original_run is not None:
                            log('Đang kiểm tra lượt gốc và B0; chưa thay đổi thiết bị.')
                            backup = await asyncio.to_thread(self.check_backup, original_run, udid)
                            result['backup_validated'] = True
                            logger.write('backup_validated', backup)
                        else:
                            log('Chạy độc lập; không tạo hoặc kiểm tra backup B0. Đang kiểm tra thiết bị…')
                            logger.write('backup_validation_skipped', {'reason': 'no_original_run'})
                        devices = await asyncio.wait_for(self.list_devices(), self.timeout)
                        usb = [d for d in devices if dev.is_usb_connection(d.connection_type)]
                        if len(usb) != 1 or usb[0].serial != udid:
                            raise DeviceMismatch('Cần cắm đúng một iPhone USB với UDID đã chọn.')
                        before = await snapshot('L3b-before-deactivate')
                        initial = await self.with_device(udid, self.read_state)
                        result['initial_activation_state'] = initial
                        log(f'Activation ban đầu: {initial}.')
                        if before.get('selected_udid') != udid or before.get('connection_error'):
                            raise DeviceMismatch('Không chụp được snapshot đúng máy trước thao tác.')
                        if initial not in {'Activated', 'Unactivated'}:
                            raise ValueError(f'Trạng thái activation chưa hỗ trợ: {initial!r}')
                        if initial == 'Activated':
                            validate_baseline(before, udid)
                            phase = 'deactivate'
                            log('Gửi deactivate; sau đó kiểm tra trạng thái trước khi reboot.')
                            result['deactivation_requested'] = True
                            try:
                                await self.with_device(udid, self.deactivate_device)
                            except DeviceMismatch:
                                raise
                            except Exception as exc:
                                log('Chưa nhận được kết quả deactivate; sẽ đọc lại trạng thái.', error_type=type(exc).__name__, error=str(exc), traceback=traceback.format_exc())
                        phase = 'verify_activation'
                        for attempt in range(1, 7):
                            try:
                                state = await self.with_device(udid, self.read_state)
                                log(f'Lần {attempt}/6: ActivationState={state}.')
                                if state == 'Unactivated':
                                    result['deactivation_confirmed'] = True
                                    break
                            except DeviceMismatch:
                                raise
                            except Exception as exc:
                                log(f'Lần {attempt}/6: chưa đọc được activation.', error_type=type(exc).__name__, error=str(exc))
                            if attempt < 6:
                                await self.sleep(2)
                        if not result['deactivation_confirmed']:
                            raise RuntimeError('Chưa xác nhận được Unactivated; không gửi reboot.')
                        await snapshot('L4-unactivated-before-restart')
                        phase = 'restart'
                        async def restart_if_still_unactivated(lockdown):
                            if await self.read_state(lockdown) != 'Unactivated':
                                raise RuntimeError('Activation đã đổi lại trước reboot; dừng thử nghiệm.')
                            result['restart_requested'] = True
                            log('Đã xác nhận Unactivated; gửi lệnh tắt máy.')
                            await self.restart_device(lockdown)
                            result['restart_acknowledged'] = True
                        await self.with_device(udid, restart_if_still_unactivated)
                        result['status'] = 'awaiting_on_device_activation'
                        log('iPhone đang tắt. Chờ màn hình tối hẳn, RÚT CÁP USB, rồi bấm giữ nút nguồn để mở máy; nhập Wi-Fi trong màn thiết lập để đăng ký.')
                    except Exception as exc:
                        if result['restart_acknowledged']:
                            result['status'] = 'awaiting_on_device_activation'
                        elif result['restart_requested']:
                            result['status'] = 'restart_unconfirmed'
                        result['error'] = {'phase': phase, 'type': type(exc).__name__, 'message': str(exc) or repr(exc)}
                        log(f'{type(exc).__name__}: {str(exc) or repr(exc)}', traceback=traceback.format_exc())
                    finally:
                        save_snapshot(result, run_dir / 'lab-result.json')
                    return result
            def main():
                require_supported_python()
                parser = argparse.ArgumentParser(description=__doc__)
                parser.add_argument('--udid', required=True)
                parser.add_argument('--from-run', type=Path, help='Lượt lab gốc để kiểm tra B0; bỏ qua để chạy độc lập')
                parser.add_argument('--ade-status', choices=('unverified', 'assigned'), default='unverified', help='Thông tin do người thử xác nhận; script không gọi backend')
                parser.add_argument('--note', default='')
                args = parser.parse_args()
                if not re.fullmatch('[0-9A-Fa-f-]{16,64}', args.udid):
                    parser.error('UDID không hợp lệ')
                if args.from_run is not None and (not args.from_run.is_dir()):
                        parser.error('Không tìm thấy thư mục --from-run')
                root = (args.from_run if args.from_run is not None else Path('lab-runs')) / 'reactivation'
                parent = create_run_directory(args.udid[(-6):], root=root)
                run_dir = parent / 'trial'
                print(f'Log thử activation: {run_dir}', flush=True)
                result = asyncio.run(ReactivationTrial().run(args.udid, args.from_run, run_dir, ade_status=args.ade_status, note=args.note))
                print(json.dumps(result, ensure_ascii=False, indent=2))
                print(f'Giữ log: {run_dir}')
                if result['status'] == 'awaiting_on_device_activation':
                    print('Chụp L5 trước Wi-Fi nếu được; L6 sau truy xuất cấu hình; L7 sau đăng ký. Không bấm xoá.')
                    return 0
                else:
                    print('Dừng tại màn hình hiện tại và gửi run.jsonl + lab-result.json; không tự chạy lại template.')
                    return 1
            if __name__ == '__main__':
                raise SystemExit(main())
