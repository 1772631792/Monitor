"""应用设置：统一用 NekoScope 作为组织名，并从旧版 Monitor 迁移一次。"""

from __future__ import annotations

from PySide6.QtCore import QSettings

APP_ORG = "NekoScope"
APP_NAME = "PacketMonitor"
LEGACY_ORG = "Monitor"


def app_settings() -> QSettings:
    settings = QSettings(APP_ORG, APP_NAME)
    if not settings.allKeys():
        legacy = QSettings(LEGACY_ORG, APP_NAME)
        keys = legacy.allKeys()
        if keys:
            for key in keys:
                settings.setValue(key, legacy.value(key))
            settings.sync()
    return settings
