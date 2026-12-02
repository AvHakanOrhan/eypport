"""
pdf_renderer.py — PDF Sayfa Render Motoru

pypdfium2 kullanarak PDF sayfalarını QPixmap'e render eder.
Sayfa önbellekleme ve proaktif yükleme desteği.
"""

from collections import OrderedDict
from typing import Optional

from PySide6.QtGui import QPixmap, QImage
from PySide6.QtCore import Qt

try:
    import pypdfium2 as pdfium
    HAS_PDFIUM = True
except ImportError:
    HAS_PDFIUM = False
    print("[PDFRenderer] pypdfium2 yüklü değil — PDF render devre dışı")

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


class PDFRenderer:
    """PDF dosyalarını sayfa sayfa QPixmap olarak render eder."""
    
    MAX_CACHE = 24  # Önbellekte tutulacak maksimum sayfa
    
    def __init__(self):
        self._document = None
        self._file_path: str = ""
        self._page_count: int = 0
        self._cache: OrderedDict[tuple[str, int, int], QPixmap] = OrderedDict()
    
    @property
    def page_count(self) -> int:
        return self._page_count
    
    @property
    def is_available(self) -> bool:
        return HAS_PDFIUM
    
    def open(self, pdf_path: str) -> int:
        """
        PDF dosyasını açar.
        
        Returns:
            Sayfa sayısı
        """
        if not HAS_PDFIUM:
            raise RuntimeError("pypdfium2 kütüphanesi yüklü değil")
        
        self.close()
        
        doc = pdfium.PdfDocument(pdf_path)
        self._document = doc
        self._file_path = pdf_path
        self._page_count = len(doc)
        
        return self._page_count
    
    def render_page(self, page_index: int, dpi: int = 192, for_print: bool = False) -> Optional[QPixmap]:
        """
        Belirtilen sayfayı QPixmap olarak render eder.
        
        Args:
            page_index: Sayfa indeksi (0 tabanlı)
            dpi: Render çözünürlüğü (varsayılan 192 DPI = 96 DPI @ 2x HiDPI)
            for_print: True ise devicePixelRatio 1.0 bırakılır (yazdırma ölçeklemesi için)
            
        Returns:
            QPixmap veya None
        """
        if not self._document or not HAS_PDFIUM:
            return None
        
        if page_index < 0 or page_index >= self._page_count:
            return None

        if not isinstance(dpi, (int, float)) or dpi <= 0:
            dpi = 192
        dpi = int(max(36, min(600, dpi)))
        
        # Önbellekte var mı? (for_print ayrı tutulur ki DPR çakışmasın)
        cache_key = (self._file_path, page_index, dpi if not for_print else -dpi)
        if cache_key in self._cache:
            self._cache.move_to_end(cache_key)
            return self._cache[cache_key]
        
        page = None
        bitmap = None
        try:
            # Sayfayı yüksek keskinlikte anti-aliased render et
            page = self._document[page_index]
            scale = dpi / 72.0
            try:
                bitmap = page.render(
                    scale=scale,
                    may_draw_forms=True,
                    no_smoothtext=False,
                    no_smoothpath=False,
                    no_smoothimage=False,
                )
            except TypeError:
                bitmap = page.render(scale=scale)
            pil_image = bitmap.to_pil()
            
            # PIL → QPixmap dönüşümü
            pixmap = self._pil_to_qpixmap(pil_image)
            # 192 DPI (= 2x @ 96 DPI) render edildiğinde ekranda mantıksal A4 boyutunu koru
            if not for_print and dpi >= 192:
                pixmap.setDevicePixelRatio(dpi / 96.0)
            
            # Önbelleğe ekle (yazdırma amaçlı büyük pixmap'leri önbelleğe doldurma)
            if not for_print:
                self._cache[cache_key] = pixmap
                if len(self._cache) > self.MAX_CACHE:
                    self._cache.popitem(last=False)
            
            return pixmap
            
        except Exception as e:
            print(f"[PDFRenderer] Sayfa render hatası (sayfa {page_index}): {e}")
            return None
        finally:
            if bitmap is not None:
                try:
                    bitmap.close()
                except Exception:
                    pass
            if page is not None:
                try:
                    page.close()
                except Exception:
                    pass
    
    def get_page_size(self, page_index: int) -> tuple[float, float]:
        """Sayfa boyutlarını (genişlik, yükseklik) punto cinsinden döndürür."""
        if not self._document or page_index < 0 or page_index >= self._page_count:
            return (0, 0)
        
        page = self._document[page_index]
        try:
            return (page.get_width(), page.get_height())
        finally:
            try:
                page.close()
            except Exception:
                pass
    
    def close(self):
        """PDF dosyasını kapatır."""
        old_path = self._file_path
        if self._document:
            try:
                self._document.close()
            except Exception:
                pass
            self._document = None
        self._page_count = 0
        self._file_path = ""
        # Bu dosyanın önbelleğini temizle
        if old_path:
            keys_to_remove = [k for k in self._cache if k[0] == old_path]
            for key in keys_to_remove:
                del self._cache[key]

    def __enter__(self) -> 'PDFRenderer':
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass
    
    def clear_cache(self):
        """Tüm önbelleği temizler."""
        self._cache.clear()
    
    def _pil_to_qpixmap(self, pil_image: 'Image.Image') -> QPixmap:
        """PIL Image → QPixmap dönüşümü."""
        # RGBA'ya dönüştür
        if pil_image.mode != 'RGBA':
            pil_image = pil_image.convert('RGBA')
        
        data = pil_image.tobytes('raw', 'RGBA')
        width, height = pil_image.size
        
        qimage = QImage(data, width, height, width * 4, QImage.Format.Format_RGBA8888)
        # QImage verisi PIL'dan bağımsız olması için kopyala
        qimage = qimage.copy()
        
        return QPixmap.fromImage(qimage)
