"""
document_session.py — Belge Oturum Yönetimi

Her açık sekme için bir DocumentSession örneği.
Önbellek zinciri ve görüntüleme durumunu yönetir.
"""

from collections import OrderedDict
from typing import Optional

from PySide6.QtGui import QPixmap

from .models import EYPPackage, EYPAttachment
from .pdf_renderer import PDFRenderer


class DocumentSession:
    """
    Açık bir belgenin oturum durumu.
    
    Her sekme bir DocumentSession'a sahiptir.
    PDF renderer, önbellek zinciri ve navigasyon durumunu tutar.
    """
    
    # Önbellek limitleri
    PIXMAP_CACHE_MAX = 24
    PROCESSED_CACHE_MAX = 16
    DISPLAY_CACHE_MAX = 40
    PRINT_CACHE_MAX = 48
    
    def __init__(self, attachment: EYPAttachment, package: EYPPackage):
        # Belge bilgileri
        self.attachment = attachment
        self.package = package
        self.file_path = attachment.path
        self.file_name = attachment.name
        self.category = attachment.category
        
        # Navigasyon durumu
        self.current_page: int = 0
        self.total_pages: int = 1
        
        # Görüntüleme durumu
        self.zoom_level: float = 1.0
        self.rotation: int = 0          # 0, 90, 180, 270
        self.fit_mode: str = "width"    # "width", "height", "page", "none"
        
        # PDF Renderer
        self._pdf_renderer: Optional[PDFRenderer] = None
        
        # 5 Katmanlı Önbellek Zinciri
        self._pixmap_cache: OrderedDict[int, QPixmap] = OrderedDict()
        self._processed_cache: OrderedDict[str, QPixmap] = OrderedDict()
        self._display_cache: OrderedDict[str, QPixmap] = OrderedDict()
        self._print_cache: OrderedDict[str, QPixmap] = OrderedDict()
        
        # PDF ise renderer'ı başlat
        if self.category == 'pdf':
            self._init_pdf()
    
    def _init_pdf(self):
        """PDF renderer'ı başlatır."""
        try:
            self._pdf_renderer = PDFRenderer()
            self.total_pages = self._pdf_renderer.open(self.file_path)
        except Exception as e:
            print(f"[DocumentSession] PDF açma hatası: {e}")
            self._pdf_renderer = None
            self.total_pages = 0
    
    @property
    def is_pdf(self) -> bool:
        return self.category == 'pdf' and self._pdf_renderer is not None
    
    @property
    def has_multiple_pages(self) -> bool:
        return self.total_pages > 1
    
    def get_current_pixmap(self, dpi: int = 150) -> Optional[QPixmap]:
        """Mevcut sayfanın pixmap'ini döndürür."""
        return self.get_page_pixmap(self.current_page, dpi)
    
    def get_page_pixmap(self, page_index: int, dpi: int = 150) -> Optional[QPixmap]:
        """
        Belirtilen sayfanın pixmap'ini döndürür.
        Önbellek zinciri: cache → renderer → None
        """
        if not self.is_pdf:
            return None
        
        # Önbellekte var mı?
        if page_index in self._pixmap_cache:
            self._pixmap_cache.move_to_end(page_index)
            return self._pixmap_cache[page_index]
        
        # Render et
        pixmap = self._pdf_renderer.render_page(page_index, dpi)
        if pixmap:
            self._pixmap_cache[page_index] = pixmap
            if len(self._pixmap_cache) > self.PIXMAP_CACHE_MAX:
                self._pixmap_cache.popitem(last=False)
        
        return pixmap
    
    def navigate_to(self, page_index: int) -> bool:
        """Belirtilen sayfaya gider."""
        if 0 <= page_index < self.total_pages:
            self.current_page = page_index
            return True
        return False
    
    def next_page(self) -> bool:
        """Sonraki sayfa."""
        return self.navigate_to(self.current_page + 1)
    
    def prev_page(self) -> bool:
        """Önceki sayfa."""
        return self.navigate_to(self.current_page - 1)
    
    def first_page(self) -> bool:
        """İlk sayfa."""
        return self.navigate_to(0)
    
    def last_page(self) -> bool:
        """Son sayfa."""
        return self.navigate_to(self.total_pages - 1)
    
    def set_zoom(self, level: float):
        """Zoom seviyesini ayarlar."""
        self.zoom_level = max(0.1, min(5.0, level))
        # Display cache'i temizle (zoom değiştiğinde yeniden oluşturulmalı)
        self._display_cache.clear()
    
    def set_rotation(self, degrees: int):
        """Rotasyonu ayarlar (0, 90, 180, 270)."""
        self.rotation = degrees % 360
        self._processed_cache.clear()
        self._display_cache.clear()
    
    def close(self):
        """Oturumu kapatır ve kaynakları temizler."""
        if self._pdf_renderer:
            self._pdf_renderer.close()
            self._pdf_renderer = None
        
        self._pixmap_cache.clear()
        self._processed_cache.clear()
        self._display_cache.clear()
        self._print_cache.clear()
    
    @property
    def source_info(self) -> str:
        """Kaynak bilgi satırı (viewer üstünde gösterilir)."""
        render_type = "QPixmap" if self.is_pdf else "N/A"
        return (f"Source: {self.attachment.relative_path} | "
                f"Type: {self.category.upper()} | "
                f"Render: [{render_type}]")
    
    @property
    def tab_title(self) -> str:
        """Sekme başlığı."""
        if self.attachment == self.package.main_document:
            return "Üst Yazı"
        return f"Ek: {self.file_name}"
