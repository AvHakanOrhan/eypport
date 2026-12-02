"""
EypPort — E-Yazışma Paketi İzleyici
Ana Giriş Noktası (Entry Point)

PySide6 (Qt 6 Widgets) tabanlı masaüstü uygulaması.
"""

import sys
import os
import tempfile


def _configure_qt_runtime_paths():
    """PyInstaller / MSIX paketli ortamda QtWebEngine ve DLL yollarını ayarlar."""
    if not getattr(sys, "frozen", False):
        return

    from pathlib import Path

    base = Path(getattr(sys, "_MEIPASS", ""))
    if not base.is_dir():
        return

    pyside = base / "PySide6"
    process = pyside / "QtWebEngineProcess.exe"
    if process.is_file():
        os.environ["QTWEBENGINEPROCESS_PATH"] = str(process)

    if hasattr(os, "add_dll_directory"):
        os.add_dll_directory(str(base))
        if pyside.is_dir():
            os.add_dll_directory(str(pyside))


_configure_qt_runtime_paths()

# MSIX / Birlikte Aç / Çift Tıklama: CWD değişmeden önce uygulama ve dosya yollarını sabitle
try:
    if getattr(sys, "frozen", False):
        os.environ["EYPPORT_LAUNCH_PATH"] = os.path.abspath(sys.executable)
    elif sys.argv and sys.argv[0]:
        os.environ["EYPPORT_LAUNCH_PATH"] = os.path.abspath(sys.argv[0])
except Exception:
    pass

for _idx in range(1, len(sys.argv)):
    _arg = sys.argv[_idx]
    if _arg and not _arg.startswith("-"):
        try:
            sys.argv[_idx] = os.path.abspath(_arg)
        except Exception:
            pass

try:
    os.chdir(tempfile.gettempdir())
except Exception:
    pass


def _install_qt_message_filter():
    """Suppress known benign Qt font warnings."""
    from PySide6.QtCore import QtMsgType, qInstallMessageHandler

    def _handler(mode, context, message):
        # Qt occasionally emits this warning on Windows even when app fonts are valid.
        if mode == QtMsgType.QtWarningMsg and "QFont::setPointSize: Point size <= 0" in message:
            return
        if sys.stderr is not None:
            try:
                print(message, file=sys.stderr)
            except Exception:
                pass

    qInstallMessageHandler(_handler)


def _is_windows_10() -> bool:
    """Windows 10 (build < 22000) kontrolü."""
    try:
        return sys.platform == "win32" and sys.getwindowsversion().build < 22000
    except Exception:
        return False


def _configure_qtwebengine_for_older_windows():
    """Windows 10'da QtWebEngine beyaz ekran (GPU/Skia) sorununu önler."""
    if not _is_windows_10():
        return

    flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    extra = "--disable-gpu --disable-gpu-compositing --disable-features=UseSkiaRenderer"
    if extra not in flags:
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (flags + " " + extra).strip()

    os.environ.setdefault("QT_OPENGL", "software")


def main():
    _configure_qtwebengine_for_older_windows()

    # ── Windows DPI & AppUserModelID (görev çubuğu ikon ayrıştırma) ──
    try:
        import ctypes
        if hasattr(ctypes.windll.user32, "SetProcessDpiAwarenessContext"):
            ctypes.windll.user32.SetProcessDpiAwarenessContext(-4)
        app_id = "Av.HakanOrhan.EYPPort"
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass

    # ── Qt uyarı filtreleme ──
    os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false;qt.text.font.db=false;qt.qpa.fonts=false"

    # ── High DPI & OpenGL/WebEngine context paylaşımı (QApplication öncesinde çağrılmalı) ──
    from PySide6.QtCore import Qt, QCoreApplication
    from PySide6.QtWidgets import QApplication

    try:
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
    except Exception:
        pass

    if _is_windows_10():
        try:
            QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_UseSoftwareOpenGL, True)
        except Exception:
            pass

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    # ── QApplication oluştur ──
    app = QApplication(sys.argv)
    app.setApplicationName("EypPort")
    app.setApplicationVersion("1.0.7.0")
    app.setOrganizationName("EypPort")
    _install_qt_message_filter()

    # ── Varsayılan font ve ikon (Global) ──
    from PySide6.QtGui import QFont, QIcon
    from src.utils.paths import assets_dir

    default_font = QFont("Segoe UI", 10)
    app.setFont(default_font)

    icon_path = str(assets_dir() / "app_icon.ico")
    if not os.path.exists(icon_path):
        icon_path = str(assets_dir() / "app_icon.png")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    # ── Loglama başlat ──
    from src.utils.file_utils import setup_logging, is_udf_like_zip
    logger = setup_logging()
    APP_TITLE = "EypPort v1.0.7"
    logger.info(f"{APP_TITLE} başlatılıyor...")

    # ── Ana pencere ──
    from src.app import EypPortApp

    window = EypPortApp()
    window.show()

    # ── CLI argüman: dosya ile açma (Çift Tıklama / Birlikte Aç) ──
    cli_files = [
        arg for arg in sys.argv[1:]
        if arg and not arg.startswith("-") and os.path.isfile(arg) and (
            arg.lower().endswith((".eyp", ".eml", ".zip", ".imz", ".udf"))
        )
    ]
    if cli_files:
        from PySide6.QtCore import QTimer
        for idx, file_path in enumerate(cli_files):
            logger.info(f"CLI ile dosya açılıyor: {file_path}")
            if is_udf_like_zip(file_path):
                QTimer.singleShot(100 + idx * 50, window, lambda p=file_path: window._open_udf_file(p))
            else:
                QTimer.singleShot(100 + idx * 50, window, lambda p=file_path: window._open_package(p))

    logger.info("Uygulama hazır.")

    # ── Event loop ──
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
