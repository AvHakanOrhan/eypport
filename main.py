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

# MSIX / Birlikte Aç / Çift Tıklama: CWD değişmeden önce dosya yolunu sabitle
if len(sys.argv) > 1:
    try:
        sys.argv[1] = os.path.abspath(sys.argv[1])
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
        print(message, file=sys.stderr)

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
    app.setApplicationVersion("1.0.6.0")
    app.setOrganizationName("EypPort")
    _install_qt_message_filter()

    # ── WebEngine Ön-Yükleme (UDF açılış hızını artırmak için) ──
    try:
        from PySide6.QtWebEngineCore import QWebEngineProfile
        _ = QWebEngineProfile.defaultProfile()
    except Exception:
        pass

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
    APP_TITLE = "EypPort v1.0.6"
    logger.info(f"{APP_TITLE} başlatılıyor...")

    # ── Ana pencere ──
    from src.app import EypPortApp

    window = EypPortApp()
    window.show()

    # ── CLI argüman: dosya ile açma (Çift Tıklama / Birlikte Aç) ──
    if len(sys.argv) > 1:
        file_path = sys.argv[1]
        if os.path.exists(file_path) and (
            file_path.lower().endswith(".eyp")
            or file_path.lower().endswith(".eml")
            or file_path.lower().endswith(".zip")
            or file_path.lower().endswith(".imz")
            or file_path.lower().endswith(".udf")
        ):
            logger.info(f"CLI ile dosya açılıyor: {file_path}")
            from PySide6.QtCore import QTimer
            if is_udf_like_zip(file_path):
                QTimer.singleShot(100, lambda: window._open_udf_file(file_path))
            else:
                QTimer.singleShot(100, lambda: window._open_package(file_path))

    logger.info("Uygulama hazır.")

    # ── Event loop ──
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
