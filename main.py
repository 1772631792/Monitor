"""启动入口：python main.py"""

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from monitor.icons import app_icon
from monitor.main_window import MainWindow
from monitor.theme import Theme


def main() -> None:
    # 保留 125%/150% 缩放，不做整数量化；配合像素字号与 FullHinting 保持清晰。
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("NekoScope")
    app.setApplicationDisplayName("NekoScope")
    app.setOrganizationName("Monitor")
    app.setFont(Theme.font(13))
    app.setWindowIcon(app_icon())

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
