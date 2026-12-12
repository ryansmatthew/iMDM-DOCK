# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\applog.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Ghi log ứng dụng ra file.\n\nGiao diện không còn hiển thị log (kỹ thuật viên không cần đọc), nhưng khi có sự\ncố thì người hỗ trợ vẫn phải dựng lại được chuyện gì đã xảy ra. Log đi vào một\nfile xoay vòng trong thư mục dữ liệu của app.\n\nĐây là log CỦA ỨNG DỤNG (khởi động, kiểm tra licence, đối chiếu thiết bị, kết\nquả workflow). Log chi tiết TỪNG LẦN CHẠY vẫn do JsonlRunLogger ghi riêng trong\nthư mục run — hai thứ phục vụ hai mục đích khác nhau và không thay thế nhau.\n"""
from __future__ import annotations
import logging
import logging.handlers
import sys
from pathlib import Path
LOG_FILENAME = 'app.log'
MAX_BYTES = 2097152
BACKUP_COUNT = 3
_configured = False
def log_dir() -> Path:
    """Thư mục log, nằm cạnh license.json trong dữ liệu ứng dụng."""
    from .licensing import config_dir
    return config_dir() / 'logs'
def log_path() -> Path:
    return log_dir() / LOG_FILENAME
def setup(level: int=logging.INFO) -> Path | None:
    """Bật ghi log ra file. Gọi một lần lúc khởi động.\n\n    Trả về đường dẫn file log, hoặc None nếu không ghi được (đĩa đầy, thư mục bị\n    chính sách chặn…). Không ghi được log thì app vẫn phải chạy — log là công cụ\n    hỗ trợ, không phải điều kiện hoạt động.\n    """
    global _configured
    if _configured:
        return log_path()
    else:
        root = logging.getLogger('imdm_dock')
        root.setLevel(level)
        root.propagate = False
        formatter = logging.Formatter('%(asctime)s %(levelname)-7s %(name)s: %(message)s', datefmt='%Y-%m-%d %H:%M:%S')
        try:
            log_dir().mkdir(parents=True, exist_ok=True)
            handler = logging.handlers.RotatingFileHandler(log_path(), maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding='utf-8')
        except OSError:
            handler = logging.StreamHandler(sys.stderr)
            handler.setFormatter(formatter)
            root.addHandler(handler)
            _configured = True
            return
        handler.setFormatter(formatter)
        root.addHandler(handler)
        _configured = True
        return log_path()
def get(name: str) -> logging.Logger:
    """Logger con dưới cây \"imdm_dock\" để dùng chung cấu hình ở trên."""
    return logging.getLogger(f'imdm_dock.{name}')
