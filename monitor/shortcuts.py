"""可配置快捷键：默认键位、动作名称与设置对话框共用同一份定义。"""

from __future__ import annotations

DEFAULT_SHORTCUTS = {
    "start_stop": "F5",
    "pause": "Ctrl+P",
    "clear": "Ctrl+L",
    "export": "Ctrl+E",
    "record": "Ctrl+S",
    "search": "Ctrl+F",
    "hex_view": "Ctrl+H",
    "theme": "Ctrl+T",
    "settings": "Ctrl+,",
}

SHORTCUT_ACTIONS = [
    ("start_stop", "开始 / 停止监视"),
    ("pause", "暂停 / 继续显示"),
    ("clear", "清空报文"),
    ("export", "导出 CSV"),
    ("record", "开始 / 停止录制"),
    ("search", "定位搜索框"),
    ("hex_view", "切换 HEX 视图"),
    ("theme", "切换明暗主题"),
    ("settings", "打开设置"),
]
