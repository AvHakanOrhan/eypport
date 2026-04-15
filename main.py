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
    os.environ["QT_LOGGING_RULES"] = "qt.qpa.fonts.warning=false"
    
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont
    
    # ── QApplication oluştur ──
    app = QApplication(sys.argv)
    app.setApplicationName("EYP-Bak")
    app.setApplicationVersion("1.0.0")
    app.setOrganizationName("EYP-Bak")
    
    # ── Varsayılan font ──
    default_font = QFont("Segoe UI", 10)
    app.setFont(default_font)
    
    # ── High DPI desteği ──
    app.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    
    # ── Loglama başlat ──
    from src.utils.file_utils import setup_logging
    logger = setup_logging()
    logger.info("EYP-Bak v1.0 başlatılıyor...")
    
    # ── Ana pencere ──
    from src.app import EYPViewerApp
    
    window = EYPViewerApp()
    
    # ── Pencere boyutlama (ekranın %80'i veya ayarlardan) ──
    screen = app.primaryScreen()
    if screen:
        screen_geo = screen.availableGeometry()
        if window.width() < 800:
            window.resize(
                int(screen_geo.width() * 0.8),
                int(screen_geo.height() * 0.8)
            )
        # Ekranda ortala (eğer konum ayarlanmamışsa)
        from src.utils.settings import SettingsManager
        s = SettingsManager.instance().settings
        if s.window_x < 0 or s.window_y < 0:
            x = (screen_geo.width() - window.width()) // 2
            y = (screen_geo.height() - window.height()) // 2
            window.move(x, y)
    
    window.show()
    
    # ── CLI argüman: dosya ile açma ──
    if len(sys.argv) > 1:
        file_path = sys.argv[1]
        if os.path.exists(file_path) and (
            file_path.lower().endswith('.eyp') or 
            file_path.lower().endswith('.zip')
        ):
            logger.info(f"CLI ile dosya açılıyor: {file_path}")
            # Bir frame sonra aç (UI tamamen yüklendikten sonra)
            from PySide6.QtCore import QTimer
            QTimer.singleShot(100, lambda: window._open_package(file_path))
    
    logger.info("Uygulama hazır.")
    
    # ── Event loop ──
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
