"""
document_session.py — Belge Oturum Yönetimi

Her açık sekme için bir DocumentSession örneği.
Önbellek zinciri ve görüntüleme durumunu yönetir.
"""

import os
import string
import zipfile
import base64
import xml.etree.ElementTree as ET
from html import escape
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Optional

from PySide6.QtGui import QPixmap

from .models import EYPPackage, EYPAttachment
from .pdf_renderer import PDFRenderer


@dataclass
class UDFRenderContext:
    """UDF render sürecinde gereken kaynaklar."""
    cdata_text: str
    images: dict[str, str] = field(default_factory=dict)


@dataclass
class UDFPackageInfo:
    """UDF kapsayıcısının iç profilini özetler."""
    profile: str = "unknown"
    content_xml_name: str = ""
    pdf_name: str = ""
    docx_name: str = ""
    metadata_name: str = ""
    signature_name: str = ""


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
        elif self.category in ['xml', 'text', 'signature', 'udf']:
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
    def is_signature(self) -> bool:
        return self.category == 'signature'

    @property
    def is_udf(self) -> bool:
        return self.category == 'udf'
    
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

    def get_signature_content(self) -> str:
        """İmza/binary dosyasını okunabilir özetle gösterir."""
        if not self.is_signature:
            return ""

        if not os.path.exists(self.file_path):
            return "İmza dosyası bulunamadı."

        try:
            size_bytes = os.path.getsize(self.file_path)
            with open(self.file_path, 'rb') as f:
                data = f.read()
        except Exception as e:
            return f"İmza dosyası okunamadı: {e}"

        lines = [
            "IMZ/Binary Dosya Özeti",
            f"Dosya: {self.file_name}",
            f"Boyut: {size_bytes} bayt",
            "",
        ]

        signature_hint = self._detect_signature_format(data)
        if signature_hint:
            lines.append(f"Tahmin Edilen Format: {signature_hint}")
            lines.append("")

        lines.append("İlk 256 bayt (HEX + ASCII):")
        lines.append(self._format_hex_dump(data[:256]))

        return "\n".join(lines)

    def get_udf_content(self) -> str:
        """UDF dosyasını mümkünse ZIP içeriğiyle, değilse metin/binary özetle gösterir."""
        if not self.is_udf:
            return ""

        if zipfile.is_zipfile(self.file_path):
            return self._get_udf_zip_preview()

        content = self._read_safe_text()
        if not content.startswith("Error: Binary Content"):
            return content

        if not os.path.exists(self.file_path):
            return "UDF dosyası bulunamadı."

        try:
            size_bytes = os.path.getsize(self.file_path)
            with open(self.file_path, 'rb') as f:
                data = f.read()
        except Exception as e:
            return f"UDF dosyası okunamadı: {e}"

        lines = [
            "UDF Dosya Önizlemesi",
            f"Dosya: {self.file_name}",
            f"Boyut: {size_bytes} bayt",
            "",
        ]

        udf_hint = self._detect_udf_format(data)
        if udf_hint:
            lines.append(f"Tahmin Edilen İçerik: {udf_hint}")
            lines.append("")

        lines.append("Not: Dosya metin olarak çözülemedi, binary önizleme gösteriliyor.")
        lines.append("")
        lines.append("İlk 256 bayt (HEX + ASCII):")
        lines.append(self._format_hex_dump(data[:256]))

        return "\n".join(lines)

    def get_udf_html(self) -> str:
        """UDF dosyasını zengin HTML önizleme olarak döndürür."""
        if not self.is_udf:
            return ""

        if not zipfile.is_zipfile(self.file_path):
            return self._wrap_html_pre(self.get_udf_content())

        try:
            with zipfile.ZipFile(self.file_path, 'r') as zf:
                info = self._inspect_udf_package(zf)

                if info.profile == "content_xml" and info.content_xml_name:
                    content_xml = self._read_zip_entry_text(zf, info.content_xml_name)
                    if content_xml and not content_xml.startswith("Error:"):
                        root = ET.fromstring(content_xml)
                        context = UDFRenderContext(
                            cdata_text=self._normalize_udf_text(self._extract_content_cdata(root)),
                            images=self._extract_udf_images(zf),
                        )
                        return self._render_udf_document_html(root, context)

                if info.profile == "pdf" and info.pdf_name:
                    return self._render_embedded_pdf_html(zf, info)

                if info.profile == "docx" and info.docx_name:
                    return self._render_embedded_docx_html(zf, info)

                return self._render_udf_container_summary_html(zf, info)
        except Exception:
            return self._wrap_html_pre(self.get_udf_content())

    def _get_udf_zip_preview(self) -> str:
        """ZIP yapısındaki UDF dosyasının içeriğini özetler."""
        try:
            with zipfile.ZipFile(self.file_path, 'r') as zf:
                info = self._inspect_udf_package(zf)

                preview_sections = []
                if info.content_xml_name:
                    content_xml = self._read_zip_entry_text(zf, info.content_xml_name)
                    if content_xml and not content_xml.startswith("Error:"):
                        preview_sections.append(
                            self._build_udf_content_xml_preview(info.content_xml_name, content_xml)
                        )

                names = [name for name in zf.namelist() if not name.endswith('/')]
                xml_candidates = [
                    n for n in names
                    if n.lower().endswith('.xml') and n != info.content_xml_name
                ]
                text_candidates = [
                    n for n in names
                    if n.lower().endswith(('.txt', '.log', '.ini', '.cfg', '.json', '.rels'))
                ]

                for name in xml_candidates[:2]:
                    content = self._read_zip_entry_text(zf, name)
                    if not content or content.startswith("Error:"):
                        continue
                    preview_sections.append(
                        f"XML Önizleme: {name}\n{self._format_xml_preview(content, limit=4000)}"
                    )

                if not preview_sections:
                    for name in text_candidates[:2]:
                        content = self._read_zip_entry_text(zf, name)
                        if not content or content.startswith("Error:"):
                            continue
                        preview_sections.append(
                            self._truncate_text(self._normalize_udf_text(content), limit=5000)
                        )

                if preview_sections:
                    return "\n\n".join(preview_sections)
                return self._build_udf_summary_text(info)
        except Exception as e:
            return f"UDF ZIP önizleme hatası: {e}"

    def _inspect_udf_package(self, zip_file: zipfile.ZipFile) -> UDFPackageInfo:
        """ZIP içeriğine bakarak UDF profilini tespit eder."""
        names = [name for name in zip_file.namelist() if not name.endswith('/')]
        lowered = {name.lower().replace("\\", "/"): name for name in names}
        info = UDFPackageInfo()

        for lower_name, original_name in lowered.items():
            base_name = os.path.basename(lower_name)
            if base_name == "content.xml" and not info.content_xml_name:
                info.content_xml_name = original_name
            elif lower_name.endswith(".pdf") and not info.pdf_name:
                info.pdf_name = original_name
            elif lower_name.endswith(".docx") and not info.docx_name:
                info.docx_name = original_name
            elif base_name in ("metadata.xml", "meta.xml") and not info.metadata_name:
                info.metadata_name = original_name
            elif base_name in ("signature.p7s", "sign.sgn", "signature.sgn", "sign.p7s") and not info.signature_name:
                info.signature_name = original_name

        if info.content_xml_name:
            info.profile = "content_xml"
        elif info.pdf_name:
            info.profile = "pdf"
        elif info.docx_name:
            info.profile = "docx"

        return info

    def _build_udf_content_xml_preview(self, name: str, content: str) -> str:
        """UDF content.xml için sade metin odaklı önizleme oluşturur."""
        try:
            root = ET.fromstring(content)
            cdata_text = self._normalize_udf_text(self._extract_content_cdata(root))
            if cdata_text:
                return self._truncate_text(cdata_text, limit=5000)
            return "(İçerik metni bulunamadı)"
        except Exception as e:
            pretty_xml = self._format_xml_preview(content, limit=5000)
            return f"UDF içerik ayrıştırma uyarısı: {e}\n\n{pretty_xml}"

    def _render_udf_document_html(self, root: ET.Element, context: UDFRenderContext) -> str:
        """UDF XML yapısını yaklaşık görsel HTML belgeye çevirir."""
        page_style = self._extract_udf_page_style(root)
        header_html = "".join(
            self._render_udf_element(child, context)
            for child in root.findall("./header/*")
        )
        footer_html = "".join(
            self._render_udf_element(child, context)
            for child in root.findall("./footer/*")
        )
        pages = [[]]
        for child in root:
            if child.tag in ("content", "properties", "header", "footer"):
                continue
            rendered = self._render_udf_element(child, context)
            if rendered:
                if rendered == "__PAGE_BREAK__":
                    if pages[-1]:
                        pages.append([])
                    continue
                pages[-1].append(rendered)

        pages = [page for page in pages if page]

        if not pages:
            return self._wrap_html_pre(context.cdata_text or self.get_udf_content())

        page_html = "".join(
            (
                f'<section class="udf-page-wrap">'
                f'<div class="udf-page" style="{page_style}">'
                f'<header class="udf-header">{header_html}</header>'
                f'{"".join(parts)}'
                f'<footer class="udf-footer">{footer_html}</footer>'
                f'</div>'
                f'<div class="udf-page-separator"></div>'
                f'</section>'
            )
            for parts in pages
        )

        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body {{
      margin: 0;
      background: #dfe8ef;
      font-family: "Times New Roman", "Noto Serif", Georgia, serif;
      color: #111;
    }}
    .udf-page-wrap {{
      margin: 24px auto;
      width: fit-content;
    }}
    .udf-page {{
      background: #fff;
      box-shadow: 0 8px 28px rgba(15, 23, 42, 0.14);
      box-sizing: border-box;
      border-top: 6px solid #42a5b8;
      position: relative;
      overflow: hidden;
    }}
    .udf-header, .udf-footer {{
      width: 100%;
    }}
    .udf-header {{
      margin-bottom: 12px;
    }}
    .udf-footer {{
      margin-top: 18px;
    }}
    .udf-paragraph {{
      margin: 0 0 8px 0;
      white-space: pre-wrap;
      word-break: break-word;
    }}
    .udf-table {{
      width: 100%;
      border-collapse: collapse;
      margin: 10px 0 14px 0;
      table-layout: fixed;
    }}
    .udf-table td {{
      border: 1px solid #222;
      vertical-align: top;
      padding: 4px 6px;
    }}
    .udf-image {{
      display: block;
      max-width: 100%;
      height: auto;
    }}
    .udf-page-separator {{
      height: 20px;
      border-top: 2px dashed #9aa7b6;
      margin: 12px 0 0 0;
    }}
  </style>
</head>
<body>
  {page_html}
</body>
</html>"""

    def _render_embedded_pdf_html(self, zip_file: zipfile.ZipFile, info: UDFPackageInfo) -> str:
        """Gömülü PDF içeren UDF için HTML önizleme üretir."""
        try:
            raw = zip_file.read(info.pdf_name)
            pdf_b64 = base64.b64encode(raw).decode("ascii")
            return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body {{ margin: 0; background: #dfe8ef; }}
    .frame {{
      width: 794px;
      height: 1123px;
      margin: 24px auto;
      box-shadow: 0 8px 28px rgba(15, 23, 42, 0.14);
      background: #fff;
      border-top: 6px solid #42a5b8;
    }}
  </style>
</head>
<body>
  <iframe class="frame" src="data:application/pdf;base64,{pdf_b64}"></iframe>
</body>
</html>"""
        except Exception as e:
            return self._wrap_html_pre(f"Gömülü PDF önizleme hatası: {e}")

    def _render_embedded_docx_html(self, zip_file: zipfile.ZipFile, info: UDFPackageInfo) -> str:
        """Gömülü DOCX içeren UDF için metin ağırlıklı HTML önizleme üretir."""
        try:
            raw = zip_file.read(info.docx_name)
            with zipfile.ZipFile(self._bytes_to_zip_stream(raw), 'r') as docx_zip:
                document_xml = docx_zip.read("word/document.xml").decode("utf-8", errors="replace")
                text = self._extract_docx_text(document_xml)
                title = escape(os.path.basename(info.docx_name))
                body = escape(self._normalize_udf_text(text))
                return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body {{ margin: 0; background: #eef3f7; font-family: "Times New Roman", "Noto Serif", Georgia, serif; }}
    .page {{
      width: 794px;
      min-height: 1123px;
      margin: 24px auto;
      padding: 36px 52px;
      box-sizing: border-box;
      background: #fff;
      box-shadow: 0 8px 28px rgba(15, 23, 42, 0.14);
      border-top: 6px solid #42a5b8;
      white-space: pre-wrap;
      line-height: 1.35;
      color: #111;
      font-size: 13pt;
    }}
    .title {{ font-size: 11pt; color: #475569; margin-bottom: 20px; }}
  </style>
</head>
<body>
  <div class="page">
    <div class="title">Gömülü DOCX Önizleme: {title}</div>
    {body}
  </div>
</body>
</html>"""
        except Exception as e:
            return self._wrap_html_pre(f"Gömülü DOCX önizleme hatası: {e}")

    def _render_udf_container_summary_html(self, zip_file: zipfile.ZipFile, info: UDFPackageInfo) -> str:
        """Bilinmeyen UDF kapsayıcısı için özet görünüm üretir."""
        names = [name for name in zip_file.namelist() if not name.endswith('/')]
        items = "".join(f"<li>{escape(name)}</li>" for name in names[:40])
        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body {{ margin: 0; background: #eef3f7; font-family: "Segoe UI", sans-serif; color: #111; }}
    .page {{
      width: 794px;
      min-height: 1123px;
      margin: 24px auto;
      padding: 36px 52px;
      box-sizing: border-box;
      background: #fff;
      box-shadow: 0 8px 28px rgba(15, 23, 42, 0.14);
      border-top: 6px solid #42a5b8;
    }}
    h1 {{ font-size: 22px; margin: 0 0 12px 0; }}
    p {{ margin: 0 0 10px 0; line-height: 1.45; }}
  </style>
</head>
<body>
  <div class="page">
    <h1>UDF Kapsayıcı Önizleme</h1>
    <p>Profil: {escape(info.profile)}</p>
    <p>Gövde dosyası otomatik görselleştirilemedi. Arşiv içeriği:</p>
    <ul>{items}</ul>
  </div>
</body>
</html>"""

    def _render_udf_element(self, element: ET.Element, context: UDFRenderContext) -> str:
        """UDF düğümünü HTML'e çevirir."""
        tag = element.tag
        if tag == "paragraph":
            return self._render_udf_paragraph(element, context)
        if tag == "table":
            return self._render_udf_table(element, context)
        if tag == "page-break":
            return "__PAGE_BREAK__"
        if tag == "image":
            return self._render_udf_image(element, context)
        return ""

    def _render_udf_paragraph(self, paragraph: ET.Element, context: UDFRenderContext) -> str:
        """Paragraf düğümünü HTML'e çevirir."""
        paragraph_style = self._build_udf_block_style(paragraph)
        parts = []

        for child in paragraph:
            rendered = self._render_udf_inline(child, context)
            if rendered:
                parts.append(rendered)

        if not parts:
            return ""

        return f'<div class="udf-paragraph" style="{paragraph_style}">{"".join(parts)}</div>'

    def _render_udf_table(self, table: ET.Element, context: UDFRenderContext) -> str:
        """Tablo düğümünü HTML'e çevirir."""
        colgroup = ""
        column_spans = table.attrib.get("columnSpans", "").strip()
        if column_spans:
            widths = []
            for value in column_spans.split(","):
                try:
                    widths.append(float(value.strip()))
                except ValueError:
                    continue
            total = sum(widths)
            if total > 0:
                cols = "".join(f'<col style="width:{(w / total) * 100:.2f}%">' for w in widths)
                colgroup = f"<colgroup>{cols}</colgroup>"

        rows_html = []
        for row in table.findall("./row"):
            cells_html = []
            for cell in row.findall("./cell"):
                cell_parts = []
                for child in cell:
                    rendered = self._render_udf_element(child, context)
                    if rendered:
                        cell_parts.append(rendered)
                cells_html.append(f"<td>{''.join(cell_parts)}</td>")
            rows_html.append(f"<tr>{''.join(cells_html)}</tr>")

        return f'<table class="udf-table">{colgroup}<tbody>{"".join(rows_html)}</tbody></table>'

    def _render_udf_inline(self, element: ET.Element, context: UDFRenderContext) -> str:
        """Satır içi UDF düğümlerini HTML'e çevirir."""
        tag = element.tag
        if tag in ("content", "space"):
            text = self._extract_udf_text_slice(context.cdata_text, element)
            if not text:
                return "<br>" if tag == "space" else ""
            style = self._build_udf_text_style(element)
            return f'<span style="{style}">{escape(text)}</span>'
        if tag == "image":
            return self._render_udf_image(element, context)
        if tag == "page-break":
            return "__PAGE_BREAK__"
        return ""

    def _render_udf_image(self, element: ET.Element, context: UDFRenderContext) -> str:
        """Base64 UDF görselini HTML img olarak döndürür."""
        image_data = (element.attrib.get("imageData") or "").strip()
        if not image_data:
            image_ref = (
                element.attrib.get("src")
                or element.attrib.get("path")
                or element.attrib.get("href")
                or element.attrib.get("imageRef")
                or ""
            ).strip().replace("\\", "/")
            if image_ref:
                image_data = context.images.get(image_ref, "")

        if not image_data:
            return ""

        width = element.attrib.get("width")
        height = element.attrib.get("height")
        style_parts = ["display:block", "max-width:100%", "margin:8px auto"]
        if width:
            style_parts.append(f"width:{self._safe_float(width):.0f}px")
        if height:
            style_parts.append(f"height:{self._safe_float(height):.0f}px")
        else:
            style_parts.append("height:auto")

        return f'<img class="udf-image" src="data:image/png;base64,{image_data}" style="{";".join(style_parts)}">'

    def _extract_udf_text_slice(self, cdata_text: str, element: ET.Element) -> str:
        """startOffset/length ile CDATA içinden metin parçası çıkarır."""
        try:
            start = int(float(element.attrib.get("startOffset", "0")))
            length = int(float(element.attrib.get("length", "0")))
        except ValueError:
            return ""

        if length <= 0 or start < 0:
            return ""

        text = cdata_text[start:start + length]
        if element.tag == "space" and not text.strip():
            return " "
        return text

    def _build_udf_block_style(self, element: ET.Element) -> str:
        """Paragraf seviyesindeki CSS stilini üretir."""
        alignment_map = {
            "0": "left",
            "1": "center",
            "2": "right",
            "3": "justify",
        }
        styles = []

        align = alignment_map.get(element.attrib.get("Alignment", ""), "")
        if align:
            styles.append(f"text-align:{align}")

        family = element.attrib.get("family")
        if family:
            styles.append(f"font-family:'{family}'")

        size = element.attrib.get("size")
        if size:
            styles.append(f"font-size:{self._safe_float(size):.0f}pt")

        if element.attrib.get("bold") == "true":
            styles.append("font-weight:700")
        if element.attrib.get("italic") == "true":
            styles.append("font-style:italic")

        left_indent = element.attrib.get("LeftIndent")
        right_indent = element.attrib.get("RightIndent")
        first_indent = element.attrib.get("FirstLineIndent")
        line_spacing = element.attrib.get("LineSpacing")
        paragraph_spacing = element.attrib.get("paragraphSpacing")

        if left_indent:
            styles.append(f"padding-left:{self._safe_float(left_indent):.0f}px")
        if right_indent:
            styles.append(f"padding-right:{self._safe_float(right_indent):.0f}px")
        if first_indent:
            styles.append(f"text-indent:{self._safe_float(first_indent):.0f}px")
        if line_spacing and self._safe_float(line_spacing) > 0:
            spacing = self._safe_float(line_spacing)
            styles.append(f"line-height:{spacing:.2f}")
        else:
            styles.append("line-height:1.25")
        if paragraph_spacing and self._safe_float(paragraph_spacing) > 0:
            styles.append(f"margin-bottom:{self._safe_float(paragraph_spacing):.0f}px")

        return ";".join(styles)

    def _build_udf_text_style(self, element: ET.Element) -> str:
        """Satır içi CSS stilini üretir."""
        styles = []
        family = element.attrib.get("family")
        size = element.attrib.get("size")

        if family:
            styles.append(f"font-family:'{family}'")
        if size:
            styles.append(f"font-size:{self._safe_float(size):.0f}pt")
        if element.attrib.get("bold") == "true":
            styles.append("font-weight:700")
        if element.attrib.get("italic") == "true":
            styles.append("font-style:italic")
        if element.attrib.get("underline") == "true":
            styles.append("text-decoration:underline")

        return ";".join(styles)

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

    def _detect_signature_format(self, data: bytes) -> str:
        """İmza dosyasının muhtemel formatını tahmin eder."""
        if not data:
            return "Boş dosya"
        if data.startswith(b"-----BEGIN"):
            return "PEM"
        if len(data) >= 2 and data[0] == 0x30 and data[1] in (0x80, 0x81, 0x82, 0x83, 0x84):
            return "ASN.1 DER / CMS"
        if data.startswith(b"PK\x03\x04"):
            return "ZIP kapsayıcı"
        return "Binary imza/veri"

    def _detect_udf_format(self, data: bytes) -> str:
        """UDF dosyasının muhtemel içeriğini tahmin eder."""
        if not data:
            return "Boş dosya"
        if data.startswith(b"%PDF"):
            return "PDF içerik"
        if data.startswith(b"PK\x03\x04"):
            return "ZIP / OOXML kapsayıcı"
        if data.startswith(b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"):
            return "OLE bileşik belge"
        if data.startswith(b"<?xml") or data.lstrip().startswith(b"<"):
            return "XML benzeri metin"
        return "Binary UDF içerik"

    def _read_zip_entry_text(self, zip_file: zipfile.ZipFile, name: str) -> str:
        """ZIP içindeki bir dosyayı metin olarak okumaya çalışır."""
        try:
            raw = zip_file.read(name)
        except Exception as e:
            return f"Error: {e}"

        if name.lower().endswith("content.xml"):
            try:
                return raw.decode("utf-8")
            except UnicodeDecodeError:
                pass

        encodings = ['utf-8', 'windows-1254', 'utf-16', 'iso-8859-9', 'latin5']
        for enc in encodings:
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue

        return raw.decode('utf-8', errors='replace')

    def _format_xml_preview(self, content: str, limit: int = 4000) -> str:
        """XML içeriğini mümkünse pretty-print edip kısaltır."""
        try:
            import xml.dom.minidom

            dom = xml.dom.minidom.parseString(content)
            pretty_xml = dom.toprettyxml(indent="  ")
            formatted = "\n".join([line for line in pretty_xml.splitlines() if line.strip()])
        except Exception:
            formatted = content

        if len(formatted) > limit:
            return formatted[:limit] + "\n... (devamı kısaltıldı)"
        return formatted

    def _extract_content_cdata(self, root: ET.Element) -> str:
        """UDF root altındaki content düğümünün ham metnini döndürür."""
        content_node = root.find("./content")
        if content_node is None:
            return ""
        return content_node.text or ""

    def _extract_udf_images(self, zip_file: zipfile.ZipFile) -> dict[str, str]:
        """ZIP içindeki olası görselleri Base64 veri olarak hazırlar."""
        image_map: dict[str, str] = {}
        image_exts = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")

        for name in zip_file.namelist():
            lowered = name.lower().replace("\\", "/")
            if lowered.endswith("/") or not lowered.endswith(image_exts):
                continue
            if "images/" not in lowered and "/image" not in lowered and not lowered.startswith("image"):
                continue

            try:
                raw = zip_file.read(name)
                import base64
                image_map[lowered] = base64.b64encode(raw).decode("ascii")
                image_map[os.path.basename(lowered)] = image_map[lowered]
            except Exception:
                continue

        return image_map

    def _extract_docx_text(self, document_xml: str) -> str:
        """DOCX içindeki ana metni kabaca çıkarır."""
        try:
            root = ET.fromstring(document_xml)
        except Exception:
            return document_xml

        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        paragraphs = []
        for paragraph in root.findall(".//w:p", ns):
            parts = []
            for node in paragraph.findall(".//w:t", ns):
                if node.text:
                    parts.append(node.text)
            if parts:
                paragraphs.append("".join(parts))
        return "\n\n".join(paragraphs)

    def _bytes_to_zip_stream(self, data: bytes):
        """Bytes verisini zipfile için file-like nesneye çevirir."""
        from io import BytesIO
        return BytesIO(data)

    def _build_udf_summary_text(self, info: UDFPackageInfo) -> str:
        """Metin tabanlı yedek UDF özetini üretir."""
        lines = ["UDF Kapsayıcı Özeti", f"Profil: {info.profile}"]
        if info.content_xml_name:
            lines.append(f"content.xml: {info.content_xml_name}")
        if info.pdf_name:
            lines.append(f"pdf: {info.pdf_name}")
        if info.docx_name:
            lines.append(f"docx: {info.docx_name}")
        if info.metadata_name:
            lines.append(f"metadata: {info.metadata_name}")
        if info.signature_name:
            lines.append(f"signature: {info.signature_name}")
        return "\n".join(lines)

    def _truncate_text(self, content: str, limit: int = 5000) -> str:
        """Uzun metni güvenli şekilde kısaltır."""
        if len(content) <= limit:
            return content
        return content[:limit] + "\n... (devamı kısaltıldı)"

    def _normalize_udf_text(self, content: str) -> str:
        """UDF metnindeki yaygın mojibake sorunlarını düzeltmeye çalışır."""
        if not content:
            return content

        cleaned = content.replace("\ufeff", "")

        mojibake_markers = ("Ã", "Ä", "Å", "â€", "â€œ", "â€�", "Â")
        if any(marker in cleaned for marker in mojibake_markers):
            try:
                repaired = cleaned.encode("latin1", errors="ignore").decode("utf-8")
                if repaired:
                    cleaned = repaired
            except Exception:
                pass

        return cleaned

    def _safe_float(self, value: str) -> float:
        """String sayıyı güvenli biçimde float'a çevirir."""
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    def _wrap_html_pre(self, text: str) -> str:
        """Ham metni HTML pre bloğu içine sarar."""
        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body {{ margin: 0; background: #eef3f7; }}
    pre {{
      white-space: pre-wrap;
      word-break: break-word;
      font-family: Consolas, "Courier New", monospace;
      font-size: 13px;
      line-height: 1.45;
      color: #111;
      background: #fff;
      margin: 24px auto;
      width: 794px;
      min-height: 1123px;
      padding: 36px 52px;
      box-sizing: border-box;
      box-shadow: 0 8px 28px rgba(15, 23, 42, 0.14);
      border-top: 6px solid #42a5b8;
    }}
  </style>
</head>
<body>
  <pre>{escape(text)}</pre>
</body>
</html>"""

    def _extract_udf_page_style(self, root: ET.Element) -> str:
        """UDF properties bölümünden sayfa stilini üretir."""
        page_format = root.find("./properties/pageFormat")

        # A4 portrait yaklaşık piksel boyutu
        width = 794
        min_height = 1123
        padding = (36, 52, 52, 52)

        if page_format is not None:
            orientation = page_format.attrib.get("paperOrientation", "1")
            if orientation == "2":
                width, min_height = 1123, 794

            top = self._safe_float(page_format.attrib.get("topMargin"))
            right = self._safe_float(page_format.attrib.get("rightMargin"))
            bottom = self._safe_float(page_format.attrib.get("bottomMargin"))
            left = self._safe_float(page_format.attrib.get("leftMargin"))
            padding = (
                max(16, round(top)),
                max(16, round(right)),
                max(16, round(bottom)),
                max(16, round(left)),
            )

        return (
            f"width:{width}px;"
            f"min-height:{min_height}px;"
            f"padding:{padding[0]}px {padding[1]}px {padding[2]}px {padding[3]}px;"
        )

    def _format_hex_dump(self, data: bytes, width: int = 16) -> str:
        """Binary içeriği hex dump olarak formatlar."""
        if not data:
            return "(veri yok)"

        rows = []
        printable = set(string.printable) - set("\r\n\t\x0b\x0c")

        for offset in range(0, len(data), width):
            chunk = data[offset:offset + width]
            hex_part = " ".join(f"{byte:02X}" for byte in chunk)
            ascii_part = "".join(chr(byte) if chr(byte) in printable and byte >= 32 else "." for byte in chunk)
            rows.append(f"{offset:08X}  {hex_part:<47}  {ascii_part}")

        return "\n".join(rows)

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
        render_type = "QPixmap" if self.is_pdf else ("Text" if self.is_xml or self.is_text or self.is_signature or self.is_udf else "N/A")
        return (f"Source: {self.attachment.relative_path} | "
                f"Type: {self.category.upper()} | "
                f"Render: [{render_type}]")
    
    @property
    def tab_title(self) -> str:
        """Sekme başlığı."""
        if self.attachment == self.package.main_document:
            return "Üst Yazı"
        return f"Ek: {self.file_name}"
