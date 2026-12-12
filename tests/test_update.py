import base64
import hashlib
import io
import json
import urllib.error
from pathlib import Path

import pytest

from imdm_dock.core import update


class Response:
    def __init__(self, data: bytes, *, length: bool = True):
        self.data = io.BytesIO(data)
        self.headers = {'Content-Length': str(len(data))} if length else {}

    def read(self, size: int = -1) -> bytes:
        return self.data.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def _release(version='2.1.4', *, stable=True):
    return {
        'tag_name': 'v' + version,
        'draft': not stable,
        'prerelease': False,
        'body': 'Release notes',
        'assets': [
            {'name': 'update-manifest.json', 'browser_download_url': 'https://github.com/ryansmatthew/iMDM-DOCK/releases/download/v' + version + '/update-manifest.json'},
            {'name': 'update-manifest.sig', 'browser_download_url': 'https://github.com/ryansmatthew/iMDM-DOCK/releases/download/v' + version + '/update-manifest.sig'},
            {'name': f'iMDM-Dock-{version}-win-x64.msi', 'browser_download_url': 'https://github.com/ryansmatthew/iMDM-DOCK/releases/download/v' + version + f'/iMDM-Dock-{version}-win-x64.msi'},
        ],
    }


def _signed_release(monkeypatch, payload=b'new-msi', version='2.1.4'):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    key = Ed25519PrivateKey.generate()
    public = base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode('ascii')
    monkeypatch.setattr(update, 'PUBLIC_KEY_B64', public)
    manifest = json.dumps({'version': version, 'asset_name': f'iMDM-Dock-{version}-win-x64.msi',
                           'sha256': hashlib.sha256(payload).hexdigest(), 'size': len(payload)},
                          sort_keys=True, separators=(',', ':')).encode()
    return _release(version), manifest, base64.b64encode(key.sign(manifest)) + b'\n', payload


def _opener(mapping):
    def opener(request, timeout):
        url = request.full_url
        if url not in mapping:
            raise AssertionError(f'unexpected URL {url}')
        value = mapping[url]
        if isinstance(value, BaseException):
            raise value
        return Response(value)
    return opener


def test_signed_newer_release_is_discovered(monkeypatch):
    release, manifest, signature, payload = _signed_release(monkeypatch)
    opener = _opener({update.GITHUB_API: json.dumps(release).encode(),
                      release['assets'][0]['browser_download_url']: manifest,
                      release['assets'][1]['browser_download_url']: signature,
                      release['assets'][2]['browser_download_url']: payload})
    info = update.check_for_update('2.1.3', opener=opener)
    assert info is not None
    assert info.version == '2.1.4'
    assert info.asset_name == 'iMDM-Dock-2.1.4-win-x64.msi'


def test_api_403_falls_back_to_signed_latest_assets(monkeypatch, tmp_path):
    _release_data, manifest, signature, payload = _signed_release(monkeypatch)
    name = 'iMDM-Dock-2.1.4-win-x64.msi'
    opener = _opener({
        update.GITHUB_API: urllib.error.HTTPError(update.GITHUB_API, 403, 'rate limited', {}, None),
        f'{update.LATEST_DOWNLOAD}/update-manifest.json': manifest,
        f'{update.LATEST_DOWNLOAD}/update-manifest.sig': signature,
        f'{update.LATEST_DOWNLOAD}/{name}': payload,
    })

    info = update.check_for_update('2.0.3', opener=opener)
    assert info is not None
    assert info.version == '2.1.4'
    target = update.download_update(info, opener=opener, destination=tmp_path / name)
    assert target.read_bytes() == payload


def test_old_or_equal_release_is_not_offered(monkeypatch):
    release, manifest, signature, _payload = _signed_release(monkeypatch, version='2.1.3')
    assert update.check_for_update('2.1.3', opener=_opener({update.GITHUB_API: json.dumps(release).encode(),
                                                              release['assets'][0]['browser_download_url']: manifest,
                                                              release['assets'][1]['browser_download_url']: signature})) is None


def test_invalid_signature_never_offers_update(monkeypatch):
    release, manifest, _signature, _payload = _signed_release(monkeypatch)
    opener = _opener({update.GITHUB_API: json.dumps(release).encode(),
                      release['assets'][0]['browser_download_url']: manifest,
                      release['assets'][1]['browser_download_url']: base64.b64encode(b'x' * 64)})
    with pytest.raises(update.UpdateError, match='Chữ ký'):
        update.check_for_update('2.1.3', opener=opener)


def test_manifest_cannot_switch_asset_after_signature(monkeypatch):
    release, manifest, signature, _payload = _signed_release(monkeypatch)
    bad = json.loads(manifest)
    bad['asset_name'] = 'another.msi'
    opener = _opener({update.GITHUB_API: json.dumps(release).encode(),
                      release['assets'][0]['browser_download_url']: json.dumps(bad).encode(),
                      release['assets'][1]['browser_download_url']: signature})
    with pytest.raises(update.UpdateError):
        update.check_for_update('2.1.3', opener=opener)


def test_draft_prerelease_and_missing_assets_fail_closed(monkeypatch):
    monkeypatch.setattr(update, 'PUBLIC_KEY_B64', base64.b64encode(b'x' * 32).decode())
    for release in (_release(stable=False), {'tag_name': 'v2.1.4', 'draft': False, 'prerelease': False, 'assets': []}):
        with pytest.raises(update.UpdateError):
            update.check_for_update('2.1.3', opener=_opener({update.GITHUB_API: json.dumps(release).encode()}))


def test_download_verifies_size_hash_and_is_atomic(monkeypatch, tmp_path):
    release, manifest, signature, payload = _signed_release(monkeypatch)
    opener = _opener({update.GITHUB_API: json.dumps(release).encode(),
                      release['assets'][0]['browser_download_url']: manifest,
                      release['assets'][1]['browser_download_url']: signature,
                      release['assets'][2]['browser_download_url']: payload})
    info = update.check_for_update('2.1.3', opener=opener)
    target = tmp_path / info.asset_name
    result = update.download_update(info, opener=opener, destination=target)
    assert result == target
    assert target.read_bytes() == payload
    assert not list(tmp_path.glob('*.download'))


def test_bad_download_hash_removes_partial(monkeypatch, tmp_path):
    release, manifest, signature, _payload = _signed_release(monkeypatch, payload=b'expected')
    opener = _opener({update.GITHUB_API: json.dumps(release).encode(),
                      release['assets'][0]['browser_download_url']: manifest,
                      release['assets'][1]['browser_download_url']: signature,
                      release['assets'][2]['browser_download_url']: b'tampered'})
    info = update.check_for_update('2.1.3', opener=opener)
    with pytest.raises(update.UpdateError, match='SHA-256'):
        update.download_update(info, opener=opener, destination=tmp_path / info.asset_name)
    assert not list(tmp_path.iterdir())


def test_download_refuses_destination_outside_verified_name(monkeypatch, tmp_path):
    release, manifest, signature, payload = _signed_release(monkeypatch)
    opener = _opener({update.GITHUB_API: json.dumps(release).encode(),
                      release['assets'][0]['browser_download_url']: manifest,
                      release['assets'][1]['browser_download_url']: signature,
                      release['assets'][2]['browser_download_url']: payload})
    info = update.check_for_update('2.1.3', opener=opener)
    with pytest.raises(update.UpdateError):
        update.download_update(info, opener=opener, destination=tmp_path / 'other.msi')


@pytest.mark.parametrize(('candidate', 'current', 'expected'), [('2.1.10', '2.1.9', True), ('2.1.3.0', '2.1.3', False), ('2.1.3', '2.1.3', False)])
def test_version_order(candidate, current, expected):
    assert update.is_newer(candidate, current) is expected


def test_installer_opens_verified_msi_with_full_ui(monkeypatch, tmp_path):
    msi = tmp_path / 'iMDM-Dock-2.1.4-win-x64.msi'
    msi.write_bytes(b'msi')
    calls = []

    def fake_popen(command, **kwargs):
        calls.append((command, kwargs))

    monkeypatch.setattr(update.subprocess, 'Popen', fake_popen)
    update.launch_msi_after_exit(msi, parent_pid=4242)

    assert len(calls) == 1
    command, kwargs = calls[0]
    assert command == ['msiexec.exe', '/i', str(msi.resolve()), '/norestart']
    assert kwargs['close_fds'] is True


def test_installer_helper_rejects_missing_msi(tmp_path):
    with pytest.raises(update.UpdateError):
        update.launch_msi_after_exit(tmp_path / 'missing.msi', parent_pid=1)

