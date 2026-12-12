# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'imdm_dock\\core\\setup_assistant.py'
# Bytecode version: 3.12.0rc2 (3531)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""Xác minh clean template trước khi restore — KHÔNG mutate.\n\nTrước đây file này SỬA template lúc chạy (ghi SkipSetup, xoá PurpleBuddy). Bỏ hẳn:\nsửa file trong backup MÃ HOÁ làm lệch digest → iOS 26/27 báo `ErrorCode 205`. Đã\nverify (iOS 26.6.1): template config-only để NGUYÊN VẸN (chỉ patch Info/Manifest\nplaintext ngoài) → gỡ supervision, giữ data/Keychain/settings. SkipSetup cũng vô\ntác dụng cho unmanage (là tính năng của máy supervised; gỡ xong iOS phớt lờ).\n\nTemplate unmanage hợp lệ phải:\n  - CloudConfigurationDetails.IsSupervised = False  → merge đè lên máy = bỏ supervision.\n  - PurpleBuddy SetupState = SetupUsingAssistant     → ép máy chạy lại Setup Assistant,\n    chính bước đó tra DEP/ABM (đã disown) mới thật sự gỡ supervision.\n"""
from __future__ import annotations
from pathlib import Path
from .backup_crypto import EncryptedBackup
CONFIGURATION_PROFILES_DOMAIN = 'SysSharedContainerDomain-systemgroup.com.apple.configurationprofiles'
CLOUD_CONFIGURATION_DETAILS = 'Library/ConfigurationProfiles/CloudConfigurationDetails.plist'
PURPLEBUDDY_DOMAIN = 'HomeDomain'
PURPLEBUDDY_PREFERENCES = 'Library/Preferences/com.apple.purplebuddy.plist'
SETUP_STATE_ASSISTANT = 'SetupUsingAssistant'
def template_state(backup_root: Path | str, password: str) -> tuple[bool, str | None]:
    """(IsSupervised, PurpleBuddy.SetupState) của template. CHỈ ĐỌC, không ghi."""
    with EncryptedBackup(backup_root, password) as backup:
        details = backup.read_plist(CONFIGURATION_PROFILES_DOMAIN, CLOUD_CONFIGURATION_DETAILS)
        if not isinstance(details, dict):
            raise ValueError('Không đọc được CloudConfigurationDetails.plist trong clean template')
        else:
            purple = backup.read_plist(PURPLEBUDDY_DOMAIN, PURPLEBUDDY_PREFERENCES)
            setup_state = purple.get('SetupState') if isinstance(purple, dict) else None
            return (bool(details.get('IsSupervised', False)), setup_state)
def verify_clean_template(backup_root: Path | str, password: str) -> None:
    """Raise ValueError nếu template không đủ điều kiện gỡ supervision."""
    is_supervised, setup_state = template_state(backup_root, password)
    if is_supervised:
        raise ValueError('Template không sạch: IsSupervised=True (phải False để gỡ supervision)')
    else:
        if setup_state != SETUP_STATE_ASSISTANT:
            raise ValueError(
                f'Template thiếu PurpleBuddy SetupState={SETUP_STATE_ASSISTANT}'
                f' (hiện: {setup_state!r}) — máy sẽ không chạy lại Setup Assistant'
            )
