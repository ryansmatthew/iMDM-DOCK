from PySide6.QtWidgets import QDialog

from imdm_dock.core import update
from imdm_dock.core.licensing import VersionInfo
from imdm_dock.gui.activation_dialog import UpdateRequiredDialog


def test_required_update_one_click_launches_verified_msi(monkeypatch, tmp_path, qapp):
    msi = tmp_path / 'iMDM-Dock-2.1.3-win-x64.msi'
    msi.write_bytes(b'msi')
    launched = []
    monkeypatch.setattr(update, 'launch_msi_after_exit', launched.append)
    dialog = UpdateRequiredDialog('2.0.3', VersionInfo(version='2.1.3'))

    assert dialog.download.text() == 'Tải và cài bản mới'
    dialog._completed(msi)

    assert launched == [msi]
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_required_update_error_allows_retry(qapp):
    dialog = UpdateRequiredDialog('2.0.3', VersionInfo(version='2.1.3'))
    dialog.download.setEnabled(False)
    dialog.close_button.setEnabled(False)

    dialog._completed(update.UpdateError('download failed'))

    assert dialog.download.isEnabled()
    assert dialog.close_button.isEnabled()
    assert dialog.result() == QDialog.DialogCode.Rejected
