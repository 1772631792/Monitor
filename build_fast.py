"""打包为分开的 Windows 程序目录：python build_fast.py

产物：
  dist/NekoScope/NekoScope.exe                     启动快，不解压临时目录
  dist/NekoScope/Create_Desktop_Shortcut.cmd     双击后在桌面建立快捷方式
  dist/NekoScope_v{version}_win64_onedir.zip     发布包

依赖：pip install pyinstaller
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import zipfile
from pathlib import Path

from monitor import __version__ as VERSION

ROOT = Path(__file__).resolve().parent
APP_NAME = "NekoScope"
APP_TITLE = "NekoScope"
ENTRY = ROOT / "main.py"
ASSETS = ROOT / "monitor" / "assets"
DIST = ROOT / "dist"
APP_DIR = DIST / APP_NAME
WORK = ROOT / "build_fast"
VERSION_FILE = WORK / "version_info.txt"
ICON_FILE = WORK / "NekoScope.ico"
SHORTCUT_NAME = "Create_Desktop_Shortcut.cmd"
RELEASE_ZIP = DIST / f"{APP_NAME}_v{VERSION}_win64_onedir.zip"

HIDDEN_IMPORTS = [
    "PySide6.QtSvg",
    "serial.tools.list_ports",
    "serial.tools.list_ports_windows",
]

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

SHORTCUT_SCRIPT = """@echo off
setlocal
set "NEKOSCOPE_DIR=%~dp0"
if not exist "%NEKOSCOPE_DIR%NekoScope.exe" (
    echo NekoScope.exe was not found beside this script.
    pause
    exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ^
 "$app = Join-Path $env:NEKOSCOPE_DIR 'NekoScope.exe';" ^
 "$desktop = [Environment]::GetFolderPath('Desktop');" ^
 "$link = Join-Path $desktop 'NekoScope.lnk';" ^
 "$shell = New-Object -ComObject WScript.Shell;" ^
 "$shortcut = $shell.CreateShortcut($link);" ^
 "$shortcut.TargetPath = $app;" ^
 "$shortcut.WorkingDirectory = $env:NEKOSCOPE_DIR.TrimEnd('\\');" ^
 "$shortcut.IconLocation = $app + ',0';" ^
 "$shortcut.Description = 'NekoScope serial / TCP frame monitor';" ^
 "$shortcut.Save()"
if errorlevel 1 (
    echo Failed to create the desktop shortcut.
    pause
    exit /b 1
)
echo Desktop shortcut created: NekoScope
pause
"""


def write_version_file() -> None:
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
        StringStruct('CompanyName', '{APP_TITLE}'),
        StringStruct('FileDescription', 'NekoScope serial / TCP frame monitor'),
        StringStruct('FileVersion', '{VERSION}'),
        StringStruct('InternalName', '{APP_NAME}'),
        StringStruct('OriginalFilename', '{APP_NAME}.exe'),
        StringStruct('ProductName', '{APP_TITLE}'),
        StringStruct('ProductVersion', '{VERSION}')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""",
        encoding="utf-8",
    )


def write_shortcut_script() -> Path:
    path = APP_DIR / SHORTCUT_NAME
    path.write_text(SHORTCUT_SCRIPT, encoding="ascii")
    return path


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
        "--onedir",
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


def package_release() -> tuple[Path, str]:
    RELEASE_ZIP.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(RELEASE_ZIP, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(APP_DIR.rglob("*")):
            if path.is_file():
                archive.write(path, arcname=f"{APP_NAME}/{path.relative_to(APP_DIR).as_posix()}")
        readme = ROOT / "README.md"
        if readme.exists():
            archive.write(readme, arcname="README.md")
    digest = hashlib.sha256(RELEASE_ZIP.read_bytes()).hexdigest()
    return RELEASE_ZIP, digest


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
        print("build_fast.py 目前只针对 Windows 打包")
        return

    write_version_file()
    write_icon_file()
    print(f"开始打包分开版 {APP_NAME}.exe（v{VERSION}，目录版）...")
    subprocess.run(build_command(), cwd=ROOT, check=True)

    exe = APP_DIR / f"{APP_NAME}.exe"
    if not exe.exists():
        print("打包结束但未找到产物，请检查 PyInstaller 输出。")
        sys.exit(1)
    shortcut = write_shortcut_script()
    total_bytes = sum(path.stat().st_size for path in APP_DIR.rglob("*") if path.is_file())
    release_zip, digest = package_release()

    print(f"\n完成：{exe}（目录共 {total_bytes / (1024 * 1024):.1f} MB）")
    print(f"快捷方式脚本：{shortcut}")
    print(f"发布包：{release_zip}")
    print(f"SHA256：{digest}")
    print("把整个 NekoScope 文件夹拷到目标电脑；双击 cmd 脚本即可创建桌面快捷方式。")
    print("目录版启动快，适合日常使用；单文件分发用 build.py。")


if __name__ == "__main__":
    main()
