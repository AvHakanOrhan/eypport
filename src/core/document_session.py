"""
document_session.py — Belge Oturum Yönetimi

Her açık sekme için bir DocumentSession örneği.
Önbellek zinciri ve görüntüleme durumunu yönetir.
"""

import os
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
        elif self.category == 'image':
            self.total_pages = 1
        elif self.category in ['xml', 'text']:
            pass # Gelecekte özel init gerekirse buraya
    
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
    def is_xml(self) -> bool:
        return self.category == 'xml'
    
    @property
    def is_image(self) -> bool:
        return self.category == 'image'
    
    @property
    def is_visual(self) -> bool:
        """PDF veya Resim gibi görsel bir belge mi?"""
        return self.is_pdf or self.is_image
    
    @property
    def is_text(self) -> bool:
        return self.category == 'text'
        
    @property
    def is_html(self) -> bool:
        return self.category == 'html'
    
    @property
    def has_multiple_pages(self) -> bool:
        return self.total_pages > 1
    
    def get_current_pixmap(self, dpi: int = 150) -> Optional[QPixmap]:
        """Mevcut sayfanın pixmap'ini döndürür."""
        return self.get_page_pixmap(self.current_page, dpi)
    
    def get_page_pixmap(self, page_index: int, dpi: int = 150) -> Optional[QPixmap]:
        """
        Belirtilen sayfanın pixmap'ini döndürür.
        Önbellek zinciri: cache → renderer/image → None
        """
        # Resim ise doğrudan dosyayı oku
        if self.is_image:
            if page_index == 0:
                if 0 in self._pixmap_cache:
                    return self._pixmap_cache[0]
                
                pixmap = QPixmap(self.file_path)
                if not pixmap.isNull():
                    self._pixmap_cache[0] = pixmap
                return pixmap
            return None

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
    
    def get_xml_content(self) -> str:
        """XML dosyasını okur ve pretty-print formatında döndürür."""
        if not self.is_xml:
            return ""
            
        try:
            # Önce metni güvenli şekilde oku
            content = self._read_safe_text()
            if content.startswith("Error: Binary Content"):
                return "Bu dosya ikili (binary) veri içeriyor ve XML olarak görüntülenemez."
            
            import xml.dom.minidom
            # Pretty print
            dom = xml.dom.minidom.parseString(content)
            pretty_xml = dom.toprettyxml(indent="  ")
            return "\n".join([line for line in pretty_xml.splitlines() if line.strip()])
        except Exception as e:
            # Eğer XML parse hatasıysa ama metin okunabildiyse, ham metni göster
            if 'content' in locals() and content:
                return f"XML Ayrıştırma Hatası (Ham Metin Gösteriliyor):\n\n{content}"
            return f"XML Okuma Hatası: {str(e)}"

    def get_text_content(self) -> str:
        """Metin/HTML dosyasını okur."""
        content = self._read_safe_text()
        if content.startswith("Error: Binary Content"):
            return "Bu dosya ikili (binary) veri içeriyor ve metin olarak görüntülenemez."
        return content

    def _read_safe_text(self) -> str:
        """
        Dosyayı farklı kodlamalarla okumayı dener. 
        İkili veri tespit ederse özel bir hata mesajı döner.
        """
        if not os.path.exists(self.file_path):
            return "Dosya bulunamadı."

        # 1. İlk olarak ikili veri kontrolü (Binary Check)
        try:
            with open(self.file_path, 'rb') as f:
                chunk = f.read(4096)
                # Null byte veya yoğun non-printable karakter varsa binary sayalım
                # ASN.1 imzalar için 0x30 0x82 kontrolü gibi spesifik kontroller de eklenebilir
                if b'\x00' in chunk:
                    return "Error: Binary Content (Null bytes detected)"
                
                # Basit bir oran kontrolü: printable olmayan karakterlerin oranı
                text_chars = bytearray({7, 8, 9, 10, 12, 13, 27} | set(range(0x20, 0x100)))
                non_printable = [b for b in chunk if b not in text_chars]
                if len(non_printable) > len(chunk) * 0.3:
                     # Eğer çok fazla non-printable varsa ve PDF/Görsel değilse binary diyelim
                     return "Error: Binary Content (High non-printable density)"
        except Exception:
            pass

        # 2. Kodlama denemeleri
        encodings = ['utf-8', 'windows-1254', 'utf-16', 'iso-8859-9', 'latin5']
        
        for enc in encodings:
            try:
                with open(self.file_path, 'r', encoding=enc) as f:
                    return f.read()
            except (UnicodeDecodeError, MemoryError):
                continue
            except Exception as e:
                return f"Okuma Hatası ({enc}): {str(e)}"
        
        # 3. Son çare: Hataları değiştir (replace)
        try:
            with open(self.file_path, 'r', encoding='utf-8', errors='replace') as f:
                return f.read()
        except Exception as e:
            return f"Okuma Hatası (Fallback): {str(e)}"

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
        render_type = "QPixmap" if self.is_pdf else ("Text" if self.is_xml or self.is_text else "N/A")
        return (f"Source: {self.attachment.relative_path} | "
                f"Type: {self.category.upper()} | "
                f"Render: [{render_type}]")
    
    @property
    def tab_title(self) -> str:
        """Sekme başlığı."""
        if self.attachment == self.package.main_document:
            return "Üst Yazı"
        return f"Ek: {self.file_name}"
