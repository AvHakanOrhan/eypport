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
        layout.setSpacing(16)
        
        # ── İkon ──
        icon_label = QLabel()
        icon_path = str(assets_dir() / "app_icon.png")
        pix = QPixmap(icon_path)
        if not pix.isNull():
            # 1. Önce dış boşlukları daraltıyoruz (%88 oranında tutuyoruz)
            w, h = pix.width(), pix.height()
            crop_size = int(min(w, h) * 0.88)
            cx, cy = w // 2, h // 2
            pix = pix.copy(cx - crop_size // 2, cy - crop_size // 2, crop_size, crop_size)
            
            # 2. Köşeleri yuvarlatıp dışını şeffaf yapıyoruz
            size = 320
            target = QPixmap(size, size)
            target.fill(Qt.GlobalColor.transparent)
            
            painter = QPainter(target)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            
            path = QPainterPath()
            # Logodaki kartın yuvarlaklığına uygun bir radius (yaklaşık %18)
            radius = size * 0.18
            path.addRoundedRect(0, 0, size, size, radius, radius)
            
            painter.setClipPath(path)
            painter.drawPixmap(0, 0, pix.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            painter.end()
            
            icon_label.setPixmap(target)
        else:
            icon_label.setPixmap(get_pixmap("upload-cloud", "#94A3B8", 80))
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon_label)
        
        # ── Ana başlık ──
        title = QLabel("EypPort")
        title.setObjectName("welcomeTitle")
        title.setFont(QFont("Segoe UI", 48, QFont.Weight.Bold))
        title.setStyleSheet("letter-spacing: 2px; color: #0F172A;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        
        # ── Alt başlık ──
        subtitle = QLabel("E-Yazışma Paketlerini (EYP), e-posta iletilerini (EML) ve KEP iletilerini (EML)\ngörüntüleyin; eklerini inceleyin, yazdırın ve dışa aktarın.")
        subtitle.setObjectName("welcomeSubtitle")
        subtitle.setFont(QFont("Segoe UI", 13))
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle)
        
        # ── Boşluk ──
        layout.addSpacing(15)
        
        # ── Dosya Seç butonu ──
        self.browse_btn = QPushButton("  Bir Dosya veya Paket Seçin")
        self.browse_btn.setIcon(get_icon("folder-open", "#FFFFFF", 18))
        self.browse_btn.setObjectName("browseButton")
        self.browse_btn.setFixedSize(260, 48)
        self.browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browse_btn.setFont(QFont("Segoe UI", 11, QFont.Weight.DemiBold))
        self.browse_btn.clicked.connect(self.file_browse_requested.emit)
        layout.addWidget(self.browse_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        
        # ── Desteklenen formatlar ──
        formats_label = QLabel("EYP, EML ve UDF formatları tam uyumlu desteklenir")
        formats_label.setObjectName("welcomeFormats")
        formats_label.setFont(QFont("Segoe UI", 9))
        formats_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(formats_label)
    
    # ── Sürükle-Bırak ──
    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                path = url.toLocalFile().lower()
                if path.endswith('.eyp') or path.endswith('.zip') or path.endswith('.udf'):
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
            if path.lower().endswith('.eyp') or path.lower().endswith('.zip') or path.lower().endswith('.udf'):
                self.file_dropped.emit(path)
                return
