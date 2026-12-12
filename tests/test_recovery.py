import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest

from imdm_dock.core import workflow as w
from imdm_dock.core.models import ErrorCode, UnmanageOptions, WorkflowError

@pytest.mark.parametrize('case,expected', [
    ('ok', None), ('none', ErrorCode.NO_DEVICE),
    ('multiple', ErrorCode.MULTIPLE_DEVICES), ('changed', ErrorCode.DEVICE_CHANGED),
    ('identity', ErrorCode.DEVICE_CHANGED), ('old', ErrorCode.UNSUPPORTED_IOS),
    ('locked', ErrorCode.DEVICE_LOCKED), ('findmy', ErrorCode.FIND_MY_ENABLED),
])
def test_preflight(case, expected, tmp_path):
    devices = [SimpleNamespace(serial='test-udid', connection_type='USB')]
    if case == 'none': devices = []
    if case == 'multiple': devices *= 2
    if case == 'changed': devices[0].serial = 'other'
    async def value(key, domain=None):
        if domain: return case == 'findmy'
        return {'UniqueDeviceID': 'other' if case == 'identity' else 'test-udid',
                'ProductVersion': '16.0' if case == 'old' else '18.0'}.get(key, 'test')
    lockdown = SimpleNamespace(get_value=value, close=AsyncMock())
    connect = AsyncMock(return_value=lockdown)
    if case == 'locked': connect.side_effect = RuntimeError('locked')
    flow = w.UnmanageWorkflow(list_devices=AsyncMock(return_value=devices), connect_existing=connect)
    flow._validate_template_source = AsyncMock()
    options = UnmanageOptions('test-udid', tmp_path, tmp_path)
    if expected:
        with pytest.raises(WorkflowError) as exc:
            asyncio.run(flow._preflight(options))
        assert exc.value.code == expected
    else:
        assert asyncio.run(flow._preflight(options))['UniqueDeviceID'] == 'test-udid'
    if case in ('ok', 'identity', 'old', 'findmy'):
        lockdown.close.assert_awaited_once()

def test_encryption_retry_closes_connections(tmp_path):
    lock = SimpleNamespace(close=AsyncMock())
    ensure = AsyncMock(side_effect=[RuntimeError('busy'), w.bk.ENCRYPTION_ENABLED])
    flow = w.UnmanageWorkflow(connect=AsyncMock(return_value=lock), ensure_encryption=ensure, sleep=AsyncMock())
    result = asyncio.run(flow._normalise_encryption(UnmanageOptions('fake', tmp_path, tmp_path), AsyncMock(), w.JsonlRunLogger(tmp_path/'log.jsonl')))
    assert result == w.bk.ENCRYPTION_ENABLED
    assert lock.close.await_count == 2
    flow.sleep.assert_awaited_once()

def test_cancel_before_device_access(tmp_path):
    from threading import Event
    cancel = Event()
    cancel.set()
    flow = w.UnmanageWorkflow()
    flow._preflight = AsyncMock(side_effect=AssertionError('must not connect'))
    result = asyncio.run(flow.run(UnmanageOptions('fake', tmp_path, tmp_path), cancel_event=cancel))
    assert result.status.value == 'cancelled'
    flow._preflight.assert_not_awaited()

def test_lab_failure_writes_result(tmp_path):
    from imdm_dock.core.enrollment_reactivation import ReactivationTrial
    flow = ReactivationTrial(list_devices=AsyncMock(return_value=[]))
    folder = tmp_path/'trial'
    result = asyncio.run(flow.run('fake', None, folder, on_event=lambda *a: None))
    assert result['status'] == 'failed'
    assert json.loads((folder/'lab-result.json').read_text(encoding='utf-8')) == result

def test_gui_widgets(qapp):
    from imdm_dock.gui.console_panes import PrepPane, RunningPane, ResultPane
    from imdm_dock.gui.widgets import FactGrid
    widgets = [PrepPane(), RunningPane({'check': 'Check'}), ResultPane(), FactGrid()]
    widgets[2].set_checklist('Check', ('First', 'Second'))
    assert widgets[2].checklist_text()
    widgets[3].set_facts([('Serial', 'FAKE-SERIAL')], copy_keys=('Serial',))
    for widget in widgets:
        widget.resize(800, 600)
        widget.show()
        qapp.processEvents()
        assert not widget.grab().isNull()
        widget.close()

def test_main_window_offscreen(qapp, monkeypatch):
    from imdm_dock.gui.main_window import MainWindow
    monkeypatch.setattr(MainWindow, '_start_monitor', lambda self: None)
    window = MainWindow()
    window.show()
    qapp.processEvents()
    assert not window.grab().isNull()
    window.close()

@pytest.mark.parametrize('published,update,code,expected', [
    (False, False, 'TEST', 'APP_RELEASE_NOT_PUBLISHED'),
    (True, True, 'TEST', 'APP_UPDATE_REQUIRED'),
    (True, False, '', 'ACTIVATION_CODE_INVALID'),
])
def test_license_gate_rejects(published, update, code, expected):
    from unittest.mock import Mock
    from imdm_dock.core import licensing as lic
    client = Mock()
    client.check_version.return_value = lic.VersionInfo(version='2.0.3', published=published, update_required=update)
    gate = lic.run_startup_gate('2.0.3', code, client)
    assert not gate.ok
    assert gate.error.code == expected
    client.activate.assert_not_called()

def test_backup_probe_closes_on_failure(monkeypatch):
    from imdm_dock.core import backup
    service = SimpleNamespace(connect=AsyncMock(side_effect=RuntimeError('busy')), close=AsyncMock())
    monkeypatch.setattr(backup, '_service', lambda _: service)
    with pytest.raises(RuntimeError, match='busy'):
        asyncio.run(backup.probe_backup_service(object()))
    service.close.assert_awaited_once()

def test_packaged_runtime_dependencies(tmp_path):
    import app
    report = tmp_path/'self-test.json'
    assert app.self_test(str(report)) == 0
    assert json.loads(report.read_text(encoding='utf-8'))['ok']

@pytest.mark.parametrize('supervised,status', [(False, 'pass'), (True, 'fail'), (None, 'inconclusive')])
def test_workflow_fake_device_integration(tmp_path, supervised, status):
    from unittest.mock import Mock
    identity = {'UniqueDeviceID': 'fake', 'ProductVersion': '18.0', 'DeviceName': 'Test'}
    async def get_value(key, domain=None):
        return False if domain else identity.get(key, 'test')
    lock = SimpleNamespace(get_value=get_value, close=AsyncMock())
    flow = w.UnmanageWorkflow(
        platform='win32', connect_existing=AsyncMock(return_value=lock),
        connect=AsyncMock(return_value=lock),
        list_devices=AsyncMock(return_value=[SimpleNamespace(serial='fake', connection_type='USB')]),
        read_will_encrypt=AsyncMock(return_value=True),
        restore_backup=AsyncMock(), supervised_reader=AsyncMock(return_value=supervised),
        sleep=AsyncMock())
    flow._validate_template_source = AsyncMock()
    flow._check_disk = AsyncMock()
    flow._prepare_template = Mock(side_effect=lambda options, ident, path: path.mkdir())
    # A missing supervision result is bounded without waiting for a real clock timeout.
    if supervised is None:
        flow._wait_and_verify = AsyncMock(return_value=None)
    events = []
    result = asyncio.run(flow.run(UnmanageOptions('fake', tmp_path, tmp_path), on_event=events.append))
    assert result.status.value == status
    flow.restore_backup.assert_awaited_once()
    assert not (tmp_path/'APPLY').exists()
    assert events[-1].stage.value == 'complete'
