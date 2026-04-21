"""
welcome_panel.py — Karşılama Ekranı

Dosya açılmadan önceki sürükle-bırak ve dosya seçme ekranı.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QPushButton,
    QSizePolicy
)
from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QFont, QDragEnterEvent, QDropEvent

from ..utils.lucide_icons import get_icon, get_pixmap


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
        icon_label.setPixmap(get_pixmap("upload-cloud", "#94A3B8", 80))
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon_label)
        
        # ── Ana başlık ──
        title = QLabel("E-Yazışma Paketi İzleyici")
        title.setObjectName("welcomeTitle")
        title.setFont(QFont("Segoe UI", 22, QFont.Weight.Bold))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        
        # ── Alt başlık ──
        subtitle = QLabel("EYP paketini buraya sürükleyin veya dosya seçin")
        subtitle.setObjectName("welcomeSubtitle")
        subtitle.setFont(QFont("Segoe UI", 12))
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle)
        
        # ── Boşluk ──
        layout.addSpacing(12)
        
        # ── Dosya Seç butonu ──
        self.browse_btn = QPushButton("  Dosya Seç ve Analiz Et")
        self.browse_btn.setIcon(get_icon("folder-open", "#FFFFFF", 18))
        self.browse_btn.setObjectName("browseButton")
        self.browse_btn.setFixedSize(240, 44)
        self.browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browse_btn.setFont(QFont("Segoe UI", 11, QFont.Weight.DemiBold))
        self.browse_btn.clicked.connect(self.file_browse_requested.emit)
        layout.addWidget(self.browse_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        
        # ── Desteklenen formatlar ──
        formats_label = QLabel("Desteklenen: .eyp, .zip, .udf")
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
