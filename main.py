"""
EypPort — E-Yazışma Paketi İzleyici
Ana Giriş Noktası (Entry Point)

PySide6 (Qt 6 Widgets) tabanlı masaüstü uygulaması.
"""

import sys
import os


def _install_qt_message_filter():
    """Suppress known benign Qt font warnings."""
    from PySide6.QtCore import QtMsgType, qInstallMessageHandler

    def _handler(mode, context, message):
        # Qt occasionally emits this warning on Windows even when app fonts are valid.
        if mode == QtMsgType.QtWarningMsg and "QFont::setPointSize: Point size <= 0" in message:
            return
        print(message, file=sys.stderr)

    qInstallMessageHandler(_handler)


def main():
    # ── Windows AppUserModelID (görev çubuğu ikon ayrıştırma) ──
    try:
        import ctypes
        app_id = "eypport.viewer.1.0"
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass
    
    # ── Qt uyarı filtreleme ──
    os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false;qt.text.font.db=false;qt.qpa.fonts=false"
    
    # ── High DPI desteği (QApplication öncesinde çağrılmalı) ──
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    # ── QApplication oluştur ──
    app = QApplication(sys.argv)
    app.setApplicationName("EypPort")
    app.setApplicationVersion("1.0.0")
    app.setOrganizationName("EypPort")
    _install_qt_message_filter()
    
    # ── WebEngine Ön-Yükleme (UDF açılış hızını artırmak için) ──
    try:
        from PySide6.QtWebEngineCore import QWebEngineProfile
        # QApplication oluştuktan sonra profil çağırmak motoru arka planda güvenle uyandırır
        _ = QWebEngineProfile.defaultProfile()
    except Exception:
        pass
    
    # ── Varsayılan font ve ikon (Global) ──
    from PySide6.QtGui import QFont, QIcon
    from src.utils.paths import assets_dir
    
    default_font = QFont("Segoe UI", 10)
    app.setFont(default_font)
    
    icon_path = str(assets_dir() / "app_icon.png")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))
    
    # ── Loglama başlat ──
    from src.utils.file_utils import setup_logging, is_udf_like_zip
    logger = setup_logging()
    logger.info("EypPort v1.0 başlatılıyor...")
    
    # ── Ana pencere ──
    from src.app import EypPortApp
    
    window = EypPortApp()
    
    window.show()
    
    # ── CLI argüman: dosya ile açma ──
    if len(sys.argv) > 1:
        file_path = sys.argv[1]
        if os.path.exists(file_path) and (
            file_path.lower().endswith('.eyp') or 
            file_path.lower().endswith('.zip') or
            file_path.lower().endswith('.imz') or
            file_path.lower().endswith('.udf')
        ):
            logger.info(f"CLI ile dosya açılıyor: {file_path}")
            # Bir frame sonra aç (UI tamamen yüklendikten sonra)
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
