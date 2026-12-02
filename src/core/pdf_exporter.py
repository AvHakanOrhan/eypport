"""
pdf_exporter.py — PDF Dışa Aktarma

Fallback stratejisi: img2pdf (birincil) → reportlab (yedek)
"""

import os
import shutil
from pathlib import Path
from typing import Optional

from .models import EYPPackage, EYPAttachment
from ..utils.file_utils import safe_filename

try:
    import img2pdf
    HAS_IMG2PDF = True
except ImportError:
    HAS_IMG2PDF = False

try:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    HAS_REPORTLAB = True
except ImportError:
    HAS_REPORTLAB = False


class PDFExporter:
    """EYP paket dosyalarını dışa aktarma."""
    
    @property
    def fallback_info(self) -> str:
        """Aktif dışa aktarma motoru bilgisi."""
        if HAS_IMG2PDF:
            return "img2pdf"
        elif HAS_REPORTLAB:
            return "reportlab"
        return "yok"
    
    def export_file(self, attachment: EYPAttachment, output_path: str) -> bool:
        """
        Tek bir dosyayı dışa aktarır.
        """
        try:
            parent_dir = os.path.dirname(output_path)
            if parent_dir:
                os.makedirs(parent_dir, exist_ok=True)
            shutil.copy2(attachment.path, output_path)
            return True
        except Exception as e:
            print(f"[PDFExporter] Dosya aktarma hatası: {e}")
            return False

    @staticmethod
    def _unique_dest_path(target_dir: str, filename: str) -> str:
        clean = safe_filename(os.path.basename(filename)) or "dosya.bin"
        candidate = os.path.join(target_dir, clean)
        if not os.path.exists(candidate):
            return candidate
        stem, ext = os.path.splitext(clean)
        idx = 1
        while os.path.exists(candidate):
            candidate = os.path.join(target_dir, f"{stem}_{idx}{ext}")
            idx += 1
        return candidate
    
    def export_all(self, package: EYPPackage, output_dir: str) -> int:
        """
        Tüm paket dosyalarını dışa aktarır (aynı isimli eklerde üzerine yazmayı önler).
        """
        os.makedirs(output_dir, exist_ok=True)
        count = 0
        
        # Ana belge
        if package.main_document:
            dest = self._unique_dest_path(output_dir, package.main_document.name)
            if self.export_file(package.main_document, dest):
                count += 1
        
        # Ekler
        if package.attachments:
            ekler_dir = os.path.join(output_dir, "Ekler")
            os.makedirs(ekler_dir, exist_ok=True)
            for att in package.attachments:
                dest = self._unique_dest_path(ekler_dir, att.name)
                if self.export_file(att, dest):
                    count += 1
        
        return count
    
    def images_to_pdf(self, image_paths: list[str], output_path: str) -> bool:
        """
        Görüntü dosyalarını PDF'e dönüştürür.
        Fallback: img2pdf → reportlab
        """
        if not image_paths:
            return False
        if HAS_IMG2PDF:
            return self._img2pdf_convert(image_paths, output_path)
        elif HAS_REPORTLAB:
            return self._reportlab_convert(image_paths, output_path)
        else:
            print("[PDFExporter] PDF oluşturma motoru bulunamadı")
            return False
    
    def _img2pdf_convert(self, image_paths: list[str], output_path: str) -> bool:
        """img2pdf ile kayıpsız PDF oluşturma (önce bellekte üretip başarısız olursa bozuk 0-byte dosya bırakmaz)."""
        try:
            pdf_bytes = img2pdf.convert(image_paths)
            parent_dir = os.path.dirname(output_path)
            if parent_dir:
                os.makedirs(parent_dir, exist_ok=True)
            with open(output_path, "wb") as f:
                f.write(pdf_bytes)
            return True
        except Exception as e:
            print(f"[PDFExporter] img2pdf hatası, reportlab'a düşülüyor: {e}")
            if HAS_REPORTLAB:
                return self._reportlab_convert(image_paths, output_path)
            return False
    
    def _reportlab_convert(self, image_paths: list[str], output_path: str) -> bool:
        """reportlab ile PDF oluşturma (fallback)."""
        try:
            from reportlab.lib.utils import ImageReader
            
            parent_dir = os.path.dirname(output_path)
            if parent_dir:
                os.makedirs(parent_dir, exist_ok=True)
            
            c = canvas.Canvas(output_path, pagesize=A4)
            page_w, page_h = A4
            written_pages = 0
            
            for img_path in image_paths:
                img = ImageReader(img_path)
                iw, ih = img.getSize()
                if iw <= 0 or ih <= 0:
                    continue
                
                # Sayfaya sığdır
                ratio = min(page_w / iw, page_h / ih)
                new_w = iw * ratio
                new_h = ih * ratio
                
                x = (page_w - new_w) / 2
                y = (page_h - new_h) / 2
                
                c.drawImage(img, x, y, new_w, new_h, mask='auto')
                c.showPage()
                written_pages += 1
            
            if written_pages == 0:
                return False
            c.save()
            return True
        except Exception as e:
            print(f"[PDFExporter] reportlab hatası: {e}")
            return False
