# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\enrollment_prepare.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""USB-only lab entry point: baseline, encrypted backup, then Setup Assistant template.\n\nRun from app/: python lab_enrollment.py --udid DEVICE_UDID\nDoes not call iMDM/ABM. Enrollment and data preservation require manual verification.\n"""
from __future__ import annotations
import argparse
import asyncio
import json
import plistlib
import re
import sys
import traceback
from importlib.metadata import version
from pathlib import Path
def require_supported_python(version_info=None):
    current = version_info or sys.version_info
    if not (3, 10) <= tuple(current[:2]) < (3, 13):
        raise SystemExit(f'Lab cần Python 3.10–3.12; đang chạy {current[0]}.{current[1]}. Tạo môi trường mới: python3.12 -m venv .venv-lab312; ./.venv-lab312/bin/python -m pip install -e .')
if __name__ == '__main__':
    require_supported_python()
from imdm_dock.core.enrollment_diagnostics import collect_snapshot, save_snapshot
from imdm_dock.core import backup as bk
from imdm_dock.core import device as dev
from imdm_dock.core.backup_crypto import EncryptedBackup
from imdm_dock.core.models import ErrorCode, ResultStatus, UnmanageOptions, WorkflowError, WorkflowStage
from imdm_dock.core.runtime import DEFAULT_TEMPLATE, create_run_directory, resolve_idevicebackup2
from imdm_dock.core.workflow import UnmanageWorkflow
TEST_SERVER = 'https://dev.imdm.vn'
TEST_WALLET_ENDPOINT = TEST_SERVER + '/api/v1/credits/wallet'
TEMPLATE_VARIANTS = ('unlock', 'empty-cloud', 'pending-setup', 'preserve-migration', 'enroll-only', 'enroll-file-only', 'enroll-base', 'setup-only-control')
GENERATED_VARIANTS = ('enroll-base', 'setup-only-control')
def validate_baseline(snapshot, udid):
    """Require readable evidence of an activated, unmanaged lab baseline."""
    if snapshot.get('connection_error') or snapshot.get('selected_udid') != udid:
        raise ValueError('Không đọc được đúng máy lab; kiểm tra USB và Trust.')
    else:
        readings = snapshot['readings']
        def value(key):
            result = readings.get(key, {})
            if result.get('status') != 'ok':
                raise ValueError(f'Không đọc được {key}; chưa đủ điều kiện chạy lab.')
            else:
                return result.get('value')
        if value('UniqueDeviceID') != udid or value('ActivationState') != 'Activated':
            raise ValueError('Cần máy đúng UDID, đã activate và thiết lập tới màn hình chính. Bấm “Kiểm tra lại” ở thanh bên trái rồi thử lại.')
        else:
            profiles = value('profiles')
            if not isinstance(profiles, dict) or profiles.get('Status') != 'Acknowledged':
                raise ValueError('Không xác minh được danh sách profile.')
            else:
                if profiles.get('ProfileMetadata') != {} or profiles.get('OrderedIdentifiers') != []:
                    raise ValueError('Máy đã có profile, vui lòng vào Cài đặt → Cài đặt chung → VPN & Quản lý thiết bị và xoá các profile hiện có, kể cả profile của app VPN/DNS.')
                else:
                    cloud = value('cloud_configuration')
                    if cloud is not None and (not isinstance(cloud, dict)):
                        raise ValueError('Cloud configuration không đúng định dạng.')
                    else:
                        cloud = cloud or {}
                        source = cloud.get('ConfigurationSource', 0)
                        server = cloud.get('ConfigurationURL') or cloud.get('CloudConfigurationURL') or cloud.get('OrganizationName')
                        leftover_setup_config = source == 2 and (not server) and (cloud.get('IsMDMUnremovable') is not True)
                        if cloud.get('IsSupervised') is True or server or (source != 0 and (not leftover_setup_config)) or (readings.get('IsSupervised', {}).get('value') is True):
                            raise ValueError(f'Máy đã có cấu hình MDM (ConfigurationSource={source}), vui lòng kiểm tra lại.')
def validate_backup(root, udid, password):
    """Check finished backup identity, decryptable manifest and regular-file presence.\n\n    This is not a full recovery test or a guarantee every app\'s data is backed up.\n    """
    root = Path(root)
    info = plistlib.loads((root / 'Info.plist').read_bytes())
    manifest = plistlib.loads((root / 'Manifest.plist').read_bytes())
    status = plistlib.loads((root / 'Status.plist').read_bytes())
    if info.get('Target Identifier') != udid:
        raise ValueError('Backup không thuộc UDID đang thử.')
    else:
        if manifest.get('IsEncrypted') is not True:
            raise ValueError('Backup chưa được mã hoá.')
        else:
            if status.get('SnapshotState') != 'finished':
                raise ValueError('Backup chưa hoàn tất.')
            else:
                count = 0
                with EncryptedBackup(root, password) as backup:
                    for file_id, _domain, _relative, flags in backup.iter_files():
                        if flags != 1:
                            continue
                        else:
                            if not re.fullmatch('[0-9a-fA-F]{40}', file_id):
                                raise ValueError('Manifest có file ID không hợp lệ.')
                            else:
                                if not (root / file_id[:2] / file_id).is_file():
                                    raise ValueError(f'Backup thiếu file: {file_id}')
                                else:
                                    count += 1
                if not count:
                    raise ValueError('Backup không chứa file dữ liệu.')
                else:
                    return {'path': str(root.resolve()), 'regular_files_present': count, 'manifest_decrypted': True, 'full_recovery_tested': False}
class LabWorkflow(UnmanageWorkflow):
    """Keep lab policy separate while sharing template restore and transport retries."""
    snapshot_label = 'L0-home-before-template'
    snapshot_note = 'dữ liệu mẫu tại Home'
    def __init__(self, *, snapshot=collect_snapshot, make_backup=bk.make_backup, validate=validate_backup, template_variant='unlock', create_backup=True, preserve_settings=False, **kwargs):
        if template_variant not in TEMPLATE_VARIANTS:
            raise ValueError('Template variant không hợp lệ')
        else:
            self.template_variant = template_variant
            self.create_backup = create_backup
            kwargs.setdefault('connect_existing', dev.connect_existing)
            kwargs['connect'] = kwargs['connect_existing']
            super().__init__(**kwargs)
            if preserve_settings and self.platform == 'win32':
                raise ValueError('Thử giữ settings khi enroll chỉ hỗ trợ idevicebackup2 trên Mac/Linux')
            else:
                if template_variant == 'setup-only-control' and self.platform == 'win32':
                    raise ValueError('Setup control hiện dùng idevicebackup2 trên Mac/Linux để giữ cùng restore options')
                else:
                    self.preserve_settings = preserve_settings
                    self.snapshot = snapshot
                    self.make_backup = make_backup
                    self.validate = validate
    async def _validate_template_source(self, options):
        if self.template_variant in GENERATED_VARIANTS:
            if not isinstance(options.password, str) or not options.password:
                raise WorkflowError(ErrorCode.TEMPLATE_INVALID, 'Base Enroll cần mật khẩu backup')
            else:
                return None
        else:
            await super()._validate_template_source(options)
    async def _preflight(self, options):
        if self.platform != 'win32' and resolve_idevicebackup2(options.idevicebackup2_path) is None:
            raise WorkflowError(ErrorCode.RESTORE_TOOL_MISSING, 'Cần idevicebackup2 trong PATH trước khi chạy lab.')
        else:
            identity = await super()._preflight(options)
            if self.template_variant in GENERATED_VARIANTS:
                from .backup_base import validate_identity
                try:
                    validate_identity(identity)
                except ValueError as exc:
                    raise WorkflowError(ErrorCode.TEMPLATE_INVALID, str(exc)) from exc
            snapshot = await self.snapshot(self.snapshot_label, udid=options.udid, note=f'Lab server: {TEST_SERVER}; {self.snapshot_note}')
            save_snapshot(snapshot, options.run_dir / f'{self.snapshot_label}.json')
            self.validate_initial_snapshot(snapshot, options.udid)
            return identity
    def validate_initial_snapshot(self, snapshot, udid):
        validate_baseline(snapshot, udid)
    def _prepare_template(self, options, identity, apply_path):
        if self.template_variant in GENERATED_VARIANTS:
            from .backup_base import build_enrollment_base
            build = build_enrollment_base
            if self.template_variant == 'setup-only-control':
                from .setup_control import build_setup_control
                build = build_setup_control
            if apply_path.exists():
                raise WorkflowError(ErrorCode.INTERNAL_ERROR, 'Thư mục APPLY đã tồn tại.')
            else:
                try:
                    report = build(apply_path / str(identity['UniqueDeviceID']), identity, options.password)
                except Exception as exc:
                    raise WorkflowError(ErrorCode.TEMPLATE_INVALID, f'Không tạo được base Enroll; chưa restore: {exc}') from exc
                save_snapshot(report, options.run_dir / 'enrollment-template.json')
        else:
            super()._prepare_template(options, identity, apply_path)
            if self.template_variant != 'unlock':
                from imdm_dock.core.enrollment_template import prepare_empty_cloud, prepare_pending_setup, prepare_preserve_migration, prepare_enroll_only, prepare_enroll_file_only
                try:
                    prepare = {'empty-cloud': prepare_empty_cloud, 'pending-setup': prepare_pending_setup, 'preserve-migration': prepare_preserve_migration, 'enroll-only': prepare_enroll_only, 'enroll-file-only': prepare_enroll_file_only}[self.template_variant]
                    report = prepare(apply_path / str(identity['UniqueDeviceID']), options.password)
                except Exception as exc:
                    raise WorkflowError(ErrorCode.TEMPLATE_INVALID, f'Không chuẩn bị được {self.template_variant}; chưa restore: {exc}') from exc
                save_snapshot(report, options.run_dir / 'enrollment-template.json')
    async def _run_restore_subprocess(self, executable, udid, apply_path, password, on_output):
        return await super()._run_restore_subprocess(executable, udid, apply_path, password, on_output, preserve_settings=self.preserve_settings)
    async def _wait_backup_service_free(self, options, emit):
        if not await super()._wait_backup_service_free(options, emit):
            raise WorkflowError(ErrorCode.ENCRYPTION_FAILED, 'Mobilebackup2 chưa sẵn sàng; dừng lab trước restore.')
        else:
            return True
    async def _normalise_encryption(self, options, emit, logger):
        state = await super()._normalise_encryption(options, emit, logger)
        if state == bk.ENCRYPTION_UNKNOWN:
            raise WorkflowError(ErrorCode.ENCRYPTION_FAILED, 'Chưa xác nhận được mật khẩu backup; dừng lab trước restore.')
        else:
            if not self.create_backup:
                logger.write('lab_backup_skipped', {'reason': 'desktop_fast_enrollment'})
                return state
            else:
                await emit(WorkflowStage.BACKUP, None, 'Đang tạo full backup B0; giữ cáp và máy mở khoá…')
                parent = options.run_dir / 'B0'
                parent.mkdir()
                try:
                    root = await self._backup_with_start_retry(options, parent, emit, logger)
                    report = await asyncio.to_thread(self.validate, root, options.udid, options.password)
                except WorkflowError:
                    raise
                except Exception as exc:
                    logger.write('lab_backup_failed', {'type': type(exc).__name__, 'message': str(exc), 'traceback': traceback.format_exc()})
                    raise WorkflowError(ErrorCode.BACKUP_FAILED, f"B0 chưa hoàn tất hoặc chưa kiểm tra được ({type(exc).__name__}: {str(exc) or 'không có thông báo chi tiết'}). Chưa áp template. Giữ máy mở khoá, kiểm tra cáp; xem lab_backup_failed trong run.jsonl.") from exc
                logger.write('lab_backup_validated', report)
                await emit(WorkflowStage.BACKUP, 60, 'B0 hoàn tất, đã mở manifest và kiểm tra file backup.')
                return state
    async def _backup_with_start_retry(self, options, parent, emit, logger):
        for attempt in range(1, 4):
            lockdown = await self.connect_existing(options.udid)
            try:
                if await lockdown.get_value(key='UniqueDeviceID') != options.udid:
                    raise WorkflowError(ErrorCode.DEVICE_CHANGED, 'UDID thay đổi trước backup.')
                return await self.make_backup(lockdown, parent)
            except bk.BackupServiceStartError as exc:
                cause = exc.__cause__
                retryable = isinstance(cause, (ConnectionError, TimeoutError)) or type(cause).__name__ in {'IncompleteReadError', 'MuxError', 'ConnectionTerminatedError'}
                logger.write('lab_backup_start_failed', {'attempt': attempt, 'retryable': retryable, 'type': type(cause).__name__, 'message': str(exc), 'traceback': traceback.format_exc()})
                if not retryable or attempt == 3:
                    raise
            finally:
                await self._close_lockdown(lockdown)
            await emit(WorkflowStage.BACKUP, None, f'Chưa mở được kết nối backup (lần {attempt}/3); chờ 10 giây rồi thử lại…', 'warning')
            await self.sleep(10)
    async def _wait_and_verify(self, options, emit):
        await emit(WorkflowStage.VERIFY, None, 'Lab: giữ nguyên màn hình sau reboot để lấy log migration trước quét/reenroll.' if self.preserve_settings or self.template_variant in GENERATED_VARIANTS else 'Lab: chờ kiểm tra Setup Assistant trên máy và chụp L1; chưa kết luận enrollment.')
async def run_lab(args):
    require_supported_python()
    variant = getattr(args, 'template_variant', 'unlock')
    create_backup = not getattr(args, 'skip_backup', False)
    preserve_settings = getattr(args, 'preserve_settings', False)
    workflow = LabWorkflow(template_variant=variant, create_backup=create_backup, preserve_settings=preserve_settings)
    run_dir = create_run_directory(args.udid[(-6):], root=args.runs_root)
    print(f"Lab: {TEST_SERVER}\nLog{(' + B0' if create_backup else ' (không tạo B0)')}: {run_dir}", flush=True)
    print(f'Template variant: {variant}', flush=True)
    base_revision = {}
    if variant in GENERATED_VARIANTS:
        from .backup_base import BASE_VERSION
        base_revision = {'base_version': BASE_VERSION}
        if variant == 'setup-only-control':
            from .setup_control import CONTROL_VERSION
            base_revision['control_version'] = CONTROL_VERSION
            print(f'Setup control v{CONTROL_VERSION}: 0 payload, không có mục thư mục đích; thử tác động của restore, chưa xác minh migration/enrollment.', flush=True)
        else:
            print(f'Base Enroll v{BASE_VERSION} sinh mới bằng code; chưa kiểm chứng restore/migration trên iPhone.', flush=True)
    if preserve_settings:
        print('Restore: thử giữ settings hiện tại của máy; lấy log sau reboot trước quét.', flush=True)
    save_snapshot({'mode': 'lab-setup-assistant', 'udid': args.udid, 'test_server': TEST_SERVER, 'wallet_endpoint': TEST_WALLET_ENDPOINT, 'python_version': sys.version, 'python_executable': sys.executable, 'pymobiledevice3_version': version('pymobiledevice3'), 'backend_requests': False, 'template_variant': variant, 'create_backup': create_backup, 'preserve_settings_requested': preserve_settings, 'note': args.note, **base_revision}, run_dir / 'lab.json')
    template = run_dir / 'generated-enroll-base' if variant in GENERATED_VARIANTS else DEFAULT_TEMPLATE
    options = UnmanageOptions(udid=args.udid, run_dir=run_dir, template=template, idevicebackup2_path=args.idevicebackup2)
    def on_event(event):
        print(f'[{event.stage.value}] {event.message}', flush=True)
    result = await workflow.run(options, on_event=on_event)
    restored = result.status == ResultStatus.INCONCLUSIVE and result.error_code == ErrorCode.VERIFY_FAILED and (result.restore_return_code == 0)
    summary = {'status': 'awaiting_manual_setup_check' if restored else 'failed', 'template_variant': variant, 'preserve_settings_requested': preserve_settings, 'restore_return_code': result.restore_return_code, 'workflow_status': result.status.value, 'workflow_error': result.error_code.value if result.error_code else None, 'enrollment_verified': False, 'data_preservation_verified': False, **base_revision}
    save_snapshot(summary, run_dir / 'lab-result.json')
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if restored:
        guide = {'enroll-only': 'docs/TEST-enrollment-only.md', 'enroll-file-only': 'docs/TEST-enrollment-file-only.md', 'enroll-base': 'docs/TEST-enrollment-base.md', 'setup-only-control': 'docs/TEST-setup-only-control.md'}.get(variant, 'docs/TEST-lab-enrollment.md')
        if variant == 'setup-only-control':
            print(f'Giữ nguyên màn hình sau reboot; lấy snapshot, syslog và MCMeta trước quét/reenroll. Đây là phép đo tác động của restore. Xem {guide}.')
        else:
            if preserve_settings:
                print('Giữ nguyên màn hình sau reboot; lấy log migration trước quét hoặc reenroll. Xem docs/TEST-enrollment-preserve-settings.md.')
            else:
                if variant in {'enroll-file-only', 'enroll-base'}:
                    print(f'Chờ reboot xong; giữ ở màn hình hiện tại để lấy log migration trước quét. Xem {guide}.')
                else:
                    print(f'Chờ iPhone lên Setup Assistant; chụp L1 trước quét. Xem {guide}.')
    return 0 if restored else 1
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--udid', required=True, help='UDID máy lab; chỉ cắm một iPhone')
    parser.add_argument('--runs-root', type=Path, default=Path('lab-runs'))
    parser.add_argument('--idevicebackup2', type=Path)
    parser.add_argument('--note', default='', help='Dữ liệu mẫu, iOS, trạng thái ABM ban đầu')
    parser.add_argument('--template-variant', choices=TEMPLATE_VARIANTS, default='unlock', help='enroll-base: tự tạo backup mã hóa mới, không dùng ios17plus; setup-only-control: đối chứng restore với 0 payload/thư mục đích; enroll-file-only: chỉ cloud rỗng, không có mục thư mục; enroll-only: cloud rỗng và thư mục cha; preserve-migration: empty-cloud, bỏ MCMeta của template; pending-setup: thử hai cờ hoàn tất Setup=false')
    parser.add_argument('--skip-backup', action='store_true', help='Chạy thẳng template, không tạo B0')
    parser.add_argument('--preserve-settings', action='store_true', help='Thử giữ settings hiện tại khi restore bằng idevicebackup2 (Mac/Linux); không xác nhận giữ migration hoặc lên Setup')
    args = parser.parse_args()
    if not re.fullmatch('[0-9A-Fa-f-]{16,64}', args.udid):
        parser.error('--udid không đúng định dạng UDID iPhone')
    if args.preserve_settings and sys.platform == 'win32':
            parser.error('--preserve-settings hiện chỉ hỗ trợ idevicebackup2 trên Mac/Linux')
    if args.template_variant == 'setup-only-control' and sys.platform == 'win32':
            parser.error('setup-only-control hiện chỉ thử bằng idevicebackup2 trên Mac/Linux')
    return asyncio.run(run_lab(args))
if __name__ == '__main__':
    raise SystemExit(main())
