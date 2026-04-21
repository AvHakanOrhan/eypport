"""
EYP-Bak — E-Yazışma Paketi İzleyici
Ana Giriş Noktası (Entry Point)

PySide6 (Qt 6 Widgets) tabanlı masaüstü uygulaması.
"""

import sys
import os


def main():
    # ── Windows AppUserModelID (görev çubuğu ikon ayrıştırma) ──
    try:
        import ctypes
        app_id = "eyp-bak.viewer.1.0"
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
    app.setApplicationName("EYP-Bak")
    app.setApplicationVersion("1.0.0")
    app.setOrganizationName("EYP-Bak")
    
    # ── Varsayılan font (Global) ──
    from PySide6.QtGui import QFont
    default_font = QFont("Segoe UI", 10)
    app.setFont(default_font)
    
    # ── Loglama başlat ──
    from src.utils.file_utils import setup_logging, is_udf_like_zip
    logger = setup_logging()
    logger.info("EYP-Bak v1.0 başlatılıyor...")
    
    # ── Ana pencere ──
    from src.app import EYPViewerApp
    
    window = EYPViewerApp()
    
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
