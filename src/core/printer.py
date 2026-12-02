"""
printer.py — Windows Yazdırma Entegrasyonu

QPrinter + QPrintDialog kullanarak belge yazdırma.
"""

from typing import Callable, Optional

from PySide6.QtWidgets import QWidget
from PySide6.QtPrintSupport import QPrinter, QPrintDialog
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtCore import Qt, QRectF


class Printer:
    """Windows yazıcı entegrasyonu."""

    def __init__(self):
        self.last_error: Optional[str] = None
        self.last_cancelled: bool = False

    @staticmethod
    def _draw_pixmap_fit(painter: QPainter, pixmap: QPixmap, page_rect: QRectF) -> bool:
        """
        HiDPI (devicePixelRatio >= 2.0) dahil her QPixmap'i fiziksel piksel oranına göre
        yazıcı sayfasına tam sığdırarak ve ortalayarak çizer (çeyrek sayfa küçülmesini önler).
        """
        if not pixmap or pixmap.isNull():
            return False
        pw = pixmap.width()
        ph = pixmap.height()
        if pw <= 0 or ph <= 0 or page_rect.width() <= 0 or page_rect.height() <= 0:
            return False

        scale = min(page_rect.width() / pw, page_rect.height() / ph)
        target_w = pw * scale
        target_h = ph * scale
        x = (page_rect.width() - target_w) / 2.0
        y = (page_rect.height() - target_h) / 2.0

        source_rect = QRectF(0.0, 0.0, float(pw), float(ph))
        target_rect = QRectF(x, y, target_w, target_h)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawPixmap(target_rect, pixmap, source_rect)
        return True

    @staticmethod
    def _selected_page_indices(printer: QPrinter, total_pages: int) -> list[int]:
        """QPrintDialog'da seçilen sayfa aralığını 0-tabanlı indeks listesine dönüştürür."""
        if total_pages <= 0:
            return []
        if printer.printRange() == QPrinter.PrintRange.PageRange:
            start = max(1, printer.fromPage() or 1)
            end = min(total_pages, printer.toPage() or total_pages)
            if start > end:
                return []
            return list(range(start - 1, end))
        return list(range(total_pages))

    def print_lazy_pages(
        self,
        total_pages: int,
        render_page_fn: Callable[[int], Optional[QPixmap]],
        parent: Optional[QWidget] = None,
        document_name: str = "EYP Belgesi",
    ) -> bool:
        """
        QPrintDialog onaylandıktan SONRA yalnızca seçilen sayfaları tembel (lazy) render ederek yazdırır.
        """
        self.last_error = None
        self.last_cancelled = False

        if total_pages <= 0:
            self.last_error = "Yazdırılacak geçerli sayfa bulunamadı."
            return False

        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setDocName(document_name)

        dialog = QPrintDialog(printer, parent)
        dialog.setWindowTitle("Yazdır")
        dialog.setMinMax(1, total_pages)
        dialog.setFromTo(1, total_pages)

        if dialog.exec() != QPrintDialog.DialogCode.Accepted:
            self.last_cancelled = True
            return False

        indices = self._selected_page_indices(printer, total_pages)
        if not indices:
            self.last_error = "Seçilen sayfa aralığı geçersiz."
            return False

        painter = QPainter()
        if not painter.begin(printer):
            self.last_error = "Seçili yazıcıya yazdırma oturumu başlatılamadı."
            return False

        try:
            page_rect = printer.pageRect(QPrinter.Unit.DevicePixel)
            printed_any = False

            for idx in indices:
                pixmap = render_page_fn(idx)
                if not pixmap or pixmap.isNull():
                    continue
                if printed_any:
                    printer.newPage()
                if self._draw_pixmap_fit(painter, pixmap, page_rect):
                    printed_any = True

            if not printed_any:
                self.last_error = "Sayfalar yazdırma için oluşturulamadı."
            return printed_any
        except Exception as e:
            self.last_error = str(e)
            return False
        finally:
            if painter.isActive():
                painter.end()

    def print_pixmaps(
        self,
        pixmaps: list[QPixmap],
        parent: Optional[QWidget] = None,
        document_name: str = "EYP Belgesi",
    ) -> bool:
        """
        QPixmap listesini sayfa aralığı ve HiDPI desteğiyle yazdırır.
        """
        valid_pixmaps = [p for p in (pixmaps or []) if p and not p.isNull()]
        if not valid_pixmaps:
            return False

        return self.print_lazy_pages(
            total_pages=len(valid_pixmaps),
            render_page_fn=lambda i: valid_pixmaps[i],
            parent=parent,
            document_name=document_name,
        )

    def print_single_pixmap(
        self,
        pixmap: QPixmap,
        parent: Optional[QWidget] = None,
        document_name: str = "EYP Belgesi",
    ) -> bool:
        """Tek bir pixmap'i yazdırır."""
        if not pixmap or pixmap.isNull():
            return False
        return self.print_pixmaps([pixmap], parent, document_name)
