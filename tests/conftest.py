import os
import socket
import pytest

os.environ['QT_QPA_PLATFORM'] = 'offscreen'

@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    from imdm_dock.core import licensing, device
    monkeypatch.setattr(licensing, 'config_path', lambda: tmp_path / 'config.json')
    monkeypatch.setattr(licensing, 'machine_id', lambda: 'TEST-MACHINE')
    monkeypatch.setattr(licensing, 'machine_name', lambda: 'TEST-HOST')
    monkeypatch.setattr(licensing, 'signing_key', lambda: b'test-only-key')
    original = socket.socket.connect
    def connect(sock, address):
        if not isinstance(address, tuple) or address[0] not in ('127.0.0.1', '::1'):
            raise AssertionError('External network blocked during tests')
        return original(sock, address)
    monkeypatch.setattr(socket.socket, 'connect', connect)
    async def forbidden(*args, **kwargs):
        raise AssertionError('Real device access blocked during tests')
    for name in ('connect', 'connect_existing', 'list_devices'):
        monkeypatch.setattr(device, name, forbidden)

@pytest.fixture(scope='session')
def qapp():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app
