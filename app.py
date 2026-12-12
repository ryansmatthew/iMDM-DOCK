# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'app.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Entry point desktop app."""
from __future__ import annotations
import json
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QDialog
from imdm_dock import __version__
from imdm_dock.core import applog, telemetry
from imdm_dock.core.licensing import StartupGate, run_startup_gate, server_url, trust_store_report
from imdm_dock.core.runtime import APP_NAME, DEFAULT_PASSWORD, DEFAULT_TEMPLATE, resolve_idevicebackup2
from imdm_dock.core.setup_assistant import SETUP_STATE_ASSISTANT, template_state
from imdm_dock.gui.activation_dialog import FATAL_ERRORS, ActivationDialog, UpdateRequiredDialog
from imdm_dock.gui.main_window import MainWindow
from imdm_dock.gui.theme import asset, base_font, load_fonts, stylesheet
def _pymobiledevice_restore_report() -> tuple[bool, str | None]:
    try:
        from pymobiledevice3.services.mobilebackup2 import Mobilebackup2Service
        package_version = version('pymobiledevice3')
        return (callable(getattr(Mobilebackup2Service, 'restore', None)), package_version)
    except (ImportError, PackageNotFoundError):
        return (False, None)
def _enrollment_runtime_report() -> dict:
    try:
        from pymobiledevice3.services.mobile_activation import MobileActivationService
        from pymobiledevice3.services.diagnostics import DiagnosticsService
        return {'enrollment_runtime_ok': all((callable(method) for method in (MobileActivationService.state, MobileActivationService.deactivate, DiagnosticsService.restart))), 'readchar_version': version('readchar')}
    except Exception as exc:
        return {'enrollment_runtime_ok': False, 'enrollment_runtime_error': f'{type(exc).__name__}: {exc}'}
def _self_test_out_path(argv: list[str]) -> str | None:
    """Đường dẫn ghi báo cáo self-test, nếu người gọi có yêu cầu.\n\n    Bản build là GUI (console=False) nên stdout không tới được tiến trình\n    gọi; build.ps1 đọc báo cáo qua file này để đối chiếu địa chỉ máy chủ.\n    """
    flag = '--self-test-out'
    for i, arg in enumerate(argv):
        if arg == flag and i + 1 < len(argv):
            return argv[i + 1]
        else:
            if arg.startswith(f'{flag}='):
                return arg[len(flag) + 1:]
    return
def self_test(out_path: str | None=None) -> int:
    tool = resolve_idevicebackup2()
    pymobiledevice_restore_ok, pymobiledevice_version = _pymobiledevice_restore_report()
    restore_backend = 'pymobiledevice3' if sys.platform == 'win32' else 'idevicebackup2'
    restore_backend_ok = pymobiledevice_restore_ok if restore_backend == 'pymobiledevice3' else bool(tool and tool.is_file())
    required = ('Info.plist', 'Manifest.plist', 'Manifest.db', 'Status.plist')
    try:
        template_supervised, template_setup_state = template_state(DEFAULT_TEMPLATE, DEFAULT_PASSWORD)
        template_clean = not template_supervised and template_setup_state == SETUP_STATE_ASSISTANT
    except Exception:
        template_clean = False
    report = {'app': APP_NAME, 'server_url': server_url(), 'template': str(DEFAULT_TEMPLATE), 'template_ok': all(((DEFAULT_TEMPLATE / name).is_file() for name in required)), 'template_file_count': sum((1 for path in DEFAULT_TEMPLATE.rglob('*') if path.is_file())), 'idevicebackup2': str(tool) if tool else None, 'idevicebackup2_ok': bool(tool and tool.is_file()), 'pymobiledevice3_version': pymobiledevice_version, 'pymobiledevice3_restore_ok': pymobiledevice_restore_ok, 'restore_backend': restore_backend, 'restore_backend_ok': restore_backend_ok, 'template_clean': template_clean, **trust_store_report(), **_enrollment_runtime_report()}
    report['ok'] = report['template_ok'] and report['template_clean'] and report['restore_backend_ok'] and report['ca_bundle_ok'] and report['enrollment_runtime_ok']
    payload = json.dumps(report, ensure_ascii=False)
    print(payload)
    if out_path:
        Path(out_path).write_text(payload, encoding='utf-8')
    return 0 if report['ok'] else 1
def run_gate(app_version: str) -> StartupGate | None:
    """Cổng 1 + 2 trước khi mở cửa sổ chính; None = người dùng không qua được.\n\n    Chỉ bản app cũ là ngõ cụt thật (phải cài bản mới, không sửa tại chỗ được).\n    Mọi lỗi còn lại đều đưa về ActivationDialog — kể cả lỗi mạng hay sai địa chỉ\n    máy chủ, vì ô \"Máy chủ iMDM\" và ô activation code nằm ngay ở đó. Trước đây\n    lỗi máy chủ bị đẩy vào một hộp thoại báo lỗi rồi đóng app, nên người dùng\n    không bao giờ tới được chỗ sửa địa chỉ.\n    """
    log = applog.get('gate')
    gate = run_startup_gate(app_version)
    if gate.ok:
        activation = gate.activation
        log.info('cổng khởi động PASS — tổ chức=%s, mã=%s', activation.tenant_name if activation else '?', activation.code_name if activation else '?')
        return gate
    else:
        error = gate.error
        log.warning('cổng khởi động FAIL — %s: %s | %s', error.code if error else '?', error.message if error else '?', error.detail if error else '')
        if gate.version.update_required or (error is not None and error.code in FATAL_ERRORS):
            UpdateRequiredDialog(app_version, gate.version).exec()
            return
        else:
            dialog = ActivationDialog(app_version, initial_error=error)
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.gate is None:
                return None
            else:
                return dialog.gate
def configure_high_dpi() -> None:
    """Bật DPI awareness trước khi tạo QApplication.\n\n    Trên màn 2K/3K/4K, nếu tiến trình không khai báo per-monitor DPI awareness\n    thì Windows bật DPI virtualization: app vẫn nghĩ mình chạy ở 96 DPI rồi bị\n    hệ điều hành phóng ảnh bitmap lên — chữ nhỏ và nhoè. PyInstaller không tự\n    nhúng manifest DPI nên phải gọi SetProcessDpiAwarenessContext ở đây, và\n    phải gọi TRƯỚC khi Qt khởi tạo, nếu không Windows đã khoá mức awareness.\n\n    PassThrough giữ nguyên hệ số scale phân số (VD 125%, 150%) thay vì làm tròn\n    xuống 100% — làm tròn chính là thứ khiến chữ bé lại trên màn 2K.\n    """
    if sys.platform == 'win32':
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p((-4)))
        except (AttributeError, OSError):
            pass
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
MACOS_ICON_CONTENT_RATIO = 0.8046875
def app_icon(path: Path, platform: str=sys.platform) -> QIcon:
    """Icon cửa sổ/Dock. Trên macOS thu hình về đúng lưới icon của hệ điều hành."""
    if platform != 'darwin':
        return QIcon(str(path))
    else:
        source = QPixmap(str(path))
        if source.isNull():
            return QIcon(str(path))
        else:
            size = max(source.width(), source.height())
            inner = round(size * MACOS_ICON_CONTENT_RATIO)
            offset = (size - inner) // 2
            canvas = QPixmap(size, size)
            canvas.fill(Qt.GlobalColor.transparent)
            painter = QPainter(canvas)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(QRect(offset, offset, inner, inner), source)
            painter.end()
            return QIcon(canvas)
def apply_brand(app: QApplication) -> None:
    """Nạp font và chủ đề iMDM cho TOÀN app, trước cả hộp thoại kích hoạt.\n\n    Phải chạy ngay sau khi có QApplication: các cổng khởi động mở hộp thoại\n    trước cả cửa sổ chính, và một hộp thoại chưa nhuộm màu brand là thứ người\n    dùng nhìn thấy đầu tiên.\n    """
    load_fonts()
    app.setFont(base_font())
    app.setStyleSheet(stylesheet())
    icon = asset('app-icon.png')
    if icon.is_file():
        app.setWindowIcon(app_icon(icon))
def _ensure_std_streams() -> None:
    """Bản đóng gói windowed (console=False) đặt sys.stdin/stdout/stderr = None.\n\n    Rất nhiều thư viện (và cả một số nhánh của asyncio/pymobiledevice3) gọi\n    sys.stdout.fileno() hoặc os.isatty(sys.stdin.fileno()); gặp None là crash\n    \"\'NoneType\' object has no attribute \'fileno\'\". Trỏ tạm về devnull để mọi thao\n    tác stream an toàn, không phụ thuộc vào việc bundle có console hay không.\n    """
    import os
    for name, mode in [('stdin', 'r'), ('stdout', 'w'), ('stderr', 'w')]:
        for stream_name in [name, f'__{name}__']:
            if getattr(sys, stream_name, None) is None:
                setattr(sys, stream_name, open(os.devnull, mode))
def main() -> int:
    _ensure_std_streams()
    if '--self-test' in sys.argv:
        return self_test(_self_test_out_path(sys.argv))
    else:
        configure_high_dpi()
        path = applog.setup()
        applog.get('app').info('khởi động %s v%s — máy chủ %s (log: %s)', APP_NAME, __version__, server_url(), path or 'stderr')
        QApplication.setApplicationName(APP_NAME)
        QApplication.setOrganizationName('iMDM')
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus)
        app = QApplication(sys.argv)
        apply_brand(app)
        gate = run_gate(__version__)
        if gate is None:
            return 1
        else:
            telemetry.resend_spool_async()
            window = MainWindow(gate)
            window.show()
            return app.exec()
if __name__ == '__main__':
    raise SystemExit(main())
