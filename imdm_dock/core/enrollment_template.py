# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\enrollment_template.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Experimental enrollment variant, applied only to a disposable lab APPLY copy.\n\nAn empty plist is not proof that MCInstall will report null on the device.\nThe experiment tests whether replacing stale cloud details permits ADE retrieval.\n"""
from pathlib import Path
import hashlib
import plistlib
import re
import stat
from imdm_dock.core.backup_crypto import EncryptedBackup, _mbfile_data
CLOUD_DOMAIN = 'SysSharedContainerDomain-systemgroup.com.apple.configurationprofiles'
CLOUD_PATH = 'Library/ConfigurationProfiles/CloudConfigurationDetails.plist'
SETUP_DOMAIN = 'HomeDomain'
SETUP_PATH = 'Library/Preferences/com.apple.purplebuddy.plist'
MIGRATION_FILES = (('HomeDomain', 'Library/UserConfigurationProfiles/PublicInfo/MCMeta.plist'), (CLOUD_DOMAIN, 'Library/ConfigurationProfiles/PublicInfo/MCMeta.plist'))
ENROLL_ONLY_DIRECTORIES = ('', 'Library', 'Library/ConfigurationProfiles')
def prepare_enroll_only(root: Path, password: str) -> dict:
    """Build a cloud-only enrollment experiment in a disposable APPLY copy.\n\n    Keep the encrypted cloud entry and its directory ancestors. Exclude all\n    other rows, including domain roots, and remove unused payloads. Directory\n    metadata and the backup envelope stay unchanged; this does not establish\n    preservation of the device\'s own MCMeta or successful migration.\n    """
    return _prepare_enrollment_cloud(root, password, keep_directories=True)
def prepare_enroll_file_only(root: Path, password: str) -> dict:
    """Keep only the cloud file row, with no directory or domain-root rows.\n\n    Isolate directory entries from the enroll-only experiment. The device may\n    reject a manifest without ancestors or still replace its containing tree;\n    successful local validation does not establish either device behavior.\n    """
    return _prepare_enrollment_cloud(root, password, keep_directories=False)
def _prepare_enrollment_cloud(root: Path, password: str, *, keep_directories: bool) -> dict:
    variant = 'enroll-only' if keep_directories else 'enroll-file-only'
    directories = ENROLL_ONLY_DIRECTORIES if keep_directories else ()
    root = Path(root)
    envelope = {name: (root / name).read_bytes() for name in ['Info.plist', 'Manifest.plist', 'Status.plist']}
    manifest_size_before = (root / 'Manifest.db').stat().st_size
    required = {(CLOUD_DOMAIN, path): 2 for path in directories}
    required[CLOUD_DOMAIN, CLOUD_PATH] = 1
    with EncryptedBackup(root, password) as backup:
        rows_before = list(backup.iter_files(include_roots=True))
        identities = [(domain, path) for _, domain, path, _ in rows_before]
        if len(set(identities)) != len(identities):
            raise ValueError(f'Manifest có đường dẫn trùng; chưa tạo {variant}')
        else:
            if any((not re.fullmatch('[0-9a-f]{40}', fid) for fid, *_ in rows_before)):
                raise ValueError('Manifest có file ID không hợp lệ')
            else:
                by_path = {(domain, path): (fid, flags) for fid, domain, path, flags in rows_before}
                directory_metadata = {}
                for identity, expected_flag in required.items():
                    entry = by_path.get(identity)
                    if entry is None or entry[1] != expected_flag:
                        raise ValueError(f'Template thiếu file/thư mục {variant} hợp lệ: {identity[1]}')
                    else:
                        blob = backup._row(*identity)[1]
                        mode = _mbfile_data(blob).get('Mode', 0)
                        if expected_flag == 2:
                            if not stat.S_ISDIR(mode):
                                raise ValueError(f'Metadata thư mục {variant} không hợp lệ: {identity[1]}')
                            else:
                                directory_metadata[identity] = blob
                        else:
                            if not stat.S_ISREG(mode):
                                raise ValueError(f'Metadata file {variant} không hợp lệ: {identity[1]}')
                cloud_id = by_path[CLOUD_DOMAIN, CLOUD_PATH][0]
    cloud_report = prepare_empty_cloud(root, password)
    expected_rows = {row for row in rows_before if (row[1], row[2]) in required}
    omitted = [row for row in rows_before if row not in expected_rows]
    with EncryptedBackup(root, password) as backup:
        for _fid, domain, path, _flags in omitted:
            if not backup.delete(domain, path):
                raise ValueError(f'Chưa loại được mục khỏi {variant}: {domain}/{path}')
        backup.compact()
    with EncryptedBackup(root, password) as backup:
        cloud_backing = backup._backing(cloud_id).relative_to(root)
    allowed_files = {Path(name) for name in (*envelope, 'Manifest.db')} | {cloud_backing}
    for path in root.rglob('*'):
        if path.is_file() and path.relative_to(root) not in allowed_files:
                path.unlink()
    for path in sorted(root.rglob('*'), key=lambda p: len(p.parts), reverse=True):
        if path.is_dir() and (not any(path.iterdir())):
                path.rmdir()
    with EncryptedBackup(root, password) as backup:
        if set(backup.iter_files(include_roots=True)) != expected_rows or backup.read_plist(CLOUD_DOMAIN, CLOUD_PATH) != {} or any((backup._row(*identity)[1] != blob for identity, blob in directory_metadata.items())):
            raise ValueError(f'Kiểm tra lại manifest {variant} không khớp')
    if any(((root / name).read_bytes() != value for name, value in envelope.items())) or {p.relative_to(root) for p in root.rglob('*') if p.is_file()} != allowed_files:
        raise ValueError(f'Bản {variant} còn file ngoài phạm vi hoặc envelope đã thay đổi')
    return {
        'variant': variant,
        'cloud': cloud_report,
        'regular_files': [{'domain': CLOUD_DOMAIN, 'path': CLOUD_PATH, 'file_id': cloud_id}],
        'directory_paths': list(directories),
        'directory_entry_count': len(directories),
        'directory_metadata_preserved': keep_directories,
        'omitted_manifest_rows': [
            {'file_id': fid, 'domain': domain, 'path': path, 'flags': flags}
            for fid, domain, path, flags in omitted
        ],
        'regular_file_count': 1,
        'manifest_row_count': len(expected_rows),
        'manifest_bytes_before': manifest_size_before,
        'manifest_bytes_after': (root / 'Manifest.db').stat().st_size,
        'requires_remove_false': True,
        'encrypted_roundtrip_verified': True,
        'device_migration_preservation_verified': False,
        'enrollment_verified': False,
        'data_preservation_verified': False,
        'manifest_db_sha256': hashlib.sha256((root / 'Manifest.db').read_bytes()).hexdigest(),
    }
def prepare_preserve_migration(root: Path, password: str) -> dict:
    """Empty cloud, omitting donor migration metadata from the restore copy.\n\n    Requires restore remove=False. Omission is intended to retain device files;\n    it cannot repair metadata overwritten by an earlier restore.\n    """
    root = Path(root)
    with EncryptedBackup(root, password) as backup:
        omitted = []
        for domain, path in MIGRATION_FILES:
            row = backup._row(domain, path)
            value = backup.read_plist(domain, path) if row else None
            if not isinstance(value, dict) or not backup._backing(row[0]).is_file():
                raise ValueError(f'Template thiếu metadata migration: {domain}/{path}')
            else:
                omitted.append({'domain': domain, 'path': path, 'file_id': row[0]})
        rows_before = set(backup.iter_files())
    cloud_report = prepare_empty_cloud(root, password)
    with EncryptedBackup(root, password) as backup:
        for domain, path in MIGRATION_FILES:
            if not backup.delete(domain, path):
                raise ValueError(f'Không loại được metadata migration: {path}')
    omitted_ids = {item['file_id'] for item in omitted}
    with EncryptedBackup(root, password) as backup:
        if set(backup.iter_files()) != {row for row in rows_before if row[0] not in omitted_ids} or any((backup._backing(fid).exists() for fid in omitted_ids)) or backup.read_plist(CLOUD_DOMAIN, CLOUD_PATH) != {}:
            raise ValueError('Kiểm tra lại preserve-migration không khớp')
    return {'variant': 'preserve-migration', 'cloud': cloud_report, 'omitted_files': omitted, 'requires_remove_false': True, 'encrypted_roundtrip_verified': True, 'device_migration_preservation_verified': False, 'enrollment_verified': False, 'data_preservation_verified': False, 'manifest_db_sha256': hashlib.sha256((root / 'Manifest.db').read_bytes()).hexdigest()}
def prepare_pending_setup(root: Path, password: str) -> dict:
    """Experiment: empty cloud plus two pending-Setup flags, on an APPLY copy only.\n\n    A successful encrypted round-trip does not establish device compatibility,\n    pairing success, or data preservation. Production keeps using empty-cloud.\n    """
    root = Path(root)
    manifest_before = (root / 'Manifest.plist').read_bytes()
    with EncryptedBackup(root, password) as backup:
        row = backup._row(SETUP_DOMAIN, SETUP_PATH)
        before = backup.read_plist(SETUP_DOMAIN, SETUP_PATH)
        if row is None or not isinstance(before, dict) or before.get('SetupState') != 'SetupUsingAssistant' or (before.get('SetupDone') is not True) or (before.get('SetupFinishedAllSteps') is not True):
            raise ValueError('PurpleBuddy nguồn không khớp template thử nghiệm')
        else:
            metadata = _mbfile_data(row[1])
            if metadata.get('Digest') != hashlib.sha1(backup._backing(row[0]).read_bytes()).digest():
                raise ValueError('Digest PurpleBuddy nguồn không khớp ciphertext')
            else:
                rows_before = list(backup.iter_files())
    cloud_report = prepare_empty_cloud(root, password)
    after = dict(before, SetupDone=False, SetupFinishedAllSteps=False)
    with EncryptedBackup(root, password) as backup:
        if not backup.rewrite_plist(SETUP_DOMAIN, SETUP_PATH, after, refresh_digest=True):
            raise ValueError('Không ghi được PurpleBuddy')
    with EncryptedBackup(root, password) as backup:
        row = backup._row(SETUP_DOMAIN, SETUP_PATH)
        expected = dict(metadata, Size=len(plistlib.dumps(after, fmt=plistlib.FMT_BINARY)), Digest=hashlib.sha1(backup._backing(row[0]).read_bytes()).digest())
        if backup.read_plist(SETUP_DOMAIN, SETUP_PATH) != after or _mbfile_data(row[1]) != expected or list(backup.iter_files()) != rows_before or (backup.read_plist(CLOUD_DOMAIN, CLOUD_PATH) != {}):
            raise ValueError('Kiểm tra lại pending-setup không khớp')
    if (root / 'Manifest.plist').read_bytes() != manifest_before:
        raise ValueError('Manifest.plist/keybag thay đổi ngoài dự kiến')
    else:
        return {'variant': 'pending-setup', 'cloud': cloud_report, 'setup_flags_before': {k: before[k] for k in ['SetupDone', 'SetupFinishedAllSteps']}, 'setup_flags_after': {k: after[k] for k in ['SetupDone', 'SetupFinishedAllSteps']}, 'encrypted_roundtrip_verified': True, 'ciphertext_digest_verified': True, 'pairing_verified': False, 'data_preservation_verified': False}
def prepare_empty_cloud(root: Path, password: str) -> dict:
    """Replace the existing cloud plist; retain its row, key and protection class.\n\n    Never delete a manifest row to simulate deletion on the device: our restore\n    uses remove=False. Refuse unfamiliar inputs before rewriting anything.\n    """
    root = Path(root)
    manifest_before = (root / 'Manifest.plist').read_bytes()
    with EncryptedBackup(root, password) as backup:
        row = backup._row(CLOUD_DOMAIN, CLOUD_PATH)
        if row is None:
            raise ValueError('Template thiếu CloudConfigurationDetails.plist')
        else:
            before = backup.read_plist(CLOUD_DOMAIN, CLOUD_PATH)
            if not isinstance(before, dict) or before.get('ConfigurationSource') != 0 or before.get('IsSupervised') is not False or (before.get('CloudConfigurationUIComplete') is not True) or before.get('ConfigurationURL') or before.get('CloudConfigurationURL'):
                raise ValueError('Cloud configuration nguồn không khớp clean template')
            else:
                metadata = _mbfile_data(row[1])
                if 'Digest' in metadata:
                    raise ValueError('Cloud plist có Digest; biến thể này chưa hỗ trợ')
                else:
                    rows_before = list(backup.iter_files())
                    if not backup.rewrite_plist(CLOUD_DOMAIN, CLOUD_PATH, {}):
                        raise ValueError('Không ghi được cloud plist')
    with EncryptedBackup(root, password) as backup:
        if backup.read_plist(CLOUD_DOMAIN, CLOUD_PATH) != {}:
            raise ValueError('Cloud plist sau mã hoá không đọc lại được thành {}')
        else:
            after_metadata = _mbfile_data(backup._row(CLOUD_DOMAIN, CLOUD_PATH)[1])
            expected_metadata = dict(metadata)
            expected_metadata['Size'] = len(plistlib.dumps({}, fmt=plistlib.FMT_BINARY))
            if after_metadata != expected_metadata or list(backup.iter_files()) != rows_before:
                raise ValueError('Metadata hoặc danh sách file thay đổi ngoài dự kiến')
    if (root / 'Manifest.plist').read_bytes() != manifest_before:
        raise ValueError('Manifest.plist/keybag đã thay đổi ngoài dự kiến')
    else:
        return {'variant': 'empty-cloud', 'domain': CLOUD_DOMAIN, 'path': CLOUD_PATH, 'before': before, 'after': {}, 'encrypted_roundtrip_verified': True, 'manifest_db_sha256': hashlib.sha256((root / 'Manifest.db').read_bytes()).hexdigest(), 'device_cloud_null_verified': False, 'enrollment_verified': False}
