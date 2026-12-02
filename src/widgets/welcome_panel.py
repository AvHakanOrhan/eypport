"""
welcome_panel.py — Karşılama Ekranı

Dosya açılmadan önceki sürükle-bırak ve dosya seçme ekranı.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QPushButton,
    QSizePolicy
)
from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QFont, QDragEnterEvent, QDropEvent, QPixmap, QPainter, QPainterPath, QRegion

from ..utils.lucide_icons import get_icon, get_pixmap
from ..utils.paths import assets_dir
from ..utils.theme_manager import ThemeManager


class WelcomePanel(QWidget):
    """Karşılama ekranı — sürükle-bırak + dosya seçme."""
    
    file_dropped = Signal(str)
    file_browse_requested = Signal()
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("welcomePanel")
        self.setAcceptDrops(True)
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(24)
        
        # ── Ana başlık ──
        title = QLabel("EYP Port")
        title.setObjectName("welcomeTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        layout.addSpacing(10)

        # ── İkon ──
        icon_label = QLabel()
        home_logo_path = assets_dir() / "home_logo.png"
        app_icon_path = assets_dir() / "app_icon.png"
        
        icon_path = str(home_logo_path if home_logo_path.exists() else app_icon_path)
        pix = QPixmap(icon_path)
        
        if not pix.isNull():
            size = 300 # Biraz daha belirgin olması için boyutu artırdık
            dpr = max(2.0, self.devicePixelRatioF())
            phys = int(round(size * dpr))
            if icon_path == str(home_logo_path):
                # Yeni logo 3D ve şeffaf olduğu için HiDPI-keskin ölçeklendiriyoruz
                target = pix.scaled(
                    phys, phys,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                target.setDevicePixelRatio(dpr)
            else:
                # Eski logo için yuvarlatma ve kırpma mantığını koruyoruz
                w, h = pix.width(), pix.height()
                crop_size = int(min(w, h) * 0.88)
                cx, cy = w // 2, h // 2
                pix = pix.copy(cx - crop_size // 2, cy - crop_size // 2, crop_size, crop_size)
                
                target = QPixmap(phys, phys)
                target.fill(Qt.GlobalColor.transparent)
                painter = QPainter(target)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                path = QPainterPath()
                radius = phys * 0.18
                path.addRoundedRect(0, 0, phys, phys, radius, radius)
                painter.setClipPath(path)
                painter.drawPixmap(0, 0, pix.scaled(phys, phys, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                painter.end()
                target.setDevicePixelRatio(dpr)
            
            icon_label.setPixmap(target)
        else:
            dim_color = ThemeManager.instance().colors["TEXT_DIM"]
            icon_label.setPixmap(get_pixmap("upload-cloud", dim_color, 80))
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon_label)
        
        # ── Alt başlık ──
        subtitle = QLabel("E-Yazışma Paketlerini (EYP), e-posta iletilerini (EML) ve KEP iletilerini (EML)\ngörüntüleyin; eklerini inceleyin, yazdırın ve dışa aktarın.")
        subtitle.setObjectName("welcomeSubtitle")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle)
        
        # ── Boşluk ──
        layout.addSpacing(20)
        
        # ── Dosya Seç butonu ──
        self.browse_btn = QPushButton("   Bir Dosya veya Paket Seçin")
        self.browse_btn.setIcon(get_icon("folder-open", "#FFFFFF", 20))
        self.browse_btn.setObjectName("browseButton")
        self.browse_btn.setFixedSize(240, 50)
        self.browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browse_btn.clicked.connect(self.file_browse_requested.emit)
        layout.addWidget(self.browse_btn, alignment=Qt.AlignmentFlag.AlignCenter)
    
    # ── Sürükle-Bırak ──
    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                path = url.toLocalFile().lower()
                if path.endswith(('.eyp', '.eml', '.imz', '.zip', '.udf', '.tif', '.tiff')):
                    event.acceptProposedAction()
                    self.setProperty("dragOver", True)
                    self.style().polish(self)
                    return
        event.ignore()
    
    def dragLeaveEvent(self, event):
        self.setProperty("dragOver", False)
        self.style().polish(self)
    
    def dropEvent(self, event: QDropEvent):
        self.setProperty("dragOver", False)
        self.style().polish(self)
        
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(('.eyp', '.eml', '.imz', '.zip', '.udf', '.tif', '.tiff')):
                self.file_dropped.emit(path)
                return
