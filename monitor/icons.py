"""小型矢量图标：不依赖图片资源，深浅色都能保持清晰。"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_SHAPES = {
    "plug": "<path d='M6 2v4M10 2v4M4 6h8v2a4 4 0 01-8 0V6zM8 12v2' fill='none' stroke='{color}' stroke-width='1.3' stroke-linejoin='round'/>",
    "pause": "<rect x='4' y='3' width='2.6' height='10' rx='1' fill='{color}'/><rect x='9.4' y='3' width='2.6' height='10' rx='1' fill='{color}'/>",
    "play": "<path d='M4 2.5l9 5.5-9 5.5z' fill='{color}'/>",
    "record": "<circle cx='8' cy='8' r='5.4' fill='none' stroke='{color}' stroke-width='2.2'/><circle cx='8' cy='8' r='2' fill='{color}'/>",
    "trash": "<path d='M3 4h10M6 4V2.5h4V4M4.5 4l.6 10h5.8l.6-10' fill='none' stroke='{color}' stroke-width='1.2' stroke-linejoin='round'/>",
    "folder": "<path d='M1.8 4.2h4l1.4 1.6h7v7.7H1.8z' fill='none' stroke='{color}' stroke-width='1.2' stroke-linejoin='round'/>",
    "download": "<path d='M8 2v8M4.8 7.2L8 10.4l3.2-3.2M2.5 13.5h11' fill='none' stroke='{color}' stroke-width='1.3' stroke-linecap='round' stroke-linejoin='round'/>",
    "sun": "<circle cx='8' cy='8' r='3' fill='none' stroke='{color}' stroke-width='1.3'/><path d='M8 1v1.8M8 13.2V15M1 8h1.8M13.2 8H15M3 3l1.3 1.3M11.7 11.7L13 13M13 3l-1.3 1.3M4.3 11.7L3 13' stroke='{color}' stroke-width='1.2' stroke-linecap='round'/>",
    "moon": "<path d='M13 9.7A5.8 5.8 0 016.3 3 5.9 5.9 0 108 14a5.9 5.9 0 005-4.3z' fill='none' stroke='{color}' stroke-width='1.3' stroke-linejoin='round'/>",
    "search": "<circle cx='7' cy='7' r='4.2' fill='none' stroke='{color}' stroke-width='1.3'/><path d='M10.2 10.2L14 14' stroke='{color}' stroke-width='1.4' stroke-linecap='round'/>",
    "refresh": "<path d='M13 8a5 5 0 11-1.5-3.6M13 2v3h-3' fill='none' stroke='{color}' stroke-width='1.3' stroke-linecap='round' stroke-linejoin='round'/>",
    "send": "<path d='M2 8l12-6-4 12-3-4.5z' fill='none' stroke='{color}' stroke-width='1.2' stroke-linejoin='round'/>",
    "settings": "<g transform='scale(0.6667)'><path fill='{color}' fill-rule='evenodd' d='M19.14 12.94c.04-.3.06-.61.06-.94 0-.32-.02-.64-.07-.94l2.03-1.58c.18-.14.23-.41.12-.61l-1.92-3.32c-.12-.22-.37-.29-.59-.22l-2.39.96c-.5-.38-1.03-.7-1.62-.94l-.36-2.54c-.04-.24-.24-.41-.48-.41h-3.84c-.24 0-.43.17-.47.41l-.36 2.54c-.59.24-1.13.57-1.62.94l-2.39-.96c-.22-.08-.47 0-.59.22L2.74 8.87c-.12.21-.08.47.12.61l2.03 1.58c-.05.3-.09.63-.09.94s.02.64.07.94l-2.03 1.58c-.18.14-.23.41-.12.61l1.92 3.32c.12.22.37.29.59.22l2.39-.96c.5.38 1.03.7 1.62.94l.36 2.54c.05.24.24.41.48.41h3.84c.24 0 .44-.17.47-.41l.36-2.54c.59-.24 1.13-.56 1.62-.94l2.39.96c.22.08.47 0 .59-.22l1.92-3.32c.12-.22.07-.47-.12-.61l-2.01-1.58zM12 15.6c-1.98 0-3.6-1.62-3.6-3.6s1.62-3.6 3.6-3.6 3.6 1.62 3.6 3.6-1.62 3.6-3.6 3.6z'/></g>",
    "copy": "<path d='M5 3h8v9H5zM3 5h8v9H3z' fill='none' stroke='{color}' stroke-width='1.2' stroke-linejoin='round'/>",
    "chevron_down": "<path d='M3 6l5 5 5-5' fill='none' stroke='{color}' stroke-width='1.5' stroke-linecap='round' stroke-linejoin='round'/>",
    "wave": "<path d='M1 10c2 0 2-6 4-6s2 8 4 8 2-8 4-8 2 6 4 6' fill='none' stroke='{color}' stroke-width='1.4' stroke-linecap='round'/>",
    "gauge": "<path d='M2 12a6 6 0 1112 0' fill='none' stroke='{color}' stroke-width='1.3' stroke-linecap='round'/><path d='M8 12l3.2-4.2' stroke='{color}' stroke-width='1.4' stroke-linecap='round'/><circle cx='8' cy='12' r='1.2' fill='{color}'/>",
    "link": "<path d='M6.5 9.5a2.5 2.5 0 003.5 0l2-2a2.5 2.5 0 00-3.5-3.5l-1 1M9.5 6.5a2.5 2.5 0 00-3.5 0l-2 2a2.5 2.5 0 003.5 3.5l1-1' fill='none' stroke='{color}' stroke-width='1.3' stroke-linecap='round'/>",
}


def _pixmap(svg: str, size: int, color: str) -> QPixmap:
    renderer = QSvgRenderer(QByteArray(svg.replace("{color}", color).encode("utf-8")))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    renderer.render(painter)
    painter.end()
    return pixmap


@lru_cache(maxsize=256)
def _icon_cached(name: str, size: int, color: str) -> QIcon:
    shape = _SHAPES.get(name, _SHAPES["wave"])
    svg = f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'>{shape}</svg>"
    result = QIcon()
    # 两档无 DPR 位图，交给 QIcon 按屏幕缩放，避免高 DPI 下被裁剪。
    for factor in (1, 2):
        result.addPixmap(_pixmap(svg, max(1, size * factor), color))
    return result


def icon(name: str, size: int = 16, color: str = "#7C8CA0") -> QIcon:
    return _icon_cached(name, size, color)


@lru_cache(maxsize=1)
def app_icon() -> QIcon:
    """白底圆角 + 青绿脉冲线，窗口、任务栏统一。"""
    svg = """<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>
    <rect x='1' y='1' width='62' height='62' rx='15' fill='#FFFFFF'/>
    <rect x='2' y='2' width='60' height='60' rx='14' fill='none'
          stroke='#D9E3EF' stroke-width='2'/>
    <rect x='12' y='16' width='40' height='32' rx='6' fill='none'
          stroke='#0AA88F' stroke-width='3' opacity='0.35'/>
    <path d='M14 33h8l4-9 5 18 4-13 3 4h12' fill='none'
          stroke='#0AA88F' stroke-width='3.4' stroke-linecap='round'
          stroke-linejoin='round'/>
    </svg>"""
    result = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        result.addPixmap(_pixmap(svg, size, "#0AA88F"))
    return result
