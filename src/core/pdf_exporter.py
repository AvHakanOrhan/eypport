"""
pdf_exporter.py — PDF Dışa Aktarma

Fallback stratejisi: img2pdf (birincil) → reportlab (yedek)
"""

import os
import shutil
from pathlib import Path
from typing import Optional

from .models import EYPPackage, EYPAttachment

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
        
        Args:
            attachment: Aktarılacak dosya
            output_path: Hedef yol
            
        Returns:
            Başarılı mı?
        """
        try:
            os.makedirs(os.path.dirname(output_path), exist_ok=True)
            shutil.copy2(attachment.path, output_path)
            return True
        except Exception as e:
            print(f"[PDFExporter] Dosya aktarma hatası: {e}")
            return False
    
    def export_all(self, package: EYPPackage, output_dir: str) -> int:
        """
        Tüm paket dosyalarını dışa aktarır.
        
        Returns:
            Başarıyla aktarılan dosya sayısı
        """
        os.makedirs(output_dir, exist_ok=True)
        count = 0
        
        # Ana belge
        if package.main_document:
            dest = os.path.join(output_dir, package.main_document.name)
            if self.export_file(package.main_document, dest):
                count += 1
        
        # Ekler
        ekler_dir = os.path.join(output_dir, "Ekler")
        for att in package.attachments:
            dest = os.path.join(ekler_dir, att.name)
            if self.export_file(att, dest):
                count += 1
        
        return count
    
    def images_to_pdf(self, image_paths: list[str], output_path: str) -> bool:
        """
        Görüntü dosyalarını PDF'e dönüştürür.
        Fallback: img2pdf → reportlab
        """
        if HAS_IMG2PDF:
            return self._img2pdf_convert(image_paths, output_path)
        elif HAS_REPORTLAB:
            return self._reportlab_convert(image_paths, output_path)
        else:
            print("[PDFExporter] PDF oluşturma motoru bulunamadı")
            return False
    
    def _img2pdf_convert(self, image_paths: list[str], output_path: str) -> bool:
        """img2pdf ile kayıpsız PDF oluşturma."""
        try:
            with open(output_path, "wb") as f:
                f.write(img2pdf.convert(image_paths))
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
            
            c = canvas.Canvas(output_path, pagesize=A4)
            page_w, page_h = A4
            
            for img_path in image_paths:
                img = ImageReader(img_path)
                iw, ih = img.getSize()
                
                # Sayfaya sığdır
                ratio = min(page_w / iw, page_h / ih)
                new_w = iw * ratio
                new_h = ih * ratio
                
                x = (page_w - new_w) / 2
                y = (page_h - new_h) / 2
                
                c.drawImage(img_path, x, y, new_w, new_h)
                c.showPage()
            
            c.save()
            return True
        except Exception as e:
            print(f"[PDFExporter] reportlab hatası: {e}")
            return False
