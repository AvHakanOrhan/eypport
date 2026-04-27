"""
print_preview.py — Yazdır Önizleme Yardımcıları

Uygulama içinden, yazdırmadan önce baskı çıktısını görebilmek için
QPrintPreviewDialog tabanlı önizleme akışı.
"""

from __future__ import annotations

from typing import Callable, Iterable, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import QWidget


def show_pixmap_print_preview(
    parent: Optional[QWidget],
    document_name: str,
    pixmaps: Iterable[QPixmap],
    title: str = "Yazdır Önizleme",
) -> None:
    """QPixmap sayfaları için yazdır-önizleme diyaloğu açar."""
    pages = [p for p in pixmaps if p is not None and not p.isNull()]
    if not pages:
        return

    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setDocName(document_name or "Belge")

    dialog = QPrintPreviewDialog(printer, parent)
    dialog.setWindowTitle(title)

    def _paint_requested(p: QPrinter):
        painter = QPainter()
        if not painter.begin(p):
            return
        try:
            # Sayfa aralığı seçildiyse onu uygula (1-tabanlı).
            first_page = p.fromPage() or 1
            last_page = p.toPage() or len(pages)
            if last_page <= 0:
                last_page = len(pages)
            first_page = max(1, first_page)
            last_page = min(len(pages), last_page)
            selected_pages = pages[first_page - 1 : last_page]

            page_rect = p.pageRect(QPrinter.Unit.DevicePixel)
            for i, pixmap in enumerate(selected_pages):
                if i > 0:
                    p.newPage()

                scaled = pixmap.scaled(
                    int(page_rect.width()),
                    int(page_rect.height()),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                x = (page_rect.width() - scaled.width()) / 2
                y = (page_rect.height() - scaled.height()) / 2
                painter.drawPixmap(int(x), int(y), scaled)
        finally:
            if painter.isActive():
                painter.end()

    dialog.paintRequested.connect(_paint_requested)
    dialog.exec()


def show_document_print_preview(
    parent: Optional[QWidget],
    document_name: str,
    render_to_printer: Callable[[QPrinter], None],
    title: str = "Yazdır Önizleme",
) -> None:
    """
    QTextDocument/QTextEdit gibi bileşenler için yazdır-önizleme diyaloğu açar.

    render_to_printer callback'i, verilen QPrinter'a içeriği basmalıdır.
    """
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setDocName(document_name or "Belge")

    dialog = QPrintPreviewDialog(printer, parent)
    dialog.setWindowTitle(title)

    def _paint_requested(p: QPrinter):
        render_to_printer(p)

    dialog.paintRequested.connect(_paint_requested)
    dialog.exec()
