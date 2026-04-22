"""
document_session.py — Belge Oturum Yönetimi

Her açık sekme için bir DocumentSession örneği.
Önbellek zinciri ve görüntüleme durumunu yönetir.
"""

import os
import re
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
    document_properties: dict[str, str] = field(default_factory=dict)
    signer_names: list[str] = field(default_factory=list)
    styles: dict[str, dict[str, str]] = field(default_factory=dict)
    list_counters: dict[tuple[str, int], int] = field(default_factory=dict)
    list_format_overrides: dict[str, str] = field(default_factory=dict)
    pending_list_format: str = ""
    plain_tab_continuation_indent_px: float = 0.0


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
    UDF_FONT_SCALE = 1.0
    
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
                        root, cdata_text, parse_warning = self._parse_udf_content_xml(content_xml)
                        if root is None:
                            fallback_text = cdata_text or self.get_udf_content()
                            if parse_warning and cdata_text:
                                fallback_text = f"{parse_warning}\n\n{fallback_text}"
                            return self._wrap_html_pre(fallback_text)
                        context = UDFRenderContext(
                            cdata_text=self._normalize_udf_text(cdata_text or self._extract_content_cdata(root)),
                            images=self._extract_udf_images(zf),
                            document_properties=self._extract_udf_document_properties(zf),
                            signer_names=self._extract_udf_signer_names(zf),
                            styles=self._extract_udf_styles(root),
                        )
                        rendered_html = self._render_udf_document_html(root, context)
                        if parse_warning:
                            return self._inject_udf_parse_warning(rendered_html, parse_warning)
                        return rendered_html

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
        root, cdata_text, parse_warning = self._parse_udf_content_xml(content)
        normalized_text = self._normalize_udf_text(cdata_text or "")
        if normalized_text:
            preview = self._truncate_text(normalized_text, limit=5000)
            return f"{parse_warning}\n\n{preview}" if parse_warning else preview
        if root is not None:
            cdata_text = self._normalize_udf_text(self._extract_content_cdata(root))
            if cdata_text:
                return self._truncate_text(cdata_text, limit=5000)
            return "(İçerik metni bulunamadı)"
        pretty_xml = self._format_xml_preview(content, limit=5000)
        return f"{parse_warning or 'UDF içerik ayrıştırma uyarısı'}\n\n{pretty_xml}"

    def _render_udf_document_html(self, root: ET.Element, context: UDFRenderContext) -> str:
        """UDF XML yapısını yaklaşık görsel HTML belgeye çevirir."""
        page_style = self._extract_udf_page_style(root)
        page_background_html = self._render_udf_page_background(root, context)
        elements_root = root.find("./elements")
        if elements_root is None:
            return self._wrap_html_pre(context.cdata_text or self.get_udf_content())
        self._apply_udf_styles(elements_root, context.styles)
        context.list_counters.clear()

        headers = elements_root.findall("./header")
        footers = elements_root.findall("./footer")
        base_content_height = self._estimate_udf_page_content_height(root, headers, footers)
        flow_children = [child for child in elements_root if child.tag not in ("header", "footer")]
        flow_estimates = [self._estimate_udf_element_height(child, context) for child in flow_children]
        pages = [[]]
        page_heights = [0.0]
        for child_index, child in enumerate(flow_children):
            estimated_height = flow_estimates[child_index]
            if child.tag == "page-break":
                pages.append([])
                page_heights.append(0.0)
                continue

            page_content_height = self._udf_page_flow_height(
                base_content_height,
                len(pages),
                headers,
            )
            if pages[-1] and page_heights[-1] + estimated_height > page_content_height:
                remaining_height = max(0.0, page_content_height - page_heights[-1])
                split_parts = self._split_udf_paragraph_for_page(child, context, remaining_height)
                if split_parts:
                    first_part, remainder = split_parts
                    rendered_first = self._render_udf_element(first_part, context)
                    if rendered_first:
                        pages[-1].append(rendered_first)
                        page_heights[-1] += self._estimate_udf_element_height(first_part, context)

                    child = remainder
                    estimated_height = self._estimate_udf_element_height(child, context)
                    next_page_height = self._udf_page_flow_height(
                        base_content_height,
                        len(pages) + 1,
                        headers,
                    )
                    while estimated_height > next_page_height:
                        pages.append([])
                        page_heights.append(0.0)
                        next_page_height = self._udf_page_flow_height(
                            base_content_height,
                            len(pages),
                            headers,
                        )
                        split_parts = self._split_udf_paragraph_for_page(child, context, next_page_height)
                        if not split_parts:
                            break
                        first_part, child = split_parts
                        rendered_first = self._render_udf_element(first_part, context)
                        if rendered_first:
                            pages[-1].append(rendered_first)
                            page_heights[-1] += self._estimate_udf_element_height(first_part, context)
                        estimated_height = self._estimate_udf_element_height(child, context)
                        next_page_height = self._udf_page_flow_height(
                            base_content_height,
                            len(pages) + 1,
                            headers,
                        )

                pages.append([])
                page_heights.append(0.0)

            rendered = self._render_udf_element(child, context)
            if rendered:
                pages[-1].append(rendered)
                page_heights[-1] += estimated_height

        pages = [page for page in pages if page or headers or footers]
        self.total_pages = max(1, len(pages))

        if not pages:
            return self._wrap_html_pre(context.cdata_text or self.get_udf_content())

        page_parts = []
        validation_footer_html = self._render_udf_validation_footer(root, context)
        for page_no, parts in enumerate(pages, start=1):
            header_html = self._render_udf_page_section(headers, page_no, context)
            footer_html = self._render_udf_page_section(footers, page_no, context)
            page_number_html = self._render_udf_page_number_for_sections(
                footers,
                page_no,
                self.total_pages,
            )
            signature_html = (
                self._render_udf_signature_block(root, context)
                if page_no == 1
                else ""
            )
            page_parts.append(
                f'<section class="udf-page-wrap">'
                f'<div class="udf-page" style="{page_style}">'
                f'{page_background_html}'
                f'{signature_html}'
                f'{page_number_html}'
                f'<header class="udf-header">{header_html}</header>'
                f'{"".join(parts)}'
                f'{validation_footer_html}'
                f'<footer class="udf-footer">{footer_html}</footer>'
                f'</div>'
                f'<div class="udf-page-separator"></div>'
                f'</section>'
            )
        page_html = "".join(page_parts)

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
    .udf-page-background {{
      position: absolute;
      inset: 0;
      pointer-events: none;
      z-index: 0;
    }}
    .udf-page-watermark {{
      position: absolute;
      inset: 0;
      overflow: hidden;
      pointer-events: none;
      z-index: 0;
    }}
    .udf-watermark-item {{
      position: absolute;
      color: rgba(106, 126, 170, 0.075);
      font: 700 28px "Times New Roman", serif;
      letter-spacing: 1px;
      transform: rotate(-45deg);
      white-space: nowrap;
      user-select: none;
    }}
    .udf-header {{
      width: 100%;
      position: relative;
      z-index: 1;
    }}
    .udf-header {{
      margin-bottom: 12px;
    }}
    .udf-footer {{
      position: absolute;
      left: 57px;
      right: 57px;
      bottom: 52px;
      z-index: 1;
    }}
    .udf-validation-footer {{
      position: absolute;
      left: 42px;
      right: 42px;
      bottom: 8px;
      z-index: 2;
      pointer-events: none;
      color: #333;
    }}
    .udf-validation-text {{
      border-top: 1px solid #c9c9c9;
      padding-top: 2px;
      font: 6.2pt "Times New Roman", serif;
      line-height: 1.05;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: clip;
    }}
    .udf-validation-code {{
      font-weight: 700;
      letter-spacing: 0.2px;
    }}
    .udf-paragraph {{
      margin: 0 0 8px 0;
      white-space: pre-wrap;
      word-break: break-word;
      position: relative;
      z-index: 1;
    }}
    .udf-table {{
      width: 100%;
      border-collapse: collapse;
      margin: 10px 0 14px 0;
      table-layout: fixed;
      position: relative;
      z-index: 1;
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
    .udf-tab {{
      display: inline-block;
      white-space: pre;
    }}
    .udf-list-marker {{
      display: inline-block;
      text-align: right;
      white-space: nowrap;
    }}
    .udf-list-row {{
      display: grid;
      grid-template-columns: 2.1em minmax(0, 1fr);
      column-gap: 0.45em;
      align-items: start;
    }}
    .udf-list-content {{
      min-width: 0;
      white-space: pre-wrap;
      word-break: normal;
      overflow-wrap: normal;
    }}
    .udf-page-separator {{
      height: 20px;
      border-top: 2px dashed #9aa7b6;
      margin: 12px 0 0 0;
    }}
    .udf-signature-block {{
      position: absolute;
      top: 52px;
      right: 42px;
      z-index: 2;
      display: grid;
      grid-template-columns: 44px auto;
      column-gap: 8px;
      align-items: start;
      font: 700 10pt Arial, sans-serif;
      line-height: 1.35;
      color: #222;
      text-align: left;
      pointer-events: none;
    }}
    .udf-signature-seal {{
      width: 36px;
      height: 36px;
      margin-top: 3px;
      border-radius: 50%;
      background: radial-gradient(circle at 35% 30%, #f8dc70 0 34%, #d39b21 35% 100%);
      box-shadow: 0 0 0 2px rgba(180, 76, 38, 0.18);
      position: relative;
    }}
    .udf-signature-seal::before,
    .udf-signature-seal::after {{
      content: "";
      position: absolute;
      top: 27px;
      width: 13px;
      height: 37px;
      background: linear-gradient(#d94a32, #b91c1c);
      z-index: -1;
    }}
    .udf-signature-seal::before {{
      left: 6px;
      transform: rotate(14deg);
    }}
    .udf-signature-seal::after {{
      right: 6px;
      transform: rotate(-14deg);
    }}
    @media print {{
      @page {{
        size: A4 portrait;
        margin: 0;
      }}
      html,
      body {{
        background: #fff;
        margin: 0;
        width: 210mm;
        min-height: 297mm;
      }}
      .udf-page-wrap {{
        margin: 0;
        width: 210mm;
        height: 297mm;
        break-after: page;
      }}
      .udf-page {{
        width: 210mm !important;
        min-height: 297mm !important;
        height: 297mm !important;
        box-shadow: none;
        border-top: none;
        overflow: hidden;
        print-color-adjust: exact;
        -webkit-print-color-adjust: exact;
      }}
      .udf-page-wrap:last-child {{
        break-after: auto;
      }}
      .udf-page-separator {{
        display: none !important;
      }}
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
      width: 840px;
      height: 1188px;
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
      width: 840px;
      min-height: 1188px;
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
      width: 840px;
      min-height: 1188px;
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
        paragraph_kind = self._classify_udf_paragraph(paragraph, context)
        if paragraph_kind == "label_value":
            rendered = self._render_udf_label_value_row(paragraph, context)
            if rendered:
                return rendered

        if paragraph_kind == "tab_continuation":
            continuation = self._render_udf_plain_tab_continuation_row(paragraph, context)
            if continuation:
                return continuation

        self._update_udf_list_directive(paragraph, context)
        paragraph_style = self._build_udf_block_style(paragraph)
        parts = []
        list_marker = self._get_udf_list_marker(paragraph, context)

        for child in paragraph:
            rendered = self._render_udf_inline(child, context)
            if rendered:
                parts.append(rendered)

        if not parts and not list_marker:
            parts.append("<br>")

        plain_text = self._extract_udf_structured_row_text(paragraph, context)
        if not plain_text.strip():
            context.plain_tab_continuation_indent_px = 0.0

        if list_marker:
            marker_style = self._build_udf_list_marker_style(paragraph)
            return self._render_udf_list_paragraph(paragraph_style, list_marker, "".join(parts), marker_style)

        return f'<div class="udf-paragraph" style="{paragraph_style}">{"".join(parts)}</div>'

    def _render_udf_list_paragraph(
        self,
        paragraph_style: str,
        marker: str,
        content_html: str,
        marker_style: str = "",
    ) -> str:
        """Render numbered/bulleted paragraphs with hanging continuation alignment."""
        if not content_html:
            content_html = "<br>"
        return (
            f'<div class="udf-paragraph udf-list-row" style="{paragraph_style}">'
            f'<span class="udf-list-marker" style="{marker_style}">{escape(marker)}</span>'
            f'<span class="udf-list-content">{content_html}</span>'
            f'</div>'
        )

    def _build_udf_list_marker_style(self, paragraph: ET.Element) -> str:
        """Use the first visible run style for generated list markers."""
        for child in paragraph:
            if child.tag in ("content", "field") and self._safe_float(child.attrib.get("length")) > 0:
                return self._build_udf_text_style(child)
        return self._build_udf_text_style(paragraph)

    def _update_udf_list_directive(self, paragraph: ET.Element, context: UDFRenderContext) -> None:
        """Örnek UDF'lerdeki metinsel liste yönlendirmelerini takip eder."""
        if paragraph.attrib.get("Numbered") == "true" or paragraph.attrib.get("Bulleted") == "true":
            return

        text = self._extract_udf_paragraph_plain_text(paragraph, context.cdata_text).casefold()
        if "madde imlendirme" in text:
            context.pending_list_format = "bullet"
        elif "alt fıkralandırma" in text or "alt fikralandirma" in text:
            context.pending_list_format = "nested-alpha"

    def _extract_udf_paragraph_plain_text(self, paragraph: ET.Element, cdata_text: str) -> str:
        """Paragrafın CDATA dilimlerinden sade metnini üretir."""
        parts = []
        for child in paragraph.iter():
            if child.tag not in ("content", "space"):
                continue
            parts.append(self._extract_udf_text_slice(cdata_text, child))
        return "".join(parts).strip()

    def _should_render_udf_label_value_row(self, paragraph: ET.Element, context: UDFRenderContext) -> bool:
        """Etiket/değer satırlarını iki kolonlu render için seçer."""
        return self._classify_udf_paragraph(paragraph, context) == "label_value"

    def _classify_udf_paragraph(self, paragraph: ET.Element, context: UDFRenderContext) -> str:
        """Classify UDF paragraph layout from XML semantics, not from a specific file."""
        row_text = self._extract_udf_structured_row_text(paragraph, context)
        if self._is_udf_body_colon_paragraph(paragraph, row_text):
            return "body"
        if ":" in row_text and self._is_udf_structured_colon_row(paragraph):
            return "label_value"
        if self._is_udf_plain_tab_colon_row(row_text, paragraph):
            return "label_value"
        if (
            context.plain_tab_continuation_indent_px > 0
            and self._is_udf_plain_tab_continuation_row(paragraph, row_text)
        ):
            return "tab_continuation"
        if self._safe_float(paragraph.attrib.get("Hanging")) <= 0:
            return "body"
        if self._udf_paragraph_has_leading_label(paragraph):
            return "label_value"
        return "body"

    def _render_udf_label_value_row(self, paragraph: ET.Element, context: UDFRenderContext) -> str:
        """Hanging + TabSet kullanan etiket/değer satırını sabit kolonla çizer."""
        label_parts = []
        label_text_parts = []
        value_parts = []
        in_value = False
        has_colon = False
        tab_count_before_colon = 0

        for child in paragraph:
            if child.tag not in ("content", "field", "space", "tab"):
                rendered = self._render_udf_inline(child, context)
                if rendered:
                    (value_parts if in_value else label_parts).append(rendered)
                continue

            text = self._extract_udf_row_child_text(child, context)
            if not in_value and ":" in text:
                before, after = text.split(":", 1)
                tab_count_before_colon += before.count(chr(9))
                label_style = self._build_udf_text_style(child)
                label_text = before.replace(chr(9), " ").strip()
                if label_text:
                    label_text_parts.append(label_text)
                    label_parts.append(f'<span style="{label_style}">{escape(label_text)}</span>')
                has_colon = True
                value_text = after.replace(chr(9), " ").lstrip()
                if value_text:
                    value_parts.append(f'<span style="{label_style}">{escape(value_text)}</span>')
                in_value = True
                continue

            if not in_value:
                tab_count_before_colon += text.count(chr(9))
                label_text = text.replace(chr(9), " ").strip()
                if label_text:
                    label_text_parts.append(label_text)
                    label_style = self._build_udf_text_style(child)
                    label_parts.append(f'<span style="{label_style}">{escape(label_text)}</span>')
                continue

            value_text = text.replace(chr(9), " ")
            if value_text:
                value_style = self._build_udf_text_style(child)
                value_parts.append(f'<span style="{value_style}">{escape(value_text)}</span>')

        if not value_parts:
            return ""

        row_style = self._build_udf_label_value_row_style(
            paragraph,
            " ".join(label_text_parts),
            tab_count_before_colon,
        )
        label_width = self._udf_label_column_width_px(
            paragraph,
            " ".join(label_text_parts),
            tab_count_before_colon,
        )
        context.plain_tab_continuation_indent_px = label_width + 18.0
        label_style = self._build_udf_label_cell_style(paragraph)
        colon_style = self._build_udf_colon_cell_style(paragraph)
        value_style = self._build_udf_value_cell_style(paragraph)

        return (
            f'<div class="udf-paragraph udf-label-row" style="{row_style}">'
            f'<span class="udf-label-cell" style="{label_style}">{"".join(label_parts)}</span>'
            f'<span class="udf-label-colon" style="{colon_style}">{":" if has_colon else ""}</span>'
            f'<span class="udf-value-cell" style="{value_style}">{"".join(value_parts)}</span>'
            f'</div>'
        )

    def _render_udf_plain_tab_continuation_row(
        self,
        paragraph: ET.Element,
        context: UDFRenderContext,
    ) -> str:
        """Render tab-prefixed continuation lines under the previous plain label row."""
        if context.plain_tab_continuation_indent_px <= 0:
            return ""
        row_text = self._extract_udf_structured_row_text(paragraph, context)
        if not row_text.strip():
            context.plain_tab_continuation_indent_px = 0.0
            return ""
        if not self._is_udf_plain_tab_continuation_row(paragraph, row_text):
            return ""

        if self._is_udf_tabular_continuation_row(paragraph):
            continuation = self._render_udf_label_continuation_row(paragraph, context)
            if continuation:
                return continuation

        parts = []
        for child in paragraph:
            if child.tag not in ("content", "field", "space", "tab"):
                rendered = self._render_udf_inline(child, context)
                if rendered:
                    parts.append(rendered)
                continue
            text = self._extract_udf_row_child_text(child, context).replace("\t", " ").lstrip()
            if text:
                parts.append(f'<span style="{self._build_udf_text_style(child)}">{escape(text)}</span>')
        if not parts:
            return ""

        style = self._build_udf_block_style(paragraph)
        style = f"{style};padding-left:{context.plain_tab_continuation_indent_px:.0f}px;text-align:left"
        return f'<div class="udf-paragraph udf-label-continuation" style="{style}">{"".join(parts)}</div>'

    def _render_udf_label_continuation_row(self, paragraph: ET.Element, context: UDFRenderContext) -> str:
        """Render tab-starting continuation rows with the same columns as label rows."""
        value_parts = []
        skipping_leading_gap = True
        for child in paragraph:
            if child.tag not in ("content", "field", "space", "tab"):
                continue
            if child.tag == "tab":
                text = "\t"
            elif child.tag == "field":
                text = self._extract_udf_field_text(child, context.cdata_text)
            else:
                text = self._extract_udf_text_slice(context.cdata_text, child)
            if skipping_leading_gap:
                text = text.lstrip(" \t")
                if not text:
                    continue
                skipping_leading_gap = False
            value_text = escape(text.replace(chr(9), " "))
            value_parts.append(
                f'<span style="{self._build_udf_text_style(child)}">{value_text}</span>'
            )

        if not value_parts:
            return ""

        row_style = self._build_udf_label_value_row_style(paragraph)
        label_style = self._build_udf_label_cell_style(paragraph)
        colon_style = self._build_udf_colon_cell_style(paragraph)
        value_style = self._build_udf_value_cell_style(paragraph)
        return (
            f'<div class="udf-paragraph udf-label-row udf-label-continuation" style="{row_style}">'
            f'<span class="udf-label-cell" style="{label_style}"></span>'
            f'<span class="udf-label-colon" style="{colon_style}"></span>'
            f'<span class="udf-value-cell" style="{value_style}">{"".join(value_parts)}</span>'
            f'</div>'
        )

    def _is_udf_structured_colon_row(self, paragraph: ET.Element) -> bool:
        """Belge metadata satırlarında ':' karakterini kolon ayırıcı olarak yorumlar."""
        if self._safe_float(paragraph.attrib.get("Hanging")) > 0:
            return True
        for child in paragraph:
            if child.attrib.get("header") == "true":
                return True
            if child.attrib.get("fieldName") in {
                "getHeyetBilgisi",
                "getIlkDereceMahkemesi",
                "getIlkDereceKararTarihi",
                "getIlkDereceEsasNo",
                "getIlkDereceKararNo",
                "tarafAdiSoyadi",
                "tarafTcKimlikNo",
                "tarafVekiliAdSoyad",
                "tarafVekiliAdresi",
                "getDavaTur",
                "getKararTarihi",
            }:
                return True
        return False

    def _is_udf_body_colon_paragraph(self, paragraph: ET.Element, row_text: str) -> bool:
        """Avoid treating body headings like TALEP:/CEVAP: as metadata columns."""
        if ":" not in row_text:
            return False
        if self._safe_float(paragraph.attrib.get("Hanging")) > 0:
            return False
        if self._safe_float(paragraph.attrib.get("FirstLineIndent")) <= 0:
            return False
        if self._is_udf_plain_tab_continuation_text(row_text):
            return False
        if paragraph.attrib.get("Alignment") == "3":
            return True
        before, after = row_text.split(":", 1)
        label = before.strip()
        return bool(label and after.strip() and len(label) <= 32)

    def _is_udf_plain_tab_colon_row(self, row_text: str, paragraph: ET.Element) -> bool:
        """Detect petition rows built with literal tab characters instead of UDF fields."""
        if ":" not in row_text or "\t" not in row_text:
            return False
        if self._is_udf_plain_tab_continuation_text(row_text):
            return False
        before, after = row_text.split(":", 1)
        label = before.replace("\t", " ").strip()
        if not label or not after.strip():
            return False
        if len(label) > 36:
            return False
        return any(child.tag == "tab" for child in paragraph) or before.count("\t") > 0

    def _is_udf_plain_tab_continuation_row(self, paragraph: ET.Element, row_text: str) -> bool:
        """Detect a tab-prefixed continuation of a previous plain label row."""
        if not self._is_udf_plain_tab_continuation_text(row_text):
            return False
        if row_text.strip().isupper() and len(row_text.strip()) > 12:
            return False
        return True

    def _is_udf_tabular_continuation_row(self, paragraph: ET.Element) -> bool:
        """Continuation rows in repeating label groups keep the parent tab columns."""
        return (
            paragraph.attrib.get("RepeatingLabel") == "true"
            and self._safe_float(paragraph.attrib.get("Hanging")) > 0
            and self._first_udf_tab_stop(paragraph.attrib.get("TabSet")) > 0
        )

    def _is_udf_plain_tab_continuation_text(self, row_text: str) -> bool:
        """Continuation rows in petition templates start with literal tab spacing."""
        return row_text.startswith("\t") or row_text.startswith(" \t")

    def _extract_udf_structured_row_text(self, paragraph: ET.Element, context: UDFRenderContext) -> str:
        """Field dahil tüm satır parçalarının sade metnini üretir."""
        return "".join(
            self._extract_udf_row_child_text(child, context)
            for child in paragraph
            if child.tag in ("content", "field", "space", "tab")
        )

    def _extract_udf_row_child_text(self, child: ET.Element, context: UDFRenderContext) -> str:
        """Label/value satırlarında content ve field metnini aynı yoldan okur."""
        if child.tag == "tab":
            return "\t"
        if child.tag == "field":
            return self._extract_udf_field_text(child, context.cdata_text)
        return self._extract_udf_text_slice(context.cdata_text, child)

    def _is_udf_repeating_continuation_row(self, paragraph: ET.Element) -> bool:
        """RepeatingLabel grubundaki etiketsiz devam satırını tanır."""
        if paragraph.attrib.get("RepeatingLabel") != "true":
            return False
        return not any(child.attrib.get("header") == "true" for child in paragraph)

    def _render_udf_table(self, table: ET.Element, context: UDFRenderContext) -> str:
        """Tablo düğümünü HTML'e çevirir."""
        colgroup = ""
        table_style = self._build_udf_table_style(table)
        table_border_none = table.attrib.get("border") == "borderNone"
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
            row_style = self._build_udf_row_style(row)
            cells_html = []
            for cell in row.findall("./cell"):
                cell_parts = []
                for child in cell:
                    rendered = self._render_udf_element(child, context)
                    if rendered:
                        cell_parts.append(rendered)
                colspan = max(1, int(self._safe_float(cell.attrib.get("colspan", "1"))))
                rowspan_attr = cell.attrib.get("rowspan")
                rowspan = max(1, int(self._safe_float(rowspan_attr))) if rowspan_attr else 1
                span_attrs = []
                if colspan > 1:
                    span_attrs.append(f' colspan="{colspan}"')
                if rowspan > 1:
                    span_attrs.append(f' rowspan="{rowspan}"')
                cell_style = self._build_udf_cell_style(cell, table_border_none)
                if not cell_parts:
                    cell_parts.append("<div class=\"udf-paragraph\"><br></div>")
                cells_html.append(f"<td style=\"{cell_style}\"{''.join(span_attrs)}>{''.join(cell_parts)}</td>")
            rows_html.append(f"<tr style=\"{row_style}\">{''.join(cells_html)}</tr>")

        return f'<table class="udf-table" style="{table_style}">{colgroup}<tbody>{"".join(rows_html)}</tbody></table>'

    def _estimate_udf_page_content_height(
        self,
        root: ET.Element,
        headers: list[ET.Element],
        footers: list[ET.Element],
    ) -> float:
        """Sayfa içinde ana içerik için yaklaşık kullanılabilir yüksekliği hesaplar."""
        height_pt = 891.0
        page_format = root.find("./properties/pageFormat")
        padding_top = self._pt_to_px(14.17)
        padding_bottom = self._pt_to_px(14.17)

        if page_format is not None:
            orientation = page_format.attrib.get("paperOrientation", "1")
            if orientation == "0" or orientation == "2":
                height_pt = 630.0
            top = self._safe_float(page_format.attrib.get("topMargin"))
            bottom = self._safe_float(page_format.attrib.get("bottomMargin"))
            padding_top = self._pt_to_px(top) if top > 0 else padding_top
            padding_bottom = self._pt_to_px(bottom) if bottom > 0 else padding_bottom

        page_height = self._pt_to_px(height_pt)
        return max(160.0, page_height - padding_top - padding_bottom)

    def _udf_page_flow_height(
        self,
        base_content_height: float,
        page_no: int,
        headers: list[ET.Element],
    ) -> float:
        """Gövde akışı için sayfaya göre kullanılabilir yaklaşık yüksekliği döndürür."""
        header_height = sum(
            self._estimate_udf_section_height(section)
            for section in headers
            if self._udf_section_applies_to_page(section, page_no)
        )
        header_reserve = min(header_height, base_content_height * 0.35)
        return max(160.0, base_content_height - header_reserve)

    def _estimate_udf_section_height(self, section: ET.Element) -> float:
        """Header/footer yüksekliğini yaklaşık hesaplar."""
        return sum(self._estimate_udf_element_height(child, None) for child in section)

    def _estimate_udf_element_height(
        self,
        element: ET.Element,
        context: Optional[UDFRenderContext],
    ) -> float:
        """UDF öğesinin yaklaşık HTML yüksekliğini hesaplar."""
        if element.tag == "paragraph":
            return self._estimate_udf_paragraph_height(element, context)
        if element.tag == "table":
            return self._estimate_udf_table_height(element, context)
        if element.tag == "image":
            return self._estimate_udf_image_height(element)
        if element.tag == "page-break":
            return 0.0
        return sum(self._estimate_udf_element_height(child, context) for child in element)

    def _estimate_udf_paragraph_height(
        self,
        paragraph: ET.Element,
        context: Optional[UDFRenderContext],
    ) -> float:
        """Paragrafın yaklaşık satır yüksekliğini hesaplar."""
        cdata_text = context.cdata_text if context is not None else ""
        text = self._extract_udf_paragraph_plain_text(paragraph, cdata_text)
        available_chars = self._estimate_udf_chars_per_line(paragraph)
        wrapped_lines = 0
        for line in text.split("\n") or [""]:
            line_len = max(1, len(line))
            wrapped_lines += max(1, (line_len + available_chars - 1) // available_chars)

        line_height = self._estimate_udf_line_height_px(paragraph)
        image_height = max(
            [0.0, *(
                self._estimate_udf_image_height(child)
                for child in paragraph.iter()
                if child.tag == "image"
            )]
        )

        space_above = self._pt_to_px(self._safe_float(paragraph.attrib.get("SpaceAbove")))
        space_below = self._pt_to_px(self._safe_float(paragraph.attrib.get("SpaceBelow")))
        content_height = max(wrapped_lines * line_height, image_height)
        return content_height + space_above + space_below + 2.0

    def _estimate_udf_table_height(
        self,
        table: ET.Element,
        context: Optional[UDFRenderContext],
    ) -> float:
        """Tablo yüksekliğini satır/hücre içeriklerinden yaklaşık hesaplar."""
        rows = table.findall("./row")
        if not rows:
            return 24.0

        total = 24.0
        for row in rows:
            row_height = self._pt_to_px(self._safe_float(row.attrib.get("height")))
            cell_heights = []
            for cell in row.findall("./cell"):
                child_height = sum(
                    self._estimate_udf_element_height(child, context)
                    for child in cell
                )
                cell_heights.append(child_height + 12.0)
            total += max([row_height, 24.0, *cell_heights])
        return total

    def _estimate_udf_image_height(self, image: ET.Element) -> float:
        """Görsel yüksekliğini UDF height özniteliğinden yaklaşık hesaplar."""
        height = self._safe_float(image.attrib.get("height"))
        if height > 0:
            return self._pt_to_px(height) + 12.0
        return 96.0

    def _split_udf_paragraph_for_page(
        self,
        element: ET.Element,
        context: UDFRenderContext,
        available_height: float,
    ) -> Optional[tuple[ET.Element, ET.Element]]:
        """Uzun, tek metinli UDF paragrafını sayfa sınırında iki parçaya böler."""
        if element.tag != "paragraph":
            return None
        if element.attrib.get("Numbered") == "true" or element.attrib.get("Bulleted") == "true":
            return None

        text_children = [
            child for child in element
            if child.tag in ("content", "space") and self._safe_float(child.attrib.get("length")) > 0
        ]
        non_text_children = [
            child for child in element
            if child.tag not in ("content", "space")
        ]
        if not text_children or non_text_children:
            return None

        line_height = self._estimate_udf_line_height_px(element)
        split_height = max(0.0, available_height - self._udf_split_bottom_reserve_px(element, line_height))
        max_lines = int(max(0.0, split_height - 6.0) // max(1.0, line_height))
        if max_lines < 2:
            return None

        full_text = "".join(
            self._extract_udf_text_slice(context.cdata_text, child)
            for child in text_children
        )
        if len(full_text) < 180:
            return None

        max_chars = max_lines * self._estimate_udf_chars_per_line(element)
        if max_chars >= len(full_text) - 30:
            return None

        split_at = self._find_udf_text_split(full_text, max_chars)
        if split_at < 80 or split_at >= len(full_text) - 30:
            return None

        first = self._clone_udf_paragraph_with_text_span(element, text_children, 0, split_at)
        remainder = self._clone_udf_paragraph_with_text_span(
            element,
            text_children,
            split_at,
            len(full_text) - split_at,
        )
        remainder.attrib["FirstLineIndent"] = "0.0"
        return first, remainder

    def _clone_udf_paragraph_with_text_span(
        self,
        paragraph: ET.Element,
        text_children: list[ET.Element],
        relative_start: int,
        length: int,
    ) -> ET.Element:
        """Çok parçalı paragrafın content/space aralığını stil parçalarını koruyarak klonlar."""
        cloned = ET.Element(paragraph.tag, dict(paragraph.attrib))
        span_start = max(0, relative_start)
        span_end = max(span_start, relative_start + max(0, length))
        cursor = 0

        for child in text_children:
            child_length = int(self._safe_float(child.attrib.get("length")))
            child_start = cursor
            child_end = cursor + child_length
            cursor = child_end

            overlap_start = max(span_start, child_start)
            overlap_end = min(span_end, child_end)
            if overlap_start >= overlap_end:
                continue

            source_start = int(float(child.attrib.get("startOffset", "0")))
            cloned_child = ET.Element(child.tag, dict(child.attrib))
            cloned_child.attrib["startOffset"] = str(source_start + (overlap_start - child_start))
            cloned_child.attrib["length"] = str(overlap_end - overlap_start)
            cloned.append(cloned_child)

        return cloned

    def _clone_udf_paragraph_with_text_range(
        self,
        paragraph: ET.Element,
        text_child: ET.Element,
        relative_start: int,
        length: int,
    ) -> ET.Element:
        """Tek metin çocuğuna sahip paragrafın offset/length aralığını klonlar."""
        cloned = ET.Element(paragraph.tag, dict(paragraph.attrib))
        base_start = int(float(text_child.attrib.get("startOffset", "0")))
        cloned_child = ET.Element(text_child.tag, dict(text_child.attrib))
        cloned_child.attrib["startOffset"] = str(base_start + relative_start)
        cloned_child.attrib["length"] = str(max(0, length))
        cloned.append(cloned_child)
        return cloned

    def _find_udf_text_split(self, text: str, max_chars: int) -> int:
        """Metni kelimeyi bölmeden sayfa parçasına ayırmak için uygun konumu bulur."""
        max_chars = min(max_chars, len(text))
        preferred = text.rfind(" ", max(0, max_chars - 90), max_chars)
        if preferred < 0:
            preferred = text.rfind(",", max(0, max_chars - 90), max_chars)
        if preferred < 0:
            preferred = max_chars
        while preferred < len(text) and text[preferred] == " ":
            preferred += 1
        return preferred

    def _udf_split_bottom_reserve_px(self, paragraph: ET.Element, line_height: float) -> float:
        """Avoid optimistic page splits when UDF has no explicit page-break marker."""
        reserve_lines = 1.0
        if paragraph.attrib.get("Alignment") == "3":
            reserve_lines += 1.0
        if self._safe_float(paragraph.attrib.get("FirstLineIndent")) > 0:
            reserve_lines += 0.5
        return max(0.0, line_height * reserve_lines)

    def _estimate_udf_line_height_px(self, paragraph: ET.Element) -> float:
        """Paragraf için yaklaşık tek satır yüksekliği."""
        font_size = self._udf_css_font_size(self._estimate_udf_paragraph_font_size(paragraph))
        return self._pt_to_px(font_size) * self._udf_line_height_multiplier(paragraph)

    def _estimate_udf_chars_per_line(self, paragraph: ET.Element) -> int:
        """Sayfa genişliği ve girintiye göre yaklaşık satır karakter kapasitesi."""
        left_indent = self._safe_float(paragraph.attrib.get("LeftIndent"))
        right_indent = self._safe_float(paragraph.attrib.get("RightIndent"))
        hanging = self._safe_float(paragraph.attrib.get("Hanging"))
        indent_penalty = (left_indent + right_indent + max(0.0, hanging - 180.0)) / 3.0
        font_size = max(6.0, self._estimate_udf_paragraph_font_size(paragraph))
        font_scale = 12.0 / font_size
        base_chars = 84.0 * font_scale
        return max(28, int(base_chars - indent_penalty))

    def _estimate_udf_paragraph_font_size(self, paragraph: ET.Element) -> float:
        """Use child content font sizes when paragraph-level size is absent."""
        paragraph_size = self._safe_float(paragraph.attrib.get("size"))
        if paragraph_size > 0:
            return paragraph_size

        child_sizes = [
            self._safe_float(child.attrib.get("size"))
            for child in paragraph.iter()
            if child.tag in ("content", "field", "space", "tab")
        ]
        child_sizes = [size for size in child_sizes if size > 0]
        if child_sizes:
            return max(child_sizes)
        return 12.0

    def _render_udf_inline(self, element: ET.Element, context: UDFRenderContext) -> str:
        """Satır içi UDF düğümlerini HTML'e çevirir."""
        tag = element.tag
        if tag in ("content", "space"):
            text = self._extract_udf_text_slice(context.cdata_text, element)
            if not text:
                return "&nbsp;" if tag == "space" else ""
            style = self._build_udf_text_style(element)
            return f'<span style="{style}">{escape(text)}</span>'
        if tag == "field":
            return self._render_udf_field(element, context)
        if tag == "tab":
            return self._render_udf_tab(element)
        if tag == "image":
            return self._render_udf_image(element, context, inline=True)
        if tag == "page-break":
            return "__PAGE_BREAK__"
        return ""

    def _render_udf_image(self, element: ET.Element, context: UDFRenderContext, inline: bool = False) -> str:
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
        style_parts = ["max-width:100%"]
        if inline:
            style_parts.extend(["display:inline-block", "vertical-align:middle", "margin:0 2px"])
        else:
            style_parts.extend(["display:block", "margin:8px auto"])
        if width:
            style_parts.append(f"width:{self._pt_to_px(self._safe_float(width)):.0f}px")
        if height:
            style_parts.append(f"height:{self._pt_to_px(self._safe_float(height)):.0f}px")
        else:
            style_parts.append("height:auto")

        return f'<img class="udf-image" src="data:image/png;base64,{image_data}" style="{";".join(style_parts)}">'

    def _render_udf_field(self, element: ET.Element, context: UDFRenderContext) -> str:
        """Field düğümünü metin/stil kaybı olmadan HTML'e çevirir."""
        text = self._extract_udf_field_text(element, context.cdata_text)
        if not text:
            return ""
        style = self._build_udf_text_style(element)
        return f'<span class="udf-field" style="{style}">{escape(text)}</span>'

    def _render_udf_tab(self, element: ET.Element) -> str:
        """UDF sekmesini yaklaşık genişlikte HTML boşluğuna çevirir."""
        tabset = element.attrib.get("TabSet", "").strip()
        width_px = self._pt_to_px(36.0)
        if tabset:
            first_stop = tabset.split(",")[0].split(":")[0].strip()
            width_px = max(width_px, self._pt_to_px(self._safe_float(first_stop)))
        style = self._build_udf_text_style(element)
        return f'<span class="udf-tab" style="width:{width_px:.0f}px;{style}">&#9;</span>'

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

    def _extract_udf_field_text(self, element: ET.Element, cdata_text: str) -> str:
        """Field içeriğini önce offset/length, sonra attribute/text fallback ile bulur."""
        text = self._extract_udf_text_slice(cdata_text, element)
        if text:
            return text

        for attr_name in ("value", "text", "default", "label", "name"):
            attr_value = (element.attrib.get(attr_name) or "").strip()
            if attr_value:
                return attr_value

        text_content = "".join(element.itertext()).strip()
        if text_content:
            return text_content

        return ""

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
        if self._udf_should_use_child_alignment(element):
            align = alignment_map.get(self._first_udf_child_alignment(element), align)
        if align:
            styles.append(f"text-align:{align}")
        styles.append("position:relative")

        left_indent = element.attrib.get("LeftIndent")
        right_indent = element.attrib.get("RightIndent")
        first_indent = element.attrib.get("FirstLineIndent")
        hanging_indent = element.attrib.get("Hanging")
        line_spacing = element.attrib.get("LineSpacing")
        space_above = element.attrib.get("SpaceAbove")
        space_below = element.attrib.get("SpaceBelow")
        foreground = self._udf_argb_to_css(element.attrib.get("foreground"))
        background = self._udf_argb_to_css(element.attrib.get("background"))

        left_indent_px = self._pt_to_px(self._safe_float(left_indent))
        first_indent_px = self._pt_to_px(self._safe_float(first_indent))
        hanging_indent_px = self._pt_to_px(self._safe_float(hanging_indent))

        if right_indent:
            styles.append(f"padding-right:{self._pt_to_px(self._safe_float(right_indent)):.0f}px")
        if hanging_indent_px > 0 and self._udf_paragraph_has_leading_label(element):
            styles.append(f"padding-left:{left_indent_px + hanging_indent_px:.0f}px")
            styles.append(f"text-indent:{first_indent_px - hanging_indent_px:.0f}px")
        elif hanging_indent_px > 0:
            continuation_px = hanging_indent_px
            if self._is_udf_repeating_continuation_row(element):
                continuation_px = max(0.0, hanging_indent_px - self._pt_to_px(22.0))
            styles.append(f"padding-left:{left_indent_px + continuation_px:.0f}px")
            if first_indent_px != 0:
                styles.append(f"text-indent:{first_indent_px:.0f}px")
        else:
            if left_indent_px > 0:
                styles.append(f"padding-left:{left_indent_px:.0f}px")
            if first_indent_px != 0:
                styles.append(f"text-indent:{first_indent_px:.0f}px")
        line_spacing_value = self._udf_line_height_multiplier(element)
        if line_spacing and self._safe_float(line_spacing) > 0:
            styles.append(f"line-height:{line_spacing_value:.2f}")
        else:
            styles.append(f"line-height:{self._default_udf_line_height(element):.2f}")
        if space_above is not None:
            styles.append(f"margin-top:{self._pt_to_px(self._safe_float(space_above)):.0f}px")
        if space_below is not None:
            styles.append(f"margin-bottom:{self._pt_to_px(self._safe_float(space_below)):.0f}px")
        if foreground:
            styles.append(f"color:{foreground}")
        if background:
            styles.append(f"background-color:{background}")

        return ";".join(styles)

    def _default_udf_line_height(self, element: ET.Element) -> float:
        """UDF paragrafları için bağlama göre varsayılan satır yüksekliği."""
        if element.attrib.get("Alignment") == "1" and self._paragraph_all_bold(element):
            return 0.88
        return 1.00

    def _udf_should_use_child_alignment(self, paragraph: ET.Element) -> bool:
        """Use inline alignment for petition title lines positioned with tabs."""
        if paragraph.attrib.get("Alignment") != "3":
            return False
        text_children = [
            child for child in paragraph
            if child.tag in ("content", "space") and self._safe_float(child.attrib.get("length")) > 0
        ]
        if len(text_children) < 2:
            return False
        alignments = {
            child.attrib.get("Alignment")
            for child in text_children
            if child.attrib.get("Alignment")
        }
        if alignments != {"0"}:
            return False
        first_length = int(self._safe_float(text_children[0].attrib.get("length")))
        return first_length <= 6

    def _first_udf_child_alignment(self, paragraph: ET.Element) -> str:
        """Return the first inline alignment value found on a paragraph child."""
        for child in paragraph:
            alignment = child.attrib.get("Alignment")
            if alignment:
                return alignment
        return ""

    def _udf_line_height_multiplier(self, element: ET.Element) -> float:
        """UDF LineSpacing degerini CSS line-height katsayisina cevirir."""
        raw = self._safe_float(element.attrib.get("LineSpacing"))
        if raw <= 0:
            return self._default_udf_line_height(element)
        if raw < 1.0:
            return max(0.75, min(1.0 + raw, 3.0))
        return max(0.75, min(raw, 3.0))

    def _paragraph_all_bold(self, paragraph: ET.Element) -> bool:
        """Paragraftaki görünür içeriklerin tamamı kalın mı?"""
        visible = [
            child for child in paragraph
            if child.tag in ("content", "field") and self._safe_float(child.attrib.get("length", "0")) > 0
        ]
        if not visible:
            return False
        return all(child.attrib.get("bold") == "true" for child in visible)

    def _build_udf_label_value_row_style(
        self,
        element: ET.Element,
        label_text: str = "",
        tab_count: int = 0,
    ) -> str:
        """Etiket/değer satırı için grid tabanlı blok stilini üretir."""
        styles = [
            "display:grid",
            f"grid-template-columns:{self._udf_label_column_width_px(element, label_text, tab_count):.0f}px 12px minmax(0, 1fr)",
            "column-gap:6px",
            "align-items:start",
            "position:relative",
            "z-index:1",
            "white-space:normal",
            "word-break:normal",
        ]

        line_spacing = element.attrib.get("LineSpacing")
        line_spacing_value = self._udf_line_height_multiplier(element)
        if line_spacing and self._safe_float(line_spacing) > 0:
            styles.append(f"line-height:{line_spacing_value:.2f}")
        else:
            styles.append(f"line-height:{self._default_udf_line_height(element):.2f}")

        space_above = element.attrib.get("SpaceAbove")
        space_below = element.attrib.get("SpaceBelow")
        if space_above is not None:
            styles.append(f"margin-top:{self._pt_to_px(self._safe_float(space_above)):.0f}px")
        if space_below is not None:
            styles.append(f"margin-bottom:{self._pt_to_px(self._safe_float(space_below)):.0f}px")

        foreground = self._udf_argb_to_css(element.attrib.get("foreground"))
        background = self._udf_argb_to_css(element.attrib.get("background"))
        if foreground:
            styles.append(f"color:{foreground}")
        if background:
            styles.append(f"background-color:{background}")

        return ";".join(styles)

    def _build_udf_label_cell_style(self, element: ET.Element) -> str:
        """Etiket ve iki noktayı sabit kolon içinde hizalar."""
        return (
            "box-sizing:border-box;"
            "white-space:nowrap;"
            "overflow:visible"
        )

    def _build_udf_value_cell_style(self, element: ET.Element) -> str:
        """Değer kolonunun sarma davranışını üretir."""
        return "min-width:0;white-space:pre-wrap;word-break:normal;overflow-wrap:normal"

    def _build_udf_colon_cell_style(self, element: ET.Element) -> str:
        """Iki nokta ayiricisini ayri ve kaymayan kolonda tutar."""
        return "white-space:nowrap;text-align:center;font-weight:700"

    def _udf_label_column_width_px(
        self,
        element: ET.Element,
        label_text: str = "",
        tab_count: int = 0,
    ) -> float:
        """UDF Hanging + ilk TabSet durağından etiket kolon genişliğini tahmin eder."""
        hanging_px = self._pt_to_px(self._safe_float(element.attrib.get("Hanging")))
        tab_px = self._pt_to_px(self._first_udf_tab_stop(element.attrib.get("TabSet")))
        if tab_count > 1 and tab_px > 0:
            tab_px += min(tab_count - 1, 3) * self._pt_to_px(18.0)
        label_px = self._pt_to_px(142.0) if self._is_udf_structured_colon_row(element) else 0.0
        if tab_count > 0:
            label_px = max(label_px, self._pt_to_px(150.0))
        if label_text:
            label_px = max(label_px, len(label_text.strip()) * 10.0 + self._pt_to_px(18.0))
        if hanging_px > 0 and tab_px > 0:
            return max(hanging_px, tab_px, label_px)
        if hanging_px > 0:
            return max(hanging_px, label_px)
        if tab_px > 0:
            return max(tab_px, label_px)
        return max(self._pt_to_px(103.0), label_px)

    def _first_udf_tab_stop(self, tabset: Optional[str]) -> float:
        """TabSet içindeki ilk tab durağını point olarak döndürür."""
        if not tabset:
            return 0.0
        try:
            return float(str(tabset).split(",")[0].split(":")[0].strip())
        except (TypeError, ValueError, IndexError):
            return 0.0

    def _udf_paragraph_has_leading_label(self, paragraph: ET.Element) -> bool:
        """Asılı girintiyi yalnızca etiketli ilk satırlarda negatif uygular."""
        if paragraph.attrib.get("RepeatingLabel") == "true":
            for child in paragraph:
                if child.attrib.get("header") == "true":
                    return True
            return False

        for child in paragraph:
            if child.attrib.get("header") == "true":
                return True

        for child in paragraph:
            if child.tag not in ("content", "field", "space"):
                continue
            if child.tag == "space":
                continue
            return child.attrib.get("bold") == "true"
        return False

    def _build_udf_text_style(self, element: ET.Element) -> str:
        """Satır içi CSS stilini üretir."""
        styles = []
        family = element.attrib.get("family")
        size = element.attrib.get("size")

        if family:
            styles.append(f"font-family:'{family}'")
        if size:
            css_size = self._udf_css_font_size(self._safe_float(size))
            if css_size > 0:
                styles.append(f"font-size:{css_size:.2f}pt")
        if element.attrib.get("bold") == "true":
            styles.append("font-weight:700")
        if element.attrib.get("italic") == "true":
            styles.append("font-style:italic")
        if element.attrib.get("underline") == "true":
            styles.append("text-decoration:underline")
        if element.attrib.get("strike") == "true" or element.attrib.get("strikethrough") == "true":
            styles.append("text-decoration:line-through")
        foreground = self._udf_argb_to_css(element.attrib.get("foreground"))
        background = self._udf_argb_to_css(element.attrib.get("background"))
        if foreground:
            styles.append(f"color:{foreground}")
        if background:
            styles.append(f"background-color:{background}")

        return ";".join(styles)

    def _udf_css_font_size(self, size_pt: float) -> float:
        """UDF editör font ölçüsünü WebEngine CSS point ölçüsüne yaklaştırır."""
        if size_pt <= 0:
            return 0.0
        return max(1.0, size_pt * self.UDF_FONT_SCALE)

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

    def _parse_udf_content_xml(self, content: str) -> tuple[Optional[ET.Element], str, str]:
        """content.xml'i önce normal, gerekirse UDF'ye özgü toleransla ayrıştırır."""
        cdata_text = self._extract_udf_cdata_from_xml(content)
        try:
            root = ET.fromstring(content)
            return root, cdata_text or self._extract_content_cdata(root), ""
        except Exception as first_error:
            sanitized = self._sanitize_udf_content_xml_for_parse(content)
            if sanitized != content:
                try:
                    root = ET.fromstring(sanitized)
                    warning = (
                        "UDF XML ayrıştırma uyarısı: content.xml standart XML değildi; "
                        "görüntüleme için güvenli biçimde temizlendi."
                    )
                    return root, cdata_text or self._extract_content_cdata(root), warning
                except Exception:
                    pass

            warning = f"UDF XML ayrıştırma uyarısı: {first_error}"
            return None, cdata_text, warning

    def _extract_udf_cdata_from_xml(self, content: str) -> str:
        """Standart XML parser'a ihtiyaç duymadan UDF content CDATA metnini çıkarır."""
        start_marker = "<content><![CDATA["
        end_marker = "]]></content>"
        start = content.find(start_marker)
        if start < 0:
            return ""
        start += len(start_marker)
        end = content.find(end_marker, start)
        if end < 0:
            return ""
        return content[start:end]

    def _sanitize_udf_content_xml_for_parse(self, content: str) -> str:
        """UDF layout bölümündeki yaygın XML dışı satır kırıcılarını parse edilebilir hale getirir."""
        end_marker = "]]></content>"
        content_end = content.find(end_marker)
        if content_end < 0:
            prefix = ""
            layout_xml = content
        else:
            content_end += len(end_marker)
            prefix = content[:content_end]
            layout_xml = content[content_end:]

        cleaned_layout = layout_xml
        for token in ("<br/>", "<br />", "<br>"):
            cleaned_layout = cleaned_layout.replace(token, "")

        return prefix + cleaned_layout

    def _inject_udf_parse_warning(self, html: str, warning: str) -> str:
        """Zengin UDF önizlemesine kısa parse uyarısı ekler."""
        banner = (
            '<div style="max-width:840px;margin:16px auto 0;padding:10px 14px;'
            'box-sizing:border-box;border-left:4px solid #d97706;'
            'background:#fff7ed;color:#7c2d12;font:13px Arial, sans-serif;">'
            f"{escape(warning)}</div>"
        )
        if "<body>" in html:
            return html.replace("<body>", f"<body>{banner}", 1)
        return banner + html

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

    def _extract_udf_document_properties(self, zip_file: zipfile.ZipFile) -> dict[str, str]:
        """documentproperties.xml içindeki anahtar/değerleri okur."""
        props_name = ""
        for name in zip_file.namelist():
            if name.lower().replace("\\", "/").endswith("documentproperties.xml"):
                props_name = name
                break
        if not props_name:
            return {}

        props_xml = self._read_zip_entry_text(zip_file, props_name)
        if not props_xml or props_xml.startswith("Error:"):
            return {}

        try:
            root = ET.fromstring(props_xml)
        except Exception:
            return {}

        props: dict[str, str] = {}
        for entry in root.findall(".//entry"):
            key = (entry.attrib.get("key") or "").strip()
            if key:
                props[key] = (entry.text or "").strip()
        return props

    def _extract_udf_signer_names(self, zip_file: zipfile.ZipFile) -> list[str]:
        """sign.sgn içindeki okunabilir sertifika kişi adlarını çıkarır."""
        try:
            sign_name = next((name for name in zip_file.namelist() if name.lower().endswith(".sgn")), "")
            if not sign_name:
                return []
            text = zip_file.read(sign_name).decode("utf-8", errors="ignore")
        except Exception:
            return []

        matches = re.findall(r"[A-ZÇĞİÖŞÜ]{2,}(?: [A-ZÇĞİÖŞÜ]{2,})+", text)
        ignored = {"TURKIYE", "TÜRKİYE", "UYAP", "YARGITAY", "KAMU SM", "TUBITAK", "TÜBİTAK"}
        names: list[str] = []
        for match in reversed(matches):
            name = " ".join(match.split())
            if name in ignored or len(name) > 42:
                continue
            if name not in names:
                names.append(name)
            if len(names) >= 4:
                break
        return names

    def _render_udf_signature_block(self, root: ET.Element, context: UDFRenderContext) -> str:
        """İlk sayfada imzacı isimlerini rozetiyle birlikte gösterir."""
        if not context.signer_names:
            return ""
        if self._has_udf_structural_signature_table(root, context):
            return ""
        names_html = "".join(f"<div>{escape(name)}</div>" for name in context.signer_names)
        return (
            '<div class="udf-signature-block">'
            '<div class="udf-signature-seal"></div>'
            f'<div>{names_html}</div>'
            '</div>'
        )

    def _has_udf_structural_signature_table(self, root: ET.Element, context: UDFRenderContext) -> bool:
        """Some UDFs already carry judge/clerk signature placement as a table."""
        for table in root.findall("./elements/table"):
            parts = []
            for paragraph in table.findall(".//paragraph"):
                parts.append(self._extract_udf_paragraph_plain_text(paragraph, context.cdata_text))
            text = " ".join(parts).casefold()
            if "hakim" in text and "katip" in text:
                return True
        return False

    def _render_udf_validation_footer(self, root: ET.Element, context: UDFRenderContext) -> str:
        """Render UYAP verification strip when package metadata exposes it."""
        web_id = self._extract_udf_web_id(root)
        verification_code = (context.document_properties.get("uyapdogrulamakodu") or "").strip()
        registry_no = (context.document_properties.get("uyapsicil") or "").strip()
        if not web_id and not verification_code:
            return ""

        display_code = web_id or verification_code
        text = (
            "UYAP Bilişim Sistemindeki bu dokümana http://vatandas.uyap.gov.tr "
            "adresinden "
        )
        if display_code:
            text += f'<span class="udf-validation-code">{escape(display_code)}</span> '
        text += "kodu ile erişebilirsiniz."
        return (
            '<div class="udf-validation-footer">'
            f'<div class="udf-validation-text">{text}</div>'
            '</div>'
        )

    def _extract_udf_web_id(self, root: ET.Element) -> str:
        """Read normalized webID value from content.xml."""
        web_id = root.find("./webID")
        if web_id is None:
            return ""
        raw = (web_id.attrib.get("id") or "").strip()
        return " ".join(raw.split())

    def _extract_udf_styles(self, root: ET.Element) -> dict[str, dict[str, str]]:
        """styles/style tanımlarını resolver zinciri çözülmüş biçimde döndürür."""
        raw_styles: dict[str, dict[str, str]] = {}
        for style in root.findall("./styles/style"):
            name = (style.attrib.get("name") or "").strip()
            if not name:
                continue
            raw_styles[name] = {
                key: value for key, value in style.attrib.items()
                if key != "name" and not key.startswith("FONT_ATTRIBUTE")
            }

        resolved: dict[str, dict[str, str]] = {}

        def resolve(name: str, seen: set[str] | None = None) -> dict[str, str]:
            if name in resolved:
                return resolved[name]
            if seen is None:
                seen = set()
            if name in seen:
                return {}
            seen.add(name)

            current = raw_styles.get(name, {})
            parent_name = current.get("resolver", "")
            merged: dict[str, str] = {}
            if parent_name and parent_name in raw_styles:
                merged.update(resolve(parent_name, seen))
            merged.update(current)
            resolved[name] = merged
            return merged

        for name in raw_styles:
            resolve(name)
        return resolved

    def _apply_udf_styles(self, root: ET.Element, styles: dict[str, dict[str, str]]) -> None:
        """Elementlerde eksik olan stil attribute'larını resolver tanımından tamamlar."""
        if not styles:
            return

        inheritable_keys = {
            "family",
            "size",
            "foreground",
            "background",
            "bold",
            "italic",
            "underline",
            "strike",
            "strikethrough",
        }

        def apply_recursive(
            element: ET.Element,
            inherited_resolver: str = "",
            inherited_attrs: dict[str, str] | None = None,
        ) -> None:
            inherited_attrs = inherited_attrs or {}
            for key, value in inherited_attrs.items():
                element.attrib.setdefault(key, value)

            resolver = (element.attrib.get("resolver") or inherited_resolver).strip()
            style = styles.get(resolver)
            if style:
                for key, value in style.items():
                    if key == "resolver":
                        continue
                    element.attrib.setdefault(key, value)

            child_attrs = {
                key: value
                for key, value in element.attrib.items()
                if key in inheritable_keys
            }
            for child in element:
                apply_recursive(child, resolver, child_attrs)

        apply_recursive(root)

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
      width: 840px;
      min-height: 1188px;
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

        # A4 portrait
        width_pt = 630.0
        min_height_pt = 891.0
        padding = (
            self._pt_to_px(14.17),
            self._pt_to_px(28.35),
            self._pt_to_px(14.17),
            self._pt_to_px(42.52),
        )

        if page_format is not None:
            orientation = page_format.attrib.get("paperOrientation", "1")
            if orientation == "0" or orientation == "2":
                width_pt, min_height_pt = 891.0, 630.0

            top = self._safe_float(page_format.attrib.get("topMargin"))
            right = self._safe_float(page_format.attrib.get("rightMargin"))
            bottom = self._safe_float(page_format.attrib.get("bottomMargin"))
            left = self._safe_float(page_format.attrib.get("leftMargin"))
            padding = (
                max(8, round(self._pt_to_px(top))),
                max(8, round(self._pt_to_px(right))),
                max(8, round(self._pt_to_px(bottom))),
                max(8, round(self._pt_to_px(left))),
            )

        return (
            f"width:{self._pt_to_px(width_pt):.0f}px;"
            f"min-height:{self._pt_to_px(min_height_pt):.0f}px;"
            f"padding:{padding[0]}px {padding[1]}px {padding[2]}px {padding[3]}px;"
        )

    def _render_udf_page_section(
        self,
        sections: list[ET.Element],
        page_no: int,
        context: UDFRenderContext,
    ) -> str:
        """Header/footer bölümlerini startPage değerine göre çizer."""
        parts = []
        for section in sections:
            if not self._udf_section_applies_to_page(section, page_no):
                continue
            for child in section:
                rendered = self._render_udf_element(child, context)
                if rendered:
                    parts.append(rendered)
        return "".join(parts)

    def _udf_section_applies_to_page(self, section: ET.Element, page_no: int) -> bool:
        """UDF header/footer startPage kuralını uygular."""
        start_page = int(max(1, self._safe_float(section.attrib.get("startPage", "1"))))
        return page_no >= start_page

    def _render_udf_page_number_for_sections(
        self,
        sections: list[ET.Element],
        page_no: int,
        total_pages: int,
    ) -> str:
        """Uygun header/footer içinden sayfa numarasını ayrı katman olarak üretir."""
        for section in sections:
            if not self._udf_section_applies_to_page(section, page_no):
                continue
            rendered = self._render_udf_page_number(section, page_no, total_pages)
            if rendered:
                return rendered
        return ""

    def _render_udf_page_number(self, section: ET.Element, page_no: int, total_pages: int) -> str:
        """Footer/header pageNumber-* özniteliklerinden sayfa numarası üretir."""
        if not any(key.startswith("pageNumber-") for key in section.attrib):
            return ""

        fore_str = section.attrib.get("pageNumber-foreStr", "")
        separator = section.attrib.get("pageNumber-seperator", "/")
        text = f"{fore_str}{page_no}{separator}{max(1, total_pages)}"
        styles = [
            "position:absolute",
            "left:50%",
            "bottom:34px",
            "transform:translateX(-50%)",
            "text-align:center",
            "z-index:2",
            "pointer-events:none",
        ]

        family = section.attrib.get("pageNumber-fontFace")
        if family:
            styles.append(f"font-family:'{family}'")
        font_size = self._safe_float(section.attrib.get("pageNumber-fontSize"))
        if font_size > 0:
            styles.append(f"font-size:{self._udf_css_font_size(font_size):.2f}pt")
        if section.attrib.get("pageNumber-fontBold") == "true":
            styles.append("font-weight:700")
        if section.attrib.get("pageNumber-fontItalic") == "true":
            styles.append("font-style:italic")

        return f'<div class="udf-page-number" style="{";".join(styles)}">{escape(text)}</div>'

    def _render_udf_page_background(self, root: ET.Element, context: UDFRenderContext) -> str:
        """Sayfa arka plan görseli veya UYAP sicil filigranı üretir."""
        bg_style = self._extract_udf_page_background_style(root)
        if bg_style:
            return f'<div class="udf-page-background" style="{bg_style}"></div>'

        watermark_text = (context.document_properties.get("uyapsicil") or "").strip()
        if not watermark_text:
            return ""

        items = []
        for row in range(11):
            for col in range(6):
                top = row * 118 - 18
                left = col * 152 - 40
                items.append(
                    f'<span class="udf-watermark-item" style="left:{left}px;top:{top}px">'
                    f'{escape(watermark_text)}</span>'
                )
        return f'<div class="udf-page-watermark">{"".join(items)}</div>'

    def _extract_udf_page_background_style(self, root: ET.Element) -> str:
        """Sayfa arka plan görseli ve boşluklarını üretir."""
        bg_image = root.find("./properties/bgImage")
        if bg_image is None:
            return ""

        image_data = (bg_image.attrib.get("bgImageData") or "").strip()
        if not image_data:
            return ""

        top = self._pt_to_px(self._safe_float(bg_image.attrib.get("bgImageUpMargin")))
        right = self._pt_to_px(self._safe_float(bg_image.attrib.get("bgImageRigtMargin")))
        bottom = self._pt_to_px(self._safe_float(bg_image.attrib.get("bgImageBottomMargin")))
        left = self._pt_to_px(self._safe_float(bg_image.attrib.get("bgImageLeftMargin")))

        return (
            f"background-image:url(data:image/png;base64,{image_data});"
            "background-repeat:no-repeat;"
            f"background-position:{left:.0f}px {top:.0f}px;"
            f"background-size:calc(100% - {left + right:.0f}px) calc(100% - {top + bottom:.0f}px);"
            "opacity:0.24;"
        )

    def _build_udf_table_style(self, element: ET.Element) -> str:
        """Tablo seviyesindeki CSS stilini üretir."""
        styles = []
        border_mode = element.attrib.get("border", "")
        if border_mode == "borderNone":
            styles.append("border:none")
            styles.append("table-layout:fixed")
        return ";".join(styles)

    def _build_udf_row_style(self, row: ET.Element) -> str:
        """Satır yüksekliği gibi row stillerini üretir."""
        styles = []
        height = row.attrib.get("height")
        if height:
            styles.append(f"height:{self._pt_to_px(self._safe_float(height)):.0f}px")
        return ";".join(styles)

    def _build_udf_cell_style(self, cell: ET.Element, table_border_none: bool = False) -> str:
        """Hücre dolgu, hizalama ve kenarlık stillerini üretir."""
        styles = []
        align = cell.attrib.get("align")
        if align == "vcenter":
            styles.append("vertical-align:middle")
        elif align == "bottom":
            styles.append("vertical-align:bottom")
        else:
            styles.append("vertical-align:top")

        fill_color = self._udf_argb_to_css(cell.attrib.get("fillColor"))
        if fill_color:
            styles.append(f"background-color:{fill_color}")

        border_mode = cell.attrib.get("border", "")
        border_style = self._map_udf_border_style(cell.attrib.get("borderStyle"))
        border_width = max(1.0, self._pt_to_px(self._safe_float(cell.attrib.get("borderWidth", "1.0"))))
        border_color = self._udf_argb_to_css(cell.attrib.get("borderColor")) or "#222"
        if table_border_none or border_mode == "borderNone":
            styles.append("border:none")
        else:
            spec = int(self._safe_float(cell.attrib.get("borderSpec", "15")))
            styles.extend(self._expand_udf_border_spec(spec, border_width, border_style, border_color))

        styles.append(f"padding:{self._pt_to_px(5.4):.0f}px")
        return ";".join(styles)

    def _map_udf_border_style(self, border_style: Optional[str]) -> str:
        """UDF borderStyle değerini CSS karşılığına çevirir."""
        mapping = {
            "borderStyle-solid": "solid",
            "borderStyle-dotted": "dotted",
            "borderStyle-dashed": "dashed",
            "borderStyle-double": "double",
        }
        return mapping.get(border_style or "", "solid")

    def _expand_udf_border_spec(self, spec: int, width: float, style: str, color: str) -> list[str]:
        """Bitwise borderSpec alanını CSS kenarlıklarına açar."""
        css_value = f"{width:.0f}px {style} {color}"
        edges = (
            ("top", 1),
            ("right", 2),
            ("bottom", 4),
            ("left", 8),
        )
        styles = []
        for edge, bit in edges:
            styles.append(f"border-{edge}:{css_value}" if spec & bit else f"border-{edge}:none")
        return styles

    def _get_udf_list_marker(self, paragraph: ET.Element, context: UDFRenderContext) -> str:
        """Liste paragrafı için yaklaşık görünen işareti üretir."""
        if paragraph.attrib.get("Bulleted") == "true":
            bullet_type = paragraph.attrib.get("BulletType", "BULLET_TYPE_ELLIPSE")
            bullet_map = {
                "BULLET_TYPE_ELLIPSE": "•",
                "BULLET_TYPE_RECTANGLE": "■",
                "BULLET_TYPE_ARROW": "➤",
                "BULLET_TYPE_DIAMOND": "◆",
                "BULLET_TYPE_DIAMOND_2": "◊",
                "BULLET_TYPE_TRIANGLE": "▲",
                "BULLET_TYPE_RECTANGLE_D": "□",
            }
            return bullet_map.get(bullet_type, "•")
        if paragraph.attrib.get("Numbered") == "true":
            list_id = paragraph.attrib.get("ListId", "default")
            level = self._udf_list_level(paragraph.attrib.get("ListLevel", "1"))
            override = context.list_format_overrides.get(list_id, "")
            if not override and context.pending_list_format:
                override = context.pending_list_format
                context.list_format_overrides[list_id] = override
                context.pending_list_format = ""
            if override == "bullet":
                return "•"

            counter_key = (list_id, level)
            context.list_counters[counter_key] = context.list_counters.get(counter_key, 0) + 1

            # A lower-level item starts a new nested sequence under this item.
            for key in list(context.list_counters):
                key_list_id, key_level = key
                if key_list_id == list_id and key_level > level:
                    del context.list_counters[key]

            counter = context.list_counters[counter_key]
            number_type = paragraph.attrib.get("NumberType", "")
            if (override == "nested-alpha" and level > 1) or self._is_udf_numeric_nested_level(number_type, level):
                number_type = "NUMBER_TYPE_LOWER_LTR"
            return self._format_udf_number_marker(number_type, counter)
        return ""

    def _udf_list_level(self, list_level: str) -> int:
        """UDF ListLevel değerini güvenli biçimde pozitif tamsayıya çevirir."""
        try:
            return max(1, int(float(list_level)))
        except (TypeError, ValueError):
            return 1

    def _format_udf_number_marker(self, number_type: str, value: int) -> str:
        """Numaralı liste için örnek belirteç döndürür."""
        if "ROMAN_BIG" in number_type:
            base = self._to_roman(value).upper()
        elif "ROMAN_SMALL" in number_type or "ROMAN_2" in number_type:
            base = self._to_roman(value).lower()
        elif "CHAR_BIG" in number_type or "UPPER_LTR" in number_type:
            base = chr(ord("A") + ((value - 1) % 26))
        elif "CHAR_SMALL" in number_type or "LOWER_LTR" in number_type:
            base = chr(ord("a") + ((value - 1) % 26))
        elif "BULLET" in number_type:
            return "•"
        else:
            base = str(value)

        if "PARENTHESIS" in number_type or "PARANTHESE" in number_type:
            return f"{base})"
        return f"{base}."

    def _is_udf_numeric_nested_level(self, number_type: str, level: int) -> bool:
        """UYAP örneklerinde numeric gelen alt fıkraları harfli gösterir."""
        if level <= 1:
            return False
        normalized = (number_type or "").upper()
        return normalized in {
            "NUMBER_TYPE_NUMBER_DOT",
            "NUMBER_TYPE_NUMBER_DOT_2",
            "NUMBER_TYPE_NUMBER",
        }

    def _to_roman(self, value: int) -> str:
        """Pozitif sayıyı roma rakamına çevirir."""
        numerals = (
            (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"),
            (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
            (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"),
        )
        result = []
        remaining = max(1, value)
        for number, symbol in numerals:
            while remaining >= number:
                result.append(symbol)
                remaining -= number
        return "".join(result)

    def _udf_argb_to_css(self, value: Optional[str]) -> str:
        """İşaretli ARGB tam sayıyı CSS rgba/rgb değerine çevirir."""
        if value is None or value == "":
            return ""
        try:
            raw = int(float(value)) & 0xFFFFFFFF
        except (TypeError, ValueError):
            return ""

        alpha = (raw >> 24) & 0xFF
        red = (raw >> 16) & 0xFF
        green = (raw >> 8) & 0xFF
        blue = raw & 0xFF

        if alpha == 0xFF:
            return f"rgb({red}, {green}, {blue})"
        if alpha == 0:
            return ""
        return f"rgba({red}, {green}, {blue}, {alpha / 255:.3f})"

    def _pt_to_px(self, value: float) -> float:
        """Punto değerini CSS piksele çevirir."""
        return value * (96.0 / 72.0)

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
        if self.package.package_type == "udf":
            return self.file_name
        if self.attachment == self.package.main_document:
            return "Üst Yazı"
        return f"Ek: {self.file_name}"
