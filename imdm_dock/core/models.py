# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\models.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Các model dùng chung giữa core workflow, CLI và desktop GUI."""
from __future__ import annotations
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any
class DeviceState(str, Enum):
    DISCONNECTED = 'disconnected'
    MULTIPLE = 'multiple'
    UNTRUSTED = 'untrusted'
    LOCKED = 'locked'
    READY = 'ready'
    ERROR = 'error'
class WorkflowStage(str, Enum):
    PREFLIGHT = 'preflight'
    ENCRYPTION = 'encryption'
    BACKUP = 'backup'
    PREPARE = 'prepare'
    RESTORE = 'restore'
    VERIFY = 'verify'
    CLEANUP = 'cleanup'
    COMPLETE = 'complete'
class ResultStatus(str, Enum):
    PASS = 'pass'
    FAIL = 'fail'
    INCONCLUSIVE = 'inconclusive'
    CANCELLED = 'cancelled'
class ErrorCode(str, Enum):
    NO_DEVICE = 'no_device'
    MULTIPLE_DEVICES = 'multiple_devices'
    NOT_TRUSTED = 'not_trusted'
    DEVICE_LOCKED = 'device_locked'
    DEVICE_CHANGED = 'device_changed'
    UNSUPPORTED_IOS = 'unsupported_ios'
    FIND_MY_ENABLED = 'find_my_enabled'
    TEMPLATE_INVALID = 'template_invalid'
    LOW_DISK = 'low_disk'
    ENCRYPTION_FAILED = 'encryption_failed'
    BACKUP_FAILED = 'backup_failed'
    RESTORE_TOOL_MISSING = 'restore_tool_missing'
    RESTORE_FAILED = 'restore_failed'
    VERIFY_FAILED = 'verify_failed'
    CANCELLED = 'cancelled'
    INTERNAL_ERROR = 'internal_error'
@dataclass(slots=True)
class DeviceSnapshot:
    state: DeviceState
    udid: str | None = None
    name: str | None = None
    model: str | None = None
    ios_version: str | None = None
    build_version: str | None = None
    serial_number: str | None = None
    imei: str | None = None
    supervised: bool | None = None
    trusted: bool | None = None
    connection_type: str | None = None
    message: str = ''
    device_count: int = 0
    @property
    def verified_ios(self) -> bool:
        try:
            return int((self.ios_version or '').split('.')[0]) in {18, 27, 26}
        except ValueError:
            return False
    @property
    def serial_suffix(self) -> str:
        value = self.serial_number or self.udid or 'unknown'
        return value[(-6):]
@dataclass(slots=True)
class WorkflowEvent:
    stage: WorkflowStage
    progress: float | None
    message: str
    severity: str = 'info'
    detail: dict[str, Any] = field(default_factory=dict)
    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['stage'] = self.stage.value
        return data
@dataclass(slots=True)
class UnmanageOptions:
    udid: str
    run_dir: Path
    template: Path
    password: str = 'imdm'
    verify_timeout_seconds: int = 600
    idevicebackup2_path: Path | None = None
@dataclass(slots=True)
class UnmanageResult:
    status: ResultStatus
    message: str
    run_dir: Path
    log_path: Path
    error_code: ErrorCode | None = None
    restore_return_code: int | None = None
    supervised: bool | str | None = None
class WorkflowError(RuntimeError):
    def __init__(self, code: ErrorCode, message: str):
        super().__init__(message)
        self.code = code
class WorkflowCancelled(WorkflowError):
    def __init__(self, message: str='Đã huỷ theo yêu cầu người dùng.'):
        super().__init__(ErrorCode.CANCELLED, message)