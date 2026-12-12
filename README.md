# Recovered iMDM Dock 2.0.3

This repository contains only the recovered Windows desktop source and its
Windows update tooling. Android projects, APKs, emulator files, and Android
development notes are deliberately outside this repository.

This is a reconstructed source tree, not the lost original repository.
See `../source-validation.json` and `../normalized-validation.json` for current
per-module verification. A compiling module is not automatically a correct one.

The source and assets come from the supplied MSI. `pyproject.toml` and this README
are newly authored reconstruction aids. Comments and original formatting are not
recoverable; most original docstrings, names and annotations remain in bytecode.

Use Python 3.12 x64. The pinned direct dependencies are based on bundled version
evidence in `../dependency-evidence.json`. Dependencies without recoverable version
metadata are left unpinned, so this is not a complete original lockfile.

Do not start the application or run device workflows before reviewing the reports.
No live server/device tests have been performed. Licensing and update checks are
preserved; the source tree does not replace the application's server backend.

The recovered `imdm_dock/core/_server.py` includes embedded signing material.
Keep the recovery private. Rotate that material through the normal server-side
process if it has been exposed; it has deliberately not been changed here.

Packaging has been verified successfully. The resulting wheel is in `dist/`.
To rebuild it after changes:

```powershell
python -m pip install build
python -m build --wheel
```

Building a wheel only packages files; it does not validate device behavior or
recreate the original signed MSI. Installer authoring/signing configuration,
backend code and the original test suite were not present in the MSI.
