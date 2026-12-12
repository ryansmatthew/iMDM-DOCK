# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\gui\\theme.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Bảng màu, font và stylesheet theo bộ nhận diện iMDM.\n\nNguồn duy nhất của các token thị giác, sinh từ design system iMDM (xem\n`docs`/artifact design-system): nền là dải màu thương hiệu navy, giao diện\ndark-only — app KHÔNG đổi màu theo palette sáng/tối của hệ điều hành.\n\nBố cục một-layout: header trên cùng, device rail bên trái, workspace bên phải\ncó Stepper ở đầu và ActionBar dính đáy. Các hằng LAYOUT bên dưới là kích thước\ngốc của design system.\n"""
from __future__ import annotations
from pathlib import Path
from PySide6.QtGui import QFont, QFontDatabase
global _loaded
ASSETS = Path(__file__).resolve().parent / 'assets'
FONTS = ASSETS / 'fonts'
FONT_UI_STACK = ('Segoe UI', 'SF Pro Text', 'Helvetica Neue', 'Roboto', 'Arial')
FONT_UI = FONT_UI_STACK[0]
FONT_UI_CSS = ', '.join((f'\"{name}\"' for name in FONT_UI_STACK)) + ', sans-serif'
FONT_DISPLAY = 'Orborn'
FONT_MONO = 'Consolas, \"Cascadia Mono\", \"SF Mono\", \"DejaVu Sans Mono\", monospace'
FONT_FILES = ('Inter-Regular.ttf', 'Inter-Medium.ttf', 'Inter-SemiBold.ttf', 'Inter-Bold.ttf', 'Orborn.ttf')
LAYOUT = {'header_height': 56, 'rail_width': 320, 'actionbar_height': 72, 'content_max': 880, 'breakpoint_rail': 960}
_BRAND_900 = '#06203b'
_BRAND_700 = '#172c57'
_BRAND = '#3f598a'
COLORS = {
    'brand_900': _BRAND_900,
    'brand_700': _BRAND_700,
    'brand': _BRAND,
    'bg_000': _BRAND_900,
    'bg_glow': _BRAND,
    'bg_header': '#051a31',
    'surface_100': '#0b2645',
    'surface_200': '#10305a',
    'surface_sunken': '#081d36',
    'line_subtle': '#143256',
    'line_strong': '#28497a',
    'control_border': '#6a8ab5',
    'ink': '#eaf0f8',
    'ink_2': '#c3d2e6',
    'ink_muted': '#a3b6d1',
    'ink_subtle': '#7d93b3',
    'accent_soft': '#16335e',
    'action': _BRAND,
    'action_hover': '#4a67a0',
    'on_action': '#ffffff',
    'disabled_bg': '#14304f',
    'disabled_ink': '#8fa2bf',
    'success_soft': '#0c2e23',
    'warning_soft': '#33250f',
    'danger_soft': '#3a1618',
    'focus': '#7aa5e8',
    'backdrop_deep': '#051a31',
    'gradient_0': _BRAND_900,
    'gradient_1': _BRAND_700,
    'gradient_2': _BRAND,
    'text': '#eaf0f8',
    'note': '#c3d2e6',
    'muted': '#a3b6d1',
    'subtle': '#7d93b3',
    'faint': '#6d84a6',
    'disabled_text': '#8fa2bf',
    'line': '#1b3c66',
    'line_soft': '#143256',
    'border': '#28497a',
    'border_hover': '#6a8ab5',
    'card': '#0b2645',
    'card_hover': '#10305a',
    'card_border': '#28497a',
    'panel': _BRAND_900,
    'inset': '#081d36',
    'modal': '#0b2645',
    'modal_inset': '#081d36',
    'scrim': 'rgba(3, 10, 18, 0.72)',
    'accent': '#7aa5e8',
    'accent_hover': '#9bbcf0',
    'primary': _BRAND,
    'primary_hover': '#4a67a0',
    'disabled': '#14304f',
    'success': '#5fd3a0',
    'success_surface': '#0c2e23',
    'danger': '#f28b82',
    'danger_surface': '#3a1618',
    'danger_border': '#5a2a28',
    'danger_ink': '#ffb4ad',
    'danger_ink_2': '#f5c9c4',
    'warning': '#f0b35a',
    'warning_surface': '#33250f',
    'warning_border': '#4a3814',
    'neutral_surface': '#10305a',
    'neutral': '#a3b6d1',
    'ui': FONT_UI_CSS,
    'display': FONT_DISPLAY,
    'mono': FONT_MONO,
    'check_icon': str(ASSETS / 'check.svg').replace('\\', '/'),
}
_loaded = False
def load_fonts() -> None:
    """Nạp font brand vào QFontDatabase. Gọi được nhiều lần, chỉ nạp một lần.\n\n    Phải chạy SAU khi QApplication tồn tại — QFontDatabase yêu cầu vậy.\n    """
    global _loaded
    if _loaded:
        return
    else:
        for name in FONT_FILES:
            path = FONTS / name
            if path.is_file():
                QFontDatabase.addApplicationFont(str(path))
        _loaded = True
def base_font() -> QFont:
    font = QFont()
    font.setFamilies(list(FONT_UI_STACK))
    font.setPointSize(10)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return font
def display_font(size: int, weight: QFont.Weight=QFont.Weight.Normal) -> QFont:
    """Font số lớn của brand, fallback về Inter nếu Orborn không nạp được."""
    font = QFont(FONT_DISPLAY, size)
    font.setWeight(weight)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return font
def mono_font(size: int, weight: QFont.Weight=QFont.Weight.DemiBold) -> QFont:
    """Font mono cho chữ số (số bước, serial)."""
    font = QFont()
    font.setFamilies(['Consolas', 'Cascadia Mono', 'SF Mono', 'DejaVu Sans Mono'])
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPointSize(size)
    font.setWeight(weight)
    return font
def asset(name: str) -> Path:
    return ASSETS / name
def stylesheet() -> str:
    """QSS dùng chung cho cửa sổ chính và mọi hộp thoại.\n\n    Lưu ý Qt: QSS không hỗ trợ letter-spacing/box-shadow/gap — những chỗ đó\n    được xử lý bằng QFont hoặc layout trong code, đừng thêm vào đây.\n    """
    return _QSS % COLORS
_QSS = '\n* { outline: 0; }\n\nQWidget {\n    color: %(ink)s;\n    font-family: %(ui)s;\n    font-size: 14px;\n}\n\nQMainWindow, QDialog { background: %(backdrop_deep)s; }\nQLabel { background: transparent; border: none; }\n\n/* ---- Chữ (thang typography của design system) ---------------------- */\nQLabel#pageTitle   { font-size: 32px; font-weight: 700; }\nQLabel#h1          { font-size: 32px; font-weight: 700; }\nQLabel#h2          { font-size: 22px; font-weight: 700; }\nQLabel#h3          { font-size: 18px; font-weight: 600; }\nQLabel#sectionTitle{ font-size: 18px; font-weight: 600; }\nQLabel#cardTitle   { font-size: 18px; font-weight: 600; }\nQLabel#rowTitle    { font-size: 15px; font-weight: 600; }\nQLabel#deviceName  { font-size: 18px; font-weight: 600; }\nQLabel#lede        { font-size: 14px; color: %(ink_muted)s; }\nQLabel#lead        { font-size: 14px; color: %(ink_muted)s; }\nQLabel#body        { font-size: 14px; color: %(ink_2)s; }\nQLabel#muted       { font-size: 14px; color: %(ink_muted)s; }\nQLabel#small       { font-size: 13px; color: %(ink_muted)s; }\nQLabel#subtle      { font-size: 12px; color: %(ink_subtle)s; }\nQLabel#faint       { font-size: 12px; color: %(faint)s; }\nQLabel#kicker      { font-size: 12px; font-weight: 600; color: %(ink_subtle)s; }\nQLabel#eyebrow     { font-size: 12px; font-weight: 600; color: %(ink_subtle)s; }\nQLabel#accent      { font-size: 13px; font-weight: 600; color: %(accent)s; }\nQLabel#stepIndex   { font-family: %(mono)s; font-size: 13px; font-weight: 600; color: %(accent)s; }\nQLabel#pct         { font-family: %(mono)s; font-size: 34px; font-weight: 600; color: %(accent)s; }\nQLabel#factKey     { font-size: 13px; color: %(ink_muted)s; }\nQLabel#factValue   { font-family: %(mono)s; font-size: 13px; color: %(ink_2)s; }\nQLabel#factText    { font-size: 13px; color: %(ink_2)s; }\n\nQLabel#chipWarning {\n    background: %(warning_soft)s;\n    border: 1px solid %(warning_border)s;\n    border-radius: 6px;\n    padding: 5px 11px;\n    font-size: 12px;\n    font-weight: 600;\n    color: %(warning)s;\n}\nQLabel#banner {\n    background: %(danger_soft)s;\n    border: 1px solid %(danger_border)s;\n    border-radius: 10px;\n    padding: 14px 16px;\n    font-size: 13px;\n    font-weight: 600;\n    color: %(danger)s;\n}\nQLabel#warning {\n    background: %(warning_soft)s;\n    border: 1px solid %(warning_border)s;\n    border-radius: 10px;\n    padding: 12px 14px;\n    font-size: 13px;\n    color: %(warning)s;\n}\n\n/* ---- Bề mặt -------------------------------------------------------- */\nQFrame#card {\n    background: %(surface_100)s;\n    border: 1px solid %(line_strong)s;\n    border-radius: 14px;\n}\nQFrame#card[clickable=\"true\"]:hover {\n    background: %(surface_200)s;\n    border-color: %(line_strong)s;\n}\nQFrame#card[clickable=\"true\"][enabledLook=\"false\"]:hover {\n    background: %(surface_100)s;\n    border-color: %(line_strong)s;\n}\nQFrame#taskCard {\n    background: %(surface_100)s;\n    border: 1px solid %(line_strong)s;\n    border-radius: 14px;\n}\nQFrame#taskCard[clickable=\"true\"]:hover { background: %(surface_200)s; }\nQFrame#taskCard[recommended=\"true\"] { border-color: %(accent)s; }\nQFrame#taskCard[enabledLook=\"false\"] { background: transparent; }\n\nQFrame#checklist {\n    background: %(surface_100)s;\n    border: 1px solid %(line_strong)s;\n    border-radius: 14px;\n}\nQFrame#resultCard {\n    background: %(surface_100)s;\n    border: 1px solid %(line_strong)s;\n    border-radius: 14px;\n}\nQFrame#inset {\n    background: %(surface_sunken)s;\n    border: 1px solid %(line)s;\n    border-radius: 12px;\n}\nQFrame#modalInset {\n    background: %(surface_sunken)s;\n    border: 1px solid %(line)s;\n    border-radius: 11px;\n}\nQFrame#rail {\n    background: %(bg_000)s;\n    border: none;\n    border-right: 1px solid %(line)s;\n}\nQFrame#sidebar { background: %(bg_000)s; border: none; }\nQFrame#header {\n    background: %(bg_header)s;\n    border: none;\n    border-bottom: 1px solid %(line)s;\n}\nQFrame#topBar {\n    background: %(bg_header)s;\n    border: none;\n    border-bottom: 1px solid %(line)s;\n}\nQFrame#actionBar {\n    background: %(bg_header)s;\n    border: none;\n    border-top: 1px solid %(line)s;\n}\nQFrame#workspace { background: transparent; border: none; }\nQFrame#consolePane { background: transparent; border: none; }\nQFrame#divider   { background: %(line)s; border: none; }\nQFrame#railEdge  { background: %(line)s; border: none; }\nQFrame#rowRule   { background: %(line_subtle)s; border: none; }\nQFrame#modalBody { background: %(surface_100)s; border: 1px solid %(line_strong)s; border-radius: 14px; }\nQFrame#modalFoot { background: transparent; border: none; border-top: 1px solid %(line)s; }\nQFrame#crumbTile {\n    background: %(accent_soft)s;\n    border-radius: 6px;\n}\n\n/* ---- Nút ----------------------------------------------------------- */\nQPushButton {\n    background: transparent;\n    border: 1px solid %(line_strong)s;\n    border-radius: 10px;\n    padding: 11px 16px;\n    color: %(ink)s;\n    font-size: 14px;\n    font-weight: 600;\n}\nQPushButton:hover    { background: %(surface_100)s; }\nQPushButton:pressed  { background: %(surface_200)s; }\nQPushButton:disabled { border-color: %(line_strong)s; color: %(disabled_ink)s; background: %(disabled_bg)s; }\n\nQPushButton#ghostButton {\n    border-color: transparent;\n    background: transparent;\n    padding: 7px 12px;\n    font-size: 13px;\n    color: %(ink_muted)s;\n}\nQPushButton#ghostButton:hover { background: %(surface_100)s; color: %(ink)s; }\nQPushButton#ghostButton:disabled { background: transparent; color: %(ink_subtle)s; }\n\nQPushButton#crumbBack {\n    border-color: transparent;\n    background: transparent;\n    padding: 6px 8px;\n    font-size: 13px;\n    font-weight: 400;\n    color: %(ink_muted)s;\n}\nQPushButton#crumbBack:hover { background: %(surface_100)s; color: %(ink)s; }\nQPushButton#crumbBack:disabled { background: transparent; color: %(ink_subtle)s; }\n\nQPushButton#primaryButton {\n    background: %(action)s;\n    border: 1px solid %(action)s;\n    border-radius: 10px;\n    padding: 12px 22px;\n    color: %(on_action)s;\n    font-size: 14px;\n    font-weight: 600;\n}\nQPushButton#primaryButton:hover    { background: %(action_hover)s; border-color: %(action_hover)s; }\nQPushButton#primaryButton:disabled { background: %(disabled_bg)s; border-color: %(line_strong)s; color: %(disabled_ink)s; }\n\nQPushButton#modalPrimary {\n    background: %(action)s;\n    border: none;\n    border-radius: 10px;\n    padding: 12px 24px;\n    color: %(on_action)s;\n    font-size: 14px;\n    font-weight: 600;\n}\nQPushButton#modalPrimary:hover { background: %(action_hover)s; }\n\n/* ---- Điều khiển --------------------------------------------------- */\nQCheckBox { background: transparent; spacing: 12px; font-size: 14px; color: %(ink_2)s; }\nQCheckBox::indicator {\n    width: 20px; height: 20px;\n    background: transparent;\n    border: 2px solid %(control_border)s;\n    border-radius: 6px;\n}\nQCheckBox::indicator:hover   { border-color: %(accent)s; }\nQCheckBox::indicator:checked {\n    background: %(accent)s;\n    border-color: %(accent)s;\n    image: url(\"%(check_icon)s\");\n}\n\nQProgressBar {\n    background: %(line)s;\n    border: none;\n    border-radius: 3px;\n    height: 6px;\n    text-align: center;\n}\nQProgressBar::chunk { background: %(accent)s; border-radius: 3px; }\n\nQLineEdit {\n    background: %(surface_sunken)s;\n    border: 1px solid %(line_strong)s;\n    border-radius: 10px;\n    padding: 11px 14px;\n    color: %(ink)s;\n    selection-background-color: %(action)s;\n}\nQLineEdit:focus { border-color: %(control_border)s; }\n\n/* ---- Vùng cuộn ---------------------------------------------------- */\nQScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }\nQScrollBar:vertical   { background: transparent; width: 10px; margin: 0; }\nQScrollBar::handle:vertical { background: %(line_strong)s; border-radius: 5px; min-height: 32px; }\nQScrollBar::handle:vertical:hover { background: %(control_border)s; }\nQScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }\nQScrollBar::handle:horizontal { background: %(line_strong)s; border-radius: 5px; min-width: 32px; }\nQScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }\nQScrollBar::add-page, QScrollBar::sub-page { background: transparent; }\n\n/* ---- Hộp thoại hệ thống ------------------------------------------- */\nQMessageBox { background: %(surface_100)s; }\nQMessageBox QLabel { color: %(ink)s; font-size: 13px; }\nQDialogButtonBox QPushButton { min-width: 96px; }\n'
