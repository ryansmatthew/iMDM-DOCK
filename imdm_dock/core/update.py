"""Signed GitHub-release updater for the Windows desktop application."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .runtime import APP_NAME
from .update_public_key import PUBLIC_KEY_B64

GITHUB_REPOSITORY = 'ryansmatthew/iMDM-DOCK'
GITHUB_API = f'https://api.github.com/repos/{GITHUB_REPOSITORY}/releases/latest'
LATEST_DOWNLOAD = f'https://github.com/{GITHUB_REPOSITORY}/releases/latest/download'
MSI_NAME_RE = re.compile(r'^iMDM-Dock-([0-9]+(?:\.[0-9]+){1,3})-win-x64\.msi$')
MAX_MANIFEST_BYTES = 16 * 1024
MAX_SIGNATURE_BYTES = 1024
MAX_MSI_BYTES = 2 * 1024 * 1024 * 1024
REQUEST_TIMEOUT = 20


class UpdateError(RuntimeError):
    """An update cannot safely be offered or installed."""


class GitHubApiLimited(UpdateError):
    """The anonymous GitHub API quota is exhausted."""


@dataclass(frozen=True, slots=True)
class UpdateInfo:
    version: str
    tag: str
    notes: str
    asset_name: str
    asset_url: str
    sha256: str
    size: int


def _version(value: str) -> tuple[int, ...]:
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]+(?:\.[0-9]+){1,3}', value):
        raise UpdateError('Phiên bản cập nhật không hợp lệ.')
    return tuple(int(part) for part in value.split('.'))


def is_newer(candidate: str, current: str) -> bool:
    left, right = _version(candidate), _version(current)
    width = max(len(left), len(right))
    return left + (0,) * (width - len(left)) > right + (0,) * (width - len(right))


def _request(url: str, *, opener: Callable[..., object]=urllib.request.urlopen) -> bytes:
    request = urllib.request.Request(url, headers={
        'Accept': 'application/vnd.github+json',
        'User-Agent': f'iMDM-Dock-Updater/{GITHUB_REPOSITORY}',
    })
    try:
        with opener(request, timeout=REQUEST_TIMEOUT) as response:
            length = response.headers.get('Content-Length')
            if length is not None and (not length.isdecimal() or int(length) > MAX_MANIFEST_BYTES):
                raise UpdateError('Phản hồi cập nhật quá lớn.')
            data = response.read(MAX_MANIFEST_BYTES + 1)
    except urllib.error.HTTPError as error:
        if error.code == 403 and url == GITHUB_API:
            raise GitHubApiLimited('GitHub API đang giới hạn truy cập.') from error
        if error.code == 404:
            raise UpdateError('Chưa có GitHub Release nào được công bố.') from error
        raise UpdateError(f'Không kiểm tra được bản cập nhật (HTTP {error.code}).') from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise UpdateError('Không kết nối được GitHub để kiểm tra cập nhật.') from error
    if len(data) > MAX_MANIFEST_BYTES:
        raise UpdateError('Phản hồi cập nhật quá lớn.')
    return data


def _json(data: bytes) -> dict:
    try:
        decoded = data.decode('utf-8')
        value = json.loads(decoded)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise UpdateError('Dữ liệu GitHub Release không hợp lệ.') from error
    if not isinstance(value, dict):
        raise UpdateError('Dữ liệu GitHub Release không hợp lệ.')
    return value


def _asset_map(release: dict) -> dict[str, str]:
    assets = release.get('assets')
    if not isinstance(assets, list) or len(assets) > 32:
        raise UpdateError('Danh sách file cập nhật không hợp lệ.')
    result: dict[str, str] = {}
    for asset in assets:
        if not isinstance(asset, dict):
            raise UpdateError('Danh sách file cập nhật không hợp lệ.')
        name, url = asset.get('name'), asset.get('browser_download_url')
        if not isinstance(name, str) or not isinstance(url, str) or name in result:
            raise UpdateError('Danh sách file cập nhật không hợp lệ.')
        if not url.startswith('https://github.com/'):
            raise UpdateError('URL file cập nhật không an toàn.')
        result[name] = url
    return result


def _public_key():
    try:
        encoded = base64.b64decode(PUBLIC_KEY_B64, validate=True)
        if len(encoded) != 32:
            raise ValueError()
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        return Ed25519PublicKey.from_public_bytes(encoded)
    except (ImportError, ValueError, TypeError) as error:
        raise UpdateError('Updater chưa được cấu hình public key phát hành.') from error


def _verified_manifest(manifest: bytes, signature: bytes) -> dict:
    try:
        decoded = base64.b64decode(signature.strip(), validate=True)
        if len(decoded) != 64:
            raise ValueError()
        _public_key().verify(decoded, manifest)
    except UpdateError:
        raise
    except Exception as error:
        raise UpdateError('Chữ ký bản cập nhật không hợp lệ.') from error
    return _json(manifest)


def _direct_update(current_version: str, *, opener: Callable[..., object]) -> UpdateInfo | None:
    """Use signed latest-release assets when GitHub's anonymous API is rate-limited."""
    manifest = _request(f'{LATEST_DOWNLOAD}/update-manifest.json', opener=opener)
    signature = _request(f'{LATEST_DOWNLOAD}/update-manifest.sig', opener=opener)
    if len(signature) > MAX_SIGNATURE_BYTES:
        raise UpdateError('Chữ ký cập nhật quá lớn.')
    data = _verified_manifest(manifest, signature)
    required = {'version', 'asset_name', 'sha256', 'size'}
    if set(data) != required:
        raise UpdateError('Manifest cập nhật có trường không hợp lệ.')
    version = data['version']
    name = data['asset_name']
    digest = data['sha256']
    size = data['size']
    if not isinstance(version, str) or not isinstance(name, str) or not isinstance(digest, str) or not isinstance(size, int):
        raise UpdateError('Manifest cập nhật không hợp lệ.')
    match = MSI_NAME_RE.fullmatch(name)
    if match is None or match.group(1) != version or not re.fullmatch(r'[0-9a-f]{64}', digest) or not 0 < size <= MAX_MSI_BYTES:
        raise UpdateError('Manifest cập nhật không an toàn.')
    if not is_newer(version, current_version):
        return None
    return UpdateInfo(version, f'v{version}', '', name, f'{LATEST_DOWNLOAD}/{name}', digest, size)


def check_for_update(current_version: str, *, opener: Callable[..., object]=urllib.request.urlopen) -> UpdateInfo | None:
    """Fetch and verify the latest stable release; failures never permit install."""
    _version(current_version)
    try:
        release = _json(_request(GITHUB_API, opener=opener))
    except GitHubApiLimited:
        return _direct_update(current_version, opener=opener)
    if release.get('draft') is not False or release.get('prerelease') is not False:
        raise UpdateError('GitHub Release mới nhất chưa phải bản stable công khai.')
    tag = release.get('tag_name')
    if not isinstance(tag, str) or not tag.startswith('v'):
        raise UpdateError('GitHub Release thiếu tag phiên bản hợp lệ.')
    release_version = tag[1:]
    _version(release_version)
    if not is_newer(release_version, current_version):
        return None
    assets = _asset_map(release)
    manifest_url = assets.get('update-manifest.json')
    signature_url = assets.get('update-manifest.sig')
    if manifest_url is None or signature_url is None:
        raise UpdateError('Release thiếu manifest cập nhật đã ký.')
    manifest = _request(manifest_url, opener=opener)
    signature = _request(signature_url, opener=opener)
    if len(signature) > MAX_SIGNATURE_BYTES:
        raise UpdateError('Chữ ký cập nhật quá lớn.')
    data = _verified_manifest(manifest, signature)
    required = {'version', 'asset_name', 'sha256', 'size'}
    if set(data) != required:
        raise UpdateError('Manifest cập nhật có trường không hợp lệ.')
    version, name, digest, size = data['version'], data['asset_name'], data['sha256'], data['size']
    if version != release_version or not isinstance(name, str) or not isinstance(digest, str) or not isinstance(size, int):
        raise UpdateError('Manifest cập nhật không khớp Release.')
    match = MSI_NAME_RE.fullmatch(name)
    if match is None or match.group(1) != version or not re.fullmatch(r'[0-9a-f]{64}', digest) or not 0 < size <= MAX_MSI_BYTES:
        raise UpdateError('Manifest cập nhật không an toàn.')
    asset_url = assets.get(name)
    if asset_url is None:
        raise UpdateError('Release thiếu file MSI được ký trong manifest.')
    notes = release.get('body')
    if not isinstance(notes, str):
        notes = ''
    return UpdateInfo(version, tag, notes[:8000], name, asset_url, digest, size)


def _updates_dir() -> Path:
    from .licensing import config_dir
    path = config_dir() / 'updates'
    path.mkdir(parents=True, exist_ok=True)
    return path


def download_update(info: UpdateInfo, *, opener: Callable[..., object]=urllib.request.urlopen,
                    destination: Path | None=None, progress: Callable[[int, int], None] | None=None) -> Path:
    """Download a verified MSI atomically. The caller must still obtain consent to install."""
    if not isinstance(info, UpdateInfo):
        raise TypeError('Expected verified update information.')
    target = destination or _updates_dir() / info.asset_name
    target = target.resolve()
    if target.name != info.asset_name or target.suffix.lower() != '.msi':
        raise UpdateError('Đường dẫn lưu cập nhật không an toàn.')
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.is_file() and target.stat().st_size == info.size:
        with target.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() == info.sha256:
                return target
    temp_path: Path | None = None
    try:
        request = urllib.request.Request(info.asset_url, headers={'Accept': 'application/octet-stream', 'User-Agent': f'iMDM-Dock-Updater/{GITHUB_REPOSITORY}'})
        with opener(request, timeout=REQUEST_TIMEOUT) as response:
            temp_fd, temp_name = tempfile.mkstemp(prefix=info.asset_name + '.', suffix='.download', dir=target.parent)
            temp_path = Path(temp_name)
            digest = hashlib.sha256()
            received = 0
            with os.fdopen(temp_fd, 'wb') as output:
                while True:
                    block = response.read(1024 * 1024)
                    if not block:
                        break
                    received += len(block)
                    if received > info.size:
                        raise UpdateError('File MSI tải về lớn hơn manifest.')
                    digest.update(block)
                    output.write(block)
                    if progress is not None:
                        progress(received, info.size)
                output.flush()
                os.fsync(output.fileno())
        if received != info.size or digest.hexdigest() != info.sha256:
            raise UpdateError('SHA-256 của MSI tải về không khớp manifest.')
        os.replace(temp_path, target)
        temp_path = None
        return target
    except UpdateError:
        raise
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise UpdateError('Không tải được bản cập nhật.') from error
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass


def launch_msi_after_exit(msi: Path, parent_pid: int | None=None) -> None:
    """Open the verified MSI with full Windows Installer UI."""
    if sys.platform != 'win32':
        raise UpdateError('Chỉ hỗ trợ cài MSI tự động trên Windows.')
    path = Path(msi).resolve()
    if not path.is_file() or path.suffix.lower() != '.msi':
        raise UpdateError('Không tìm thấy MSI đã xác minh.')
    try:
        subprocess.Popen(
            ['msiexec.exe', '/i', str(path), '/norestart'],
            close_fds=True,
            creationflags=getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0),
        )
    except OSError as error:
        raise UpdateError('Không thể khởi chạy Windows Installer.') from error


def _launch_msi_after_exit_legacy(msi: Path, parent_pid: int | None=None) -> None:
    """Create a temporary cmd helper so msiexec starts after this frozen EXE exits."""
    if sys.platform != 'win32':
        raise UpdateError('Chỉ hỗ trợ cài MSI tự động trên Windows.')
    path = Path(msi).resolve()
    if not path.is_file() or path.suffix.lower() != '.msi':
        raise UpdateError('Không tìm thấy MSI đã xác minh.')
    pid = os.getpid() if parent_pid is None else parent_pid
    if not isinstance(pid, int) or pid < 1:
        raise UpdateError('PID ứng dụng không hợp lệ.')
    # Paths are quoted and cannot contain a quote on Windows; the script itself is external to the frozen EXE.
    if '"' in str(path):
        raise UpdateError('Đường dẫn MSI không an toàn.')
    script = Path(tempfile.gettempdir()) / f'imdm-update-{pid}-{time.time_ns()}.cmd'
    content = '\r\n'.join((
        '@echo off',
        'setlocal EnableExtensions DisableDelayedExpansion',
        f'set "PARENT_PID={pid}"',
        ':wait_for_parent',
        'tasklist /FI "PID eq %PARENT_PID%" /NH | findstr /R /C:"^[^ ]*[ ]*%PARENT_PID% " >nul',
        'if not errorlevel 1 (timeout /t 1 /nobreak >nul & goto wait_for_parent)',
        f'msiexec.exe /i "{path}" /passive /norestart',
        'set "RESULT=%ERRORLEVEL%"',
        'del "%~f0"',
        'exit /b %RESULT%',
        '',
    ))
    try:
        script.write_text(content, encoding='ascii', newline='')
        subprocess.Popen(['cmd.exe', '/d', '/c', str(script)], close_fds=True,
                         creationflags=getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0))
    except OSError as error:
        try:
            script.unlink(missing_ok=True)
        except OSError:
            pass
        raise UpdateError('Không thể khởi chạy Windows Installer.') from error

