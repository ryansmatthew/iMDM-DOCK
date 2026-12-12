# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\backup_crypto.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Encrypted iOS backup — chiều ENCRYPT (iOSbackup chỉ có decrypt).\n\niOS 26 validate digest per-file khi restore backup UNENCRYPTED → sửa file = fail 205.\nBackup ENCRYPTED dùng keybag + per-file wrapped key làm integrity → iOS 26 chấp nhận.\n(Reverse-engineer từ template AnyUnlock anyunlockmdm_17above, password \"a\" — xem\ndocs/ANYUNLOCK-RE-ios26.md §2c.)\n\nModule này bọc một backup ĐÃ MÃ HOÁ (device tự tạo khi bật encryption) và cho phép:\n  - đọc plaintext file (qua iOSbackup)\n  - ghi đè file: mã hoá lại nội dung mới bằng CHÍNH per-file key cũ (không đổi keybag)\n  - xoá file\n  - re-encrypt Manifest.db sau khi sửa\nChỉ đụng vài file quản lý; toàn bộ file khác giữ nguyên như device đã mã hoá.\n\nScheme (khớp iOSbackup decrypt):\n  - key derive: PBKDF2-SHA256(pwd, DPSL, DPIC) → PBKDF2-SHA1(., SALT, ITER)  [iOS ≥10.2]\n  - class key: AESUnwrap(decryptionKey, WPKY)\n  - per-file key: AESUnwrap(classKey, MBFile.EncryptionKey[0x28])\n  - file content: AES-256-CBC, IV = 16 byte 0, PKCS#7; Size = độ dài sau unpad\n  - Manifest.db: giữ cơ chế block-align riêng, không dùng quy tắc payload file\n"""
from __future__ import annotations
import hashlib
import plistlib
import shutil
import sqlite3
import struct
import tempfile
from pathlib import Path
from typing import Any
import NSKeyedUnArchiver
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
from iOSbackup import iOSbackup
from .mbfile import set_mbfile_digest, set_mbfile_size
def _mbfile_data(blob: bytes) -> dict:
    """Deserialize MBFile blob (resolve UID) -> dict có Size/ProtectionClass/EncryptionKey."""
    m = NSKeyedUnArchiver.unserializeNSKeyedArchiver(blob)
    if '$version' in m and m.get('$version') == 100000:
        return m['$objects'][1]
    else:
        return m
BLOCK = 16
ZERO_IV = b'\x00' * BLOCK
def _pad_block(data: bytes) -> bytes:
    """Block-align Manifest.db only; never use this for regular-file payloads."""
    r = len(data) % BLOCK
    if r == 0:
        return data
    else:
        return data + b'\x00' * (BLOCK - r)
def _encrypt_file(plain: bytes, key: bytes) -> bytes:
    """Regular-file payloads require PKCS#7, including a full aligned block.\n\n    Verified against the bundled donor and device-created B0 payloads. iOS can\n    write zero padding to disk despite MBFile.Size; Size is not an unpad method.\n    """
    return AES.new(key, AES.MODE_CBC, ZERO_IV).encrypt(pad(plain, BLOCK, style='pkcs7'))
def _decrypt_file(ciphertext: bytes, key: bytes, declared_size: int) -> bytes:
    """Strict restore-format validation: no truncation or legacy zero fallback."""
    if type(declared_size) is not int or declared_size < 0:
        raise ValueError('MBFile.Size phải là số nguyên không âm')
    else:
        if not ciphertext or len(ciphertext) % BLOCK:
            raise ValueError('Payload mã hoá không đủ AES blocks')
        else:
            padded = AES.new(key, AES.MODE_CBC, ZERO_IV).decrypt(ciphertext)
            try:
                plain = unpad(padded, BLOCK, style='pkcs7')
            except ValueError as exc:
                raise ValueError('Payload backup không có PKCS#7 padding hợp lệ') from exc
            if len(plain) != declared_size:
                raise ValueError('Payload backup sau unpad không khớp MBFile.Size')
            else:
                return plain
def _keybag_tlvs(blob: bytes) -> list[tuple[bytes, bytes]]:
    """Parse BackupKeyBag TLVs while preserving their original order."""
    out = []
    offset = 0
    while offset < len(blob):
        if offset + 8 > len(blob):
            raise ValueError('BackupKeyBag TLV header bị cắt')
        tag = blob[offset:offset + 4]
        size = struct.unpack('>I', blob[offset + 4:offset + 8])[0]
        end = offset + 8 + size
        if end > len(blob):
            raise ValueError(f'BackupKeyBag TLV {tag!r} bị cắt')
        out.append((tag, blob[offset + 8:end]))
        offset = end
    return out
def _build_keybag_tlvs(items: list[tuple[bytes, bytes]]) -> bytes:
    return b''.join((tag + struct.pack('>I', len(data)) + data for tag, data in items))
def _derive_backup_key(password: str, attrs: dict[bytes, bytes | int]) -> bytes:
    """Derive the passcode-wrapping key used by iOS 10.2+ backup keybags."""
    raw = password.encode('utf-8')
    dpic = attrs.get(b'DPIC')
    dpsl = attrs.get(b'DPSL')
    if dpic is not None and dpsl is not None:
            raw = hashlib.pbkdf2_hmac('sha256', raw, bytes(dpsl), int(dpic), 32)
    return hashlib.pbkdf2_hmac('sha1', raw, bytes(attrs[b'SALT']), int(attrs[b'ITER']), 32)
def change_backup_password(root: str | Path, old_password: str, new_password: str) -> None:
    """Re-wrap BackupKeyBag class keys with a new password.\n\n    Class keys, ManifestKey and per-file keys stay unchanged, so no backup content\n    needs to be decrypted or re-encrypted.\n    """
    root = Path(root)
    manifest_path = root / 'Manifest.plist'
    manifest = plistlib.loads(manifest_path.read_bytes())
    if not manifest.get('IsEncrypted'):
        raise ValueError('Template không phải encrypted backup')
    else:
        items = _keybag_tlvs(bytes(manifest['BackupKeyBag']))
        attrs = {}
        for tag, data in items:
            attrs[tag] = struct.unpack('>I', data)[0] if len(data) == 4 else data
        old_key = _derive_backup_key(old_password, attrs)
        new_key = _derive_backup_key(new_password, attrs)
        current_wrap = 0
        changed = 0
        updated = []
        for tag, data in items:
            if tag == b'WRAP':
                current_wrap = struct.unpack('>I', data)[0]
            else:
                if tag == b'WPKY' and current_wrap & 2:
                        try:
                            class_key = AES.new(old_key, AES.MODE_KW).unseal(data)
                            data = AES.new(new_key, AES.MODE_KW).seal(class_key)
                        except ValueError as e:
                            raise ValueError('Backup password cũ không đúng') from e
                        changed += 1
            updated.append((tag, data))
        if not changed:
            raise ValueError('BackupKeyBag không có class key được bảo vệ bằng password')
        else:
            manifest['BackupKeyBag'] = _build_keybag_tlvs(updated)
            manifest_path.write_bytes(plistlib.dumps(manifest, fmt=plistlib.FMT_BINARY))
class EncryptedBackup:
    """Bọc thư mục backup ĐÃ MÃ HOÁ; sửa file quản lý tại chỗ, giữ nguyên keybag."""
    def __init__(self, root: str | Path, password: str):
        self.root = Path(root)
        self.password = password
        self._ib = iOSbackup(udid=self.root.name, cleartextpassword=password, backuproot=str(self.root.parent))
        self._manifest_plist = plistlib.loads((self.root / 'Manifest.plist').read_bytes())
        self._db_path = self.root / 'Manifest.db'
        self._tmpdir = tempfile.TemporaryDirectory(prefix='imdm-manifest-')
        self._plain_db = self._decrypt_manifest_db()
        self._con = sqlite3.connect(self._plain_db)
        self._con.execute('PRAGMA journal_mode=DELETE')
        self._dirty = False
    def _manifest_key(self) -> bytes:
        mk = self._manifest_plist['ManifestKey']
        cls = int.from_bytes(mk[:4], 'little')
        wrapped = mk[4:]
        if len(wrapped) == 40:
            return self._ib.unwrapKeyForClass(cls, wrapped)
        else:
            return iOSbackup.AESUnwrap(self._ib.classKeys[cls][b'KEY'], wrapped)
    def _decrypt_manifest_db(self) -> Path:
        enc = self._db_path.read_bytes()
        key = self._manifest_key()
        dec = AES.new(key, AES.MODE_CBC, ZERO_IV).decrypt(enc[:len(enc) // BLOCK * BLOCK])
        out = Path(self._tmpdir.name) / 'Manifest.db'
        out.write_bytes(dec)
        return out
    def _encrypt_manifest_db(self) -> None:
        plain = self._plain_db.read_bytes()
        key = self._manifest_key()
        enc = AES.new(key, AES.MODE_CBC, ZERO_IV).encrypt(_pad_block(plain))
        self._db_path.write_bytes(enc)
    def _backing(self, file_id: str) -> Path:
        p = self.root / file_id[:2] / file_id
        if p.exists():
            return p
        else:
            return self.root / file_id
    def _row(self, domain: str, rel: str):
        return self._con.execute('SELECT fileID, file FROM Files WHERE domain=? AND relativePath=?', (domain, rel)).fetchone()
    def _file_key(self, mbfile_blob: bytes) -> tuple[int, bytes]:
        """Trả (protection_class, per-file key) — mirror iOSbackup getFileDecryptedCopy."""
        fd = _mbfile_data(mbfile_blob)
        if 'EncryptionKey' not in fd:
            raise ValueError('MBFile không có EncryptionKey (file không mã hoá / folder?)')
        else:
            enc = bytes(fd['EncryptionKey'])[4:]
            cls = fd['ProtectionClass']
            return (cls, self._ib.unwrapKeyForClass(cls, enc))
    def read_file(self, domain: str, rel: str) -> bytes | None:
        """Read a regular file with strict padding and declared-size checks.\n\n        Missing entries return None; malformed encrypted payloads raise. Legacy\n        zero-padded experiment artifacts are deliberately not accepted here.\n        """
        row = self._row(domain, rel)
        if not row:
            return
        else:
            file_id, blob = row
            fd = _mbfile_data(blob)
            _cls, key = self._file_key(blob)
            return _decrypt_file(self._backing(file_id).read_bytes(), key, fd.get('Size'))
    def read_plist(self, domain: str, rel: str) -> Any | None:
        """Read a valid plist, or None for missing/invalid file or padding/size.\n\n        This keeps the existing invalid-plist sentinel, but no longer silently\n        truncates zero-padded artifacts into apparently valid restore payloads.\n        For forensic analysis of old artifacts, use an explicit raw decoder.\n        """
        try:
            plain = self.read_file(domain, rel)
        except ValueError:
            return None
        if plain is None:
            return
        else:
            try:
                return plistlib.loads(plain)
            except Exception:
                return None
    def rewrite_plist(self, domain: str, rel: str, new_obj: Any, *, refresh_digest: bool=False) -> bool:
        """Mã hoá lại file plist với per-file key cũ; cập nhật Size trong Manifest.db."""
        row = self._row(domain, rel)
        if not row:
            return False
        else:
            file_id, blob = row
            _cls, key = self._file_key(blob)
            plain = plistlib.dumps(new_obj, fmt=plistlib.FMT_BINARY)
            enc = _encrypt_file(plain, key)
            updated = set_mbfile_size(blob, len(plain))
            if refresh_digest:
                updated = set_mbfile_digest(updated, hashlib.sha1(enc).digest())
            bf = self._backing(file_id)
            bf.parent.mkdir(parents=True, exist_ok=True)
            bf.write_bytes(enc)
            self._con.execute('UPDATE Files SET file=? WHERE fileID=?', (updated, file_id))
            self._dirty = True
            return True
    def delete(self, domain: str, rel: str) -> bool:
        row = self._row(domain, rel)
        if not row:
            return False
        else:
            file_id = row[0]
            self._con.execute('DELETE FROM Files WHERE fileID=?', (file_id,))
            bf = self._backing(file_id)
            if bf.exists():
                bf.unlink()
            self._dirty = True
            return True
    def iter_files(self, *, include_roots: bool=False):
        where = '' if include_roots else ' WHERE relativePath!=\'\''
        for fid, dom, rel, flags in self._con.execute('SELECT fileID, domain, relativePath, flags FROM Files' + where):
            yield fid, dom, rel, flags
    def compact(self) -> None:
        """Reclaim deleted manifest rows before re-encrypting on close."""
        self._con.commit()
        self._dirty = True
        self._con.execute('VACUUM')
    def close(self) -> None:
        self._con.commit()
        self._con.close()
        if self._dirty:
            self._encrypt_manifest_db()
        self._tmpdir.cleanup()
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
def copy_encrypted_backup(src: str | Path, dst: str | Path, password: str) -> EncryptedBackup:
    src, dst = (Path(src), Path(dst))
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    return EncryptedBackup(dst, password)
