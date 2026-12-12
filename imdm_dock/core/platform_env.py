# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\platform_env.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Điểm nối nền tảng (platform seam) — tách phần \"app đang chạy ở đâu\" ra khỏi core.\n\nCore chạy trên macOS, Windows, Linux và — bản mới — Android (Chaquopy, trong APK\nBeeWare/Toga). Trên Android nhiều giả định desktop sai:\n\n* `sys.platform` là ``\"linux\"`` chứ không phải ``\"android\"`` (Chaquopy ≤ 3.12),\n  nên KHÔNG được dùng `sys.platform` để nhận ra Android.\n* Không có thư mục ``~/.local/share`` ổn định: dữ liệu phải nằm trong thư mục\n  riêng của app (Toga ``App.paths.data``) — app bơm vào đây qua `set_data_dir`.\n* Không có ``idevicebackup2``: bước restore phải đi nhánh pymobiledevice3 (giống\n  bản Windows) — xem `uses_pymobiledevice_restore`.\n* Không đọc được tên máy/định danh phần cứng kiểu desktop: app bơm tên hiển thị\n  qua `set_machine_name`.\n\nModule này là LÁ trong đồ thị import (chỉ phụ thuộc thư viện chuẩn) để\n`runtime` và `licensing` cùng gọi được mà không tạo vòng import. App Toga gọi\n`set_android()`, `set_data_dir()`, `set_machine_name()` đúng MỘT lần lúc khởi\nđộng, trước mọi lệnh gọi licensing/pymobiledevice3.\n"""
from __future__ import annotations
import os
import sys
from pathlib import Path
_android: bool | None = None
_data_dir: Path | None = None
_machine_name: str | None = None
def set_android(value: bool=True) -> None:
    """App Toga gọi một lần lúc khởi động để khẳng định đang chạy trên Android."""
    global _android
    _android = bool(value)
def is_android() -> bool:
    """Có đang chạy trên Android không.\n\n    Ưu tiên cờ app đã bơm; nếu chưa bơm thì suy luận qua\n    ``sys.getandroidapilevel`` — thuộc tính CHỈ tồn tại trên bản CPython dựng cho\n    Android (Chaquopy), kể cả khi ``sys.platform`` vẫn báo ``\"linux\"``. Trên\n    desktop thuộc tính này không có nên trả về False.\n    """
    if _android is not None:
        return _android
    else:
        return hasattr(sys, 'getandroidapilevel')
def current_platform() -> str:
    """Nhãn nền tảng cho core: ``\"android\"`` nếu là Android, còn lại ``sys.platform``."""
    return 'android' if is_android() else sys.platform
def set_data_dir(path: str | os.PathLike[str] | None) -> None:
    """App Toga bơm ``App.paths.data`` vào đây (gọi trước mọi truy cập cấu hình)."""
    global _data_dir
    _data_dir = Path(path) if path is not None else None
def data_dir() -> Path | None:
    """Thư mục dữ liệu app đã bơm, hoặc None nếu chưa đặt."""
    return _data_dir
def data_root(app_name: str) -> Path:
    """Thư mục dữ liệu gốc của app cho người dùng hiện tại.\n\n    Trên Android trả về đúng thư mục app đã bơm (đã là riêng của app, nên không\n    gắn thêm ``app_name``). Trên desktop giữ nguyên quy ước cũ để không đổi hành\n    vi bản đã phát hành.\n    """
    if is_android():
        injected = data_dir()
        if injected is not None:
            return injected
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / app_name
    else:
        if sys.platform == 'win32':
            return Path.home() / 'AppData' / 'Local' / app_name
        else:
            return Path.home() / '.local' / 'share' / app_name
def set_machine_name(name: str | None) -> None:
    """App bơm tên hiển thị (vd ``\"Samsung SM-G991B\"`` từ ``Build.MANUFACTURER/MODEL``).\n\n    Giữ lời gọi Java ở tầng app, core không phải import ``java``.\n    """
    global _machine_name
    if isinstance(name, str) and name.strip():
        _machine_name = name.strip()
    else:
        _machine_name = None
def machine_name_override() -> str:
    """Tên máy app đã bơm, hoặc \"\" nếu để core tự quyết (``platform.node()``)."""
    return _machine_name or ''
def uses_pymobiledevice_restore(platform_name: str) -> bool:
    """Nền tảng này dùng nhánh restore pymobiledevice3 (thay cho idevicebackup2)?\n\n    Windows và Android đều KHÔNG có ``idevicebackup2`` dùng được, nên cùng đi\n    nhánh restore trong tiến trình của pymobiledevice3.\n    """
    return platform_name in ('win32', 'android')
def reset_for_tests() -> None:
    """Xoá mọi trạng thái đã bơm — gọi giữa các test để tránh rò trạng thái."""
    global _machine_name
    global _data_dir
    global _android
    _android = None
    _data_dir = None
    _machine_name = None
