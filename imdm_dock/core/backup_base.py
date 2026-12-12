# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\backup_base.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Generate an experimental encrypted enrollment backup without a donor.\n\nThis is a host-side format implementation, not a guarantee that iOS accepts the\nbackup or preserves the destination directory tree. No migration-complete flags,\nMDM identities, certificates, or source-device backup material are included.\nSee docs/TEST-enrollment-base.md for the format assumptions and device test gate.\n"""
from __future__ import annotations
import hashlib
import os
import plistlib
import re
import shutil
import sqlite3
import stat
import struct
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from Crypto.Cipher import AES
from .backup_crypto import EncryptedBackup, _encrypt_file, _keybag_tlvs, _mbfile_data
BASE_VERSION = 5
SYSTEM_DOMAINS_VERSION = '24.0'
MANIFEST_DB_VERSION = 2
DOMAIN = 'SysSharedContainerDomain-systemgroup.com.apple.configurationprofiles'
CLOUD_PATH = 'Library/ConfigurationProfiles/CloudConfigurationDetails.plist'
DIRECTORIES = (('', 0, 0, 493, 0), ('Library', (-2), (-2), 511, 0), ('Library/ConfigurationProfiles', 501, (-2), 511, 4))
IDENTITY_KEYS = ('UniqueDeviceID', 'SerialNumber', 'ProductType', 'ProductVersion', 'BuildVersion')
PBKDF2_SHA256_ROUNDS = 10000000
PBKDF2_SHA1_ROUNDS = 10000
MANIFEST_CLASS = 3
FILE_CLASS = 4
ENVELOPE_FILES = ('Info.plist', 'Manifest.plist', 'Status.plist', 'Manifest.db')
def validate_identity(identity: dict) -> dict[str, str]:
    """Require current target identity; do not fall back to a donor or model map."""
    if not isinstance(identity, dict):
        raise ValueError('Identity base Enroll không đúng định dạng')
    else:
        result = {}
        for key in IDENTITY_KEYS:
            value = identity.get(key)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f'Base Enroll thiếu thông tin máy: {key}')
            else:
                result[key] = value
        if not re.fullmatch('[0-9A-Fa-f-]{16,64}', result['UniqueDeviceID']):
            raise ValueError('UDID không hợp lệ cho base Enroll')
        else:
            version = result['ProductVersion']
            if not re.fullmatch('\\d+\\.\\d+(?:\\.\\d+)?', version) or int(version.split('.')[0]) < 17:
                raise ValueError('Base Enroll lab yêu cầu phiên bản iOS 17+ đọc được')
            else:
                if not re.fullmatch('iPhone\\d+,\\d+', result['ProductType']):
                    raise ValueError('Base Enroll lab hiện chỉ dành cho iPhone')
                else:
                    if not re.fullmatch('\\d+[A-Z]\\d+[a-z]?', result['BuildVersion']):
                        raise ValueError('BuildVersion không hợp lệ cho base Enroll')
                    else:
                        result['DeviceName'] = identity.get('DeviceName') or 'iPhone'
                        if not isinstance(result['DeviceName'], str):
                            raise ValueError('DeviceName không hợp lệ')
                        else:
                            return result
def identity_from_snapshot(snapshot: dict) -> dict[str, str]:
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get('readings'), dict):
        raise ValueError('Snapshot base Enroll không đúng định dạng')
    else:
        readings = snapshot.get('readings', {})
        identity = {
            key: value.get('value')
            for key, value in readings.items()
            if key in (*IDENTITY_KEYS, 'DeviceName')
            if isinstance(value, dict)
            if value.get('status') == 'ok'
        }
        identity = validate_identity(identity)
        if snapshot.get('selected_udid') != identity['UniqueDeviceID']:
            raise ValueError('Snapshot không khớp UDID')
        else:
            return identity
def _tlv(tag: bytes, value: bytes | int) -> bytes:
    if isinstance(value, int):
        value = struct.pack('>I', value)
    return tag + struct.pack('>I', len(value)) + value
def _new_keybag(password: str) -> tuple[bytes, dict[int, bytes]]:
    """Password-only backup classes; no hardware-bound keys or donor keybag.\n\n    The native backup-bag parser requires a 40-byte HMCK header, even without\n    SIGN. It is a fresh opaque format field here, not a device-authenticated\n    HMAC key. Do not use this recipe for system/escrow keybags or add SIGN.\n    """
    salt, dpsl = (os.urandom(20), os.urandom(20))
    stage = hashlib.pbkdf2_hmac('sha256', password.encode(), dpsl, PBKDF2_SHA256_ROUNDS, 32)
    kek = hashlib.pbkdf2_hmac('sha1', stage, salt, PBKDF2_SHA1_ROUNDS, 32)
    fields = [(b'VERS', 5), (b'TYPE', 1), (b'UUID', uuid.uuid4().bytes), (b'HMCK', os.urandom(40)), (b'WRAP', 0), (b'SALT', salt), (b'ITER', PBKDF2_SHA1_ROUNDS), (b'DPWT', 1), (b'DPIC', PBKDF2_SHA256_ROUNDS), (b'DPSL', dpsl)]
    keys = {cls: os.urandom(32) for cls in (MANIFEST_CLASS, FILE_CLASS)}
    for cls, key in keys.items():
        fields.extend([(b'UUID', uuid.uuid4().bytes), (b'CLAS', cls), (b'WRAP', 2), (b'KTYP', 0), (b'WPKY', AES.new(kek, AES.MODE_KW).seal(key))])
    return (b''.join((_tlv(tag, value) for tag, value in fields)), keys)
def _encrypt(plain: bytes, key: bytes) -> bytes:
    padded = plain + bytes(-len(plain) % AES.block_size)
    return AES.new(key, AES.MODE_CBC, bytes(AES.block_size)).encrypt(padded)
def _mbfile(path: str, *, mode: int, uid: int, gid: int, protection: int, timestamp: int, inode: int, size: int=0, wrapped_key: bytes | None=None) -> bytes:
    objects = ['$null', {}, path]
    record = {'RelativePath': plistlib.UID(2), 'Mode': mode, 'UserID': uid, 'GroupID': gid, 'ProtectionClass': protection, 'Size': size, 'Flags': 0, 'InodeNumber': inode, 'Birth': timestamp, 'LastModified': timestamp, 'LastStatusChange': timestamp}
    if wrapped_key is not None:
        record['EncryptionKey'] = plistlib.UID(len(objects))
        objects.append({'NS.data': wrapped_key, '$class': plistlib.UID(len(objects) + 1)})
        objects.append({'$classname': 'NSMutableData', '$classes': ['NSMutableData', 'NSData', 'NSObject']})
    record['$class'] = plistlib.UID(len(objects))
    objects.append({'$classname': 'MBFile', '$classes': ['MBFile', 'NSObject']})
    objects[1] = record
    return plistlib.dumps({'$version': 100000, '$archiver': 'NSKeyedArchiver', '$top': {'root': plistlib.UID(1)}, '$objects': objects}, fmt=plistlib.FMT_BINARY)
def _file_id(path: str) -> str:
    return hashlib.sha1(f'{DOMAIN}-{path}'.encode()).hexdigest()
def _write_base(root: Path, identity: dict, password: str, created: datetime) -> None:
    keybag, keys = _new_keybag(password)
    manifest_key, file_key = (os.urandom(32), os.urandom(32))
    cloud = plistlib.dumps({}, fmt=plistlib.FMT_BINARY)
    file_id = _file_id(CLOUD_PATH)
    backing = root / file_id[:2] / file_id
    backing.parent.mkdir()
    backing.write_bytes(_encrypt_file(cloud, file_key))
    wrapped = struct.pack('<I', FILE_CLASS) + AES.new(keys[FILE_CLASS], AES.MODE_KW).seal(file_key)
    stamp = int(created.replace(tzinfo=timezone.utc).timestamp())
    rows = [(_file_id(path), DOMAIN, path, 2, _mbfile(path, mode=stat.S_IFDIR | perms, uid=uid, gid=gid, protection=cls, timestamp=stamp, inode=index)) for index, (path, uid, gid, perms, cls) in enumerate(DIRECTORIES, 1)]
    rows.append((file_id, DOMAIN, CLOUD_PATH, 1, _mbfile(CLOUD_PATH, mode=stat.S_IFREG | 420, uid=501, gid=(-2), protection=FILE_CLASS, timestamp=stamp, inode=len(rows) + 1, size=len(cloud), wrapped_key=wrapped)))
    with tempfile.TemporaryDirectory(prefix='imdm-base-db-') as tmp:
        path = Path(tmp) / 'Manifest.db'
        con = sqlite3.connect(path)
        try:
            con.executescript('\n                CREATE TABLE Files (fileID TEXT PRIMARY KEY, domain TEXT, relativePath TEXT, flags INTEGER, file BLOB);\n                CREATE INDEX FilesDomainIdx ON Files(domain);\n                CREATE INDEX FilesRelativePathIdx ON Files(relativePath);\n                CREATE INDEX FilesFlagsIdx ON Files(flags);\n                CREATE TABLE Properties (key TEXT PRIMARY KEY, value BLOB);\n            ')
            con.execute(f'PRAGMA user_version = {MANIFEST_DB_VERSION}')
            con.executemany('INSERT INTO Files VALUES (?,?,?,?,?)', rows)
            con.commit()
        finally:
            con.close()
        (root / 'Manifest.db').write_bytes(_encrypt(path.read_bytes(), manifest_key))
    info = {'Target Identifier': identity['UniqueDeviceID'], 'Unique Identifier': identity['UniqueDeviceID'], 'Serial Number': identity['SerialNumber'], 'Product Type': identity['ProductType'], 'Product Version': identity['ProductVersion'], 'Build Version': identity['BuildVersion'], 'Device Name': identity['DeviceName'], 'Display Name': identity['DeviceName'], 'GUID': str(uuid.uuid4()).upper(), 'Target Type': 'Device', 'Last Backup Date': created, 'Applications': {}, 'Installed Applications': [], 'iTunes Files': {}, 'iTunes Settings': {}}
    manifest = {'Version': '10.0', 'SystemDomainsVersion': SYSTEM_DOMAINS_VERSION, 'Date': created, 'IsEncrypted': True, 'Lockdown': identity, 'Applications': {}, 'BackupKeyBag': keybag, 'ManifestKey': struct.pack('<I', MANIFEST_CLASS) + AES.new(keys[MANIFEST_CLASS], AES.MODE_KW).seal(manifest_key)}
    status = {'Version': '3.3', 'UUID': str(uuid.uuid4()).upper(), 'Date': created, 'IsFullBackup': False, 'BackupState': 'new', 'SnapshotState': 'finished'}
    for name, value in [('Info.plist', info), ('Manifest.plist', manifest), ('Status.plist', status)]:
        (root / name).write_bytes(plistlib.dumps(value, fmt=plistlib.FMT_BINARY))
def _validate_envelope(root: Path, identity: dict) -> dict:
    """Validate the generated envelope shared by the base and restore control."""
    root = Path(root)
    identity = validate_identity(identity)
    info = plistlib.loads((root / 'Info.plist').read_bytes())
    manifest = plistlib.loads((root / 'Manifest.plist').read_bytes())
    status = plistlib.loads((root / 'Status.plist').read_bytes())
    system_domains_version = manifest.get('SystemDomainsVersion')
    if not isinstance(system_domains_version, str) or system_domains_version != SYSTEM_DOMAINS_VERSION:
        raise ValueError(f'Manifest.plist: SystemDomainsVersion phải là chuỗi \'{SYSTEM_DOMAINS_VERSION}\'')
    else:
        keybag = manifest.get('BackupKeyBag')
        if not isinstance(keybag, bytes):
            raise ValueError('Manifest.plist: BackupKeyBag phải là data')
        else:
            tags = _keybag_tlvs(keybag)
            if len(tags) < 4 or [tag for tag, _ in tags[:4]] != [b'VERS', b'TYPE', b'UUID', b'HMCK'] or len(tags[3][1]) != 40 or sum((tag == b'HMCK' for tag, _ in tags)) != 1:
                raise ValueError('BackupKeyBag: header HMCK phải có đúng 40 bytes')
            else:
                expected_info = {'Target Identifier': identity['UniqueDeviceID'], 'Unique Identifier': identity['UniqueDeviceID'], 'Serial Number': identity['SerialNumber'], 'Product Type': identity['ProductType'], 'Product Version': identity['ProductVersion'], 'Build Version': identity['BuildVersion'], 'Device Name': identity['DeviceName'], 'Display Name': identity['DeviceName']}
                if manifest.get('Lockdown') != identity or manifest.get('IsEncrypted') is not True or any((info.get(k) != v for k, v in expected_info.items())) or (status.get('SnapshotState') != 'finished') or (status.get('IsFullBackup') is not False):
                    raise ValueError('Identity/envelope base Enroll không khớp')
                else:
                    return {'system_domains_version': system_domains_version, 'keybag_hmck_bytes': len(tags[3][1])}
def validate_enrollment_base(root: Path, identity: dict, password: str) -> dict:
    """Reopen persisted output; the enrollment base always requires four rows."""
    root = Path(root)
    identity = validate_identity(identity)
    envelope = _validate_envelope(root, identity)
    expected = {(DOMAIN, p, 2) for p, *_ in DIRECTORIES} | {(DOMAIN, CLOUD_PATH, 1)}
    with EncryptedBackup(root, password) as backup:
        db_version = backup._con.execute('PRAGMA user_version').fetchone()[0]
        if db_version != MANIFEST_DB_VERSION:
            raise ValueError(f'Manifest.db: user_version phải là {MANIFEST_DB_VERSION}, nhận {db_version}')
        else:
            if backup._con.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('Manifest.db base Enroll không hợp lệ')
            else:
                rows = list(backup.iter_files(include_roots=True))
                if len(rows) != 4 or {(d, p, f) for _, d, p, f in rows} != expected:
                    raise ValueError('Base Enroll có file ngoài recipe hoặc thiếu thư mục cha')
                else:
                    if backup.read_file(DOMAIN, CLOUD_PATH) != plistlib.dumps({}, fmt=plistlib.FMT_BINARY):
                        raise ValueError('Payload cloud base Enroll không khớp')
                    else:
                        metadata = []
                        for file_id, domain, path, flags in rows:
                            if file_id != _file_id(path):
                                raise ValueError('File ID base Enroll không khớp')
                            else:
                                fd = _mbfile_data(backup._row(domain, path)[1])
                                if fd.get('RelativePath') != path or 'ExtendedAttributes' in fd or stat.S_IFMT(fd.get('Mode', 0)) != (stat.S_IFDIR if flags == 2 else stat.S_IFREG):
                                    raise ValueError('Metadata base Enroll không hợp lệ')
                                else:
                                    metadata.append({'domain': domain, 'path': path, 'flags': flags, **{k: fd[k] for k in ['Mode', 'UserID', 'GroupID', 'ProtectionClass', 'Size']}})
    file_id = _file_id(CLOUD_PATH)
    allowed = {Path(n) for n in ENVELOPE_FILES} | {Path(file_id[:2]) / file_id}
    if any((p.is_symlink() for p in root.rglob('*'))) or {p.relative_to(root) for p in root.rglob('*') if p.is_file()} != allowed:
        raise ValueError('Base Enroll chứa file thừa hoặc symlink')
    return {
        'variant': 'enroll-base', 'base_version': BASE_VERSION, **envelope,
        'manifest_db_user_version': db_version, 'source_template': None,
        'generated_keybag': True, 'target_identity': identity,
        'manifest_row_count': len(rows), 'regular_file_count': 1,
        'directory_entry_count': 3, 'metadata': metadata,
        'directory_metadata_source': 'generated-recipe-not-target-filesystem',
        'contains_migration_metadata': False, 'contains_purplebuddy': False,
        'contains_mdm_identity': False, 'host_format_verified': True,
        'encrypted_roundtrip_verified': True, 'payload_padding': 'pkcs7',
        'requires_remove_false': True, 'device_restore_verified': False,
        'device_migration_preservation_verified': False,
        'enrollment_verified': False, 'data_preservation_verified': False,
        'keybag_profile': 'experimental-password-only-classes-3-4-with-hmck',
        'files': [
            {'path': str(p), 'bytes': (root / p).stat().st_size,
             'sha256': hashlib.sha256((root / p).read_bytes()).hexdigest()}
            for p in sorted(allowed)
        ],
    }
def build_enrollment_base(root: Path, identity: dict, password: str, *, now: datetime | None=None) -> dict:
    """Build a fresh base at an absent destination; never read ios17plus or B0."""
    identity = validate_identity(identity)
    if not isinstance(password, str) or not password:
        raise ValueError('Base Enroll cần mật khẩu backup không rỗng')
    else:
        created = now or datetime.now(timezone.utc)
        if created.tzinfo is None:
            raise ValueError('Thời điểm tạo base cần timezone')
        else:
            created = created.astimezone(timezone.utc).replace(tzinfo=None)
            root = Path(root)
            if root.name != identity['UniqueDeviceID']:
                raise ValueError('Thư mục base Enroll phải mang UDID máy đích')
            else:
                root.parent.mkdir(parents=True, exist_ok=True)
                root.mkdir(mode=448)
                try:
                    _write_base(root, identity, password, created)
                    return validate_enrollment_base(root, identity, password)
                except BaseException:
                    shutil.rmtree(root)
                    raise
