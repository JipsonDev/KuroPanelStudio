"""Entry point for KuroPanel Studio."""
import faulthandler
import multiprocessing
import os
import sys
import traceback
from pathlib import Path
from time import perf_counter

_crash_stream = None


def _install_crash_log() -> None:
    """Persist Python and native crash diagnostics instead of failing silently."""
    global _crash_stream
    log_root = Path(os.environ.get("LOCALAPPDATA", str(Path.cwd()))) / "ManhuaSuiteEditor"
    log_root.mkdir(parents=True, exist_ok=True)
    _crash_stream = (log_root / "crash.log").open("a", encoding="utf-8", buffering=1)
    faulthandler.enable(_crash_stream, all_threads=True)

    def report_exception(exc_type, exc_value, exc_traceback) -> None:
        traceback.print_exception(exc_type, exc_value, exc_traceback, file=_crash_stream)
        _crash_stream.flush()

    sys.excepthook = report_exception


def main() -> int:
    startup_started = perf_counter()
    # Keep Qt and the complete UI graph out of multiprocessing's spawned LaMa
    # worker. This both shortens worker startup and is required by frozen
    # Windows builds, where freeze_support must run before application imports.
    multiprocessing.freeze_support()
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
    from PySide6.QtWidgets import QApplication, QSplashScreen

    _install_crash_log()
    app = QApplication(sys.argv)
    app.setApplicationName("KuroPanel Studio")
    app.setOrganizationName("KuroPanel")
    from ui.theme import UI_FONT, apply_dark, color, load_fonts
    apply_dark(app)
    load_fonts()
    from core.settings_manager import SettingsManager
    ui_language = SettingsManager(
        Path(os.environ.get("LOCALAPPDATA", str(Path.cwd())))
        / "ManhuaSuiteEditor" / "settings.json"
    ).data["general"]["ui_language"]
    english_ui = ui_language == "en"
    icon_path = Path(__file__).resolve().parent / "assets" / "icons" / "app_icon.ico"
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    # Show a responsive first frame before importing the complete editor
    # graph.  On a cold Windows start, Qt/OpenCV/NumPy DLL discovery can take
    # several seconds even though MainWindow itself is fast to construct.
    # Previously that whole interval looked like a frozen launch.
    splash_image = QPixmap(520, 230)
    splash_image.fill(QColor(color("bg2")))
    painter = QPainter(splash_image)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    painter.fillRect(0, 0, 6, 230, QColor(color("accent")))
    painter.setPen(QColor(color("text")))
    painter.setFont(QFont(UI_FONT, 24, QFont.Weight.DemiBold))
    painter.drawText(34, 92, "KuroPanel Studio")
    painter.setPen(QColor(color("text2")))
    painter.setFont(QFont(UI_FONT, 11))
    painter.drawText(35, 124, "OCR · cleaning · translation · typesetting" if english_ui else "OCR · limpieza · traducción · rotulación")
    painter.end()
    splash = QSplashScreen(splash_image)
    splash.show()
    splash.showMessage(
        "Loading interface…" if english_ui else "Cargando interfaz…",
        Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft,
        QColor(color("text2")),
    )
    app.processEvents()

    from ui.main_window import MainWindow

    splash.showMessage(
        "Restoring settings…" if english_ui else "Restaurando configuración…",
        Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft,
        QColor(color("text2")),
    )
    app.processEvents()
    window = MainWindow()
    window.show()
    from ui.collector import WindowThreadCollector
    WindowThreadCollector(app)
    splash.finish(window)
    window.record_startup_time(perf_counter() - startup_started)
    from ui.font_utils import load_font_families_when_idle
    load_font_families_when_idle(window)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
