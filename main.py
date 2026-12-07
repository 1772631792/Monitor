"""启动入口：python main.py"""

import os
import sys
import time
import traceback
from pathlib import Path
from types import TracebackType

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from monitor.icons import app_icon
from monitor.main_window import MainWindow
from monitor.theme import Theme


def _install_crash_log() -> None:
    """未捕获异常写入本地日志，避免现场崩溃后没有任何线索。"""

    def hook(
        exc_type: type[BaseException],
        exc: BaseException,
        tb: TracebackType | None,
    ) -> None:
        try:
            folder = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "NekoScope"
            folder.mkdir(parents=True, exist_ok=True)
            with (folder / "crash.log").open("a", encoding="utf-8") as handle:
                stamp = time.strftime("%Y-%m-%d %H:%M:%S")
                _ = handle.write(f"\n[{stamp}] {exc_type.__name__}: {exc}\n")
                traceback.print_exception(exc_type, exc, tb, file=handle)
        except OSError:
            pass
        sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = hook


def main() -> None:
    _install_crash_log()
    # 保留 125%/150% 缩放，不做整数量化；配合像素字号与 FullHinting 保持清晰。
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    _ = app.setStyle("Fusion")
    app.setApplicationName("NekoScope")
    app.setApplicationDisplayName("NekoScope")
    app.setOrganizationName("NekoScope")
    app.setFont(Theme.font(13))
    app.setWindowIcon(app_icon())

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
