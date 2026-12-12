# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\gui\\workers.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""QThread workers để không block Qt UI thread."""
from __future__ import annotations
import asyncio
from threading import Event
from PySide6.QtCore import QThread, Signal
from ..core import device as dev
from ..core.licensing import LicenseClient, LicenseError, run_startup_gate
from ..core.models import DeviceState, UnmanageOptions
from ..core.removal_clean import RemovalCleanWorkflow
class DeviceMonitorThread(QThread):
    snapshot_ready = Signal(object)
    def __init__(self, parent=None):
        super().__init__(parent)
        self._stop = Event()
    def stop(self) -> None:
        self._stop.set()
    def run(self) -> None:
        while not self._stop.is_set():
            try:
                snapshot = asyncio.run(dev.inspect_devices())
                self.snapshot_ready.emit(snapshot)
            except Exception as exc:
                self.snapshot_ready.emit(exc)
            for _ in range(10):
                if self._stop.is_set():
                    return
                else:
                    self.msleep(100)
class PreflightThread(QThread):
    """Kiểm tra lại licence VÀ trạng thái máy ngay trước mỗi lần chạy.\n\n    Hai lý do phải làm lại thay vì tin kết quả lúc khởi động:\n\n    - Snapshot từ monitor có thể đã cũ tới một nhịp poll; trong khoảng đó người\n      dùng có thể đã rút cáp hoặc bấm \"Don\'t Trust\".\n    - Ba cổng chỉ chạy lúc mở app. Nếu kỹ thuật viên để app mở cả ngày mà iMDM\n      thu hồi code hoặc phát hành bản mới, bản đang mở vẫn chạy tiếp. Kiểm lại ở\n      đây khiến thay đổi có hiệu lực từ thiết bị KẾ TIẾP.\n\n    - Kết quả `/devices/check` hiện trên rail có từ lúc cắm máy. Trong lúc đó\n      admin có thể đã thêm máy lại vào iMDM hoặc tổ chức khác đã nhận lại máy,\n      nên phải hỏi lại server bằng đúng serial/IMEI vừa đọc lại từ máy.\n\n    Cố ý đặt ở đầu mỗi lần chạy chứ không phải theo chu kỳ: cắt ngang một\n    workflow đang restore có thể làm hỏng iPhone.\n    """
    preflight_finished = Signal(object, object, object)
    def __init__(self, app_version: str, code: str='', parent=None):
        super().__init__(parent)
        self.app_version = app_version
        self.code = code
    def run(self) -> None:
        gate = run_startup_gate(self.app_version, self.code or None)
        try:
            snapshot = asyncio.run(dev.inspect_devices())
        except Exception as exc:
            snapshot = exc
        check = None
        if gate.ok and (not isinstance(snapshot, Exception)) and (snapshot.state is DeviceState.READY) and (snapshot.serial_number or snapshot.imei):
                        try:
                            check = LicenseClient().check_device(self.code, serial_number=snapshot.serial_number or '', imei=snapshot.imei or '', udid=snapshot.udid or '', ios_version=snapshot.ios_version or '')
                        except LicenseError as exc:
                            check = exc
        self.preflight_finished.emit(gate, snapshot, check)
class ActivityReportThread(QThread):
    """Gửi kết quả một lần chạy (gỡ MDM hoặc enroll) về iMDM.\n\n    Chạy nền và không chặn UI: lịch sử là để đối soát, gửi hỏng không được phép\n    làm hỏng kết quả người dùng vừa thấy.\n    """
    report_finished = Signal(object)
    def __init__(self, code: str, action: str, payload: dict, parent=None):
        super().__init__(parent)
        self.code = code
        self.action = action
        self.payload = payload
    def run(self) -> None:
        try:
            self.report_finished.emit(LicenseClient().report_activity(self.code, self.action, **self.payload))
        except LicenseError as exc:
            self.report_finished.emit(exc)
class PairingThread(QThread):
    pairing_finished = Signal(bool, str)
    def __init__(self, udid: str, parent=None):
        super().__init__(parent)
        self.udid = udid
    def run(self) -> None:
        try:
            async def pair():
                lockdown = await dev.connect(self.udid, autopair=True)
                await lockdown.close()
            asyncio.run(pair())
            self.pairing_finished.emit(True, 'Đã Trust thiết bị.')
        except Exception as exc:
            self.pairing_finished.emit(False, str(exc))
class WorkflowThread(QThread):
    event_received = Signal(object)
    workflow_finished = Signal(object)
    def __init__(self, options: UnmanageOptions, parent=None):
        super().__init__(parent)
        self.options = options
        self.cancel_event = Event()
    def cancel(self) -> None:
        self.cancel_event.set()
    def run(self) -> None:
        workflow = RemovalCleanWorkflow()
        result = asyncio.run(workflow.run(self.options, on_event=self.event_received.emit, cancel_event=self.cancel_event))
        self.workflow_finished.emit(result)