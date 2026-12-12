# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\mbfile.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""MBFile blob helpers — đọc/ghi metadata trong cột Files.file của Manifest.db.\n\nCột `file` là NSKeyedArchiver bplist của object MBFile (Size/Mode/EncryptionKey/...).\nbackup_crypto cần cập nhật `Size` khi ghi đè nội dung file.\n"""
from __future__ import annotations
import plistlib
def _mbfile_record(archive: dict) -> dict:
    """Object MBFile trong $objects (dict có key \'Size\' & \'Mode\')."""
    for obj in archive.get('$objects', []):
        if isinstance(obj, dict) and 'Size' in obj and ('Mode' in obj):
                    return obj
    raise ValueError('Không tìm thấy MBFile record trong blob')
def set_mbfile_size(blob: bytes, new_size: int) -> bytes:
    """Trả blob mới với Size = new_size, giữ nguyên mọi trường khác (UID an toàn qua plistlib)."""
    archive = plistlib.loads(blob)
    _mbfile_record(archive)['Size'] = new_size
    return plistlib.dumps(archive, fmt=plistlib.FMT_BINARY)
def set_mbfile_digest(blob: bytes, digest: bytes) -> bytes:
    """Update an existing SHA-1 digest without changing shared archive objects."""
    if len(digest) != 20:
        raise ValueError('Digest phải là SHA-1 20 bytes')
    else:
        archive = plistlib.loads(blob)
        record = _mbfile_record(archive)
        current = record.get('Digest')
        if isinstance(current, plistlib.UID):
            objects = archive['$objects']
            if current.data >= len(objects) or not isinstance(objects[current.data], bytes):
                raise ValueError('Digest archive không được hỗ trợ')
            else:
                record['Digest'] = plistlib.UID(len(objects))
                objects.append(digest)
        else:
            if isinstance(current, bytes):
                record['Digest'] = digest
            else:
                raise ValueError('Thiếu Digest hoặc định dạng không được hỗ trợ')
        return plistlib.dumps(archive, fmt=plistlib.FMT_BINARY)