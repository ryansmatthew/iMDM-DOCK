"""Build a signed GitHub Release payload from an already-built MSI."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization

MSI_RE = re.compile(r'^iMDM-Dock-([0-9]+(?:\.[0-9]+){1,3})-win-x64\.msi$')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--msi', type=Path, required=True)
    parser.add_argument('--private-key', type=Path, required=True)
    parser.add_argument('--repository', default='ryansmatthew/iMDM-DOCK')
    parser.add_argument('--notes-file', type=Path)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    msi = args.msi.resolve()
    match = MSI_RE.fullmatch(msi.name)
    if not msi.is_file() or match is None:
        raise SystemExit('MSI must use iMDM-Dock-X.Y.Z-win-x64.msi naming.')
    key_path = args.private_key.expanduser().resolve()
    if not key_path.is_file():
        raise SystemExit('Private signing key not found.')
    private = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    version = match.group(1)
    manifest = json.dumps({'version': version, 'asset_name': msi.name,
                           'sha256': hashlib.file_digest(msi.open('rb'), 'sha256').hexdigest(),
                           'size': msi.stat().st_size}, sort_keys=True, separators=(',', ':')).encode('utf-8')
    signature = base64.b64encode(private.sign(manifest)) + b'\n'
    with tempfile.TemporaryDirectory(prefix='imdm-release-') as directory:
        root = Path(directory)
        manifest_path, signature_path = root / 'update-manifest.json', root / 'update-manifest.sig'
        manifest_path.write_bytes(manifest)
        signature_path.write_bytes(signature)
        command = ['gh', 'release', 'create', 'v' + version, str(msi), str(manifest_path), str(signature_path), '--repo', args.repository, '--title', 'iMDM Dock ' + version]
        if args.notes_file:
            command += ['--notes-file', str(args.notes_file.resolve())]
        else:
            command += ['--generate-notes']
        print(' '.join(repr(part) for part in command))
        if not args.dry_run:
            subprocess.run(command, check=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
