"""
status_bar.py — Durum ve Güvenlik Barı

Sol: İmza durumu (renk kodlu ikon + metin)
Sağ: Teknik bilgi (Paths, Fallback, Cache bilgisi) + Zoom kontrolleri
"""

from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLabel, QSlider,
    QToolButton, QSizePolicy
)
from PySide6.QtCore import Signal, Qt, QSize
from PySide6.QtGui import QFont

from ..utils.lucide_icons import get_icon, get_pixmap
from ..utils.paths import is_frozen


class StatusBar(QWidget):
    """Alt durum çubuğu (30px) — imza durumu + teknik bilgi + zoom."""
    
    zoom_changed = Signal(int)  # zoom yüzdesi
    
    STATUS_HEIGHT = 30
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("statusBar")
        self.setFixedHeight(self.STATUS_HEIGHT)
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setSpacing(8)
        
        # ═══ SOL: İmza Durumu ═══
        self.status_icon = QLabel()
        self.status_icon.setFixedSize(16, 16)
        layout.addWidget(self.status_icon)
        
        self.status_text = QLabel("Sistem Hazır")
        self.status_text.setObjectName("statusText")
        self.status_text.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        layout.addWidget(self.status_text)
        
        # Ayırıcı
        layout.addSpacing(16)
        
        # ═══ ORTA: Teknik Bilgi ═══
        self.tech_info = QLabel("")
        self.tech_info.setObjectName("techInfo")
        self.tech_info.setFont(QFont("Consolas", 8))
        layout.addWidget(self.tech_info)
        
        layout.addStretch()
        
        # ═══ SAĞ: Zoom Kontrolleri ═══
        # Zoom out
        self.btn_zoom_out = QToolButton()
        self.btn_zoom_out.setIcon(get_icon("zoom-out", "#94A3B8", 14))
        self.btn_zoom_out.setFixedSize(22, 22)
        self.btn_zoom_out.setObjectName("zoomButton")
        self.btn_zoom_out.clicked.connect(lambda: self._adjust_zoom(-10))
        layout.addWidget(self.btn_zoom_out)
        
        # Zoom slider
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setObjectName("zoomSlider")
        self.zoom_slider.setRange(10, 300)
        self.zoom_slider.setValue(100)
        self.zoom_slider.setFixedWidth(120)
        self.zoom_slider.valueChanged.connect(self._on_zoom_changed)
        layout.addWidget(self.zoom_slider)
        
        # Zoom in
        self.btn_zoom_in = QToolButton()
        self.btn_zoom_in.setIcon(get_icon("zoom-in", "#94A3B8", 14))
        self.btn_zoom_in.setFixedSize(22, 22)
        self.btn_zoom_in.setObjectName("zoomButton")
        self.btn_zoom_in.clicked.connect(lambda: self._adjust_zoom(10))
        layout.addWidget(self.btn_zoom_in)
        
        # Zoom yüzdesi
        self.zoom_label = QLabel("%100")
        self.zoom_label.setObjectName("zoomLabel")
        self.zoom_label.setFont(QFont("Segoe UI", 9))
        self.zoom_label.setFixedWidth(45)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.zoom_label)
        
        # Varsayılan durumu ayarla
        self._set_status_icon("shield-alert", "#94A3B8")
        self._update_tech_info()
    
    def set_signature_status(self, text: str, is_valid: bool = None):
        """İmza durumunu günceller."""
        self.status_text.setText(text)
        
        if is_valid is True:
            self._set_status_icon("shield-check", "#16A34A")
            self.status_text.setStyleSheet("color: #16A34A;")
        elif is_valid is False:
            self._set_status_icon("shield-x", "#DC2626")
            self.status_text.setStyleSheet("color: #DC2626;")
        else:
            self._set_status_icon("shield-alert", "#94A3B8")
            self.status_text.setStyleSheet("color: #94A3B8;")
    
    def set_package_info(self, version: str = "EYP 2.0", size: str = ""):
        """Paket bilgisini günceller."""
        self._update_tech_info(version, size)
    
    def set_zoom(self, percent: int):
        """Zoom değerini ayarlar (slider'ı günceller)."""
        self.zoom_slider.blockSignals(True)
        self.zoom_slider.setValue(percent)
        self.zoom_slider.blockSignals(False)
        self.zoom_label.setText(f"%{percent}")
    
    def _set_status_icon(self, icon_name: str, color: str):
        """Durum ikonunu günceller."""
        self.status_icon.setPixmap(get_pixmap(icon_name, color, 16))
    
    def _adjust_zoom(self, delta: int):
        """Zoom'u artır/azalt."""
        new_val = self.zoom_slider.value() + delta
        self.zoom_slider.setValue(max(10, min(300, new_val)))
    
    def _on_zoom_changed(self, value: int):
        """Slider değiştiğinde."""
        self.zoom_label.setText(f"%{value}")
        self.zoom_changed.emit(value)
    
    def _update_tech_info(self, version: str = "", size: str = ""):
        """Teknik bilgi satırını günceller."""
        mode = "DevMode" if not is_frozen() else "Frozen"
        
        parts = [f"Paths: [Paths.py / {mode}]"]
        
        # Fallback bilgisi
        try:
            from ..core.pdf_exporter import HAS_IMG2PDF, HAS_REPORTLAB
            if HAS_IMG2PDF:
                parts.append("Fallback: [img2pdf→reportlab]")
            elif HAS_REPORTLAB:
                parts.append("Fallback: [reportlab]")
            else:
                parts.append("Fallback: [yok]")
        except Exception:
            pass
        
        # Önbellek zinciri
        parts.append("Cache: [Disk > PIL > QPixmap > Processed > Display > Print]")
        
        if version:
            parts.append(f"{version}")
        if size:
            parts.append(size)
        
        self.tech_info.setText("  |  ".join(parts))
    
    def reset(self):
        """Durum çubuğunu sıfırlar."""
        self.set_signature_status("Sistem Hazır", None)
        self._update_tech_info()
        self.set_zoom(100)
