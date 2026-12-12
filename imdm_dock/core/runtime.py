# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\runtime.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Đường dẫn runtime và dependency resolver cho CLI/desktop package."""
from __future__ import annotations
import shutil
import sys
from datetime import datetime
from pathlib import Path
APP_NAME = 'iMDM Dock'
DEFAULT_PASSWORD = 'imdm'
PACKAGE_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TEMPLATE = PACKAGE_ROOT / 'templates' / 'ios17plus'
def default_runs_root() -> Path:
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / APP_NAME / 'Runs'
    else:
        if sys.platform == 'win32':
            return Path.home() / 'AppData' / 'Local' / APP_NAME / 'Runs'
        else:
            return Path.home() / '.local' / 'share' / APP_NAME / 'Runs'
def create_run_directory(serial_suffix: str='device', root: Path | None=None) -> Path:
    base = root or default_runs_root()
    safe_suffix = ''.join((c for c in serial_suffix if c.isalnum() or c in '-_'))[(-12):] or 'device'
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    candidate = base / f'{stamp}-{safe_suffix}'
    index = 1
    while candidate.exists():
        candidate = base / f'{stamp}-{safe_suffix}-{index}'
        index += 1
    candidate.mkdir(parents=True, exist_ok=False)
    return candidate
def resolve_idevicebackup2(explicit: Path | None=None) -> Path | None:
    candidates = []
    if explicit is not None:
        candidates.append(explicit)
    bundle_root = Path(getattr(sys, '_MEIPASS', PACKAGE_ROOT))
    executable_root = Path(sys.executable).resolve().parent
    names = ['idevicebackup2.exe', 'idevicebackup2'] if sys.platform == 'win32' else ['idevicebackup2']
    for name in names:
        candidates.extend([
            bundle_root / 'resources' / 'bin' / name,
            bundle_root / 'bin' / name,
            executable_root / 'resources' / 'bin' / name,
            PACKAGE_ROOT / 'bin' / name,
        ])
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    found = shutil.which('idevicebackup2')
    return Path(found) if found else None
