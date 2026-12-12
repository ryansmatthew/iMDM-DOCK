# Reconstructed Windows onedir build. No test mocks are included.
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, copy_metadata

root = Path(SPECPATH)
datas = [(str(root / 'imdm_dock/gui/assets'), 'imdm_dock/gui/assets'),
         (str(root / 'imdm_dock/templates'), 'imdm_dock/templates')]
binaries = []
hiddenimports = []
for package in ('pymobiledevice3', 'certifi', 'readchar'):
    data, binary, hidden = collect_all(package)
    datas += data
    binaries += binary
    hiddenimports += hidden
datas += copy_metadata('pymobiledevice3', recursive=True)
a = Analysis([str(root / 'app.py')], pathex=[str(root)], binaries=binaries,
             datas=datas, hiddenimports=hiddenimports, excludes=['pytest'],
             noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='iMDM-Dock-Recovered',
          console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name='iMDM-Dock-Recovered', upx=False)
