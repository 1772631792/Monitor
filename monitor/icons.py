"""小型矢量图标：不依赖图片资源，深浅色都能保持清晰。"""

from __future__ import annotations

import struct
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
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


# 应用图标：奶油色猫耳显示器 + 薄荷色波形，扁平描边、无渐变。
# 大尺寸保留腮红与录制点；≤24px 换用加粗简化稿，避免细节糊成灰点。
_APP_ICON_FULL = """<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>
  <path d='M9 26 L14 6 L33 16 Z' fill='#FFF3DF' stroke='#22303F' stroke-width='3.4' stroke-linejoin='round'/>
  <path d='M31 16 L50 6 L55 26 Z' fill='#FFF3DF' stroke='#22303F' stroke-width='3.4' stroke-linejoin='round'/>
  <path d='M15 21 L17 11 L28.5 16.5 Z' fill='#FF9FB4'/>
  <path d='M35.5 16.5 L47 11 L49 21 Z' fill='#FF9FB4'/>
  <rect x='4' y='14' width='56' height='44' rx='12' fill='#FFF3DF' stroke='#22303F' stroke-width='3.6'/>
  <rect x='10' y='21' width='44' height='27' rx='7' fill='#16324A'/>
  <path d='M13 35.5 h6 l3.5-9 5 15 4.5-11 3 5 H51' fill='none'
        stroke='#57F0C0' stroke-width='3.6' stroke-linecap='round' stroke-linejoin='round'/>
  <circle cx='47' cy='26' r='2.6' fill='#FF7C9A'/>
  <ellipse cx='15.5' cy='52' rx='3.8' ry='2.2' fill='#FFAFC1'/>
  <ellipse cx='48.5' cy='52' rx='3.8' ry='2.2' fill='#FFAFC1'/>
</svg>"""

_APP_ICON_SMALL = """<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>
  <path d='M7 26 L13 4 L34 17 Z' fill='#FFF3DF' stroke='#22303F' stroke-width='4.6' stroke-linejoin='round'/>
  <path d='M30 17 L51 4 L57 26 Z' fill='#FFF3DF' stroke='#22303F' stroke-width='4.6' stroke-linejoin='round'/>
  <path d='M14 21 L16.5 9.5 L29 17 Z' fill='#FF9FB4'/>
  <path d='M35 17 L47.5 9.5 L50 21 Z' fill='#FF9FB4'/>
  <rect x='3' y='13' width='58' height='46' rx='13' fill='#FFF3DF' stroke='#22303F' stroke-width='4.6'/>
  <rect x='9' y='20' width='46' height='30' rx='7' fill='#16324A'/>
  <path d='M12 35 h8 l4.5-10 6 17 5-12 3.5 5 H52' fill='none'
        stroke='#57F0C0' stroke-width='4.4' stroke-linecap='round' stroke-linejoin='round'/>
</svg>"""

APP_ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def _render_image(svg: str, size: int) -> QImage:
    """用 QImage 渲染，不需要 QGuiApplication，打包脚本生成 .ico 时可复用。"""
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    renderer.render(painter)
    painter.end()
    return image


def app_icon_image(size: int) -> QImage:
    svg = _APP_ICON_SMALL if size <= 24 else _APP_ICON_FULL
    return _render_image(svg, size)


@lru_cache(maxsize=1)
def app_icon() -> QIcon:
    """奶油色猫耳显示器 + 薄荷波形：窗口、任务栏、桌面快捷方式统一。"""
    result = QIcon()
    for size in APP_ICON_SIZES:
        result.addPixmap(QPixmap.fromImage(app_icon_image(size)))
    return result


def _dib_frame(image: QImage) -> bytes:
    """32 位 DIB 帧：老版本外壳也能正确读取小尺寸图标。"""
    image = image.convertToFormat(QImage.Format.Format_ARGB32)
    size = image.width()
    row_bytes = size * 4
    bits = image.constBits()
    rows = [
        bytes(bits[y * image.bytesPerLine(): y * image.bytesPerLine() + row_bytes])
        for y in range(size)
    ]
    pixels = b"".join(reversed(rows))
    mask_row = ((size + 31) // 32) * 4
    mask = b"\x00" * (mask_row * size)
    header = struct.pack(
        "<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, len(pixels) + len(mask), 0, 0, 0, 0
    )
    return header + pixels + mask


def write_ico(path: str | Path) -> Path:
    """写出多尺寸 .ico（≤128px 用 DIB、256px 用 PNG），供 PyInstaller 嵌入 exe。"""
    frames: list[bytes] = []
    for size in APP_ICON_SIZES:
        image = app_icon_image(size)
        if size >= 256:
            buffer = QBuffer()
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            image.save(buffer, "PNG")
            frames.append(bytes(buffer.data()))
        else:
            frames.append(_dib_frame(image))

    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries = b""
    for size, data in zip(APP_ICON_SIZES, frames):
        side = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(data), offset)
        offset += len(data)

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(header + entries + b"".join(frames))
    return target
