"""
printer.py — Windows Yazdırma Entegrasyonu

QPrinter + QPrintDialog kullanarak belge yazdırma.
"""

from typing import Optional

from PySide6.QtWidgets import QWidget
from PySide6.QtPrintSupport import QPrinter, QPrintDialog
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtCore import Qt, QRectF


class Printer:
    """Windows yazıcı entegrasyonu."""
    
    def print_pixmaps(self, pixmaps: list[QPixmap], 
                       parent: Optional[QWidget] = None,
                       document_name: str = "EYP Belgesi") -> bool:
        """
        QPixmap listesini yazdırır.
        
        Args:
            pixmaps: Yazdırılacak sayfa pixmap'leri
            parent: Diyalog için parent widget
            document_name: Belge adı
            
        Returns:
            Yazdırma başarılı mı?
        """
        if not pixmaps:
            return False
        
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setDocName(document_name)
        
        dialog = QPrintDialog(printer, parent)
        dialog.setWindowTitle("Yazdır")
        
        if dialog.exec() != QPrintDialog.DialogCode.Accepted:
            return False
        
        painter = QPainter()
        if not painter.begin(printer):
            return False
        
        try:
            page_rect = printer.pageRect(QPrinter.Unit.DevicePixel)
            
            for i, pixmap in enumerate(pixmaps):
                if i > 0:
                    printer.newPage()
                
                # Sayfaya sığdır
                scaled = pixmap.scaled(
                    int(page_rect.width()),
                    int(page_rect.height()),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation
                )
                
                # Ortala
                x = (page_rect.width() - scaled.width()) / 2
                y = (page_rect.height() - scaled.height()) / 2
                
                painter.drawPixmap(int(x), int(y), scaled)
            
            return True
            
        finally:
            if painter.isActive():
                painter.end()
    
    def print_single_pixmap(self, pixmap: QPixmap,
                             parent: Optional[QWidget] = None,
                             document_name: str = "EYP Belgesi") -> bool:
        """Tek bir pixmap'i yazdırır."""
        return self.print_pixmaps([pixmap], parent, document_name)
