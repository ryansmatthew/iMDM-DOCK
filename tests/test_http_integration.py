import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from imdm_dock.core import licensing as lic

def test_local_license_contract():
    requests = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def do_GET(self): self.respond()
        def do_POST(self): self.respond()
        def respond(self):
            body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or b'{}')
            requests.append((self.path, body, dict(self.headers)))
            if '/version' in self.path:
                data = {'published': True, 'version': '2.0.3', 'update_required': False}
            elif '/activate' in self.path:
                data = {'tenant_id': 'test', 'tenant_name': 'Local test', 'code_kind': 'tenant'}
            elif '/devices/check' in self.path:
                data = {'found': True, 'serial_number': body['serial_number'], 'status': 'deleted', 'is_deleted': True}
            else:
                data = {'tenant_name': 'Local test', 'action': body.get('action'), 'attempt_number': 1}
            payload = json.dumps({'success': True, 'data': data}).encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = lic.LicenseClient(f'http://127.0.0.1:{server.server_port}')
        gate = lic.run_startup_gate('2.0.3', 'TEST-ONLY-NOT-A-LICENSE', client)
        assert gate.ok
        check = client.check_device('TEST-ONLY', serial_number='FAKE-SERIAL', udid='FAKE-UDID')
        assert check.found and check.is_deleted
        report = client.report_activity('TEST-ONLY', lic.ACTION_UNMANAGE, serial_number='FAKE-SERIAL', udid='FAKE-UDID', device_model='FAKE-MODEL', status='fail')
        assert report.attempt_number == 1
        assert requests[-1][1]['device_model'] == 'FAKE-MODEL'
        assert requests[-1][1]['serial_number'] == 'FAKE-SERIAL'
        assert requests[-1][1]['udid'] == 'FAKE-UDID'
        assert all('X-signature' in headers or 'X-Signature' in headers for _, _, headers in requests)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
