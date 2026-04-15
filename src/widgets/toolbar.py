"""
toolbar.py — Üst Araç Çubuğu

Dosya Aç, Dışa Aktar, Yazdır, Ayarlar butonları ve Arama kutusu.
Resimden alınan yatay toolbar layout.
"""

from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QToolButton, QLineEdit,
    QSizePolicy, QFrame
)
from PySide6.QtCore import Signal, Qt, QSize
from PySide6.QtGui import QFont

from ..utils.lucide_icons import get_icon


class Toolbar(QWidget):
    """Üst araç çubuğu — ana aksiyon butonları + arama."""
    
    # Sinyaller
    open_file_clicked = Signal()
    export_clicked = Signal()
    print_clicked = Signal()
    settings_clicked = Signal()
    search_requested = Signal(str)
    
    # Tasarım sabitleri
    TOOLBAR_HEIGHT = 48
    BUTTON_ICON_SIZE = 18
    ICON_COLOR = "#475569"
    ICON_COLOR_HOVER = "#1565C0"
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(self.TOOLBAR_HEIGHT)
        self.setObjectName("mainToolbar")
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 4, 12, 4)
        layout.setSpacing(4)
        
        # ── Aksiyon Butonları ──
        self.btn_open = self._create_button("folder-open", "DOSYA AÇ")
        self.btn_open.clicked.connect(self.open_file_clicked.emit)
        layout.addWidget(self.btn_open)
        
        self.btn_export = self._create_button("download", "DIŞA AKTAR")
        self.btn_export.clicked.connect(self.export_clicked.emit)
        layout.addWidget(self.btn_export)
        
        self.btn_print = self._create_button("printer", "YAZDIR")
        self.btn_print.clicked.connect(self.print_clicked.emit)
        layout.addWidget(self.btn_print)
        
        self.btn_settings = self._create_button("settings", "AYARLAR")
        self.btn_settings.clicked.connect(self.settings_clicked.emit)
        layout.addWidget(self.btn_settings)
        
        # ── Esnek boşluk ──
        layout.addStretch()
        
        # ── Arama kutusu ──
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("ARA...")
        self.search_input.setFixedWidth(200)
        self.search_input.setFixedHeight(32)
        self.search_input.setObjectName("searchInput")
        self.search_input.returnPressed.connect(
            lambda: self.search_requested.emit(self.search_input.text())
        )
        layout.addWidget(self.search_input)
        
        # Arama ikonu butonu
        self.btn_search = QToolButton()
        self.btn_search.setIcon(get_icon("search", self.ICON_COLOR, self.BUTTON_ICON_SIZE))
        self.btn_search.setIconSize(QSize(self.BUTTON_ICON_SIZE, self.BUTTON_ICON_SIZE))
        self.btn_search.setFixedSize(32, 32)
        self.btn_search.setObjectName("searchButton")
        self.btn_search.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_search.clicked.connect(
            lambda: self.search_requested.emit(self.search_input.text())
        )
        layout.addWidget(self.btn_search)
    
    def _create_button(self, icon_name: str, text: str) -> QToolButton:
        """Toolbar butonu oluşturur."""
        btn = QToolButton()
        btn.setIcon(get_icon(icon_name, self.ICON_COLOR, self.BUTTON_ICON_SIZE))
        btn.setIconSize(QSize(self.BUTTON_ICON_SIZE, self.BUTTON_ICON_SIZE))
        btn.setText(text)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setObjectName(f"toolbar_{icon_name.replace('-', '_')}")
        
        font = QFont("Segoe UI", 10, QFont.Weight.DemiBold)
        btn.setFont(font)
        
        return btn
    
    def set_export_enabled(self, enabled: bool):
        """Dışa aktarma butonunu aktif/pasif yapar."""
        self.btn_export.setEnabled(enabled)
    
    def set_print_enabled(self, enabled: bool):
        """Yazdırma butonunu aktif/pasif yapar."""
        self.btn_print.setEnabled(enabled)
