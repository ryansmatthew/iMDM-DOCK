# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\setup_control.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Generate an empty restore control to investigate Setup/migration side effects.\n\nNo file or domain-directory entries are sent. A restore still changes device\nstate: this is NOT an enrollment fix or a promise of a no-op on the iPhone.\nThe existing enrollment base validator remains strict about its four rows.\n"""
from __future__ import annotations
import hashlib
import shutil
from datetime import datetime
from pathlib import Path
from .backup_base import BASE_VERSION, ENVELOPE_FILES, MANIFEST_DB_VERSION, _validate_envelope, build_enrollment_base, validate_identity
from .backup_crypto import EncryptedBackup
CONTROL_VERSION = 1
VARIANT = 'setup-only-control'
def validate_setup_control(root: Path, identity: dict, password: str) -> dict:
    """Require an encrypted schema-v2 database with zero rows and no payload."""
    root = Path(root)
    identity = validate_identity(identity)
    allowed = {Path(name) for name in ENVELOPE_FILES}
    entries = list(root.rglob('*'))
    if root.is_symlink() or any((p.is_symlink() or not p.is_file() for p in entries)) or {p.relative_to(root) for p in entries} != allowed:
        raise ValueError('Setup control chỉ được chứa bốn file envelope, không có payload/thư mục')
    envelope = _validate_envelope(root, identity)
    with EncryptedBackup(root, password) as backup:
        con = backup._con
        db_version = con.execute('PRAGMA user_version').fetchone()[0]
        if db_version != MANIFEST_DB_VERSION:
            raise ValueError(f'Manifest.db control: user_version phải là {MANIFEST_DB_VERSION}')
        else:
            if con.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('Manifest.db control không hợp lệ')
            else:
                if con.execute('SELECT COUNT(*) FROM Files').fetchone()[0] or con.execute('SELECT COUNT(*) FROM Properties').fetchone()[0]:
                    raise ValueError('Setup control phải có 0 manifest rows và 0 properties')
    return {
        'variant': VARIANT, 'control_version': CONTROL_VERSION, 'base_version': BASE_VERSION,
        **envelope, 'manifest_db_user_version': db_version, 'target_identity': identity,
        'source_template': None, 'generated_keybag': True, 'manifest_row_count': 0,
        'regular_file_count': 0, 'directory_entry_count': 0, 'payload_domains': [],
        'metadata': [], 'contains_migration_metadata': False, 'contains_purplebuddy': False,
        'contains_mdm_identity': False, 'host_format_verified': True,
        'encrypted_roundtrip_verified': True, 'requires_remove_false': True,
        'device_restore_verified': False, 'device_migration_preservation_verified': False,
        'enrollment_verified': False, 'data_preservation_verified': False,
        'purpose': 'Measure restore/Setup side effects without targeting ConfigurationProfiles',
        'files': [{'path': str(p), 'bytes': (root / p).stat().st_size,
                   'sha256': hashlib.sha256((root / p).read_bytes()).hexdigest()}
                  for p in sorted(allowed)],
    }
def build_setup_control(root: Path, identity: dict, password: str, *, now: datetime | None=None) -> dict:
    """Generate/validate a fresh base on the host, then remove its entire payload.\n\n    Reuse the tested keybag/envelope recipe. No USB, B0, donor, or existing output\n    is read. The temporary cloud payload never reaches the phone. VACUUM removes\n    deleted record bytes from the generated database before re-encryption.\n    """
    root = Path(root)
    build_enrollment_base(root, identity, password, now=now)
    try:
        with EncryptedBackup(root, password) as backup:
            rows = list(backup.iter_files(include_roots=True))
            for _fid, domain, path, _flags in rows:
                if not backup.delete(domain, path):
                    raise ValueError('Không loại bỏ được payload của setup control')
            backup._con.commit()
            backup._con.execute('VACUUM')
        for path in root.iterdir():
            if path.is_dir():
                path.rmdir()
        return validate_setup_control(root, identity, password)
    except BaseException:
        shutil.rmtree(root)
        raise
