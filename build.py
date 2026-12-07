"""打包为单文件 Windows 程序：python build.py

产物：dist/NekoScope.exe（双击即用，目标机器不需要 Python 环境）
依赖：pip install pyinstaller
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

from monitor import __version__ as VERSION

ROOT = Path(__file__).resolve().parent
APP_NAME = "NekoScope"
ENTRY = ROOT / "main.py"
ASSETS = ROOT / "monitor" / "assets"
DIST = ROOT / "dist"
WORK = ROOT / "build"
VERSION_FILE = WORK / "version_info.txt"
ICON_FILE = WORK / "NekoScope.ico"

# 运行期动态导入 / 按名称加载的模块，PyInstaller 静态分析看不到
HIDDEN_IMPORTS = [
    "PySide6.QtSvg",
    "serial.tools.list_ports",
    "serial.tools.list_ports_windows",
]

# 完全不用的重型依赖，排除后体积更小
EXCLUDES = [
    "tkinter",
    "PyQt5",
    "PyQt6",
    "matplotlib",
    "scipy",
    "IPython",
    "pytest",
    "OpenGL",
    "pyqtgraph",
    "pyqtgraph.opengl",
]


def write_version_file() -> None:
    """写入 Windows exe 文件属性：版本、产品名。"""

    parts = [int(part) for part in VERSION.split(".") if part.isdigit()]
    version_tuple = tuple((parts + [0, 0, 0, 0])[:4])
    WORK.mkdir(parents=True, exist_ok=True)
    VERSION_FILE.write_text(
        f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={version_tuple},
    prodvers={version_tuple},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', 'NekoScope'),
        StringStruct('FileDescription', 'NekoScope serial / TCP frame monitor'),
        StringStruct('FileVersion', '{VERSION}'),
        StringStruct('InternalName', '{APP_NAME}'),
        StringStruct('OriginalFilename', '{APP_NAME}.exe'),
        StringStruct('ProductName', 'NekoScope'),
        StringStruct('ProductVersion', '{VERSION}')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""",
        encoding="utf-8",
    )


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_icon_file() -> None:
    """由应用内矢量图标生成 exe 图标，避免 PyInstaller 默认图标。"""

    from monitor.icons import write_ico

    WORK.mkdir(parents=True, exist_ok=True)
    write_ico(ICON_FILE)


def build_command() -> list[str]:
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        APP_NAME,
        "--distpath",
        str(DIST),
        "--workpath",
        str(WORK),
        "--specpath",
        str(WORK),
    ]
    for name in HIDDEN_IMPORTS:
        cmd += ["--hidden-import", name]
    for name in EXCLUDES:
        cmd += ["--exclude-module", name]
    if ASSETS.is_dir():
        cmd += ["--add-data", f"{ASSETS}{os.pathsep}monitor/assets"]
    if VERSION_FILE.exists():
        cmd += ["--version-file", str(VERSION_FILE)]
    if ICON_FILE.exists():
        cmd += ["--icon", str(ICON_FILE)]
    cmd.append(str(ENTRY))
    return cmd


def main() -> None:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("缺少 PyInstaller，请先运行: pip install pyinstaller")
        sys.exit(1)
    if not ENTRY.exists():
        print(f"找不到入口文件: {ENTRY}")
        sys.exit(1)
    if sys.platform != "win32":
        print("build.py 目前只针对 Windows 打包")
        return

    write_version_file()
    write_icon_file()
    print(f"开始打包 {APP_NAME}.exe（v{VERSION}，单文件）...")
    subprocess.run(build_command(), cwd=ROOT, check=True)

    exe = DIST / f"{APP_NAME}.exe"
    if not exe.exists():
        print("打包结束但未找到产物，请检查 PyInstaller 输出。")
        sys.exit(1)
    size_mb = exe.stat().st_size / (1024 * 1024)
    print(f"\n完成：{exe}（{size_mb:.1f} MB）")
    print(f"SHA256：{sha256_of(exe)}")
    print("单文件版启动时需解压到临时目录，启动会稍慢；追求启动速度请用 build_fast.py。")


if __name__ == "__main__":
    main()
