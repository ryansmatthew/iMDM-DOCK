# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\enrollment_metadata_trial.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Host-only Option A experiment: empty cloud plus this device\'s MCMeta bytes.\n\nThis reconstructs part of ConfigurationProfiles; it does NOT establish that\nrestored migration markers describe a consistent destination state. Never infer\ndevice migration, enrollment, or data preservation from host validation. Source\nidentity is collector provenance, not a cryptographic device attestation. The\noperator must verify that the saved capture is still the current baseline.\n"""
from __future__ import annotations
import hashlib
import json
import os
import plistlib
import re
import shutil
import stat
import struct
import tarfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from Crypto.Cipher import AES
from . import backup_base as base
from .backup_crypto import EncryptedBackup, _encrypt_file, _mbfile_data
VARIANT = 'enroll-metadata-trial'
TRIAL_VERSION = 2
PUBLIC_INFO_PATH = 'Library/ConfigurationProfiles/PublicInfo'
MCMETA_PATH = PUBLIC_INFO_PATH + '/MCMeta.plist'
MCMETA_KEYS = frozenset({'LastMigratedBuild', 'LastMDMMigratedBuild'})
SOURCE_MEMBER_SUFFIX = 'logs/MCState/Shared/PublicInfo/MCMeta.plist'
PUBLIC_INFO_RECIPE = (PUBLIC_INFO_PATH, 501, (-2), 493, base.FILE_CLASS)
USER_SETTINGS_PATH = 'Library/ConfigurationProfiles/UserSettings.plist'
RATING_APPS_ALLOW_ALL = {'value': 1000, 'rangeMaximum': 2000, 'rangeMinimum': 0}
def _utc(now: datetime | None) -> datetime:
    value = now if now is not None else datetime.now(timezone.utc)
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError('Metadata trial cần thời điểm có timezone')
    else:
        return value.astimezone(timezone.utc)
def _no_symlinks(path: Path) -> Path:
    """Reject even dangling links, including links in the caller\'s path."""
    path = path.absolute()
    if any((p.is_symlink() for p in (path, *path.parents))):
        raise ValueError('Metadata trial không chấp nhận symlink')
    else:
        return path
def _safe_child(parent: Path, relative: str) -> Path:
    if not isinstance(relative, str):
        raise ValueError('Đường dẫn evidence không hợp lệ')
    else:
        parts = PurePosixPath(relative)
        if parts.is_absolute() or not parts.parts or '..' in parts.parts or ('\\' in relative) or (str(parts) != relative):
            raise ValueError('Đường dẫn evidence nằm ngoài capture')
        else:
            path = _no_symlinks(parent / relative)
            if not path.is_relative_to(parent.absolute()) or not path.is_file():
                raise ValueError('Thiếu file evidence trong capture')
            else:
                return path
def _sha256_file(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()
def _parse_utc(value: object) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError('Timestamp evidence không hợp lệ') from exc
    if parsed.tzinfo is None:
        raise ValueError('Timestamp evidence thiếu timezone')
    else:
        return parsed.astimezone(timezone.utc)
def _load_source(source_summary: Path, identity: dict, now: datetime) -> tuple[bytes, dict]:
    summary_path = _no_symlinks(Path(source_summary))
    if not summary_path.is_file():
        raise ValueError('Thiếu sysdiagnose summary')
    else:
        summary_bytes = summary_path.read_bytes()
        summary = json.loads(summary_bytes)
        if not isinstance(summary, dict) or summary.get('status') != 'downloaded_and_readable' or summary.get('udid') != identity['UniqueDeviceID'] or (summary.get('serial') != identity['SerialNumber']):
            raise ValueError('Nguồn MCMeta chưa đọc được hoặc không đúng UDID/serial')
        else:
            stage = summary.get('stage')
            if not isinstance(stage, str) or not re.fullmatch('[A-Za-z][A-Za-z0-9_-]{0,31}', stage):
                raise ValueError('Stage sysdiagnose không hợp lệ')
            else:
                archive = _safe_child(summary_path.parent, summary.get('archive'))
                if archive.parent != summary_path.parent / f'{stage}-sysdiagnose':
                    raise ValueError('Archive nằm ngoài thư mục sysdiagnose của stage')
                else:
                    pattern = 'sysdiagnose_(\\d{4}\\.\\d{2}\\.\\d{2}_\\d{2}-\\d{2}-\\d{2}[+-]\\d{4})_iPhone-OS_iPhone_(\\d+[A-Z]\\d+[a-z]?)\\.tar\\.gz'
                    match = re.fullmatch(pattern, archive.name)
                    if match is None or match[2] != identity['BuildVersion']:
                        raise ValueError('BuildVersion archive không khớp máy hiện tại')
                    else:
                        trigger = datetime.strptime(match[1], '%Y.%m.%d_%H-%M-%S%z').astimezone(timezone.utc)
                        started, finished = (_parse_utc(summary.get(key)) for key in ('started_at_utc', 'finished_at_utc'))
                        if not trigger <= started <= finished <= now:
                            raise ValueError('Timestamp sysdiagnose sai thứ tự hoặc ở tương lai')
                        if archive.stat().st_size != summary.get('archive_bytes') or _sha256_file(archive) != summary.get('archive_sha256'):
                            raise ValueError('Hash/size archive sysdiagnose không khớp')
                        member_name = archive.name.removesuffix('.tar.gz') + '/' + SOURCE_MEMBER_SUFFIX
                        entries = summary.get('selected_members')
                        mcmeta_entries = summary.get('mcmeta')
                        if not isinstance(entries, list) or not isinstance(mcmeta_entries, list):
                            raise ValueError('Sysdiagnose thiếu inventory MCMeta')
                        matches = [e for e in entries if isinstance(e, dict) and e.get('member') == member_name]
                        parsed_entries = [e for e in mcmeta_entries if isinstance(e, dict) and e.get('member') == member_name]
                        if len(matches) != 1 or len(parsed_entries) != 1:
                            raise ValueError('Cần đúng một Shared/PublicInfo/MCMeta.plist trong inventory')
                        entry, parsed_entry = matches[0], parsed_entries[0]
                        selected = _safe_child(archive.parent / 'selected', member_name)
                        if not 0 < selected.stat().st_size <= 65536:
                            raise ValueError('Kích thước MCMeta ngoài giới hạn phép thử')
                        plain = selected.read_bytes()
                        digest = hashlib.sha256(plain).hexdigest()
                        for metadata in [entry, parsed_entry]:
                            if metadata.get('bytes') != len(plain) or metadata.get('sha256') != digest:
                                raise ValueError('Hash/size Shared MCMeta không khớp evidence')
                        with tarfile.open(archive, 'r:gz') as bundle:
                            members = [m for m in bundle if m.name == member_name]
                            if len(members) != 1 or not members[0].isfile() or members[0].size != len(plain):
                                raise ValueError('MCMeta archive member không phải một regular file duy nhất')
                            with bundle.extractfile(members[0]) as stream:
                                if stream.read(len(plain) + 1) != plain:
                                    raise ValueError('MCMeta selected khác nội dung archive')
    value = plistlib.loads(plain)
    if not isinstance(value, dict) or set(value) != MCMETA_KEYS or any((type(v) is not str or v != identity['BuildVersion'] for v in value.values())) or parsed_entry.get('value') != value:
        raise ValueError('Shared MCMeta phải giữ đúng hai key/build gốc, không thêm hoặc sửa marker')
    return plain, {
        'summary': str(summary_path), 'summary_sha256': hashlib.sha256(summary_bytes).hexdigest(),
        'stage': stage, 'udid': summary['udid'], 'serial': summary['serial'],
        'build_version': match[2], 'archive': str(archive),
        'archive_sha256': summary['archive_sha256'], 'member': member_name,
        'selected_file': str(selected), 'mcmeta_sha256': digest,
        'mcmeta_bytes': len(plain), 'mcmeta_value': value,
        'triggered_at_utc': trigger.isoformat(),
        'download_started_at_utc': started.isoformat(),
        'download_finished_at_utc': finished.isoformat(),
        'capture_age_seconds': (now - trigger).total_seconds(),
        'source_archive_member_verified': True,
        'current_device_baseline_verified': False,
    }

def validate_metadata_trial(root: Path, identity: dict, password: str, source_summary: Path | None=None, *, now: datetime | None=None, include_cloud: bool=True, expected_mcmeta: bytes | None=None, include_user_settings: bool=True) -> dict:
    """Read persisted output and evidence; enforce this trial\'s exact row set.\n\n    include_cloud=True (v2): 6 rows = 4 dirs + empty cloud {} + MCMeta.\n    include_cloud=False (v3): 5 rows = 4 dirs + MCMeta only; NO cloud payload. The\n    intent is that restoring the reborn ConfigurationProfiles container without a\n    cloud file drops the device\'s existing cloud config (absent, not empty {}),\n    while the device\'s own MCMeta bytes are preserved. This is a host-format choice\n    only; it does not establish device-side cloud absence, migration, or enrollment.\n    """
    root = _no_symlinks(Path(root))
    identity = base.validate_identity(identity)
    if root.name != identity['UniqueDeviceID']:
        raise ValueError('Thư mục metadata trial phải mang UDID máy đích')
    else:
        if not isinstance(password, str) or not password:
            raise ValueError('Metadata trial cần mật khẩu backup không rỗng')
        else:
            if expected_mcmeta is not None:
                plain = expected_mcmeta
                value = plistlib.loads(plain)
                if not isinstance(value, dict) or set(value) != MCMETA_KEYS or any((v != identity['BuildVersion'] for v in value.values())):
                    raise ValueError('MCMeta synth phải đúng hai key và = build hiện tại')
                else:
                    source = {'synthesized': True, 'build_version': identity['BuildVersion'], 'mcmeta_sha256': hashlib.sha256(plain).hexdigest(), 'mcmeta_bytes': len(plain), 'mcmeta_value': value, 'current_device_baseline_verified': False}
            else:
                plain, source = _load_source(source_summary, identity, _utc(now))
            payloads = {MCMETA_PATH: plain}
            if include_cloud:
                payloads[base.CLOUD_PATH] = plistlib.dumps({}, fmt=plistlib.FMT_BINARY)
            if include_user_settings:
                payloads[USER_SETTINGS_PATH] = _user_settings_payload()
            allowed_files = {Path(p) for p in base.ENVELOPE_FILES} | {Path(base._file_id(p)[:2]) / base._file_id(p) for p in payloads}
            allowed_dirs = {p.parent for p in allowed_files if p.parent != Path('.')}
            entries = list(root.rglob('*'))
            if any((p.is_symlink() for p in entries)) or {p.relative_to(root) for p in entries if p.is_file()} != allowed_files or {p.relative_to(root) for p in entries if p.is_dir()} != allowed_dirs or any((not p.is_file() and not p.is_dir() for p in entries)):
                raise ValueError('Metadata trial có file/thư mục thừa, thiếu hoặc symlink')
            else:
                envelope = base._validate_envelope(root, identity)
                created = plistlib.loads((root / 'Manifest.plist').read_bytes())['Date']
                stamp = int(created.replace(tzinfo=timezone.utc).timestamp())
                directories = (*base.DIRECTORIES, PUBLIC_INFO_RECIPE)
                expected = {(base.DOMAIN, p, 2) for p, *_ in directories} | {(base.DOMAIN, p, 1) for p in payloads}
                metadata, file_keys = ([], [])
                with EncryptedBackup(root, password) as backup:
                    con = backup._con
                    db_version = con.execute('PRAGMA user_version').fetchone()[0]
                    if db_version != base.MANIFEST_DB_VERSION:
                        raise ValueError('Metadata trial Manifest.db user_version phải là 2')
                    if con.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or con.execute('SELECT COUNT(*) FROM Properties').fetchone()[0]:
                        raise ValueError('Metadata trial Manifest.db/Properties không hợp lệ')
                    rows = list(backup.iter_files(include_roots=True))
                    expected_row_count = len(directories) + len(payloads)
                    if len(rows) != expected_row_count or {(d, p, f) for _, d, p, f in rows} != expected:
                        raise ValueError(f'Metadata trial phải có đúng {expected_row_count} rows, {len(payloads)} payload theo recipe')
                    dir_recipe = {p: (uid, gid, perms, cls) for p, uid, gid, perms, cls in directories}
                    for fid, domain, path, flags in rows:
                        if fid != base._file_id(path):
                            raise ValueError('Metadata trial fileID không khớp')
                        blob = backup._row(domain, path)[1]
                        fd = _mbfile_data(blob)
                        if flags == 2:
                            uid, gid, perms, cls = dir_recipe[path]
                            expected_fd = {'Mode': stat.S_IFDIR | perms, 'UserID': uid, 'GroupID': gid, 'ProtectionClass': cls, 'Size': 0}
                            if 'EncryptionKey' in fd:
                                raise ValueError('Directory trial không được có EncryptionKey')
                        else:
                            expected_fd = {'Mode': stat.S_IFREG | 420, 'UserID': 501, 'GroupID': (-2), 'ProtectionClass': base.FILE_CLASS, 'Size': len(payloads[path])}
                            cls, key = backup._file_key(blob)
                            file_keys.append(key)
                            if backup.read_file(domain, path) != payloads[path]:
                                raise ValueError('Payload trial không giữ nguyên byte nguồn/cloud rỗng')
                        expected_fd.update({'RelativePath': path, 'Flags': 0, 'Birth': stamp, 'LastModified': stamp, 'LastStatusChange': stamp})
                        if any((fd.get(k) != v for k, v in expected_fd.items())) or 'ExtendedAttributes' in fd or 'Digest' in fd:
                            raise ValueError('Metadata trial lệch generated recipe')
                        metadata.append({'domain': domain, 'path': path, 'flags': flags, **expected_fd})
                    if len(set(file_keys)) != len(payloads):
                        raise ValueError('Payload trial phải có per-file key riêng')
    return {
        'variant': VARIANT, 'trial_version': TRIAL_VERSION, 'base_version': base.BASE_VERSION,
        **envelope, 'manifest_db_user_version': db_version, 'target_identity': identity,
        'source_template': None, 'source_mcmeta': source, 'generated_keybag': True,
        'manifest_row_count': len(rows), 'regular_file_count': len(payloads),
        'directory_entry_count': len(directories), 'contains_cloud_payload': include_cloud,
        'metadata': metadata, 'directory_metadata_source': 'generated-recipe-not-target-filesystem',
        'contains_migration_metadata': True, 'synthesized_mcmeta': expected_mcmeta is not None,
        'migration_metadata_bytes_unchanged': expected_mcmeta is None,
        'contains_purplebuddy': False, 'contains_mdm_identity': False,
        'host_format_verified': True, 'encrypted_roundtrip_verified': True,
        'payload_padding': 'pkcs7', 'requires_remove_false': True,
        'device_restore_verified': False, 'device_migration_preservation_verified': False,
        'enrollment_verified': False, 'data_preservation_verified': False,
        'files': [{'path': str(p), 'bytes': (root / p).stat().st_size,
                   'sha256': _sha256_file(root / p)} for p in sorted(allowed_files)],
    }
def _synth_mcmeta(build: str) -> bytes:
    """Construct the deterministic clean-baseline Shared MCMeta for a build.\n\n    A freshly-set-up personal device has Shared MCMeta with both keys equal to the\n    running build (nothing to migrate). Verified on 22H355 and 22H374. This is the\n    true clean-state value, not a fabricated migration marker; only use it when the\n    device is a validated clean personal baseline.\n    """
    if not isinstance(build, str) or not re.fullmatch('\\d+[A-Z]\\d+[a-z]?', build):
        raise ValueError('BuildVersion không hợp lệ cho MCMeta')
    else:
        return plistlib.dumps({'LastMDMMigratedBuild': build, 'LastMigratedBuild': build}, fmt=plistlib.FMT_BINARY)
def _user_settings_payload() -> bytes:
    """UserSettings.plist với ratingApps = cho phép tất cả.\n\n    Restore dựng lại (rebirth) container Library/ConfigurationProfiles để cloud config\n    biến mất — nhưng nó cũng xoá luôn UserSettings.plist trong container đó. iOS 27 tự\n    dựng lại file này đầy đủ; **iOS 26 chỉ dựng lại section `restrictedBool` và KHÔNG\n    bao giờ ghi `restrictedValue`**, nên `ratingApps` vắng mặt và iOS coi như không cho\n    phép app có xếp hạng tuổi nào → mọi app App Store mới cài đều xám, không bấm được.\n\n    Đo trên 4 máy (24/09): hai máy iOS 26 lỗi có UserSettings.plist chỉ gồm\n    [\'restrictedBool\'], không có ratingApps; hai máy iOS 27 khoẻ có đủ\n    [\'assignedObject\',\'intersection\',\'restrictedBool\',\'restrictedValue\',\'union\'] với\n    ratingApps = {value: 1000, rangeMaximum: 2000, rangeMinimum: 0}. Triệu chứng sống\n    sót qua cả gỡ MDM, đổi Apple ID, restart và tắt/bật Screen Time — nên nó là state\n    của container trên máy, không phải MDM/tài khoản.\n\n    Ta ghi lại đúng giá trị của máy khoẻ. Chỉ đặt `restrictedValue`; các section khác\n    do iOS tự tính như hiện nay.\n    """
    return plistlib.dumps({'restrictedValue': {'ratingApps': dict(RATING_APPS_ALLOW_ALL)}}, fmt=plistlib.FMT_BINARY)
def _assemble(root: Path, password: str, plain: bytes, created: datetime, include_cloud: bool, include_user_settings: bool=True) -> None:
    """On a base already built at root: add PublicInfo dir + MCMeta(plain); drop cloud if v3.\n\n    include_user_settings adds UserSettings.plist so the rebirthed container keeps a\n    ratingApps value (see _user_settings_payload).\n    """
    stamp = int(created.timestamp())
    with EncryptedBackup(root, password) as backup:
        class_key = backup._ib.classKeys[base.FILE_CLASS][b'KEY']
        def add_payload(path: str, payload: bytes):
            key = os.urandom(32)
            sealed = struct.pack('<I', base.FILE_CLASS) + AES.new(class_key, AES.MODE_KW).seal(key)
            fid = base._file_id(path)
            backing = root / fid[:2] / fid
            backing.parent.mkdir(exist_ok=True)
            with backing.open('xb') as stream:
                stream.write(_encrypt_file(payload, key))
            return (fid, sealed)
        fid, wrapped = add_payload(MCMETA_PATH, plain)
        path, uid, gid, perms, cls = PUBLIC_INFO_RECIPE
        rows = [(base._file_id(path), base.DOMAIN, path, 2, base._mbfile(path, mode=stat.S_IFDIR | perms, uid=uid, gid=gid, protection=cls, timestamp=stamp, inode=5)), (fid, base.DOMAIN, MCMETA_PATH, 1, base._mbfile(MCMETA_PATH, mode=stat.S_IFREG | 420, uid=501, gid=(-2), protection=base.FILE_CLASS, timestamp=stamp, inode=6, size=len(plain), wrapped_key=wrapped))]
        if include_user_settings:
            settings = _user_settings_payload()
            sfid, swrapped = add_payload(USER_SETTINGS_PATH, settings)
            rows.append((sfid, base.DOMAIN, USER_SETTINGS_PATH, 1, base._mbfile(USER_SETTINGS_PATH, mode=stat.S_IFREG | 420, uid=501, gid=(-2), protection=base.FILE_CLASS, timestamp=stamp, inode=7, size=len(settings), wrapped_key=swrapped)))
        backup._con.executemany('INSERT INTO Files VALUES (?,?,?,?,?)', rows)
        if not include_cloud and (not backup.delete(base.DOMAIN, base.CLOUD_PATH)):
            raise ValueError('Metadata trial v3 không loại bỏ được cloud payload')
        else:
            backup._dirty = True
    if not include_cloud:
        for leftover in sorted(root.rglob('*'), key=lambda p: len(p.parts), reverse=True):
            if leftover.is_dir() and (not any(leftover.iterdir())):
                    leftover.rmdir()
def build_metadata_trial(root: Path, identity: dict, password: str, source_summary: Path, *, now: datetime | None=None, include_cloud: bool=True, include_user_settings: bool=True) -> dict:
    """Build from a real sysdiagnose (provenance-checked). No donor/synthetic markers.\n\n    include_cloud=False builds the v3 variant: the empty cloud {} payload created by\n    the base is removed, leaving only the four directories and the MCMeta payload.\n    """
    root = _no_symlinks(Path(root))
    identity = base.validate_identity(identity)
    created = _utc(now)
    plain, _source = _load_source(source_summary, identity, created)
    base.build_enrollment_base(root, identity, password, now=created)
    try:
        _assemble(root, password, plain, created, include_cloud, include_user_settings)
        return validate_metadata_trial(root, identity, password, source_summary, now=created, include_cloud=include_cloud, include_user_settings=include_user_settings)
    except BaseException:
        shutil.rmtree(root)
        raise
def build_metadata_synth(root: Path, identity: dict, password: str, *, now: datetime | None=None, include_cloud: bool=False, include_user_settings: bool=True) -> dict:
    """Build v3 WITHOUT a sysdiagnose: MCMeta is the constructed deterministic\n    clean-baseline value ({both keys} = current build). Only valid when the caller has\n    verified a clean personal baseline; the constructed MCMeta is the true\n    nothing-to-migrate state, not a fabricated marker.\n    """
    root = _no_symlinks(Path(root))
    identity = base.validate_identity(identity)
    created = _utc(now)
    plain = _synth_mcmeta(identity['BuildVersion'])
    base.build_enrollment_base(root, identity, password, now=created)
    try:
        _assemble(root, password, plain, created, include_cloud, include_user_settings)
        return validate_metadata_trial(root, identity, password, now=created, include_cloud=include_cloud, expected_mcmeta=plain, include_user_settings=include_user_settings)
    except BaseException:
        shutil.rmtree(root)
        raise
