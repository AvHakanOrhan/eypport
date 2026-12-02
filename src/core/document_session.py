"""
document_session.py — Belge Oturum Yönetimi

Her açık sekme için bir DocumentSession örneği.
Önbellek zinciri ve görüntüleme durumunu yönetir.
"""

import os
import io
import re
import json
import string
import struct
import math
import zipfile
import base64
import zlib
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html import escape, unescape
from html.parser import HTMLParser
from urllib.parse import quote, urlparse
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Optional

from PySide6.QtGui import QPixmap

from .models import EYPPackage, EYPAttachment
from .pdf_renderer import PDFRenderer


def _tr_lower(text: str) -> str:
    """Türkçe İ/I harflerini bozmadan küçük harfe çevirir."""
    if not text:
        return ""
    return text.replace("İ", "i").replace("I", "ı").lower()


def _sanitize_base64(data: str) -> str:
    """Base64 görsel verisinden geçersiz/enjekte karakterleri temizler."""
    if not data:
        return ""
    return re.sub(r"[^A-Za-z0-9+/=]", "", data)


def _detect_base64_image_mime(b64_data: str) -> str:
    """Base64 görsel başlık baytlarından gerçek MIME türünü tespit eder."""
    if not b64_data:
        return "image/png"
    try:
        prefix = b64_data[:32]
        pad = (-len(prefix)) % 4
        head = base64.b64decode(prefix + ("=" * pad), validate=False)
        if head.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if head.startswith((b"GIF87a", b"GIF89a")):
            return "image/gif"
        if head.startswith(b"RIFF") and len(head) >= 12 and head[8:12] == b"WEBP":
            return "image/webp"
        if head.startswith(b"BM"):
            return "image/bmp"
    except Exception:
        pass
    return "image/png"


def _sanitize_css_font_family(family: str) -> str:
    """CSS font-family değerini enjeksiyon/tırnak kırılmasına karşı temizler."""
    if not family:
        return ""
    cleaned = re.sub(r"""['";{}<>\\/\r\n]""", "", str(family)).strip()
    return cleaned[:80]


class _SafeTableHTMLSanitizer(HTMLParser):
    """<data> içindeki gömülü HTML tabloları için beyaz-liste (allowlist) temizleyici."""

    ALLOWED_TAGS = {
        "table", "thead", "tbody", "tfoot", "tr", "th", "td",
        "div", "span", "p", "br", "b", "strong", "i", "em", "u",
        "small", "sub", "sup", "hr", "ul", "ol", "li", "center",
    }
    VOID_TAGS = {"br", "hr"}
    ALLOWED_ATTRS = {"colspan", "rowspan", "align", "valign"}
    SAFE_STYLE_PROPS = {
        "text-align", "font-weight", "font-style", "text-decoration",
        "vertical-align", "white-space", "padding", "padding-left",
        "padding-right", "padding-top", "padding-bottom", "width",
        "border", "border-top", "border-bottom", "border-left",
        "border-right", "border-collapse", "font-size", "color",
        "background-color",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._out: list[str] = []
        self._skip_depth = 0
        self._in_td = 0

    def _filter_style(self, raw_style: str) -> str:
        if not raw_style:
            return ""
        safe_decls: list[str] = []
        for decl in raw_style.split(";"):
            if ":" not in decl:
                continue
            prop, val = decl.split(":", 1)
            prop_l = prop.strip().lower()
            val_s = val.strip()
            if prop_l not in self.SAFE_STYLE_PROPS:
                continue
            val_low = val_s.lower()
            if any(bad in val_low for bad in ("url(", "expression(", "javascript:", "vbscript:", "@import", "behavior:")):
                continue
            if re.search(r"""[<>"'\\]""", val_s):
                continue
            safe_decls.append(f"{prop_l}:{val_s}")
        return ";".join(safe_decls)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]):
        t = tag.lower()
        if t in ("script", "style", "iframe", "object", "embed", "applet", "svg", "math"):
            self._skip_depth += 1
            return
        if self._skip_depth > 0 or t not in self.ALLOWED_TAGS:
            return
        safe_attrs: list[str] = []
        for k, v in attrs:
            kl = (k or "").lower()
            if kl in self.ALLOWED_ATTRS and v is not None:
                if kl in ("colspan", "rowspan"):
                    if re.fullmatch(r"\d{1,3}", v.strip()):
                        safe_attrs.append(f' {kl}="{v.strip()}"')
                else:
                    safe_attrs.append(f' {kl}="{escape(v.strip(), quote=True)}"')
            elif kl == "style" and v:
                filtered = self._filter_style(v)
                if filtered:
                    safe_attrs.append(f' style="{escape(filtered, quote=True)}"')
        if t in ("td", "th"):
            self._in_td += 1
        self._out.append(f"<{t}{''.join(safe_attrs)}>")

    def handle_endtag(self, tag: str):
        t = tag.lower()
        if t in ("script", "style", "iframe", "object", "embed", "applet", "svg", "math"):
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0 or t not in self.ALLOWED_TAGS or t in self.VOID_TAGS:
            return
        if t in ("td", "th") and self._in_td > 0:
            self._in_td -= 1
        self._out.append(f"</{t}>")

    def handle_data(self, data: str):
        if self._skip_depth > 0 or not data:
            return
        escaped = escape(data)
        if self._in_td > 0:
            escaped = escaped.replace("\r\n", "\n").replace("\n", "<br>")
        self._out.append(escaped)

    def get_html(self) -> str:
        return "".join(self._out)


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
    shared_colon_column_px: float = 0.0
    list_continuation_left_indent: float = 0.0
    current_section_tag: str = ""
    current_section_start_page: int = 1
    data_fields: dict[str, str] = field(default_factory=dict)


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
    PDF renderer, önbellek ve navigasyon durumunu tutar.
    """

    # Önbellek limitleri
    PIXMAP_CACHE_MAX = 24
    UDF_FONT_SCALE = 1.0
    UDF_LAYOUT_DEBUG = os.getenv("EYP_UDF_LAYOUT_DEBUG", "0").strip().lower() in {"1", "true", "yes", "on"}
    UDF_PAGE_BOTTOM_GUARD_PX = 12.0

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
        self._udf_padding_px: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
        self._udf_header_offset_px: float = self._pt_to_px(20.0)
        self._udf_footer_offset_px: float = self._pt_to_px(20.0)
        self._udf_page_size_mm: tuple[str, str] = ("210mm", "297mm")
        self._text_content: Optional[str] = None

        # PDF Renderer
        self._pdf_renderer: Optional[PDFRenderer] = None

        # Sayfa önbelleği: (page_index, dpi) -> QPixmap
        self._pixmap_cache: OrderedDict[tuple[int, int], QPixmap] = OrderedDict()

        # PDF ise renderer'ı başlat
        if self.category == 'pdf':
            self._init_pdf()
        elif self.category == 'image':
            self.total_pages = 1
        elif self.category in ['xml', 'text', 'signature', 'udf', 'eml']:
            pass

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
        """PDF veya Resim gibi gÃ¶rsel bir belge mi?"""
        return self.is_pdf or self.is_image
    
    @property
    def is_text(self) -> bool:
        return self.category == 'text'
        
    @property
    def is_html(self) -> bool:
        return self.category == 'html'

    @property
    def is_eml(self) -> bool:
        return self.category == 'eml' or self.file_name.lower().endswith('.eml')
    
    @property
    def is_sig_card(self) -> bool:
        return self.category == 'sig_card'
    
    @property
    def has_multiple_pages(self) -> bool:
        return self.total_pages > 1
    
    def get_signature_card_html(self, for_print: bool = False) -> str:
        """
        EYP / KEP paketi imza, mühür, kurum ve dosya özeti doğrulama raporu.
        TIF PORT tasarım standardına uygun, açık/koyu tema destekli ve yalnızca
        gerçekleştirilen teknik kontrolleri dürüstçe raporlar.
        """
        if not self.package or not self.package.metadata:
            return self._wrap_html_pre("Üstveri bulunamadı.")

        from ..utils.theme_manager import ThemeManager

        meta = self.package.metadata
        tm = ThemeManager.instance()
        is_dark = tm.is_dark and not for_print
        c = tm.colors

        # Renk paleti (Açık / Koyu tema uyumlu)
        bg_page = "#FFFFFF" if for_print else c["BG_WORKSPACE"]
        bg_card = "#FFFFFF" if for_print else c["BG_CARD"]
        bg_header = "#F8FAFC" if (for_print or not is_dark) else "#162033"
        bg_subtle = "#F8FAFC" if (for_print or not is_dark) else "#162033"
        border_col = "#E2E8F0" if (for_print or not is_dark) else "#334155"
        text_main = "#1E293B" if (for_print or not is_dark) else "#F1F5F9"
        text_muted = "#64748B" if (for_print or not is_dark) else "#94A3B8"
        navy_col = "#192A48" if (for_print or not is_dark) else "#E2E8F0"
        accent_col = "#234A83" if (for_print or not is_dark) else "#60A5FA"
        accent_soft = "#EDF3FF" if (for_print or not is_dark) else "#1E3A5F"
        ok_fg = "#065F46" if not is_dark else "#34D399"
        ok_bg = "#ECFDF5" if not is_dark else "#064E3B"
        ok_bd = "#A7F3D0" if not is_dark else "#065F46"
        err_fg = "#991B1B" if not is_dark else "#F87171"
        err_bg = "#FEF2F2" if not is_dark else "#450A0A"
        err_bd = "#FECACA" if not is_dark else "#7F1D1D"
        neu_fg = "#475569" if not is_dark else "#CBD5E1"
        neu_bg = "#F1F5F9" if not is_dark else "#334155"
        neu_bd = "#CBD5E1" if not is_dark else "#475569"

        def _fmt_dt(raw: str) -> str:
            val = (raw or "").strip()
            if not val:
                return ""
            if "T" in val:
                try:
                    date_part, time_part = val.split("T", 1)
                    y, m, d = date_part.split("-")[:3]
                    hms = time_part.split(".")[0].split("+")[0].split("Z")[0]
                    return f"{d}.{m}.{y} {hms}"
                except Exception:
                    return val
            return val

        # ── 1. Elektronik İmza Bilgileri ──
        actual_signers = list(meta.signer_certs) if meta.signer_certs else []
        if not actual_signers and meta.signer_name:
            actual_signers = [{
                "name": meta.signer_name,
                "title": meta.signer_title,
                "serial": "",
                "issuer": "",
                "organization": "",
                "unit": "",
                "date": meta.date,
            }]

        signers_blocks = []
        for s in actual_signers:
            s_name = (s.get("name") or "Bilinmiyor").strip()
            s_title = (s.get("title") or meta.signer_title or "").strip()
            s_serial = (s.get("serial") or "").strip()
            s_issuer = (s.get("issuer") or "").strip()
            s_org = (s.get("organization") or "").strip()
            s_unit = (s.get("unit") or "").strip()
            s_date = _fmt_dt(s.get("date") or meta.date or "")

            details = []
            if s_title:
                details.append(("Unvan", s_title))
            if s_org:
                details.append(("Kurum", s_org))
            if s_unit:
                details.append(("Birim", s_unit))
            if s_issuer:
                details.append(("Sertifika Makamı", s_issuer))
            if s_serial:
                details.append(("Sertifika Seri No", s_serial))
            if s_date:
                details.append(("Beyan Edilen İmza Zamanı", s_date))

            rows_html = "".join(
                f'<div class="kv-row"><span class="kv-label">{escape(k)}</span>'
                f'<span class="kv-val">{escape(v)}</span></div>'
                for k, v in details
            )
            signers_blocks.append(
                f'<div class="entity-block">'
                f'<div class="entity-name">{escape(s_name)}</div>'
                f'{rows_html}'
                f'</div>'
            )

        signers_html = (
            "".join(signers_blocks)
            if signers_blocks
            else '<div class="empty-note">Elektronik imza kaydı bulunamadı.</div>'
        )

        # ── 2. Elektronik Mühür Bilgileri ──
        sealer_blocks = []
        if meta.sealer_certs:
            for m in meta.sealer_certs:
                m_name = (m.get("name") or "Bilinmiyor").strip()
                m_serial = (m.get("serial") or "").strip()
                m_issuer = (m.get("issuer") or "").strip()
                m_org = (m.get("organization") or "").strip()
                m_unit = (m.get("unit") or "").strip()

                details = []
                if m_org:
                    details.append(("Kurum", m_org))
                if m_unit:
                    details.append(("Birim", m_unit))
                if m_issuer:
                    details.append(("Sertifika Makamı", m_issuer))
                if m_serial:
                    details.append(("Sertifika Seri No", m_serial))

                rows_html = "".join(
                    f'<div class="kv-row"><span class="kv-label">{escape(k)}</span>'
                    f'<span class="kv-val">{escape(v)}</span></div>'
                    for k, v in details
                )
                sealer_blocks.append(
                    f'<div class="entity-block">'
                    f'<div class="entity-name">{escape(m_name)}</div>'
                    f'{rows_html}'
                    f'</div>'
                )
        else:
            sealer_name = (meta.sealer_name or "").strip()
            if sealer_name and sealer_name != "Belirtilmedi":
                sealer_blocks.append(
                    f'<div class="entity-block">'
                    f'<div class="entity-name">{escape(sealer_name)}</div>'
                    f'<div class="kv-row"><span class="kv-label">Kaynak</span>'
                    f'<span class="kv-val">Paket üstveri kaydı (XML)</span></div>'
                    f'</div>'
                )

        sealer_html = (
            "".join(sealer_blocks)
            if sealer_blocks
            else '<div class="empty-note">Elektronik mühür bilgisi bulunamadı.</div>'
        )

        # ── 3. Paraflayanlar (varsa) ──
        all_paraphers = list(meta.paraf_certs) if meta.paraf_certs else []
        if not all_paraphers and meta.paraphers:
            for p in meta.paraphers:
                all_paraphers.append({
                    "name": p.get("name", ""),
                    "title": p.get("title", ""),
                    "date": p.get("date", ""),
                    "serial": "",
                })

        paraf_section_html = ""
        if all_paraphers:
            paraf_blocks = []
            for p in all_paraphers:
                p_name = (p.get("name") or "Bilinmiyor").strip()
                p_title = (p.get("title") or "").strip()
                p_date = _fmt_dt(p.get("date") or "")
                p_serial = (p.get("serial") or "").strip()

                p_details = []
                if p_title:
                    p_details.append(("Unvan", p_title))
                if p_serial:
                    p_details.append(("Seri No", p_serial))
                if p_date:
                    p_details.append(("Beyan Edilen Zaman", p_date))

                p_rows = "".join(
                    f'<div class="kv-row"><span class="kv-label">{escape(k)}</span>'
                    f'<span class="kv-val">{escape(v)}</span></div>'
                    for k, v in p_details
                )
                paraf_blocks.append(
                    f'<div class="entity-block">'
                    f'<div class="entity-name">{escape(p_name)}</div>'
                    f'{p_rows}'
                    f'</div>'
                )
            paraf_section_html = (
                '<div class="section">'
                '<div class="section-title">Belgedeki Paraflar</div>'
                f'{"".join(paraf_blocks)}'
                '</div>'
            )

        # ── 4. Paket ve Kurum Bilgileri ──
        preparer = (meta.preparer_name or "").strip()
        if not preparer or preparer == "Belirtilmedi":
            preparer = (meta.sender or "").strip() or "Belirtilmedi"
        if meta.preparer_title and meta.preparer_title.strip():
            preparer = f"{preparer} ({meta.preparer_title.strip()})"

        is_kep_or_eml = self.package.package_type in ("kep", "eml")
        pkg_version = (
            "KEP / EML"
            if is_kep_or_eml
            else (f"EYP {meta.version}" if meta.version else "EYP")
        )
        kep_val = (meta.kep_address or "").strip() or "Belirtilmedi"
        detsis_val = (meta.sender_detsis or "").strip() or "Belirtilmedi"
        sec_val = (meta.security_category or "").strip() or "Belirtilmedi"

        pkg_rows = [
            ("Belgeyi Hazırlayan", preparer),
            ("KEP Adresi", kep_val),
            ("DETSİS Numarası", detsis_val),
            ("Güvenlik Derecesi", sec_val),
            ("Paket Sürümü", pkg_version),
        ]
        pkg_rows_html = "".join(
            f'<div class="kv-row"><span class="kv-label">{escape(k)}</span>'
            f'<span class="kv-val">{escape(v)}</span></div>'
            for k, v in pkg_rows
        )

        # ── 5. Dosya Özetleri (SHA-512) ──
        digest_html = ""
        if meta.digests:
            priority_tokens = ("ustyazi", "ustveri", "nihaiustveri", "imzacades", "muhurcades", "parafimzacades")

            def _digest_sort_key(item):
                fname = item[0].lower()
                for idx, tok in enumerate(priority_tokens):
                    if tok in fname:
                        return (0, idx, fname)
                return (1, 0, fname)

            rows = []
            for idx, (file_name, digest) in enumerate(sorted(meta.digests.items(), key=_digest_sort_key)):
                digest_clean = (digest or "").strip()
                if not digest_clean:
                    continue
                rows.append(
                    f'<div class="digest-row">'
                    f'<div class="digest-top">'
                    f'<span class="digest-name">{escape(file_name)}</span>'
                    f'<button type="button" class="copy-btn" onclick="copyDigest(\'dg_{idx}\', this)">Kopyala</button>'
                    f'</div>'
                    f'<div id="dg_{idx}" class="digest-hash">{escape(digest_clean)}</div>'
                    f'</div>'
                )
            digest_html = (
                "".join(rows)
                if rows
                else '<div class="empty-note">Özet bilgisi bulunamadı.</div>'
            )
        else:
            digest_html = '<div class="empty-note">Özet bilgisi bulunamadı.</div>'

        # ── 6. Dürüst Doğrulama Göstergeleri (3 ayrı teknik kontrol) ──
        has_any_sig = bool(actual_signers or meta.sealer_certs or all_paraphers)
        has_any_cert = bool(meta.signer_certs or meta.sealer_certs or meta.paraf_certs)
        status_lower = _tr_lower(self.package.signature_status or "")

        # (a) Kriptografik İmza Doğrulaması: Uygulama yalnızca metadata/sertifika okur
        if has_any_sig:
            sig_check_cls = "pill-neutral"
            sig_check_txt = "Kontrol edilmedi (Salt okuma)"
        else:
            sig_check_cls = "pill-neutral"
            sig_check_txt = "İmza kaydı bulunamadı"

        # (b) Sertifika Doğrulaması: X.509 alanları okunur; güven zinciri/OCSP/CRL kontrol edilmez
        if has_any_cert:
            cert_check_cls = "pill-neutral"
            cert_check_txt = "Bilgi okundu (Güven zinciri kontrol edilmedi)"
        else:
            cert_check_cls = "pill-neutral"
            cert_check_txt = "Sertifika bulunamadı"

        # (c) Dosya Bütünlüğü (SHA-512): Yalnızca paketozeti.xml / NihaiOzet.xml kontrolü geçtiyse yeşil
        if self.package.is_valid is False or "uyuşmazlığ" in status_lower or "uyuşmazlık" in status_lower or "hata" in status_lower:
            hash_check_cls = "pill-error"
            hash_check_txt = "Uyuşmazlık tespit edildi"
        elif self.package.is_valid is True and ("doğrulandı" in status_lower or "verified" in status_lower):
            hash_check_cls = "pill-ok"
            hash_check_txt = "Doğrulandı"
        else:
            hash_check_cls = "pill-neutral"
            hash_check_txt = "Kontrol edilmedi"

        card_subtitle = (
            f"KEP / E-Posta İletisi • {escape(self.package.file_name)}"
            if is_kep_or_eml
            else f"{escape(pkg_version)} • {escape(self.package.file_name)}"
        )

        verify_link_html = ""
        if meta.verification_url:
            v_url = meta.verification_url.strip()
            v_scheme = urlparse(v_url).scheme.lower()
            if v_scheme in ("http", "https"):
                verify_link_html = (
                    f'<a class="verify-link" href="{escape(v_url, quote=True)}">'
                    f'e-Devlet Belge Doğrulama</a>'
                )

        css = f"""
        * {{ box-sizing: border-box; }}
        body {{
            margin: 0;
            padding: 16px;
            background: {bg_page};
            font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
            font-size: 13px;
            line-height: 1.45;
            color: {text_main};
        }}
        .report-wrap {{
            max-width: 780px;
            margin: 0 auto;
        }}
        .card {{
            background: {bg_card};
            border: 1px solid {border_col};
            border-radius: 6px;
            overflow: hidden;
        }}
        .card-header {{
            background: {bg_header};
            padding: 14px 16px;
            border-bottom: 1px solid {border_col};
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
            flex-wrap: wrap;
        }}
        .header-left {{
            min-width: 0;
            flex: 1;
        }}
        .header-title {{
            margin: 0;
            font-size: 15px;
            font-weight: 700;
            color: {navy_col};
        }}
        .header-sub {{
            margin: 2px 0 0 0;
            font-size: 12px;
            color: {text_muted};
            word-break: break-word;
        }}
        .verify-link {{
            display: inline-block;
            color: {accent_col};
            background: {accent_soft};
            border: 1px solid {border_col};
            border-radius: 6px;
            padding: 5px 10px;
            font-size: 12px;
            font-weight: 600;
            text-decoration: none;
            white-space: nowrap;
        }}
        .verify-link:hover {{
            text-decoration: underline;
        }}
        .status-strip {{
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 8px;
            padding: 12px 16px;
            border-bottom: 1px solid {border_col};
            background: {bg_card};
        }}
        .status-cell {{
            display: flex;
            flex-direction: column;
            gap: 4px;
            padding: 8px 10px;
            background: {bg_subtle};
            border: 1px solid {border_col};
            border-radius: 6px;
        }}
        .status-label {{
            font-size: 11px;
            font-weight: 600;
            color: {text_muted};
        }}
        .pill {{
            display: inline-block;
            align-self: flex-start;
            font-size: 11px;
            font-weight: 600;
            padding: 2px 8px;
            border-radius: 4px;
            border: 1px solid transparent;
        }}
        .pill-ok {{
            background: {ok_bg};
            color: {ok_fg};
            border-color: {ok_bd};
        }}
        .pill-error {{
            background: {err_bg};
            color: {err_fg};
            border-color: {err_bd};
        }}
        .pill-neutral {{
            background: {neu_bg};
            color: {neu_fg};
            border-color: {neu_bd};
        }}
        .section {{
            padding: 12px 16px;
            border-bottom: 1px solid {border_col};
        }}
        .section:last-child {{
            border-bottom: none;
        }}
        .section-title {{
            font-size: 13px;
            font-weight: 700;
            color: {navy_col};
            margin: 0 0 8px 0;
        }}
        .entity-block {{
            padding: 6px 0;
            border-bottom: 1px solid {border_col};
        }}
        .entity-block:first-of-type {{
            padding-top: 0;
        }}
        .entity-block:last-of-type {{
            border-bottom: none;
            padding-bottom: 0;
        }}
        .entity-name {{
            font-size: 13px;
            font-weight: 600;
            color: {text_main};
            margin-bottom: 4px;
        }}
        .kv-row {{
            display: flex;
            align-items: baseline;
            gap: 12px;
            padding: 3px 0;
        }}
        .kv-label {{
            width: 175px;
            flex-shrink: 0;
            font-size: 12px;
            color: {text_muted};
        }}
        .kv-val {{
            flex: 1;
            min-width: 0;
            font-size: 12px;
            color: {text_main};
            word-break: break-word;
            user-select: text;
        }}
        .empty-note {{
            font-size: 12px;
            color: {text_muted};
            padding: 2px 0;
        }}
        .digest-row {{
            padding: 6px 0;
            border-bottom: 1px solid {border_col};
        }}
        .digest-row:first-child {{
            padding-top: 0;
        }}
        .digest-row:last-child {{
            border-bottom: none;
            padding-bottom: 0;
        }}
        .digest-top {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            margin-bottom: 3px;
        }}
        .digest-name {{
            font-size: 12px;
            font-weight: 600;
            color: {text_main};
            word-break: break-all;
        }}
        .copy-btn {{
            background: {bg_subtle};
            color: {accent_col};
            border: 1px solid {border_col};
            border-radius: 4px;
            padding: 2px 8px;
            font-size: 11px;
            font-weight: 600;
            cursor: pointer;
            flex-shrink: 0;
        }}
        .copy-btn:hover {{
            background: {accent_soft};
        }}
        .digest-hash {{
            font-family: 'Cascadia Mono', 'Consolas', monospace;
            font-size: 11px;
            color: {text_muted};
            word-break: break-all;
            user-select: all;
            line-height: 1.4;
        }}
        .disclaimer {{
            padding: 10px 16px;
            background: {bg_subtle};
            border-top: 1px solid {border_col};
            font-size: 11px;
            color: {text_muted};
        }}
        @media (max-width: 640px) {{
            .status-strip {{ grid-template-columns: 1fr; }}
            .kv-row {{ flex-direction: column; gap: 2px; }}
            .kv-label {{ width: auto; }}
        }}
        @media print {{
            @page {{ margin: 14mm; }}
            body {{ background: #FFFFFF !important; padding: 0 !important; }}
            .report-wrap {{ max-width: 100% !important; }}
            .card {{ border: 1px solid #CBD5E1 !important; border-radius: 0 !important; }}
            .verify-link, .copy-btn {{ display: none !important; }}
        }}
        """

        copy_script = """
        <script>
        function _fallbackCopy(txt, btn) {
            try {
                var ta = document.createElement("textarea");
                ta.value = txt;
                ta.style.position = "fixed";
                ta.style.opacity = "0";
                document.body.appendChild(ta);
                ta.select();
                document.execCommand("copy");
                document.body.removeChild(ta);
                var orig = btn.innerText;
                btn.innerText = "Kopyalandı";
                setTimeout(function() { btn.innerText = orig; }, 1400);
            } catch (e) {}
        }
        function copyDigest(id, btn) {
            var el = document.getElementById(id);
            if (!el) return;
            var txt = el.innerText || el.textContent || "";
            if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(txt).then(function() {
                    var orig = btn.innerText;
                    btn.innerText = "Kopyalandı";
                    setTimeout(function() { btn.innerText = orig; }, 1400);
                }).catch(function() {
                    _fallbackCopy(txt, btn);
                });
            } else {
                _fallbackCopy(txt, btn);
            }
        }
        </script>
        """

        html = f"""<!DOCTYPE html>
<html lang="tr">
<head>
    <meta charset="utf-8">
    <style>{css}</style>
    {copy_script}
</head>
<body>
    <div class="report-wrap">
        <div class="card">
            <div class="card-header">
                <div class="header-left">
                    <h2 class="header-title">İmza ve Mühür Bilgileri</h2>
                    <p class="header-sub">{card_subtitle}</p>
                </div>
                {verify_link_html}
            </div>

            <div class="status-strip">
                <div class="status-cell">
                    <span class="status-label">Elektronik İmza Doğrulaması</span>
                    <span class="pill {sig_check_cls}">{escape(sig_check_txt)}</span>
                </div>
                <div class="status-cell">
                    <span class="status-label">Sertifika Doğrulaması</span>
                    <span class="pill {cert_check_cls}">{escape(cert_check_txt)}</span>
                </div>
                <div class="status-cell">
                    <span class="status-label">Dosya Bütünlüğü (SHA-512)</span>
                    <span class="pill {hash_check_cls}">{escape(hash_check_txt)}</span>
                </div>
            </div>

            <div class="section">
                <div class="section-title">Elektronik İmza</div>
                {signers_html}
            </div>

            <div class="section">
                <div class="section-title">Elektronik Mühür</div>
                {sealer_html}
            </div>

            {paraf_section_html}

            <div class="section">
                <div class="section-title">Paket ve Kurum Bilgileri</div>
                {pkg_rows_html}
            </div>

            <div class="section">
                <div class="section-title">Dosya Özetleri (SHA-512)</div>
                {digest_html}
            </div>

            <div class="disclaimer">
                Not: EYP Port yalnızca paket içindeki üstveri, sertifika ve özet alanlarını okur; EYP paketlerinde
                paketozeti.xml mevcutsa SHA-512 dosya bütünlüğünü kontrol eder. Kriptografik imza geçerliliği ve
                sertifika güven zinciri doğrulaması yapılmaz.
            </div>
        </div>
    </div>
</body>
</html>"""
        return html
    
    def get_current_pixmap(self, dpi: int = 192) -> Optional[QPixmap]:
        """Mevcut sayfanın pixmap'ini döndürür."""
        return self.get_page_pixmap(self.current_page, dpi)

    def get_page_pixmap(self, page_index: int, dpi: int = 192, for_print: bool = False) -> Optional[QPixmap]:
        """
        Belirtilen sayfanın pixmap'ini döndürür.
        Önbellek anahtarı (page_index, dpi) çiftidir.
        """
        # Resim ise doğrudan dosyayı oku
        if self.is_image:
            if page_index == 0:
                img_key = (0, 0)
                if img_key in self._pixmap_cache:
                    return self._pixmap_cache[img_key]

                pixmap = QPixmap(self.file_path)
                if not pixmap.isNull():
                    self._pixmap_cache[img_key] = pixmap
                return pixmap
            return None

        if not self.is_pdf:
            return None

        if for_print:
            return self._pdf_renderer.render_page(page_index, dpi, for_print=True)

        cache_key = (page_index, int(dpi))
        if cache_key in self._pixmap_cache:
            self._pixmap_cache.move_to_end(cache_key)
            return self._pixmap_cache[cache_key]

        # Render et
        pixmap = self._pdf_renderer.render_page(page_index, dpi)
        if pixmap:
            self._pixmap_cache[cache_key] = pixmap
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

    def set_rotation(self, degrees: int):
        """Rotasyonu ayarlar (0, 90, 180, 270)."""
        self.rotation = degrees % 360

    def get_xml_content(self) -> str:
        """XML dosyasını okur ve pretty-print formatında döndürür."""
        if not self.is_xml:
            return ""

        try:
            # Önce metni güvenli şekilde oku
            content = self._read_safe_text()
            if content.startswith("Hata: Binary Content"):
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

    @property
    def is_dava_xml(self) -> bool:
        """Dosya bilgileri XML'i <dava> köklü UYAP formatında mı?"""
        if not self.is_xml:
            return False
        try:
            with open(self.file_path, "rb") as f:
                first_bytes = f.read(1024).decode("utf-8", errors="replace")
            return bool(re.search(r"<(?:[A-Za-z0-9_]+:)?dava[\s>]", first_bytes, re.IGNORECASE))
        except Exception:
            return False

    def get_dava_bilgileri_html(self) -> str:
        """<dava> köklü dosya bilgileri XML'ini HTML kart görünümüne çevirir."""
        import xml.etree.ElementTree as _ET
        from html import escape as _esc
        try:
            tree = _ET.parse(self.file_path)
            root = tree.getroot()

            def txt(path):
                e = root.find(path)
                return _esc(e.text.strip()) if e is not None and e.text else "\u2014"

            mahkeme   = txt("birim/adi")
            dosya_no  = txt("dosyabilgileri/dosyano")
            dosya_tur = txt("dosyabilgileri/dosyatur")
            barkod    = txt("barkodNo")

            rol_renk = {
                "davaci":   ("#1D4ED8", "#EFF6FF"),
                "davali":   ("#B45309", "#FFFBEB"),
                "alacakli": ("#1D4ED8", "#EFF6FF"),
                "borclu":   ("#B45309", "#FFFBEB"),
                "vekil":    ("#059669", "#ECFDF5"),
                "mudahil":  ("#7C3AED", "#F5F3FF"),
            }

            def rol_stil(rol_raw):
                key = _tr_lower(rol_raw)
                for fr, to in [("\u0131","i"),("\u00fc","u"),("\u00f6","o"),("\u015f","s"),("\u011f","g"),("\u00e7","c")]:
                    key = key.replace(fr, to)
                key = key.replace(" ", "")
                for k, (fg, bg) in rol_renk.items():
                    if k in key:
                        return fg, bg
                return "#475569", "#F1F5F9"

            taraf_rows = ""
            for taraf in root.findall(".//taraf"):
                ad_e  = taraf.find("tarafadi")
                rol_e = taraf.find("tarafrolu")
                ad  = _esc(ad_e.text.strip())  if ad_e  is not None and ad_e.text  else "\u2014"
                rol = _esc(rol_e.text.strip()) if rol_e is not None and rol_e.text else "\u2014"
                fg, bg = rol_stil(rol_e.text.strip() if rol_e is not None and rol_e.text else "")
                taraf_rows += (
                    f"<tr>"
                    f'<td style="padding:9px 14px;border-bottom:1px solid #F1F5F9;font-weight:600;color:#0F172A">{ad}</td>'
                    f'<td style="padding:9px 14px;border-bottom:1px solid #F1F5F9;">'
                    f'<span style="background:{bg};color:{fg};padding:2px 10px;border-radius:12px;font-size:11px;font-weight:700">{rol}</span>'
                    f"</td></tr>"
                )

            css = (
                "body{margin:0;padding:24px;background:#F1F5F9;"
                "font-family:'Segoe UI',Inter,sans-serif;color:#1E293B;font-size:13px}"
                ".card{background:#fff;border:1px solid #E2E8F0;border-radius:12px;"
                "padding:20px 24px;margin-bottom:16px;box-shadow:0 2px 8px rgba(15,23,42,.06)}"
                ".card-title{font-size:10px;font-weight:800;letter-spacing:1px;color:#94A3B8;"
                "margin-bottom:14px}"
                ".row{display:flex;align-items:flex-start;margin-bottom:10px;gap:12px}"
                ".lbl{min-width:110px;font-size:11px;font-weight:700;color:#64748B;"
                "letter-spacing:.4px;padding-top:4px}"
                ".val{flex:1;background:#F8FAFC;border:1px solid #E2E8F0;border-radius:6px;"
                "padding:6px 12px;font-size:12px;color:#0F172A}"
                "table{width:100%;border-collapse:collapse}"
                "th{text-align:left;font-size:10px;font-weight:700;color:#94A3B8;"
                "letter-spacing:.5px;padding:0 14px 8px;"
                "border-bottom:2px solid #E2E8F0}"
            )
            return (
                f'<!DOCTYPE html><html><head><meta charset="utf-8">'
                f"<style>{css}</style></head><body>"
                f'<div class="card">'
                f'<div class="card-title">DOSYA BİLGİLERİ</div>'
                f'<div class="row"><span class="lbl">MAHKEME</span><span class="val">{mahkeme}</span></div>'
                f'<div class="row"><span class="lbl">DOSYA NO</span><span class="val">{dosya_no}</span></div>'
                f'<div class="row"><span class="lbl">TÜRÜ</span><span class="val">{dosya_tur}</span></div>'
                f'<div class="row"><span class="lbl">BARKOD</span><span class="val">{barkod}</span></div>'
                f"</div>"
                f'<div class="card">'
                f'<div class="card-title">TARAFLAR</div>'
                f"<table><tr><th>AD SOYAD / UNVAN</th><th>ROLÜ</th></tr>"
                f"{taraf_rows}"
                f"</table></div>"
                f"</body></html>"
            )
        except Exception as e:
            return f"<pre>Dosya bilgileri okunamadı: {_esc(str(e))}</pre>"

    def get_text_content(self) -> str:
        """Metin/HTML dosyasını (veya önceden ayrıştırılmış EML önbelleğini) okur."""
        if self._text_content is not None:
            return self._text_content
        content = self._read_safe_text()
        if content.startswith("Hata: Binary Content"):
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

    def get_signature_html(self) -> str:
        """İmza dosyasını şık bir HTML kartı olarak döndürür."""
        if not self.is_signature:
            return ""

        if not os.path.exists(self.file_path):
            return self._wrap_html_pre("İmza dosyası bulunamadı.")

        try:
            with open(self.file_path, 'rb') as f:
                data = f.read()
        except Exception as e:
            return self._wrap_html_pre(f"İmza dosyası okunamadı: {e}")

        info = self._extract_signature_info(data)
        
        # Eğer bilgi çıkarılamadıysa hex dump'a dön
        if not info.get("signer") and not info.get("issuer"):
            return self._wrap_html_pre(self.get_signature_content())

        # HTML Şablonu
        signer = info.get("signer") or "Belirlenemedi"
        issuer = info.get("issuer") or "Belirlenemedi"
        org = info.get("org") or "Bilgi Yok"
        unit = info.get("unit") or ""
        title_val = info.get("title") or ""
        serial = info.get("serial") or ""
        email_val = info.get("email") or ""
        date = info.get("date") or "Bilgi Yok"
        
        # Ek bilgileri birleştir
        extra_info = []
        if unit: extra_info.append(f"<b>Birim:</b> {escape(unit)}")
        if title_val: extra_info.append(f"<b>Unvan:</b> {escape(title_val)}")
        if serial: extra_info.append(f"<b>Seri No / TC:</b> {escape(serial)}")
        if email_val: extra_info.append(f"<b>E-Posta:</b> {escape(email_val)}")
        if info.get("desc"): extra_info.append(f"<b>Açıklama:</b> {escape(info['desc'])}")
        
        # Lokasyon
        loc_parts = []
        if info.get("city"): loc_parts.append(info["city"])
        if info.get("state"): loc_parts.append(info["state"])
        if info.get("country"): loc_parts.append(info["country"])
        if loc_parts: extra_info.append(f"<b>Konum:</b> {escape(' / '.join(loc_parts))}")
        
        extra_html = ""
        if extra_info:
            extra_html = '<div class="info-group"><div class="label">Ek Detaylar</div><div class="value" style="font-size: 13px;">' + " | ".join(extra_info) + "</div></div>"

        css = """
        body { margin: 0; background: #f8fafc; font-family: 'Segoe UI', system-ui, sans-serif; display: flex; justify-content: center; align-items: center; min-height: 100vh; }
        .card { background: white; border-radius: 12px; box-shadow: 0 4px 20px rgba(0,0,0,0.08); width: 500px; padding: 25px; position: relative; border: 1px solid #e2e8f0; }
        .card::before { content: ''; position: absolute; top: 0; left: 0; width: 100%; height: 4px; background: #2563eb; border-radius: 12px 12px 0 0; }
        
        .header { display: flex; align-items: center; margin-bottom: 20px; padding-bottom: 15px; border-bottom: 1px solid #f1f5f9; }
        .seal-box { width: 44px; height: 44px; background: #eff6ff; border-radius: 10px; display: flex; align-items: center; justify-content: center; margin-right: 12px; color: #2563eb; }
        .title-box { flex: 1; }
        .title { font-size: 10px; font-weight: 800; color: #64748b; text-transform: uppercase; letter-spacing: 0.5px; }
        .status { font-size: 16px; font-weight: 700; color: #1e293b; }
        
        .info-group { margin-bottom: 15px; }
        .label { font-size: 9px; font-weight: 700; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 4px; }
        .value { font-size: 14px; font-weight: 600; color: #334155; line-height: 1.4; }
        .value.highlight { color: #2563eb; font-size: 17px; }
        
        .footer { margin-top: 20px; padding-top: 15px; border-top: 1px dashed #e2e8f0; display: flex; justify-content: space-between; align-items: center; }
        .date-box { color: #64748b; font-size: 12px; font-weight: 500; }
        .info-badge { background: #f1f5f9; color: #475569; padding: 4px 10px; border-radius: 6px; font-size: 10px; font-weight: 700; }
        """
        
        seal_svg = """<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.5 3.8 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/></svg>"""
        
        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>{css}</style>
        </head>
        <body>
            <div class="card">
                <div class="header">
                    <div class="seal-box">{seal_svg}</div>
                    <div class="title-box">
                        <div class="title">SERTİFİKA BİLGİLERİ</div>
                        <div class="status">Elektronik İmza Detayları</div>
                    </div>
                </div>
                
                <div class="info-group">
                    <div class="label">Sertifika Sahibi (İmzalayan)</div>
                    <div class="value highlight">{escape(signer)}</div>
                </div>
                
                <div class="info-group">
                    <div class="label">Kurum / Organizasyon</div>
                    <div class="value">{escape(org)}</div>
                </div>

                {extra_html}
                
                <div class="info-group">
                    <div class="label">Sertifika Makamı (Issuer)</div>
                    <div class="value" style="font-size: 12px; color: #64748b; font-weight: 500;">{escape(issuer)}</div>
                </div>
                
                <div class="footer">
                    <div class="date-box">İmza Zamanı: <b>{escape(date)}</b></div>
                    <div class="info-badge">P7S / ASN.1</div>
                </div>
            </div>
        </body>
        </html>
        """
        return html

    def _extract_signature_info(self, data: bytes) -> dict:
        """ASN.1/CMS verisinden imza bilgilerini öncelikle asn1crypto ile, gerekirse güvenli ASN.1 taramasıyla ayıklar."""
        info = {
            "signer": "", "issuer": "", "org": "", "date": "",
            "unit": "", "serial": "", "title": "", "email": "",
            "city": "", "state": "", "country": "", "desc": ""
        }
        if not data:
            return info

        # 1. Öncelik: asn1crypto (gerçek CMS SignerInfo -> sertifika eşleşmesi)
        try:
            from .xml_parser import EYPXmlParser
            certs = EYPXmlParser()._extract_certs_from_binary(data)
            if certs:
                c0 = certs[0]
                info["signer"] = c0.get("name", "")
                info["issuer"] = c0.get("issuer", "")
                info["org"] = c0.get("organization", "")
                info["unit"] = c0.get("unit", "")
                info["title"] = c0.get("title", "")
                info["serial"] = c0.get("tckn") or c0.get("serial", "")
                info["date"] = c0.get("date", "")
                return info
        except Exception:
            pass

        # 2. Yedek: ASN.1 OID taraması
        cns = self._find_asn1_strings(data, b"\x55\x04\x03")
        orgs = self._find_asn1_strings(data, b"\x55\x04\x0A")
        ous = self._find_asn1_strings(data, b"\x55\x04\x0B")
        serials = self._find_asn1_strings(data, b"\x55\x04\x05")
        titles = self._find_asn1_strings(data, b"\x55\x04\x0C")
        emails = self._find_asn1_strings(data, b"\x2A\x86\x48\x86\xF7\x0D\x01\x09\x01")
        cities = self._find_asn1_strings(data, b"\x55\x04\x07")
        states = self._find_asn1_strings(data, b"\x55\x04\x08")
        countries = self._find_asn1_strings(data, b"\x55\x04\x06")
        descs = self._find_asn1_strings(data, b"\x55\x04\x0D")
        givens = self._find_asn1_strings(data, b"\x55\x04\x2A")
        surnames = self._find_asn1_strings(data, b"\x55\x04\x04")
        dates = self._find_asn1_strings(data, b"\x2A\x86\x48\x86\xF7\x0D\x01\x09\x05", is_time=True)

        potential_signers = []
        potential_issuers = []

        for cn in cns:
            cn_clean = cn.strip()
            if not cn_clean:
                continue

            cn_low = _tr_lower(cn_clean)
            is_issuer = any(x in cn_low for x in (
                "kamu sm", "sertifika", "makam", "root", "authority", "ca ",
                "hizmet sağlayıcı", "hizmet saglayici", "sağlayıcısı", "saglayicisi",
                "tübitak", "tubitak", "e-tuğra", "e-guven", "turktrust",
            ))

            if is_issuer:
                potential_issuers.append(cn_clean)
            else:
                potential_signers.append(cn_clean)

        if potential_signers:
            info["signer"] = potential_signers[0]
        if potential_issuers:
            info["issuer"] = potential_issuers[0]
        if orgs:
            info["org"] = orgs[0]
        if ous:
            info["unit"] = ous[0]
        if serials:
            info["serial"] = serials[0]
        if titles:
            info["title"] = titles[0]
        if descs:
            info["desc"] = descs[0]
        if givens and surnames and not info["signer"]:
            info["signer"] = f"{givens[0]} {surnames[0]}"
        if emails:
            info["email"] = emails[0]
        if cities:
            info["city"] = cities[0]
        if states:
            info["state"] = states[0]
        if countries:
            info["country"] = countries[0]

        if dates:
            raw_date = dates[0].strip()
            formatted_dt = self._format_asn1_time(raw_date)
            info["date"] = formatted_dt or raw_date

        if not info["signer"] and cns:
            info["signer"] = cns[-1]

        return info

    @staticmethod
    def _format_asn1_time(raw_date: str) -> str:
        """UTCTime (YYMMDDHHMMSSZ) veya GeneralizedTime (YYYYMMDDHHMMSSZ) metnini yerel saate çevirir."""
        if not raw_date:
            return ""
        m = re.match(r"^(\d{12}|\d{14})(Z|[+-]\d{4})?$", raw_date)
        if not m:
            return raw_date
        digits, tz_part = m.group(1), m.group(2)
        try:
            if len(digits) == 14:
                year = int(digits[0:4])
                rest = digits[4:]
            else:
                yy = int(digits[0:2])
                year = (2000 + yy) if yy < 50 else (1900 + yy)
                rest = digits[2:]
            month, day = int(rest[0:2]), int(rest[2:4])
            hour, minute, sec = int(rest[4:6]), int(rest[6:8]), int(rest[8:10])
            dt = datetime(year, month, day, hour, minute, sec)
            if tz_part == "Z":
                dt = dt.replace(tzinfo=timezone.utc).astimezone()
            elif tz_part and len(tz_part) == 5:
                sign = 1 if tz_part[0] == "+" else -1
                off_h, off_m = int(tz_part[1:3]), int(tz_part[3:5])
                from datetime import timedelta
                tz = timezone(timedelta(hours=sign * off_h, minutes=sign * off_m))
                dt = dt.replace(tzinfo=tz).astimezone()
            return dt.strftime("%d.%m.%Y %H:%M:%S")
        except Exception:
            return raw_date

    def _find_asn1_strings(self, data: bytes, oid: bytes, is_time: bool = False) -> list[str]:
        """Belirli bir OID'den sonra gelen ASN.1 string veya zaman değerlerini sınır kontrollü okur."""
        results: list[str] = []
        data_len = len(data)
        pos = 0
        while True:
            pos = data.find(oid, pos)
            if pos == -1:
                break

            i = pos + len(oid)
            limit = min(data_len, i + 24)
            while i < limit:
                tag = data[i]
                if i + 1 >= data_len:
                    break

                # Uzunluk alanını güvenli çöz
                len_byte = data[i + 1]
                if len_byte == 0x80:
                    # Belirsiz (indefinite) uzunluk — atla
                    i += 2
                    continue
                if len_byte & 0x80:
                    num_len_bytes = len_byte & 0x7F
                    if num_len_bytes == 0 or num_len_bytes > 4 or i + 2 + num_len_bytes > data_len:
                        i += 1
                        continue
                    val_len = int.from_bytes(data[i + 2:i + 2 + num_len_bytes], "big")
                    val_start = i + 2 + num_len_bytes
                else:
                    val_len = len_byte
                    val_start = i + 2

                val_end = val_start + val_len
                if val_end > data_len or val_len > 2048:
                    i += 1
                    continue

                if is_time and tag in (0x17, 0x18):
                    val = data[val_start:val_end].decode("ascii", errors="ignore")
                    if val:
                        results.append(val)
                    break
                elif not is_time and tag in (0x0C, 0x13, 0x16, 0x1E):
                    raw_val = data[val_start:val_end]
                    if tag == 0x1E:  # BMPString (UTF-16BE)
                        val = raw_val.decode("utf-16be", errors="ignore")
                    else:
                        try:
                            val = raw_val.decode("utf-8")
                        except UnicodeDecodeError:
                            try:
                                val = raw_val.decode("cp1254")
                            except UnicodeDecodeError:
                                val = raw_val.decode("latin-5", errors="replace")
                    if val:
                        results.append(val)
                    break

                i += 1

            pos += len(oid)
        return results

    def get_udf_content(self) -> str:
        """UDF dosyasını mümkünse ZIP içeriğiyle, değilse metin/binary özetle gösterir."""
        if not self.is_udf:
            return ""

        if zipfile.is_zipfile(self.file_path):
            return self._get_udf_zip_preview()

        try:
            with open(self.file_path, "rb") as f:
                raw_data = f.read()
        except Exception:
            raw_data = b""

        recovered_zip_preview = self._get_udf_zip_preview_from_bytes(raw_data)
        if recovered_zip_preview:
            return recovered_zip_preview

        recovered_entries = self._recover_udf_local_zip_entries(raw_data)
        recovered_content_xml = self._decode_udf_xml_bytes(recovered_entries.get("content.xml", b""))
        if recovered_content_xml:
            preview = self._build_udf_content_xml_preview("content.xml", recovered_content_xml)
            if preview:
                return preview

        content = self._read_safe_text()
        if not content.startswith("Hata: Binary Content"):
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

    def get_udf_html(self, for_print: bool = False) -> str:
        """UDF dosyasını zengin HTML önizleme olarak döndürür."""
        if not self.is_udf:
            return ""

        if not zipfile.is_zipfile(self.file_path):
            try:
                with open(self.file_path, "rb") as f:
                    raw_data = f.read()
            except Exception:
                raw_data = b""

            recovered_html = self._render_udf_html_from_zip_bytes(raw_data)
            if recovered_html:
                return recovered_html

            recovered_entries = self._recover_udf_local_zip_entries(raw_data)
            recovered_content_xml = self._decode_udf_xml_bytes(recovered_entries.get("content.xml", b""))
            if recovered_content_xml:
                cdata_preview = self._extract_udf_cdata_from_xml(recovered_content_xml)
                if cdata_preview and cdata_preview.lstrip().lower().startswith(r"{\rtf"):
                    rtf_html = self._rtf_to_html(cdata_preview)
                    return rtf_html if rtf_html else self._wrap_html_pre(cdata_preview)
                root, cdata_text, parse_warning = self._parse_udf_content_xml(recovered_content_xml)
                if root is None:
                    fallback_text = cdata_text or self.get_udf_content()
                    if parse_warning and cdata_text:
                        fallback_text = f"{parse_warning}\n\n{fallback_text}"
                    return self._wrap_html_pre(fallback_text)
                context = UDFRenderContext(
                    cdata_text=(cdata_text or self._extract_content_cdata(root)),
                    images=self._extract_udf_images_from_entries(recovered_entries),
                    document_properties=self._extract_udf_document_properties_from_entries(recovered_entries),
                    signer_names=self._extract_udf_signer_names_from_entries(recovered_entries),
                    styles=self._extract_udf_styles(root),
                )
                rendered_html = self._render_udf_document_html(root, context)
                if parse_warning and not for_print:
                    return self._inject_udf_parse_warning(rendered_html, parse_warning)
                return rendered_html
            return self._wrap_html_pre(self.get_udf_content())

        try:
            with zipfile.ZipFile(self.file_path, 'r') as zf:
                info = self._inspect_udf_package(zf)

                if info.profile == "content_xml" and info.content_xml_name:
                    content_xml = self._read_zip_entry_text(zf, info.content_xml_name)
                    if content_xml and not content_xml.startswith("Hata:"):
                        cdata_preview = self._extract_udf_cdata_from_xml(content_xml)
                        if cdata_preview and cdata_preview.lstrip().lower().startswith(r"{\rtf"):
                            rtf_html = self._rtf_to_html(cdata_preview)
                            return rtf_html if rtf_html else self._wrap_html_pre(cdata_preview)
                        root, cdata_text, parse_warning = self._parse_udf_content_xml(content_xml)
                        if root is None:
                            fallback_text = cdata_text or self.get_udf_content()
                            if parse_warning and cdata_text:
                                fallback_text = f"{parse_warning}\n\n{fallback_text}"
                            return self._wrap_html_pre(fallback_text)
                        # IMPORTANT: UDF startOffset/length values are based on the original CDATA codepoints.
                        # Do not globally "repair/normalize" the CDATA here, or offsets will drift.
                        context = UDFRenderContext(
                            cdata_text=(cdata_text or self._extract_content_cdata(root)),
                            images=self._extract_udf_images(zf),
                            document_properties=self._extract_udf_document_properties(zf),
                            signer_names=self._extract_udf_signer_names(zf),
                            styles=self._extract_udf_styles(root),
                        )
                        rendered_html = self._render_udf_document_html(root, context)
                        if parse_warning and not for_print:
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
        """ZIP yapÄ±sÄ±ndaki UDF dosyasÄ±nÄ±n iÃ§eriÄŸini Ã¶zetler."""
        try:
            with zipfile.ZipFile(self.file_path, 'r') as zf:
                info = self._inspect_udf_package(zf)

                preview_sections = []
                if info.content_xml_name:
                    content_xml = self._read_zip_entry_text(zf, info.content_xml_name)
                    if content_xml and not content_xml.startswith("Hata:"):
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
                    if not content or content.startswith("Hata:"):
                        continue
                    preview_sections.append(
                        f"XML Önizleme: {name}\n{self._format_xml_preview(content, limit=4000)}"
                    )

                if not preview_sections:
                    for name in text_candidates[:2]:
                        content = self._read_zip_entry_text(zf, name)
                        if not content or content.startswith("Hata:"):
                            continue
                        preview_sections.append(
                            self._truncate_text(self._normalize_udf_text(content), limit=5000)
                        )

                if preview_sections:
                    return "\n\n".join(preview_sections)
                return self._build_udf_summary_text(info)
        except Exception as e:
            return f"UDF ZIP önizleme hatası: {e}"

    def _render_udf_html_from_zip_bytes(self, data: bytes) -> str:
        """Raw binary icindeki gomulu ZIP'ten UDF HTML üretmeyi dener."""
        if not data:
            return ""
        start = data.find(b"PK\x03\x04")
        if start < 0:
            return ""
        try:
            with zipfile.ZipFile(io.BytesIO(data[start:]), "r") as zf:
                return self._render_udf_html_from_zip(zf)
        except Exception:
            return ""

    def _render_udf_html_from_zip(self, zf: zipfile.ZipFile) -> str:
        """Acik ZIP handle uzerinden UDF HTML üretir."""
        info = self._inspect_udf_package(zf)

        if info.profile == "content_xml" and info.content_xml_name:
            content_xml = self._read_zip_entry_text(zf, info.content_xml_name)
            if content_xml and not content_xml.startswith("Hata:"):
                cdata_preview = self._extract_udf_cdata_from_xml(content_xml)
                if cdata_preview and cdata_preview.lstrip().lower().startswith(r"{\rtf"):
                    rtf_html = self._rtf_to_html(cdata_preview)
                    return rtf_html if rtf_html else self._wrap_html_pre(cdata_preview)
                root, cdata_text, parse_warning = self._parse_udf_content_xml(content_xml)
                if root is None:
                    fallback_text = cdata_text or self.get_udf_content()
                    if parse_warning and cdata_text:
                        fallback_text = f"{parse_warning}\n\n{fallback_text}"
                    return self._wrap_html_pre(fallback_text)
                context = UDFRenderContext(
                    cdata_text=(cdata_text or self._extract_content_cdata(root)),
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

    def _get_udf_zip_preview_from_bytes(self, data: bytes) -> str:
        """Raw binary icindeki gömülü ZIP'ten metin önizleme üretmeyi dener."""
        if not data:
            return ""
        start = data.find(b"PK\x03\x04")
        if start < 0:
            return ""
        try:
            with zipfile.ZipFile(io.BytesIO(data[start:]), "r") as zf:
                return self._get_udf_zip_preview_from_zip(zf)
        except Exception:
            return ""

    def _get_udf_zip_preview_from_zip(self, zf: zipfile.ZipFile) -> str:
        """Acik ZIP handle uzerinden UDF metin önizlemesi üretir."""
        info = self._inspect_udf_package(zf)

        preview_sections = []
        if info.content_xml_name:
            content_xml = self._read_zip_entry_text(zf, info.content_xml_name)
            if content_xml and not content_xml.startswith("Hata:"):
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
            if not content or content.startswith("Hata:"):
                continue
            preview_sections.append(
                f"XML Önizleme: {name}\n{self._format_xml_preview(content, limit=4000)}"
            )

        if not preview_sections:
            for name in text_candidates[:2]:
                content = self._read_zip_entry_text(zf, name)
                if not content or content.startswith("Hata:"):
                    continue
                preview_sections.append(
                    self._truncate_text(self._normalize_udf_text(content), limit=5000)
                )

        if preview_sections:
            return "\n\n".join(preview_sections)
        return self._build_udf_summary_text(info)

    def _recover_udf_local_zip_content_xml(self) -> str:
        """Merkezi dizini eksik bozuk UDF ZIP'lerinden content.xml kurtar."""
        entries = self._recover_udf_local_zip_entries()
        return self._decode_udf_xml_bytes(entries.get("content.xml", b""))

    def _recover_udf_local_zip_entries(self, raw_data: Optional[bytes] = None) -> dict[str, bytes]:
        """Merkezi dizini bozuk/eksik UDF ZIP'lerinden tüm dosyaları (content.xml, documentproperties.xml, imza, görseller) kurtarır."""
        if raw_data is None:
            if not os.path.exists(self.file_path):
                return {}
            try:
                with open(self.file_path, "rb") as f:
                    raw_data = f.read()
            except Exception:
                return {}
        return self._extract_all_from_local_zip_bytes(raw_data)

    def _decode_udf_xml_bytes(self, raw: bytes) -> str:
        """Kurtarılan XML baytlarını güvenli kodlama sırasıyla metne çevirir."""
        if not raw:
            return ""
        for enc in ("utf-8-sig", "utf-8", "windows-1254", "iso-8859-9", "utf-16"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")

    def _extract_all_from_local_zip_bytes(self, data: bytes) -> dict[str, bytes]:
        """Bozuk/eksik merkezi dizinli ZIP verisinden tüm PK\\x03\\x04 girişlerini çıkarır (udfport UdfZipHelper uyumlu)."""
        entries: dict[str, bytes] = {}
        if not data or len(data) < 30:
            return entries

        signature = b"PK\x03\x04"
        central_dir_sig = b"PK\x01\x02"
        offset = 0
        data_len = len(data)

        while offset + 30 <= data_len:
            start = data.find(signature, offset)
            if start < 0 or start + 30 > data_len:
                break

            try:
                (
                    _version,
                    flags,
                    compression,
                    _mod_time,
                    _mod_date,
                    _crc32,
                    compressed_size,
                    _uncompressed_size,
                    name_length,
                    extra_length,
                ) = struct.unpack("<HHHHHIIIHH", data[start + 4:start + 30])
            except Exception:
                offset = start + 4
                continue

            name_start = start + 30
            name_end = name_start + name_length
            extra_end = name_end + extra_length
            if extra_end > data_len or name_length == 0:
                offset = start + 4
                continue

            entry_name = data[name_start:name_end].decode("utf-8", errors="replace").replace("\\", "/")
            normalized_name = entry_name.lstrip("/")
            if not normalized_name or normalized_name.endswith("/"):
                offset = extra_end
                continue

            next_local = data.find(signature, extra_end)
            next_cd = data.find(central_dir_sig, extra_end)
            candidates = [pos for pos in (next_local, next_cd) if pos >= 0]
            next_boundary = min(candidates) if candidates else data_len

            use_descriptor = bool(flags & 0x08) or compressed_size == 0
            if not use_descriptor and compressed_size > 0 and extra_end + compressed_size <= data_len:
                payload = data[extra_end:extra_end + compressed_size]
                advance_to = extra_end + compressed_size
            else:
                payload = data[extra_end:next_boundary]
                advance_to = next_boundary

            raw_bytes: Optional[bytes] = None
            try:
                if compression == 0:
                    raw_bytes = payload
                elif compression == 8:
                    decompressor = zlib.decompressobj(-15)
                    raw_bytes = decompressor.decompress(payload) + decompressor.flush()
            except Exception:
                # Veri tanımlayıcı veya kuyruk baytları varsa tüm kalan akıştan raw deflate dene
                if compression == 8:
                    try:
                        decompressor = zlib.decompressobj(-15)
                        raw_bytes = decompressor.decompress(data[extra_end:next_boundary]) + decompressor.flush()
                    except Exception:
                        raw_bytes = None

            if raw_bytes is not None:
                entries[normalized_name] = raw_bytes
                lower_key = normalized_name.lower()
                if lower_key not in entries:
                    entries[lower_key] = raw_bytes
                base_lower = os.path.basename(lower_key)
                if base_lower in ("content.xml", "documentproperties.xml") and base_lower not in entries:
                    entries[base_lower] = raw_bytes

            offset = max(start + 4, advance_to)

        return entries

    def _extract_content_xml_from_local_zip_bytes(self, data: bytes) -> str:
        """Bozuk/eksik merkezi dizinli ZIP verisinden content.xml içeriğini çıkarır (geriye dönük uyumluluk)."""
        entries = self._extract_all_from_local_zip_bytes(data)
        return self._decode_udf_xml_bytes(entries.get("content.xml", b""))

    def _inspect_udf_package(self, zip_file: zipfile.ZipFile) -> UDFPackageInfo:
        """ZIP iÃ§eriÄŸine bakarak UDF profilini tespit eder."""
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
        """UDF content.xml iÃ§in sade metin odaklÄ± Ã¶nizleme oluÅŸturur."""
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
        """
        UDF XML yapısını UYAP Editör geometrisine uygun HTML belgeye çevirir:
        - Format 1.7 <data> alan değerleri ve gömülü HTML tabloları
        - Gerçek cetvel (TabSet) durakları (sol/sağ/orta hizalama + boş sekme sönümleme)
        - Gerçek headerFOffset/footerFOffset ve dikey/yatay A4/Letter/Legal geometrisi
        - Chromium DOM ölçümlü taşmasız dinamik sayfalama + kesin 1/N sayfa numarası
        """
        context.data_fields = self._extract_udf_data_fields(root)
        page_style = self._extract_udf_page_style(root)
        page_background_html = self._render_udf_page_background(root, context)
        elements_root = root.find("./elements")
        if elements_root is None:
            return self._wrap_html_pre(context.cdata_text or self.get_udf_content())
        self._apply_udf_styles(elements_root, context.styles)

        def _reset_flow_context():
            context.list_counters.clear()
            context.list_format_overrides.clear()
            context.pending_list_format = ""
            context.plain_tab_continuation_indent_px = 0.0
            context.shared_colon_column_px = 0.0
            context.list_continuation_left_indent = 0.0

        headers = elements_root.findall("./header")
        footers = elements_root.findall("./footer")
        validation_footer_html = self._render_udf_validation_footer(root, context)
        signature_page1_html = self._render_udf_signature_block(root, context)

        # Header / Footer şablonları (startPage >= 3 dahil tüm başlangıç sayfalarını destekler)
        def _build_section_templates(sections: list[ET.Element]) -> list[dict]:
            templates: list[dict] = []
            for sec in sections:
                sp = int(max(1, self._safe_float(sec.attrib.get("startPage", "1"))))
                _reset_flow_context()
                sec_html = self._render_udf_page_section([sec], sp, context)
                templates.append({"startPage": sp, "html": sec_html})
            return templates

        header_templates = _build_section_templates(headers)
        footer_templates = _build_section_templates(footers)

        def _combine_templates_for_page(templates: list[dict], page_no: int) -> str:
            return "".join(t["html"] for t in templates if page_no >= t["startPage"])

        header_p1_html = _combine_templates_for_page(header_templates, 1)
        header_p2_html = _combine_templates_for_page(header_templates, 2)
        footer_p1_html = _combine_templates_for_page(footer_templates, 1)
        footer_p2_html = _combine_templates_for_page(footer_templates, 2)

        # Gövdeye geçmeden önce liste/girinti bağlamını tamamen sıfırla
        _reset_flow_context()

        # Sayfa numarası yalnızca footer gerçekten görünür metin (&nbsp; hariç) içeriyorsa kapatılır
        def _has_visible_html_text(h: str) -> bool:
            plain = unescape(re.sub(r"<[^>]+>", "", h or "")).replace("\u00a0", "").strip()
            return bool(plain)

        page_num_cfg = self._extract_udf_page_number_config(footers)
        if _has_visible_html_text(footer_p1_html) and _has_visible_html_text(footer_p2_html):
            page_num_cfg["enabled"] = False

        # Tüm gövde akışını tahminle bölmeden sırayla üret
        flow_html_parts: list[str] = []
        for child in elements_root:
            if child.tag in ("header", "footer"):
                continue
            if child.tag in ("page-break", "pagebreak"):
                flow_html_parts.append('<div class="udf-explicit-break"></div>')
                continue
            rendered = self._render_udf_element(child, context)
            if rendered == "__PAGE_BREAK__":
                flow_html_parts.append('<div class="udf-explicit-break"></div>')
            elif rendered:
                flow_html_parts.append(rendered)

        if not flow_html_parts and not header_p1_html and not footer_p1_html:
            return self._wrap_html_pre(context.cdata_text or self.get_udf_content())

        self.total_pages = 1
        is_landscape = bool(getattr(self, "_udf_is_landscape", False))
        page_w_mm, page_h_mm = getattr(
            self,
            "_udf_page_size_mm",
            ("297mm", "210mm") if is_landscape else ("210mm", "297mm"),
        )
        orient_css = "landscape" if is_landscape else "portrait"

        pad_top, pad_right, pad_bottom, pad_left = self._udf_padding_px
        header_top_px = max(6.0, float(getattr(self, "_udf_header_offset_px", 26.0)))
        footer_bot_px = max(8.0, float(getattr(self, "_udf_footer_offset_px", 26.0)))

        # Sayfa şablon verilerini JS'e güvenli JSON olarak göm
        pagination_cfg_json = json.dumps(
            {
                "pageStyle": page_style,
                "pageBackgroundHtml": page_background_html,
                "signaturePage1Html": signature_page1_html,
                "headerTemplates": header_templates,
                "footerTemplates": footer_templates,
                "headerP1Html": header_p1_html,
                "headerP2Html": header_p2_html,
                "footerP1Html": footer_p1_html,
                "footerP2Html": footer_p2_html,
                "validationFooterHtml": validation_footer_html,
                "pageNumber": page_num_cfg,
                "padTopPx": pad_top,
                "padBottomPx": pad_bottom,
                "headerTopPx": header_top_px,
            },
            ensure_ascii=False,
        ).replace("</", "<\\/")

        initial_page_html = (
            f'<section class="udf-page-wrap">'
            f'<div class="udf-page" style="{page_style}">'
            f'{page_background_html}'
            f'{signature_page1_html}'
            f'<header class="udf-header">{header_p1_html}</header>'
            f'<main class="udf-body-flow">{"".join(flow_html_parts)}</main>'
            f'{validation_footer_html}'
            f'<footer class="udf-footer">{footer_p1_html}</footer>'
            f'</div>'
            f'<div class="udf-page-separator"></div>'
            f'</section>'
        )

        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body {{
      margin: 0;
      background: #E8EDF3;
      font-family: "Times New Roman", "Liberation Serif", Georgia, serif;
      font-kerning: none;
      font-variant-ligatures: none;
      color: #111;
    }}
    .udf-page-wrap {{
      margin: 20px auto;
      width: fit-content;
    }}
    .udf-page {{
      background: #fff;
      box-shadow: 0 4px 18px rgba(15, 23, 42, 0.12);
      box-sizing: border-box;
      position: relative;
      overflow: hidden;
    }}
    .udf-explicit-break {{
      display: none;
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
      position: absolute;
      top: {header_top_px:.0f}px;
      left: {pad_left:.0f}px;
      right: {pad_right:.0f}px;
      z-index: 3;
      pointer-events: none;
    }}
    .udf-footer {{
      position: absolute;
      left: {pad_left:.0f}px;
      right: {pad_right:.0f}px;
      bottom: {footer_bot_px:.0f}px;
      z-index: 5;
      pointer-events: none;
    }}
    .udf-page-number {{
      z-index: 4;
      pointer-events: none;
    }}
    .udf-validation-footer {{
      position: absolute;
      left: {pad_left:.0f}px;
      right: {max(16.0, pad_right * 0.25):.0f}px;
      bottom: {max(6.0, footer_bot_px * 0.35):.0f}px;
      z-index: 10;
      pointer-events: none;
      color: #333;
      font-size: 10px;
      display: flex;
      align-items: flex-end;
      justify-content: space-between;
      gap: 10px;
    }}
    .udf-validation-text {{
      flex: 1;
      min-width: 0;
      border-top: 1px solid #c9c9c9;
      padding-top: 2px;
      font: 6.2pt "Times New Roman", "Liberation Serif", serif;
      line-height: 1.05;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: clip;
    }}
    .udf-validation-qr {{
      width: 44px;
      height: 44px;
      flex: 0 0 44px;
      display: block;
      margin-bottom: -2px;
    }}
    .udf-validation-code {{
      font-weight: 700;
      letter-spacing: 0.2px;
    }}
    .udf-paragraph {{
      margin: 0;
      white-space: pre-wrap;
      word-break: break-word;
      position: relative;
      z-index: 1;
      font-family: "Times New Roman", "Liberation Serif", serif;
      font-kerning: none;
      font-variant-ligatures: none;
    }}
    .udf-body-flow {{
      position: relative;
      z-index: 1;
    }}
    .udf-table {{
      width: 100%;
      border-collapse: collapse;
      margin: 2px 0;
      table-layout: fixed;
      position: relative;
      z-index: 1;
      box-sizing: border-box;
    }}
    .udf-table + .udf-table {{
      margin-top: -3px;
    }}
    .udf-table td {{
      border: 1px solid #222;
      vertical-align: top;
      padding: 3px 5px;
      box-sizing: border-box;
      overflow-wrap: break-word;
      word-break: break-word;
    }}
    .udf-table td > .udf-table {{
      margin: 2px 0 0 0;
      width: 100%;
    }}
    .udf-color-divider {{
      display: block;
      width: 100%;
      margin: 3px 0;
      padding: 0;
      line-height: 0;
      font-size: 0;
    }}
    .udf-data-html {{
      display: block;
      width: 100%;
      margin: 8px 0;
    }}
    .udf-data-html table {{
      width: 100%;
      border-collapse: collapse;
      border: none;
      font-family: "Times New Roman", serif;
      font-size: 11pt;
    }}
    .udf-data-html td {{
      border: none;
      vertical-align: top;
      padding: 4px 8px;
    }}
    .udf-image {{
      display: block;
      max-width: 100%;
      height: auto;
    }}
    .udf-tab {{
      display: inline-block;
      width: 24px;
      text-decoration: inherit;
      white-space: pre;
      vertical-align: baseline;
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
      height: 16px;
      border-top: 1px dashed #94A3B8;
      margin: 10px 0 0 0;
    }}
    .udf-page-wrap:last-of-type .udf-page-separator {{
      display: none;
    }}
    .udf-signature-block {{
      position: absolute;
      top: 10px;
      right: 22px;
      z-index: 2;
      display: grid;
      grid-template-columns: 32px auto;
      column-gap: 6px;
      align-items: center;
      font: 700 9pt Arial, sans-serif;
      line-height: 1.25;
      color: #222;
      text-align: left;
      pointer-events: none;
    }}
    .udf-signature-seal {{
      width: 26px;
      height: 26px;
      margin-top: 0;
      border-radius: 50%;
      background: radial-gradient(circle at 35% 30%, #f8dc70 0 34%, #d39b21 35% 100%);
      box-shadow: 0 0 0 2px rgba(180, 76, 38, 0.18);
      position: relative;
    }}
    .udf-signature-seal::before,
    .udf-signature-seal::after {{
      content: "";
      position: absolute;
      top: 19px;
      width: 9px;
      height: 18px;
      background: linear-gradient(#d94a32, #b91c1c);
      z-index: -1;
    }}
    .udf-signature-seal::before {{ left: 4px; transform: rotate(14deg); }}
    .udf-signature-seal::after {{ right: 4px; transform: rotate(-14deg); }}
    @media print {{
      @page {{
        size: A4 {orient_css};
        margin: 0;
      }}
      html,
      body {{
        background: #fff !important;
        margin: 0 !important;
        width: {page_w_mm};
        min-height: {page_h_mm};
      }}
      .udf-page-wrap {{
        margin: 0 !important;
        width: {page_w_mm} !important;
        height: {page_h_mm} !important;
        padding: 0 !important;
        break-after: page !important;
        page-break-after: always !important;
      }}
      .udf-page {{
        width: {page_w_mm} !important;
        min-height: {page_h_mm} !important;
        height: {page_h_mm} !important;
        box-shadow: none !important;
        border: none !important;
        overflow: hidden;
        print-color-adjust: exact;
        -webkit-print-color-adjust: exact;
      }}
      .udf-page-wrap:last-of-type {{
        break-after: auto !important;
        page-break-after: auto !important;
      }}
      .udf-page-separator,
      .udf-warning-banner {{
        display: none !important;
      }}
      .udf-page-watermark {{ opacity: 0.12 !important; }}
    }}
  </style>
</head>
<body>
  <div id="udf-pages-root">{initial_page_html}</div>
  <script>
    (function() {{
      const CFG = {pagination_cfg_json};
      const DEFAULT_TAB_STEP_PX = 96; // 72pt (1 inch) @ 96dpi — Java Swing TabSet==null varsayılanı
      const POST_TABSET_STEP_PX = 6.67; // 5pt @ 96dpi — Java Swing ParagraphView.nextTabStop taşma adımı

      // ── 1. Gerçek Cetvel (TabSet) Motoru ──
      function parseTabStops(attr) {{
        if (!attr) return [];
        const stops = [];
        for (const item of attr.split(',')) {{
          const parts = item.split(':');
          const x = parseFloat(parts[0]);
          const align = parseInt(parts[1] || '0', 10) || 0;
          if (!isNaN(x) && x > 0) stops.push({{ x, align }});
        }}
        stops.sort((a, b) => a.x - b.x);
        return stops;
      }}

      function hasVisibleContentAfter(tabEl, para) {{
        // İç içe <span> düğümlerini de kapsayacak şekilde para sınırına kadar sonraki kardeşleri tara
        let node = tabEl;
        while (node && node !== para) {{
          let cur = node.nextSibling;
          while (cur) {{
            if (cur.nodeType === 1) {{
              if (!cur.classList.contains('udf-tab-marker')) {{
                const txt = (cur.textContent || '').replace(/[\\s\\u00a0]/g, '');
                if (txt.length > 0 || cur.querySelector('img,table')) return true;
              }}
            }} else if (cur.nodeType === 3) {{
              if ((cur.textContent || '').replace(/[\\s\\u00a0]/g, '').length > 0) return true;
            }}
            cur = cur.nextSibling;
          }}
          node = node.parentNode;
        }}
        return false;
      }}

      function measureSegmentWidth(tabEl) {{
        let w = 0;
        let cur = tabEl.nextSibling;
        while (cur) {{
          if (cur.nodeType === 1) {{
            if (cur.classList.contains('udf-tab-marker')) break;
            if (cur.tagName === 'BR') break;
            const r = cur.getBoundingClientRect();
            w += r.width;
          }} else if (cur.nodeType === 3 && cur.textContent) {{
            const range = document.createRange();
            range.selectNodeContents(cur);
            w += range.getBoundingClientRect().width;
          }}
          cur = cur.nextSibling;
        }}
        return w;
      }}

      function layoutParagraphTabs(para) {{
        const tabs = para.querySelectorAll(':scope > .udf-tab-marker, :scope > span > .udf-tab-marker');
        if (!tabs.length) return;
        const stops = parseTabStops(para.getAttribute('data-tabset') || '');
        const pRect = para.getBoundingClientRect();
        const cs = getComputedStyle(para);
        const padRight = parseFloat(cs.paddingRight) || 0;
        // UYAP cetvelinin 0 noktası daima paragrafın sol kenarıdır (pRect.left);
        // Hanging (paddingLeft + negatif textIndent) 1. satırın cetvel başlangıcını kaydırmaz!
        const rulerOriginX = pRect.left;
        const contentWidth = Math.max(80, pRect.width - padRight);

        // Paragraf sonundaki boş sekmeleri sıfırla (34-61 ardışık \\t taşmasını önler)
        for (let i = tabs.length - 1; i >= 0; i--) {{
          if (!hasVisibleContentAfter(tabs[i], para)) {{
            tabs[i].style.width = '0px';
            tabs[i].style.display = 'none';
          }} else {{
            break;
          }}
        }}

        for (let i = 0; i < tabs.length; i++) {{
          const tab = tabs[i];
          if (tab.style.display === 'none') continue;
          tab.style.width = '0px';
          const tRect = tab.getBoundingClientRect();
          const curX = Math.max(0, tRect.left - rulerOriginX);

          // Sonraki uygun durağı bul
          let stop = null;
          for (const s of stops) {{
            if (s.x > curX + 2) {{
              stop = s;
              break;
            }}
          }}

          let targetX;
          let align = 0;
          if (stop) {{
            targetX = Math.min(stop.x, contentWidth - 4);
            align = stop.align;
          }} else if (stops.length > 0) {{
            // Java Swing ParagraphView.nextTabStop(): TabSet tanımlıysa ve son durak geçildiyse
            // her ek \t yalnızca 5pt (6.67px) ilerler (örn. KARAR TARİHİ / YAZILDIĞI TARİH).
            if (curX + POST_TABSET_STEP_PX >= contentWidth - 8) {{
              const nextSib = tab.nextElementSibling;
              if (nextSib && nextSib.classList.contains('udf-tab-marker')) {{
                tab.style.width = '0px';
                tab.style.display = 'none';
                continue;
              }}
              tab.style.width = '4px';
              continue;
            }}
            targetX = curX + POST_TABSET_STEP_PX;
          }} else {{
            const nextStep = (Math.floor((curX + 1) / DEFAULT_TAB_STEP_PX) + 1) * DEFAULT_TAB_STEP_PX;
            if (nextStep >= contentWidth - 16) {{
              // Satır sonuna dayanan ardışık boş sekmeleri yeni satıra taşırma
              const nextSib = tab.nextElementSibling;
              if (nextSib && nextSib.classList.contains('udf-tab-marker')) {{
                tab.style.width = '0px';
                tab.style.display = 'none';
                continue;
              }}
              tab.style.width = '8px';
              continue;
            }}
            targetX = nextStep;
          }}

          let tabW = targetX - curX;
          if (align === 2) {{
            // Ortalanmış sekme (:2:)
            const segW = measureSegmentWidth(tab);
            tabW = Math.max(4, (targetX - segW / 2) - curX);
          }} else if (align === 1) {{
            // Sağa hizalı sekme (:1:)
            const segW = measureSegmentWidth(tab);
            tabW = Math.max(4, (targetX - segW) - curX);
          }}

          tabW = Math.max(4, Math.min(tabW, Math.max(4, contentWidth - curX - 2)));
          tab.style.width = tabW.toFixed(1) + 'px';
        }}
      }}

      function layoutAllTabs(rootEl) {{
        const paras = rootEl.querySelectorAll('.udf-paragraph');
        for (const p of paras) layoutParagraphTabs(p);
      }}

      // ── 2. Sayfa Fabrikası ve Alt Sınır Ölçümü ──
      const root = document.getElementById('udf-pages-root');
      const firstPage = root.querySelector('.udf-page');
      if (!firstPage) return;

      // Önce tüm sekmeleri gerçek DOM koordinatlarına oturt
      layoutAllTabs(root);

      function resolveSectionHtml(templates, fallbackP1, fallbackP2, pageNo) {{
        if (Array.isArray(templates) && templates.length > 0) {{
          let out = '';
          for (const t of templates) {{
            if (pageNo >= (t.startPage || 1)) out += (t.html || '');
          }}
          return out;
        }}
        return pageNo === 1 ? (fallbackP1 || '') : (fallbackP2 || '');
      }}

      function buildPageSection(pageNo) {{
        const wrap = document.createElement('section');
        wrap.className = 'udf-page-wrap';
        const headerHtml = resolveSectionHtml(CFG.headerTemplates, CFG.headerP1Html, CFG.headerP2Html, pageNo);
        const footerHtml = resolveSectionHtml(CFG.footerTemplates, CFG.footerP1Html, CFG.footerP2Html, pageNo);
        const sigHtml = pageNo === 1 ? CFG.signaturePage1Html : '';
        wrap.innerHTML =
          '<div class="udf-page" style="' + CFG.pageStyle + '">' +
            CFG.pageBackgroundHtml +
            sigHtml +
            '<header class="udf-header">' + headerHtml + '</header>' +
            '<main class="udf-body-flow"></main>' +
            CFG.validationFooterHtml +
            '<footer class="udf-footer">' + footerHtml + '</footer>' +
          '</div>' +
          '<div class="udf-page-separator"></div>';
        return wrap;
      }}

      function adjustHeaderClearance(pageEl) {{
        const header = pageEl.querySelector('.udf-header');
        if (!header) return;
        const hText = (header.textContent || '').trim();
        if (!hText && !header.querySelector('img,table')) return;
        layoutAllTabs(header);
        const neededTop = CFG.headerTopPx + header.offsetHeight + 8;
        if (neededTop > CFG.padTopPx) {{
          pageEl.style.paddingTop = neededTop.toFixed(1) + 'px';
        }}
      }}

      function getFlowBottomLimit(pageEl) {{
        let limit = pageEl.clientHeight - Math.max(8, CFG.padBottomPx);
        const footer = pageEl.querySelector('.udf-footer');
        if (footer && ((footer.textContent || '').trim() || footer.querySelector('img,table'))) {{
          limit = Math.min(limit, footer.offsetTop - 4);
        }}
        if (CFG.pageNumber && CFG.pageNumber.enabled) {{
          const pnBottom = parseFloat(CFG.pageNumber.bottomPx) || 0;
          const pnHeight = parseFloat(CFG.pageNumber.heightPx) || 18;
          if (pnBottom > 0) {{
            limit = Math.min(limit, pageEl.clientHeight - pnBottom - pnHeight - 10);
          }}
        }}
        const valText = pageEl.querySelector('.udf-validation-text') || pageEl.querySelector('.udf-validation-footer');
        if (valText) {{
          const vTop = valText.getBoundingClientRect().top - pageEl.getBoundingClientRect().top;
          if (vTop > 0) limit = Math.min(limit, vTop - 4);
        }}
        return limit;
      }}

      function getFlowEndY(flowEl) {{
        const last = flowEl.lastElementChild;
        if (!last) return flowEl.offsetTop;
        const pRect = flowEl.parentElement.getBoundingClientRect();
        const lRect = last.getBoundingClientRect();
        return lRect.bottom - pRect.top;
      }}

      // ── 3. Uzun Paragrafı Gerçek Satır Sınırından Bölme ──
      function collectTextNodes(el) {{
        const list = [];
        const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
        let n;
        while ((n = walker.nextNode())) {{
          if (n.parentElement && n.parentElement.classList.contains('udf-tab-marker')) continue;
          if (n.nodeValue && n.nodeValue.length > 0) list.push(n);
        }}
        return list;
      }}

      function splitParagraphAtLimit(paraEl, flowEl, limitY) {{
        // Tablo/görsel/liste içeren özel blokları bölme; uzun sekme-başlıklı paragraflar bölünebilir
        if (paraEl.querySelector('table,img,.udf-data-html,.udf-list-row')) {{
          return null;
        }}
        const hasTabs = !!paraEl.querySelector('.udf-tab-marker');
        const cs = getComputedStyle(paraEl);
        const lineH = parseFloat(cs.lineHeight) || (parseFloat(cs.fontSize) * 1.25) || 18;
        const pRect = flowEl.parentElement.getBoundingClientRect();
        const elTop = paraEl.getBoundingClientRect().top - pRect.top;
        const avail = limitY - elTop;
        if (avail < lineH * 2.1) return null;
        if (hasTabs && paraEl.getBoundingClientRect().height < lineH * 3.5) return null;

        const textNodes = collectTextNodes(paraEl);
        if (!textNodes.length) return null;

        // Tüm karakter konumlarını (nodeIdx, offset) üzerinden ikili arama ile bul
        const segments = [];
        let totalLen = 0;
        for (const tn of textNodes) {{
          segments.push({{ node: tn, start: totalLen, len: tn.nodeValue.length, orig: tn.nodeValue }});
          totalLen += tn.nodeValue.length;
        }}
        if (totalLen < 30) return null;

        function setVisiblePrefix(charCount) {{
          for (const seg of segments) {{
            if (charCount <= seg.start) {{
              seg.node.nodeValue = '';
            }} else if (charCount >= seg.start + seg.len) {{
              seg.node.nodeValue = seg.orig;
            }} else {{
              seg.node.nodeValue = seg.orig.slice(0, charCount - seg.start);
            }}
          }}
        }}

        let lo = 1, hi = totalLen - 1, best = 0;
        while (lo <= hi) {{
          const mid = (lo + hi) >> 1;
          setVisiblePrefix(mid);
          if (getFlowEndY(flowEl) <= limitY) {{
            best = mid;
            lo = mid + 1;
          }} else {{
            hi = mid - 1;
          }}
        }}

        // Tam metni geri yükle
        setVisiblePrefix(totalLen);
        if (best < 15 || best >= totalLen - 5) return null;

        // Kelime ortasından bölmemek için en yakın boşluğa geri çek
        let fullText = segments.map(s => s.orig).join('');
        let splitAt = best;
        while (splitAt > 10 && !/\\s/.test(fullText[splitAt - 1])) {{
          splitAt--;
        }}
        if (splitAt < 10) splitAt = best;

        // Klon oluştur: paraEl ilk parça, restEl kalan parça
        const restEl = paraEl.cloneNode(true);
        restEl.style.textIndent = '0px';

        // Yalnızca bölme noktasından ÖNCE gelen sekme işaretçilerini kaldır; devam satırındaki sekmeleri koru
        const restNodes = collectTextNodes(restEl);
        const firstKeptIdx = segments.findIndex(s => splitAt < s.start + s.len);
        const firstKeptNode = firstKeptIdx >= 0 ? restNodes[firstKeptIdx] : null;
        if (firstKeptNode) {{
          restEl.querySelectorAll('.udf-tab-marker').forEach(t => {{
            const rel = t.compareDocumentPosition(firstKeptNode);
            if (rel & Node.DOCUMENT_POSITION_FOLLOWING) {{
              t.remove();
            }}
          }});
        }}
        setVisiblePrefix(splitAt);

        let pos = 0;
        for (let i = 0; i < restNodes.length; i++) {{
          const orig = segments[i].orig;
          const len = orig.length;
          if (splitAt <= pos) {{
            restNodes[i].nodeValue = orig;
          }} else if (splitAt >= pos + len) {{
            restNodes[i].nodeValue = '';
          }} else {{
            restNodes[i].nodeValue = orig.slice(splitAt - pos).replace(/^\\s+/, '');
          }}
          pos += len;
        }}

        // İlk parça boş kaldıysa iptal et
        if (!(paraEl.textContent || '').trim() || !(restEl.textContent || '').trim()) {{
          setVisiblePrefix(totalLen);
          return null;
        }}
        return restEl;
      }}

      // ── 4. Çok Uzun Tabloyu Satır (TR / Form Row) veya Tek Hücre Paragrafları Bazında Bölme ──
      function splitTableAtLimit(tableEl, flowEl, limitY) {{
        const tbody = tableEl.tBodies && tableEl.tBodies[0] ? tableEl.tBodies[0] : tableEl;
        const rows = Array.from(tbody.children).filter(r => r.tagName === 'TR');
        if (rows.length === 1) {{
          // Tek satırlı, tek hücreli uzun beyan/not kutusu (ör. DİĞER BEYANLAR):
          // Alt bilgiyle çakışmaması için hücre içi paragraflardan böl.
          const cells = Array.from(rows[0].children).filter(c => c.tagName === 'TD' || c.tagName === 'TH');
          if (cells.length === 1) {{
            const cell = cells[0];
            const blocks = Array.from(cell.children);
            if (blocks.length >= 2) {{
              const movedBlocks = [];
              while (blocks.length > 1 && getFlowEndY(flowEl) > limitY) {{
                const lastBlock = blocks.pop();
                movedBlocks.unshift(lastBlock);
                lastBlock.remove();
              }}
              if (movedBlocks.length > 0) {{
                if (getFlowEndY(flowEl) > limitY && flowEl.children.length > 1) {{
                  for (const b of movedBlocks) cell.appendChild(b);
                  return null;
                }}
                const nextTable = tableEl.cloneNode(false);
                const colgroup = tableEl.querySelector(':scope > colgroup');
                if (colgroup) nextTable.appendChild(colgroup.cloneNode(true));
                const nextTbody = document.createElement('tbody');
                const nextTr = rows[0].cloneNode(false);
                nextTr.style.minHeight = '';
                nextTr.style.height = '';
                const nextTd = cell.cloneNode(false);
                for (const b of movedBlocks) nextTd.appendChild(b);
                nextTr.appendChild(nextTd);
                nextTbody.appendChild(nextTr);
                nextTable.appendChild(nextTbody);
                return nextTable;
              }}
            }}
          }}
          return null;
        }}
        if (rows.length < 2) return null;
        // rowspan > 1 içeren tabloları satır ortasından bölerek bozmayı engelle
        const hasRowspan = Array.from(tableEl.querySelectorAll('td[rowspan], th[rowspan]')).some(
          c => (parseInt(c.getAttribute('rowspan') || '1', 10) || 1) > 1
        );
        if (hasRowspan) return null;

        const movedRows = [];
        while (rows.length > 1 && getFlowEndY(flowEl) > limitY) {{
          const lastRow = rows.pop();
          movedRows.unshift(lastRow);
          lastRow.remove();
        }}
        if (!movedRows.length) return null;
        // Eğer tek kalan satır bile taşıyorsa ve sayfada başka eleman varsa tabloyu komple taşı
        if (getFlowEndY(flowEl) > limitY && flowEl.children.length > 1) {{
          for (const r of movedRows) tbody.appendChild(r);
          return null;
        }}
        const nextTable = tableEl.cloneNode(false);
        const colgroup = tableEl.querySelector(':scope > colgroup');
        if (colgroup) nextTable.appendChild(colgroup.cloneNode(true));
        const nextTbody = document.createElement('tbody');
        for (const r of movedRows) nextTbody.appendChild(r);
        nextTable.appendChild(nextTbody);
        return nextTable;
      }}

      function splitFormTableAtLimit(formEl, flowEl, limitY) {{
        const rows = Array.from(formEl.children).filter(r => r.classList && r.classList.contains('udf-form-row'));
        if (rows.length < 2) return null;
        const movedRows = [];
        while (rows.length > 1 && getFlowEndY(flowEl) > limitY) {{
          const lastRow = rows.pop();
          movedRows.unshift(lastRow);
          lastRow.remove();
        }}
        if (!movedRows.length) return null;
        if (getFlowEndY(flowEl) > limitY && flowEl.children.length > 1) {{
          for (const r of movedRows) formEl.appendChild(r);
          return null;
        }}
        const nextForm = formEl.cloneNode(false);
        for (const r of movedRows) nextForm.appendChild(r);
        return nextForm;
      }}

      // ── 5. Gerçek DOM Ölçümlü Dinamik Sayfalama Döngüsü ──
      const sourceFlow = firstPage.querySelector('.udf-body-flow');
      const items = Array.from(sourceFlow.children);
      root.innerHTML = '';

      let pageNo = 1;
      let curWrap = buildPageSection(pageNo);
      root.appendChild(curWrap);
      let curPage = curWrap.querySelector('.udf-page');
      adjustHeaderClearance(curPage);
      let curFlow = curPage.querySelector('.udf-body-flow');
      let limitY = getFlowBottomLimit(curPage);

      function startNewPage() {{
        pageNo += 1;
        curWrap = buildPageSection(pageNo);
        root.appendChild(curWrap);
        curPage = curWrap.querySelector('.udf-page');
        adjustHeaderClearance(curPage);
        curFlow = curPage.querySelector('.udf-body-flow');
        limitY = getFlowBottomLimit(curPage);
      }}

      const queue = items.slice();
      let safety = 0;
      while (queue.length > 0 && safety < 5000) {{
        safety++;
        const node = queue.shift();
        if (node.classList && node.classList.contains('udf-explicit-break')) {{
          if (curFlow.children.length > 0) startNewPage();
          continue;
        }}

        curFlow.appendChild(node);
        if (node.classList && node.classList.contains('udf-paragraph')) {{
          layoutParagraphTabs(node);
        }}

        if (getFlowEndY(curFlow) <= limitY) {{
          continue;
        }}

        // Taşma oldu: önce paragraf/tablo bölme dene
        if (node.classList && node.classList.contains('udf-paragraph')) {{
          const remainder = splitParagraphAtLimit(node, curFlow, limitY);
          if (remainder) {{
            startNewPage();
            queue.unshift(remainder);
            continue;
          }}
        }} else if (node.tagName === 'TABLE' && node.classList.contains('udf-table')) {{
          const nextTable = splitTableAtLimit(node, curFlow, limitY);
          if (nextTable) {{
            startNewPage();
            queue.unshift(nextTable);
            continue;
          }}
        }} else if (node.classList && node.classList.contains('udf-form-table')) {{
          const nextForm = splitFormTableAtLimit(node, curFlow, limitY);
          if (nextForm) {{
            startNewPage();
            queue.unshift(nextForm);
            continue;
          }}
        }}

        // Sayfada başka içerik varsa bu elemanı temiz bir sonraki sayfaya al
        if (curFlow.children.length > 1) {{
          curFlow.removeChild(node);
          startNewPage();
          queue.unshift(node);
        }}
        // Sayfada tek başına dev bir elemansa sonsuz döngüye girmeden bırak
      }}

      // Son sayfa tamamen boşsa (ör. sonda kalan explicit break) temizle
      const allWraps = Array.from(root.querySelectorAll('.udf-page-wrap'));
      if (allWraps.length > 1) {{
        const lastWrap = allWraps[allWraps.length - 1];
        const lastFlow = lastWrap.querySelector('.udf-body-flow');
        if (lastFlow && lastFlow.children.length === 0) {{
          lastWrap.remove();
        }}
      }}

      // ── 5b. Yetim İmza Koruması (Kâtip/Hâkim/Başkan/Üye tek başına yeni sayfada kalmasın) ──
      (function preventOrphanSignatures() {{
        const pages = Array.from(root.querySelectorAll('.udf-page'));
        const sigRe = /(k[aâ]tip|h[aâ]kim|ba[şs]kan|[üu]ye|zab[ıi]t\\s+k[aâ]tibi)/i;
        const closingRe = /(karar\\s+verildi|h[üu]kmedildi|imzaland[ıi]|tefhim|tensiben)/i;
        for (let i = 1; i < pages.length; i++) {{
          const prevFlow = pages[i - 1].querySelector('.udf-body-flow');
          const curFlow = pages[i].querySelector('.udf-body-flow');
          if (!prevFlow || !curFlow || !curFlow.firstElementChild) continue;
          const firstChild = curFlow.firstElementChild;
          if (firstChild.tagName !== 'TABLE') continue;
          const sigTxt = (firstChild.textContent || '').trim();
          if (!sigTxt || sigTxt.length > 260 || !sigRe.test(sigTxt)) continue;

          // Önceki sayfanın sondaki boş satırlarını ve kapanış karar paragrafını birlikte al
          const trailingEmpty = [];
          let candidate = prevFlow.lastElementChild;
          while (candidate && !(candidate.textContent || '').trim() && !candidate.querySelector('img,table')) {{
            trailingEmpty.unshift(candidate);
            candidate = candidate.previousElementSibling;
          }}
          if (candidate && prevFlow.children.length > trailingEmpty.length + 2) {{
            const candTxt = (candidate.textContent || '').trim();
            if (candTxt && candTxt.length <= 450 && closingRe.test(candTxt)) {{
              curFlow.insertBefore(candidate, firstChild);
              for (const em of trailingEmpty) curFlow.insertBefore(em, firstChild);
            }}
          }}
        }}
      }})();

      // ── 6. Kesin Toplam Sayfa Sayısı ve 1/N Sayfa Numarası Basımı ──
      const finalPages = Array.from(root.querySelectorAll('.udf-page'));
      const totalPages = Math.max(1, finalPages.length);
      window.__UDF_PAGE_COUNT = totalPages;

      if (CFG.pageNumber && CFG.pageNumber.enabled) {{
        const pn = CFG.pageNumber;
        finalPages.forEach((pg, idx) => {{
          const pNo = idx + 1;
          if (pNo < (pn.startPage || 1)) return;
          const badge = document.createElement('div');
          badge.className = 'udf-page-number';
          badge.setAttribute('style', pn.styleCss || '');
          badge.textContent = (pn.foreStr || '') + pNo + (pn.separator || '/') + totalPages;
          pg.appendChild(badge);
        }});
      }}
    }})();
  </script>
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
        if tag in ("page-break", "pagebreak"):
            return "__PAGE_BREAK__"
        if tag == "image":
            return self._render_udf_image(element, context)
        return ""

    def _iter_udf_paragraph_children(self, paragraph: ET.Element) -> list[ET.Element]:
        """Paragraf altındaki satır içi düğümleri (<elements> sarmalayıcısını da açarak) düz listeler."""
        children: list[ET.Element] = []
        for child in paragraph:
            if child.tag == "elements":
                children.extend(list(child))
            else:
                children.append(child)
        return children

    def _render_udf_color_divider_paragraph(
        self,
        paragraph: ET.Element,
        para_children: list[ET.Element],
        context: UDFRenderContext,
    ) -> str:
        """UYAP'ta ince renkli ayraç çizgisi olarak kullanılan uzun boşluklu paragrafları temiz blok çizgiye dönüştürür."""
        if not para_children:
            return ""
        total_ws = 0
        bar_bg = ""
        max_size = 0.0
        for child in para_children:
            if child.tag not in ("content", "space", "tab"):
                return ""
            txt = "\t" if child.tag == "tab" else self._extract_udf_text_slice(context.cdata_text, child)
            if txt.strip():
                return ""
            ws_count = sum(1 for ch in txt if ch in (" ", "\t", "\u00a0"))
            total_ws += ws_count
            bg = self._udf_argb_to_css(child.attrib.get("background"))
            if bg and ws_count >= 20:
                if not bar_bg:
                    bar_bg = bg
                sz = self._safe_float(child.attrib.get("size", "0"))
                if sz > max_size:
                    max_size = sz
        if total_ws >= 40 and bar_bg and (max_size <= 0 or max_size <= 6.0):
            bar_h = 3 if (0 < max_size <= 2.5) else 4
            return (
                f'<div class="udf-paragraph udf-color-divider" '
                f'style="height:{bar_h}px;background-color:{bar_bg};"></div>'
            )
        return ""

    def _render_udf_paragraph(self, paragraph: ET.Element, context: UDFRenderContext) -> str:
        """Paragraf düğümünü HTML'e çevirir."""
        if paragraph.attrib.get("SplitListContinuation") == "true":
            return self._render_udf_split_list_continuation(paragraph, context)

        special_header_row = self._render_udf_esas_karar_header_row(paragraph, context)
        if special_header_row:
            return special_header_row

        para_children = self._iter_udf_paragraph_children(paragraph)
        divider_html = self._render_udf_color_divider_paragraph(paragraph, para_children, context)
        if divider_html:
            context.plain_tab_continuation_indent_px = 0.0
            context.list_continuation_left_indent = 0.0
            return divider_html

        raw_tabset = (paragraph.attrib.get("TabSet") or "").strip()
        parsed_tabset = self._parse_udf_tabset_attr(raw_tabset)
        has_explicit_tabset = bool(parsed_tabset)

        # Saf TabSet + Hanging cetvel motoru: XML'de açık TabSet tanımlıysa
        # CSS Grid hack'lerine girmeden doğrudan cetvel koordinatlarıyla çiz.
        if not has_explicit_tabset:
            if self._is_udf_inline_numbered_tab_row(paragraph, context):
                rendered = self._render_udf_inline_numbered_tab_row(paragraph, context)
                if rendered:
                    return rendered

            paragraph_kind = self._classify_udf_paragraph(paragraph, context)
            if paragraph_kind == "label_value":
                rendered = self._render_udf_label_value_row(paragraph, context)
                if rendered:
                    return rendered
            if paragraph_kind == "plain_tab_label":
                rendered = self._render_udf_plain_tab_label_row(paragraph, context)
                if rendered:
                    return rendered

            if paragraph_kind == "list_continuation":
                continuation = self._render_udf_list_value_continuation(paragraph, context)
                if continuation:
                    return continuation

            if paragraph_kind == "hanging_value_continuation":
                continuation = self._render_udf_hanging_value_continuation_row(paragraph, context)
                if continuation:
                    return continuation

            if paragraph_kind == "tab_continuation":
                continuation = self._render_udf_plain_tab_continuation_row(paragraph, context)
                if continuation:
                    return continuation

        self._update_udf_list_directive(paragraph, context)
        paragraph_style = self._build_udf_block_style(paragraph, context)
        parts = []
        list_marker = self._get_udf_list_marker(paragraph, context)

        last_inline_idx = -1
        for idx, child in enumerate(para_children):
            if child.tag in ("content", "space", "field", "tab"):
                last_inline_idx = idx

        has_inline_break = False
        for idx, child in enumerate(para_children):
            rendered = self._render_udf_inline(
                child,
                context,
                trim_trailing_newline=(idx == last_inline_idx),
                paragraph_tabset=paragraph.attrib.get("TabSet", ""),
            )
            if rendered == "__PAGE_BREAK__":
                has_inline_break = True
                parts.append("__PAGE_BREAK__")
            elif rendered:
                parts.append(rendered)

        plain_text = self._extract_udf_structured_row_text(paragraph, context)
        has_rich_part = any(
            (
                "<table" in p.lower()
                or "<img" in p.lower()
                or "udf-data-html" in p
                or "udf-color-divider" in p
            )
            for p in parts
            if p != "__PAGE_BREAK__"
        )
        if has_inline_break and not plain_text.strip() and not list_marker and not has_rich_part:
            return "__PAGE_BREAK__"

        if not plain_text.strip() and not list_marker and not has_rich_part:
            parts = ["<br>"]
        elif not parts and not list_marker:
            parts.append("<br>")

        if not plain_text.strip():
            context.plain_tab_continuation_indent_px = 0.0
            context.list_continuation_left_indent = 0.0

        tabset_attr = self._parse_udf_tabset_attr(paragraph.attrib.get("TabSet", ""))
        data_attr = f' data-tabset="{escape(tabset_attr)}"' if tabset_attr else ""

        if has_inline_break:
            # Paragraf içinde <page-break/> varsa satır içi sentinel yerine temiz sayfa sonu ayırıcı üret
            chunks: list[list[str]] = [[]]
            for p in parts:
                if p == "__PAGE_BREAK__":
                    chunks.append([])
                else:
                    chunks[-1].append(p)
            out_blocks: list[str] = []
            for ci, chunk in enumerate(chunks):
                if ci > 0:
                    out_blocks.append('<div class="udf-explicit-break"></div>')
                chunk_html = "".join(chunk)
                if chunk_html:
                    if ci == 0 and list_marker:
                        list_li_pt = self._safe_float(paragraph.attrib.get("LeftIndent"))
                        context.list_continuation_left_indent = 0.0 if list_li_pt >= 18.0 else list_li_pt
                        marker_style = self._build_udf_list_marker_style(paragraph)
                        out_blocks.append(
                            self._render_udf_list_paragraph(
                                paragraph_style, list_marker, chunk_html, marker_style, left_indent_pt=list_li_pt
                            )
                        )
                    else:
                        out_blocks.append(f'<div class="udf-paragraph"{data_attr} style="{paragraph_style}">{chunk_html}</div>')
            return "".join(out_blocks)

        if list_marker:
            list_li_pt = self._safe_float(paragraph.attrib.get("LeftIndent"))
            # LeftIndent >= 18pt olduğunda numara sol girinti oluğunun içine çizilir;
            # devam paragrafları aynı LeftIndent ile kendiliğinden birebir hizalanır.
            context.list_continuation_left_indent = 0.0 if list_li_pt >= 18.0 else list_li_pt
            marker_style = self._build_udf_list_marker_style(paragraph)
            return self._render_udf_list_paragraph(
                paragraph_style, list_marker, "".join(parts), marker_style, left_indent_pt=list_li_pt
            )

        return f'<div class="udf-paragraph"{data_attr} style="{paragraph_style}">{"".join(parts)}</div>'

    def _render_udf_esas_karar_header_row(self, paragraph: ET.Element, context: UDFRenderContext) -> str:
        """Render only structural multi-field header tab row as stable two-column layout."""
        # Yapisal koruma:
        # - Sadece header section'da
        # - startPage>1 olan tekrar eden ust bilgi satirinda
        if context.current_section_tag != "header":
            return ""
        if int(max(1, context.current_section_start_page)) <= 1:
            return ""

        field_names = [
            (child.attrib.get("fieldName") or "").strip()
            for child in paragraph
            if child.tag == "field"
        ]
        if field_names.count("yEsasNo") != 1 or field_names.count("yKararNo") != 1:
            return ""

        runs: list[str] = []
        has_tab = False
        for child in paragraph:
            if child.tag == "tab":
                runs.append("\t")
                has_tab = True
                continue
            if child.tag == "field":
                runs.append(self._extract_udf_field_text(child, context.cdata_text, context.data_fields))
                continue
            if child.tag in ("content", "space"):
                runs.append(self._extract_udf_text_slice(context.cdata_text, child))
                continue
        if not has_tab:
            return ""
        if runs.count("\t") != 1:
            return ""

        merged = self._repair_udf_mojibake("".join(runs))
        if "Karar" not in merged and "Esas" not in merged:
            return ""

        left_raw, right_raw = (merged.split("\t", 1) + [""])[:2]
        left_text = " ".join(left_raw.split())
        right_text = " ".join(right_raw.split())
        if not left_text or not right_text:
            return ""
        # Normal "Esas No / Karar No" bloklarini disla: solda iki etiket satiri olur.
        if "\n" in left_raw or left_text.count(":") > 0:
            return ""
        if ":" not in right_text:
            return ""

        block_style = self._build_udf_block_style(paragraph)
        row_style = (
            f"{block_style};display:flex;justify-content:space-between;align-items:baseline;"
            "gap:16px;white-space:nowrap"
        )
        return (
            f'<div class="udf-paragraph udf-esas-karar-header-row" style="{row_style}">'
            f'<span class="udf-esas-karar-left">{escape(left_text)}</span>'
            f'<span class="udf-esas-karar-right">{escape(right_text)}</span>'
            f"</div>"
        )

    def _render_udf_list_paragraph(
        self,
        paragraph_style: str,
        marker: str,
        content_html: str,
        marker_style: str = "",
        left_indent_pt: float = 0.0,
    ) -> str:
        """Numaralı/madde imli paragrafları UYAP NumberedParagraphView oluğuna göre çizer."""
        if not content_html:
            content_html = "<br>"
        left_indent_px = self._pt_to_px(max(0.0, left_indent_pt))
        effective_style = paragraph_style
        if left_indent_px >= 24.0:
            # UYAP'ta numara (1., 2., 12.) LeftIndent sol girintisinin İÇİNDE yer alır;
            # metin tam olarak LeftIndent (ör. 25pt = 33.3px) noktasından başlar.
            gutter_px = min(left_indent_px, 32.0)
            gap_px = 6.0
            marker_col_px = max(16.0, gutter_px - gap_px)
            outer_pad_px = max(0.0, left_indent_px - (marker_col_px + gap_px))
            # _build_udf_block_style'dan gelen padding-left'i çift girintiyi önlemek için değiştir
            cleaned = re.sub(r"(?:^|;)padding-left:[^;]+", "", effective_style).lstrip(";")
            grid_css = (
                f"padding-left:{outer_pad_px:.1f}px;"
                f"grid-template-columns:{marker_col_px:.1f}px minmax(0, 1fr);"
                f"column-gap:{gap_px:.1f}px"
            )
            effective_style = f"{cleaned};{grid_css}" if cleaned else grid_css
        return (
            f'<div class="udf-paragraph udf-list-row" style="{effective_style}">'
            f'<span class="udf-list-marker" style="{marker_style}">{escape(marker)}</span>'
            f'<span class="udf-list-content">{content_html}</span>'
            f'</div>'
        )

    def _render_udf_split_list_continuation(
        self,
        paragraph: ET.Element,
        context: UDFRenderContext,
    ) -> str:
        """Continue a split list item on the next page without repeating its marker."""
        paragraph_style = self._build_udf_block_style(paragraph)
        parts = []
        last_inline_idx = -1
        for idx, child in enumerate(paragraph):
            if child.tag in ("content", "space", "field", "tab"):
                last_inline_idx = idx

        for idx, child in enumerate(paragraph):
            rendered = self._render_udf_inline(
                child,
                context,
                trim_trailing_newline=(idx == last_inline_idx),
                paragraph_tabset=paragraph.attrib.get("TabSet", ""),
            )
            if rendered:
                parts.append(rendered)

        content_html = "".join(parts) if parts else "<br>"
        return (
            f'<div class="udf-paragraph udf-list-row udf-list-continuation" style="{paragraph_style}">'
            f'<span class="udf-list-marker" aria-hidden="true"></span>'
            f'<span class="udf-list-content">{content_html}</span>'
            f'</div>'
        )

    def _is_udf_inline_numbered_tab_row(self, paragraph: ET.Element, context: UDFRenderContext) -> bool:
        """Detect plain paragraphs whose text starts with an inline numeric marker plus TAB."""
        if paragraph.attrib.get("Numbered") == "true" or paragraph.attrib.get("Bulleted") == "true":
            return False
        row_text = self._extract_udf_structured_row_text(paragraph, context)
        return bool(re.match(r"^\s*\d+\.\t+\S", row_text))

    def _render_udf_inline_numbered_tab_row(self, paragraph: ET.Element, context: UDFRenderContext) -> str:
        """Render text-encoded numbered rows as normal body paragraphs with a compact marker gap."""
        row_text = self._extract_udf_structured_row_text(paragraph, context)
        match = re.match(r"^\s*(\d+\.)\t+(.+)$", row_text, re.DOTALL)
        if not match:
            return ""
        marker, content_text = match.groups()
        paragraph_style = self._build_udf_block_style(paragraph)
        content_style = self._build_udf_text_style(paragraph)
        inline_text = f"{marker} {content_text.lstrip()}"
        return f'<div class="udf-paragraph" style="{paragraph_style}"><span style="{content_style}">{escape(inline_text)}</span></div>'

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
        # RepeatingLabel devam satirlari (header=false) colon icerse bile once continuation olarak ele alinmali.
        if (
            self._is_udf_repeating_continuation_row(paragraph)
            and self._is_udf_plain_tab_continuation_text(row_text)
        ):
            return "tab_continuation"
        if ":" in row_text and self._is_udf_structured_colon_row(paragraph):
            return "label_value"
        if self._is_udf_plain_tab_colon_row(row_text, paragraph):
            return "label_value"
        if self._is_udf_plain_tab_label_row(row_text, paragraph):
            return "plain_tab_label"
        if (
            context.plain_tab_continuation_indent_px > 0
            and self._is_udf_plain_tab_continuation_row(paragraph, row_text)
        ):
            return "tab_continuation"
        if (
            context.plain_tab_continuation_indent_px > 0
            and self._is_udf_hanging_value_continuation_row(paragraph, row_text)
        ):
            return "hanging_value_continuation"
        if (
            context.plain_tab_continuation_indent_px > 0
            and self._is_udf_left_indent_value_continuation_row(paragraph, row_text, context)
        ):
            return "hanging_value_continuation"
        if self._is_udf_list_value_continuation_row(paragraph, context, row_text):
            return "list_continuation"
        if self._safe_float(paragraph.attrib.get("Hanging")) <= 0:
            return "body"
        if ":" not in row_text and "\t" not in row_text:
            return "body"
        if self._udf_paragraph_has_leading_label(paragraph):
            return "label_value"
        return "body"

    def _render_udf_label_value_row(self, paragraph: ET.Element, context: UDFRenderContext) -> str:
        """Hanging + TabSet kullanan etiket/değer satırını sabit kolonla çizer."""
        label_parts = []
        label_text_parts = []
        label_width_parts = []
        value_parts = []
        in_value = False
        has_colon = False
        label_has_underline = False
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
                # Tab karakterlerini boşluğa çevir ama sonundaki boşlukları (tabları) silme
                # Böylece altı çizili tablar görünmeye devam eder.
                if child.attrib.get("underline") == "true":
                    label_has_underline = True
                    label_style = self._strip_udf_underline_style(label_style)
                label_text = self._expand_udf_tab_text(before)
                label_text_clean = label_text.strip()
                if label_text_clean:
                    label_text_parts.append(label_text_clean)
                    label_width_parts.append(label_text)
                    label_parts.append(
                        f'<span style="{label_style}">{self._escape_udf_label_text(label_text)}</span>'
                    )
                
                has_colon = True
                # Eğer etiketin son parçası altı çiziliyse iki noktayı da altı çizili yap
                value_text = after
                if value_text.startswith((" ", "\t")):
                    value_text = value_text.lstrip(" \t")
                if value_text:
                    value_tabset = child.attrib.get("TabSet") or paragraph.attrib.get("TabSet", "")
                    value_parts.append(
                        self._render_udf_text_with_tabs(value_text, label_style, value_tabset)
                    )
                in_value = True
                continue

            if not in_value:
                tab_count_before_colon += text.count(chr(9))
                label_text = self._expand_udf_tab_text(text)
                label_text_clean = label_text.strip()
                if label_text_clean:
                    label_text_parts.append(label_text_clean)
                    label_width_parts.append(label_text)
                    label_style = self._build_udf_text_style(child)
                    if child.attrib.get("underline") == "true":
                        label_has_underline = True
                        label_style = self._strip_udf_underline_style(label_style)
                    label_parts.append(
                        f'<span style="{label_style}">{self._escape_udf_label_text(label_text)}</span>'
                    )
                elif (child.tag == "space" or " " in label_text) and label_parts:
                    label_width_parts.append(" ")
                    label_style = self._build_udf_text_style(child)
                    if child.attrib.get("underline") == "true":
                        label_has_underline = True
                        label_style = self._strip_udf_underline_style(label_style)
                    label_parts.append(f'<span style="{label_style}"> </span>')
                continue

            value_text = text
            if not value_parts and value_text and not value_text.strip():
                continue
            if value_text:
                value_style = self._build_udf_text_style(child)
                value_tabset = child.attrib.get("TabSet") or paragraph.attrib.get("TabSet", "")
                value_parts.append(
                    self._render_udf_text_with_tabs(value_text, value_style, value_tabset)
                )

        if not label_parts and not value_parts:
            return ""

        label_text_joined = " ".join(label_text_parts)
        label_width_text = "".join(label_width_parts)
        if self._is_udf_full_width_label_row(label_text_joined):
            return self._render_udf_full_width_label_row(
                paragraph,
                label_text_joined,
                value_parts,
                label_has_underline,
                has_colon,
            )

        explicit_tab_pt = self._udf_label_tab_stop_width_pt(paragraph.attrib.get("TabSet"))
        label_width = self._udf_label_column_width_px(
            paragraph,
            label_width_text or label_text_joined,
            tab_count_before_colon,
        )
        if context.current_section_tag == "header" and explicit_tab_pt > 0:
            # Üst bilgi satırları (ör. ESAS NO / KARAR NO TabSet=72pt) kendi sekme durağını korur
            label_width = max(self._pt_to_px(explicit_tab_pt), len(label_text_joined) * 7.5 + 8.0)
        elif explicit_tab_pt > 0:
            # Belgenin açıkça tanımladığı TabSet durağına sadık kal (ör. 134pt veya 189pt)
            label_width = max(label_width, self._pt_to_px(explicit_tab_pt))
        else:
            base_shared_label_px = self._pt_to_px(144.0)
            if context.shared_colon_column_px <= 0:
                context.shared_colon_column_px = base_shared_label_px
            label_width = max(label_width, context.shared_colon_column_px, base_shared_label_px)
            context.shared_colon_column_px = max(context.shared_colon_column_px, label_width)
        row_style = self._build_udf_label_value_row_style(
            paragraph,
            label_width_text or label_text_joined,
            tab_count_before_colon,
            forced_label_width_px=label_width,
        )
        if context.current_section_tag != "header":
            context.plain_tab_continuation_indent_px = label_width + 10.0
        label_style = self._build_udf_label_cell_style(paragraph)
        colon_style = self._build_udf_colon_cell_style(paragraph)

        value_style = self._build_udf_value_cell_style(paragraph)
        label_html = "".join(label_parts)
        # In many UDFs (including engin önder.udf), the label->colon gap is created with a single TAB.
        # Extend the underline to the ":" column whenever at least one TAB exists before the colon.
        leader_mode = label_has_underline and has_colon and tab_count_before_colon >= 1
        if leader_mode:
            # Extend line across the ":" column (0px gap + 10px column = 10px)
            label_html = (
                '<span style="display:inline-block;width:calc(100% + 10px);border-bottom:1px solid currentColor;'
                'padding-bottom:1px;line-height:1.05;box-sizing:border-box;">'
                f'{label_html}'
                '</span>'
            )
        elif label_has_underline:
            label_html = f'<span style="text-decoration:underline">{label_html}</span>'

        return (
            f'<div class="udf-paragraph udf-label-row" style="{row_style}">'
            f'<span class="udf-label-cell" style="{label_style}">{label_html}</span>'
            f'<span class="udf-label-colon" style="{colon_style}">{":" if has_colon else ""}</span>'
            f'<span class="udf-value-cell" style="{value_style}">{"".join(value_parts) if value_parts else "&nbsp;"}</span>'
            f'</div>'
        )

    def _render_udf_full_width_label_row(
        self,
        paragraph: ET.Element,
        label_text: str,
        value_parts: list[str],
        label_has_underline: bool,
        has_colon: bool,
    ) -> str:
        """Render body label rows whose wrapped text returns to the full paragraph width."""
        style = self._build_udf_block_style(paragraph)
        style = f"{style};white-space:normal"
        label_style = self._build_udf_text_style(paragraph)
        label_style = self._strip_udf_underline_style(label_style)
        if "font-weight" not in label_style:
            label_style = f"{label_style};font-weight:700" if label_style else "font-weight:700"
        label_html = escape(label_text.strip())
        if label_has_underline:
            label_html = f'<span style="{label_style};text-decoration:underline">{label_html}</span>'
        else:
            label_html = f'<span style="{label_style}">{label_html}</span>'
        colon_html = ":" if has_colon else ""
        value_html = "".join(value_parts) if value_parts else "&nbsp;"
        return (
            f'<div class="udf-paragraph udf-label-inline" style="{style}">'
            f'{label_html}<span style="font-weight:700">&nbsp;{colon_html}&nbsp;</span>{value_html}'
            f'</div>'
        )

    def _render_udf_plain_tab_label_row(self, paragraph: ET.Element, context: UDFRenderContext) -> str:
        """Render tab-separated label/value rows that do not use ':' as a separator."""
        label_parts = []
        label_text_parts = []
        label_width_parts = []
        value_parts = []
        in_value = False
        skipping_leading_value_gap = False
        label_has_underline = False
        tab_count_before_value = 0
        has_colon = False

        for child in paragraph:
            if child.tag not in ("content", "field", "space", "tab"):
                rendered = self._render_udf_inline(child, context)
                if rendered:
                    (value_parts if in_value else label_parts).append(rendered)
                continue

            text = self._extract_udf_row_child_text(child, context)
            if not in_value and "\t" in text:
                before, after = re.split(r"\t+", text, maxsplit=1)
                separator_match = re.search(r"\t+", text)
                if separator_match:
                    tab_count_before_value += len(separator_match.group(0))
                label_style = self._build_udf_text_style(child)
                if child.attrib.get("underline") == "true":
                    label_has_underline = True
                    label_style = self._strip_udf_underline_style(label_style)
                label_text = self._expand_udf_tab_text(before)
                label_text_clean = label_text.strip()
                if label_text_clean:
                    label_text_parts.append(label_text_clean)
                    label_width_parts.append(label_text)
                    label_parts.append(
                        f'<span style="{label_style}">{self._escape_udf_label_text(label_text)}</span>'
                    )
                value_text = after.lstrip()
                if value_text.startswith(":"):
                    has_colon = True
                    value_text = value_text[1:].lstrip()
                if value_text:
                    value_style = self._build_udf_text_style(child)
                    value_tabset = child.attrib.get("TabSet") or paragraph.attrib.get("TabSet", "")
                    value_parts.append(
                        self._render_udf_text_with_tabs(value_text, value_style, value_tabset)
                    )
                    skipping_leading_value_gap = False
                else:
                    skipping_leading_value_gap = True
                in_value = True
                continue

            if not in_value:
                label_text = self._expand_udf_tab_text(text)
                label_text_clean = label_text.strip()
                if label_text_clean:
                    label_text_parts.append(label_text_clean)
                    label_width_parts.append(label_text)
                    label_style = self._build_udf_text_style(child)
                    if child.attrib.get("underline") == "true":
                        label_has_underline = True
                        label_style = self._strip_udf_underline_style(label_style)
                    label_parts.append(
                        f'<span style="{label_style}">{self._escape_udf_label_text(label_text)}</span>'
                    )
                elif (child.tag == "space" or " " in label_text) and label_parts:
                    label_width_parts.append(" ")
                    label_style = self._build_udf_text_style(child)
                    if child.attrib.get("underline") == "true":
                        label_has_underline = True
                        label_style = self._strip_udf_underline_style(label_style)
                    label_parts.append(f'<span style="{label_style}"> </span>')
                continue

            value_text = text
            if skipping_leading_value_gap:
                value_text = re.sub(r"^[ \t]+", "", value_text)
                if value_text == "":
                    continue
                skipping_leading_value_gap = False
            if value_text:
                value_style = self._build_udf_text_style(child)
                value_tabset = child.attrib.get("TabSet") or paragraph.attrib.get("TabSet", "")
                if not has_colon and value_text.lstrip().startswith(":"):
                    has_colon = True
                    value_text = value_text.lstrip()[1:].lstrip()
                value_parts.append(
                    self._render_udf_text_with_tabs(value_text, value_style, value_tabset)
                )

        if not label_parts and not value_parts:
            return ""

        label_text_joined = " ".join(label_text_parts)
        label_width_text = "".join(label_width_parts)
        base_shared_label_px = self._pt_to_px(155.0)
        if context.shared_colon_column_px <= 0:
            context.shared_colon_column_px = base_shared_label_px

        label_width = self._udf_label_column_width_px(
            paragraph,
            label_width_text or label_text_joined,
            tab_count_before_value,
        )
        label_width = max(label_width, context.shared_colon_column_px, base_shared_label_px)
        context.shared_colon_column_px = max(context.shared_colon_column_px, label_width)
        row_style = self._build_udf_label_value_row_style(
            paragraph,
            label_width_text or label_text_joined,
            tab_count_before_value,
            forced_label_width_px=label_width,
        )
        context.plain_tab_continuation_indent_px = label_width + 18.0

        label_style = self._build_udf_label_cell_style(paragraph)
        colon_style = self._build_udf_colon_cell_style(paragraph)
        value_style = self._build_udf_value_cell_style(paragraph)
        label_html = "".join(label_parts)
        if label_has_underline:
            label_html = (
                '<span style="display:inline-block;width:calc(100% + 18px);border-bottom:1px solid currentColor;'
                'padding-bottom:1px;line-height:1.05;box-sizing:border-box;">'
                f'{label_html}'
                '</span>'
            )

        return (
            f'<div class="udf-paragraph udf-label-row" style="{row_style}">'
            f'<span class="udf-label-cell" style="{label_style}">{label_html}</span>'
            f'<span class="udf-label-colon" style="{colon_style}">{":" if has_colon else ""}</span>'
            f'<span class="udf-value-cell" style="{value_style}">{"".join(value_parts) if value_parts else "&nbsp;"}</span>'
            f'</div>'
        )

    def _expand_udf_tab_text(self, text: str) -> str:
        """Expand literal TAB chars to a stable visible width for UDF layout fidelity."""
        if not text:
            return ""
        return text.replace("\t", " " * 8)

    def _escape_udf_label_text(self, text: str) -> str:
        """Escape label text while preserving spacing inside label cells."""
        if not text:
            return ""
        return escape(text).replace(" ", "&nbsp;")

    def _strip_udf_underline_style(self, style: str) -> str:
        """Remove inline underline so label leader line stays single and clean."""
        if not style:
            return ""
        parts = [
            part
            for part in style.split(";")
            if part.strip() and "text-decoration:underline" not in part
        ]
        return ";".join(parts)

    def _is_udf_full_width_label_row(self, label_text: str) -> bool:
        """Legal body labels wrap as normal paragraphs after the first line."""
        normalized = self._normalize_udf_label_key(label_text)
        if not normalized:
            return False
        full_width_labels = {
            "DELILLER",
            "DELILLERIMIZ",
            "HUKUKI DELILLER",
            "HUKUKI NEDENLER",
            "HUKUKI SEBEPLER",
            "NETICE VE TALEP",
            "SONUC",
            "SONUC VE ISTEM",
            "SONUC VE TALEP",
            "TALEP",
        }
        return normalized in full_width_labels

    def _udf_common_legal_label_width_px(self, label_text: str) -> float:
        """Keep common petition labels close to one shared ':' column across templates."""
        normalized = self._normalize_udf_label_key(label_text)
        if not normalized:
            return 0.0
        common_labels = {
            "DAVACI",
            "DAVACILAR",
            "DAVALI",
            "DAVALILAR",
            "VEKILI",
            "VEKILLERI",
            "DAVACI VEKILI",
            "DAVALI VEKILI",
            "ITIRAZ EDEN",
            "TEDBIR TALEP EDEN",
            "KORUMA KARARINA",
            "BASVURAN DAVACI",
            "BASVURAN DAVALI",
            "BASVURANDAVALI",
            "KARSI TARAF DAVACILAR",
            "KARSI TARAF",
            "TEMYIZ EDEN DAVACILAR",
            "KONU",
            "ACIKLAMALAR",
            "TALEP",
            "ESAS NO",
            "KARAR NO",
            "BASKAN",
            "UYE",
            "KATIP",
            "MAHKEMESI",
            "TARIHI",
            "KARAR TARIHI",
            "NUMARASI",
            "DAVANIN KONUSU",
            "KARARIN YAZ TARIHI",
            "KARARIN YAZ. TARIHI",
            "INCELENEN KARARIN MAHKEMESI",
            "INCELENEN KARARIN NUMARASI",
            "INCELEME KONUSU",
        }
        if normalized not in common_labels:
            return 0.0
        # 144pt = 2 inç (Java Swing 2. varsayılan sekme durağı ve UYAP TabSet=144.0 ile birebir hizalı)
        return self._pt_to_px(144.0)

    def _normalize_udf_label_key(self, text: str) -> str:
        """Normalize Turkish legal labels for layout classification."""
        if not text:
            return ""
        normalized = text.strip()
        # Handle both real Turkish chars and mojibake variants defensively.
        replacements = {
            "ç": "c", "Ç": "C", "Ã§": "c", "Ã‡": "C",
            "ğ": "g", "Ğ": "G", "ÄŸ": "g", "Äž": "G",
            "ı": "i", "İ": "I", "Ä±": "i", "Ä°": "I",
            "ö": "o", "Ö": "O", "Ã¶": "o", "Ã–": "O",
            "ş": "s", "Ş": "S", "ÅŸ": "s", "Åž": "S",
            "ü": "u", "Ü": "U", "Ã¼": "u", "Ãœ": "U",
        }
        for source, target in replacements.items():
            normalized = normalized.replace(source, target)
        normalized = normalized.upper()
        return " ".join(normalized.split())

    def _udf_label_tab_stop_width_pt(self, tabset: Optional[str]) -> float:
        """Return effective label-column tab width from UDF TabSet (points)."""
        if not tabset:
            return 0.0
        try:
            points = []
            for stop in str(tabset).split(","):
                points.append(float(stop.split(":")[0].strip()))
            if not points:
                return 0.0
            # Common pattern: 18,145 -> first is helper, label width is second-first.
            if len(points) >= 2 and points[0] <= 24.0 and points[1] > points[0]:
                return points[1] - points[0]
            return points[0]
        except (TypeError, ValueError, IndexError):
            return 0.0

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
        skipping_leading_gap = True
        for child in paragraph:
            if child.tag not in ("content", "field", "space", "tab"):
                rendered = self._render_udf_inline(child, context)
                if rendered:
                    parts.append(rendered)
                continue
            text = self._extract_udf_row_child_text(child, context)
            if skipping_leading_gap:
                text = re.sub(r"^[ \t]+", "", text)
                if text == "":
                    continue
                skipping_leading_gap = False
            text = self._expand_udf_tab_text(text)
            if text:
                parts.append(f'<span style="{self._build_udf_text_style(child)}">{escape(text)}</span>')
        if not parts:
            return ""

        style = self._build_udf_block_style(paragraph)
        style = f"{style};padding-left:{context.plain_tab_continuation_indent_px:.0f}px;text-indent:0;text-align:left"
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
                text = self._extract_udf_field_text(child, context.cdata_text, context.data_fields)
            else:
                text = self._extract_udf_text_slice(context.cdata_text, child)
            if skipping_leading_gap:
                # Continuation rows in many UDFs use a mix of tabs and spaces only to reach the
                # shared value column. Once we already render inside that column, keep none of
                # that prefix so every follow-up row starts at the same horizontal position.
                text = re.sub(r"^[ \t]+", "", text)
                if text == "":
                    continue
                skipping_leading_gap = False
            value_text = escape(self._expand_udf_tab_text(text))
            value_parts.append(
                f'<span style="{self._build_udf_text_style(child)}">{value_text}</span>'
            )

        if not value_parts:
            return ""

        row_style = self._build_udf_label_value_row_style(paragraph)
        if context.plain_tab_continuation_indent_px > 12.0:
            continuation_label_width = max(0.0, context.plain_tab_continuation_indent_px - 12.0)
            row_style = re.sub(
                r"grid-template-columns:[^;]+",
                f"grid-template-columns:{continuation_label_width:.0f}px 12px minmax(0, 1fr)",
                row_style,
                count=1,
            )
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

    def _render_udf_hanging_value_continuation_row(
        self,
        paragraph: ET.Element,
        context: UDFRenderContext,
    ) -> str:
        """Render hanging continuation paragraphs inside the previous value column."""
        value_parts = []
        skipping_leading_gap = True
        for child in paragraph:
            if child.tag not in ("content", "field", "space", "tab"):
                rendered = self._render_udf_inline(child, context)
                if rendered:
                    value_parts.append(rendered)
                continue
            text = self._extract_udf_row_child_text(child, context)
            if skipping_leading_gap:
                text = re.sub(r"^[ \t]+", "", text)
                if text == "":
                    continue
                skipping_leading_gap = False
            if text:
                value_style = self._build_udf_text_style(child)
                value_tabset = child.attrib.get("TabSet") or paragraph.attrib.get("TabSet", "")
                value_parts.append(
                    self._render_udf_text_with_tabs(text, value_style, value_tabset)
                )

        if not value_parts:
            return ""

        row_style = self._build_udf_label_value_row_style(paragraph)
        if context.plain_tab_continuation_indent_px > 12.0:
            continuation_label_width = max(0.0, context.plain_tab_continuation_indent_px - 12.0)
            row_style = re.sub(
                r"grid-template-columns:[^;]+",
                f"grid-template-columns:{continuation_label_width:.0f}px 12px minmax(0, 1fr)",
                row_style,
                count=1,
            )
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

    def _is_udf_list_value_continuation_row(
        self,
        paragraph: ET.Element,
        context: UDFRenderContext,
        row_text: str,
    ) -> bool:
        """Detect body paragraphs that continue the text column of the preceding list item."""
        if context.list_continuation_left_indent <= 0 or not row_text.strip():
            return False
        if paragraph.attrib.get("Numbered") == "true" or paragraph.attrib.get("Bulleted") == "true":
            return False
        if ":" in row_text or "\t" in row_text:
            return False
        if self._safe_float(paragraph.attrib.get("Hanging")) > 0:
            return False
        left_indent = self._safe_float(paragraph.attrib.get("LeftIndent"))
        return abs(left_indent - context.list_continuation_left_indent) <= 1.0

    def _render_udf_list_value_continuation(
        self,
        paragraph: ET.Element,
        context: UDFRenderContext,
    ) -> str:
        """Render a non-numbered paragraph under the previous list item's text column."""
        paragraph_style = self._build_udf_block_style(paragraph)
        parts = []
        last_inline_idx = -1
        for idx, child in enumerate(paragraph):
            if child.tag in ("content", "space", "field", "tab"):
                last_inline_idx = idx

        for idx, child in enumerate(paragraph):
            rendered = self._render_udf_inline(
                child,
                context,
                trim_trailing_newline=(idx == last_inline_idx),
            )
            if rendered:
                parts.append(rendered)

        content_html = "".join(parts) if parts else "<br>"
        return (
            f'<div class="udf-paragraph udf-list-row udf-list-continuation" style="{paragraph_style}">'
            f'<span class="udf-list-marker" aria-hidden="true"></span>'
            f'<span class="udf-list-content">{content_html}</span>'
            f'</div>'
        )

    def _is_udf_structured_colon_row(self, paragraph: ET.Element) -> bool:
        """Belge metadata satırlarında ':' karakterini kolon ayırıcı olarak yorumlar."""
        if self._safe_float(paragraph.attrib.get("Hanging")) > 0:
            # Not every hanging paragraph is a label/value row. Continuation rows in petitions
            # often contain literal ':' inside values such as "TC:123..." and must stay in the
            # previous value column instead of being split again at that colon.
            return self._udf_paragraph_has_leading_label(paragraph)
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
        """Avoid treating body headings like TALEP:/CEVAP:/DAVANIN ÖZETİ: as narrow 2-column grids."""
        if ":" not in row_text:
            return False
        if self._safe_float(paragraph.attrib.get("Hanging")) > 0:
            return False
        if self._is_udf_plain_tab_continuation_text(row_text):
            return False
        # Hanging=0 ve iki yana yaslı (Alignment=3) paragraflar (DAVANIN ÖZETİ, SAVUNMANIN ÖZETİ vb.)
        # 1. satırda TabSet durağını kullanır, 2. satırdan itibaren sol kenardan (x=0) devam eder.
        if paragraph.attrib.get("Alignment") == "3":
            return True
        before, after = row_text.split(":", 1)
        label = before.strip()
        if len(after.strip()) > 95:
            return True
        if self._safe_float(paragraph.attrib.get("FirstLineIndent")) <= 0:
            return False
        return bool(label and after.strip() and len(label) <= 32)

    def _is_udf_plain_tab_colon_row(self, row_text: str, paragraph: ET.Element) -> bool:
        """Detect petition rows built with literal tab characters instead of UDF fields."""
        if ":" not in row_text or "\t" not in row_text:
            return False
        if self._is_udf_plain_tab_continuation_text(row_text):
            return False
        match = re.match(r"^(?P<label>[^\t:\n]+?)\t+\s*:\s*(?P<value>\S.*)$", row_text, re.DOTALL)
        if not match:
            return False
        label = match.group("label").replace("\t", " ").strip()
        if len(label) > 36:
            return False
        return any(child.tag == "tab" for child in paragraph) or row_text.count("\t") > 0

    def _is_udf_plain_tab_label_row(self, row_text: str, paragraph: ET.Element) -> bool:
        """Detect label/value rows separated only by literal tabs."""
        if "\t" not in row_text:
            return False
        if self._is_udf_plain_tab_continuation_text(row_text):
            return False
        if re.match(r"^[^\t:\n]+?\t+\s*:\s*\S", row_text, re.DOTALL):
            return False
        match = re.match(r"^(?P<label>[^\t\n]+?)\t+(?P<value>[^\n]*?)\s*$", row_text, re.DOTALL)
        if not match:
            return False
        label = match.group("label").strip()
        value = match.group("value").strip()
        if not label:
            return False
        if len(label) > 36:
            return False
        return (
            any(child.tag == "tab" for child in paragraph)
            or row_text.count("\t") > 0
            or value == ""
        )

    def _is_udf_plain_tab_continuation_row(self, paragraph: ET.Element, row_text: str) -> bool:
        """Detect a tab-prefixed continuation of a previous plain label row."""
        if not self._is_udf_plain_tab_continuation_text(row_text):
            return False
        if (
            paragraph.attrib.get("RepeatingLabel") != "true"
            and self._safe_float(paragraph.attrib.get("Hanging")) <= 0
            and row_text.strip().isupper()
            and len(row_text.strip()) > 12
        ):
            return False
        return True

    def _is_udf_hanging_value_continuation_row(self, paragraph: ET.Element, row_text: str) -> bool:
        """Detect hanging paragraphs that should continue the previous value column."""
        if not row_text.strip():
            return False
        if self._safe_float(paragraph.attrib.get("Hanging")) <= 0:
            return False
        if self._udf_paragraph_has_leading_label(paragraph):
            return False
        return True

    def _is_udf_left_indent_value_continuation_row(
        self,
        paragraph: ET.Element,
        row_text: str,
        context: UDFRenderContext,
    ) -> bool:
        """Detect non-hanging left-indented rows that continue the previous value column."""
        if not row_text.strip():
            return False
        if paragraph.attrib.get("Alignment") != "3":
            return False
        if self._safe_float(paragraph.attrib.get("Hanging")) > 0:
            return False
        if self._udf_paragraph_has_leading_label(paragraph):
            return False
        if "\t" in row_text:
            return False

        left_indent_px = self._pt_to_px(self._safe_float(paragraph.attrib.get("LeftIndent")))
        if left_indent_px <= 0 or context.plain_tab_continuation_indent_px <= 0:
            return False

        # UDF editors often store continuation rows with only left indent (no Hanging),
        # while the visual target is the previous label row's value column.
        tolerance_px = self._pt_to_px(28.0)
        return abs(left_indent_px - context.plain_tab_continuation_indent_px) <= tolerance_px

    def _is_udf_tabular_continuation_row(self, paragraph: ET.Element) -> bool:
        """Continuation rows in repeating label groups keep the parent tab columns."""
        return (
            (
                self._first_udf_tab_stop(paragraph.attrib.get("TabSet")) > 0
                or self._safe_float(paragraph.attrib.get("Hanging")) <= 0
            )
            and not self._udf_paragraph_has_leading_label(paragraph)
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
        """Label/değer satırlarında content ve field metnini aynı yoldan okur."""
        if child.tag == "tab":
            return "\t"
        if child.tag == "field":
            return self._extract_udf_field_text(child, context.cdata_text, context.data_fields)
        return self._extract_udf_text_slice(context.cdata_text, child)

    def _is_udf_repeating_continuation_row(self, paragraph: ET.Element) -> bool:
        """RepeatingLabel grubundaki etiketsiz devam satırını tanır."""
        if paragraph.attrib.get("RepeatingLabel") != "true":
            return False
        return not any(child.attrib.get("header") == "true" for child in paragraph)

    def _render_udf_table(self, table: ET.Element, context: UDFRenderContext) -> str:
        """Tablo düğümünü orantılı genişlikler, kenarlık mirası ve hücre birleştirme ile HTML'e çevirir."""
        if self._is_udf_form_like_table(table):
            rendered_form = self._render_udf_form_like_table(table, context)
            if rendered_form:
                return rendered_form
        colgroup = ""
        table_style = self._build_udf_table_style(table)
        table_border_none = self._is_udf_border_none(table.attrib)
        column_spans = self._parse_udf_numeric_list(
            table.attrib.get("columnSpans") or table.attrib.get("ColumnSpans", "")
        )
        column_count = max(
            1,
            int(
                self._safe_float(
                    table.attrib.get("columnCount", str(len(column_spans) or 1))
                )
            ),
        )
        # UYAP columnSpans değerleri orantılı sütun ağırlıklarıdır; her zaman %100 genişliğe oranla.
        if column_spans:
            effective_spans = [max(0.0, w) for w in column_spans[:column_count]]
            if len(effective_spans) < column_count:
                avg = (sum(effective_spans) / len(effective_spans)) if effective_spans else 1.0
                effective_spans.extend([max(1.0, avg)] * (column_count - len(effective_spans)))
            total = sum(effective_spans)
            if total > 0:
                cols = "".join(
                    f'<col style="width:{(w / total) * 100:.2f}%">'
                    for w in effective_spans
                )
                colgroup = f"<colgroup>{cols}</colgroup>"
        elif column_count > 1:
            pct = 100.0 / column_count
            cols = "".join(f'<col style="width:{pct:.2f}%">' for _ in range(column_count))
            colgroup = f"<colgroup>{cols}</colgroup>"

        table_name = escape((table.attrib.get("tableName") or "").strip())

        rows_html = []
        active_rowspans: dict[int, int] = {}  # col_idx -> kalan satır sayısı
        total_cell_count = 0
        hidden_border_cell_count = 0

        for row_index, row in enumerate(table.findall("./row")):
            # rowSpans UYAP'ta satır yüksekliği değildir; sadece açık <row height> kullanılır.
            row_style = self._build_udf_row_style(row)
            row_name = escape((row.attrib.get("rowName") or "").strip())
            row_type = escape((row.attrib.get("rowType") or "").strip())
            row_cells = list(row.findall("./cell"))
            explicit_colspans = [
                max(
                    1,
                    int(
                        self._safe_float(
                            cell.attrib.get("colspan")
                            or cell.attrib.get("columnSpan")
                            or cell.attrib.get("colSpan")
                            or "1"
                        )
                    ),
                )
                for cell in row_cells
            ]
            occupied_by_prev_rowspan = sum(1 for rem in active_rowspans.values() if rem > 0)
            consumed_columns = occupied_by_prev_rowspan + sum(explicit_colspans)
            missing_columns = max(0, column_count - consumed_columns)
            last_implicit_index = -1
            if missing_columns > 0:
                for cell_index, cell in enumerate(row_cells):
                    if not any(k in cell.attrib for k in ("colspan", "columnSpan", "colSpan")):
                        last_implicit_index = cell_index

            # Mevcut satırdaki rowspan sayaçlarını bir sonraki satır için güncelle
            next_rowspans = {col: rem - 1 for col, rem in active_rowspans.items() if rem > 1}
            col_cursor = 0
            cells_html = []
            for cell_index, cell in enumerate(row_cells):
                while active_rowspans.get(col_cursor, 0) > 0:
                    col_cursor += 1
                cell_parts = []
                for child in cell:
                    rendered = self._render_udf_element(child, context)
                    if rendered and rendered != "__PAGE_BREAK__":
                        cell_parts.append(rendered)
                colspan = explicit_colspans[cell_index]
                if cell_index == last_implicit_index:
                    colspan += missing_columns
                rowspan_attr = (
                    cell.attrib.get("rowspan")
                    or cell.attrib.get("rowSpan")
                )
                rowspan = max(1, int(self._safe_float(rowspan_attr))) if rowspan_attr else 1
                if rowspan > 1:
                    for offset in range(colspan):
                        next_rowspans[col_cursor + offset] = max(
                            next_rowspans.get(col_cursor + offset, 0), rowspan - 1
                        )
                col_cursor += colspan
                span_attrs = []
                if colspan > 1:
                    span_attrs.append(f' colspan="{colspan}"')
                if rowspan > 1:
                    span_attrs.append(f' rowspan="{rowspan}"')
                cell_style, cell_hidden = self._build_udf_cell_style_with_meta(
                    cell,
                    row=row,
                    table=table,
                    table_border_none=table_border_none,
                )
                total_cell_count += 1
                if cell_hidden:
                    hidden_border_cell_count += 1
                if not cell_parts:
                    cell_parts.append('<div class="udf-paragraph" style="font-size:1px;line-height:1">&nbsp;</div>')
                else:
                    # Boş onay/boşluk hücreleri (yalnızca <br> üretenler) komşu küçük puntolu satırları şişirmesin
                    joined_cell = "".join(cell_parts)
                    if "<table" not in joined_cell.lower() and "<img" not in joined_cell.lower() and "udf-color-divider" not in joined_cell:
                        visible_cell_text = unescape(re.sub(r"<[^>]+>", "", joined_cell)).replace("\u00a0", "").strip()
                        if not visible_cell_text:
                            cell_parts = ['<div class="udf-paragraph" style="font-size:1px;line-height:1">&nbsp;</div>']
                cells_html.append(f'<td style="{cell_style}"{"".join(span_attrs)}>{"".join(cell_parts)}</td>')
            active_rowspans = next_rowspans
            rows_html.append(
                f'<tr style="{row_style}" data-row-name="{row_name}" data-row-type="{row_type}">{"".join(cells_html)}</tr>'
            )

        # Tüm hücreler gizli kenarlıklıysa (udfport davranışı) dış tablo kenarlığını da kapat
        if total_cell_count > 0 and hidden_border_cell_count == total_cell_count and "border:none" not in table_style:
            table_style = f"{table_style};border:none" if table_style else "border:none"

        return (
            f'<table class="udf-table" style="{table_style}" data-table-name="{table_name}">'
            f"{colgroup}<tbody>{''.join(rows_html)}</tbody></table>"
        )

    def _is_udf_form_like_table(self, table: ET.Element) -> bool:
        """Yalnızca kenarlıksız (borderNone) 3 sütunlu form tablolarını düz etiket/değer satırları olarak tanır."""
        border_mode = (table.attrib.get("border") or "").strip()
        if border_mode and border_mode != "borderNone":
            return False
        column_count = int(self._safe_float(table.attrib.get("columnCount", "0")))
        column_spans = self._parse_udf_numeric_list(table.attrib.get("columnSpans", ""))
        if column_count != 3 or len(column_spans) < 3:
            return False
        if max(0.0, column_spans[1]) > 18.0:
            return False
        rows = table.findall("./row")
        if len(rows) < 3:
            return False
        # 3'ten fazla hücre içeren satır varsa normal HTML tablo olarak çizilsin (veri kaybı olmasın)
        if any(len(r.findall("./cell")) > 3 for r in rows):
            return False
        structured_rows = 0
        merged_rows = 0
        for row in rows[: min(12, len(rows))]:
            cells = row.findall("./cell")
            if len(cells) == 3:
                structured_rows += 1
            elif len(cells) == 1:
                merged_rows += 1
        return structured_rows >= 2 and merged_rows >= 1

    def _render_udf_form_like_table(self, table: ET.Element, context: UDFRenderContext) -> str:
        """Render 3-column UDF form tables without visible grid borders (2 hücreli satırları da korur)."""
        column_spans = self._parse_udf_numeric_list(table.attrib.get("columnSpans", ""))
        label_width = self._pt_to_px(max(0.0, column_spans[0])) if column_spans else self._pt_to_px(103.0)
        colon_width = self._pt_to_px(max(0.0, column_spans[1])) if len(column_spans) > 1 else 12.0
        rows_html = []
        for row in table.findall("./row"):
            row_style = self._build_udf_row_style(row)
            cells = list(row.findall("./cell"))
            if len(cells) == 1:
                merged_parts = []
                for child in cells[0]:
                    rendered = self._render_udf_element(child, context)
                    if rendered and rendered != "__PAGE_BREAK__":
                        merged_parts.append(rendered)
                merged_html = "".join(merged_parts).strip()
                if merged_html:
                    merged_style = "white-space:normal"
                    if row_style:
                        merged_style = f"{merged_style};{row_style}"
                    rows_html.append(
                        f'<div class="udf-form-row udf-form-row-merged" style="{merged_style}">{merged_html}</div>'
                    )
                else:
                    spacer_style = row_style or "height:12px"
                    rows_html.append(f'<div class="udf-form-row udf-form-row-spacer" style="{spacer_style}"></div>')
                continue

            if len(cells) == 2:
                pair_html = []
                for cell in cells:
                    parts = []
                    for child in cell:
                        rendered = self._render_udf_element(child, context)
                        if rendered and rendered != "__PAGE_BREAK__":
                            parts.append(rendered)
                    pair_html.append("".join(parts).strip())
                if not any(pair_html):
                    spacer_style = row_style or "height:12px"
                    rows_html.append(f'<div class="udf-form-row udf-form-row-spacer" style="{spacer_style}"></div>')
                    continue
                pair_row_style = (
                    f"display:grid;grid-template-columns:{label_width:.0f}px minmax(0, 1fr);"
                    "column-gap:8px;align-items:start;white-space:normal"
                )
                if row_style:
                    pair_row_style = f"{pair_row_style};{row_style}"
                rows_html.append(
                    f'<div class="udf-form-row" style="{pair_row_style}">'
                    f'<div class="udf-form-label">{pair_html[0] or "&nbsp;"}</div>'
                    f'<div class="udf-form-value">{pair_html[1] or "&nbsp;"}</div>'
                    f'</div>'
                )
                continue

            if len(cells) < 3:
                continue

            cell_html = []
            for cell in cells[:3]:
                parts = []
                for child in cell:
                    rendered = self._render_udf_element(child, context)
                    if rendered and rendered != "__PAGE_BREAK__":
                        parts.append(rendered)
                cell_html.append("".join(parts).strip())

            if not any(cell_html):
                spacer_style = row_style or "height:12px"
                rows_html.append(f'<div class="udf-form-row udf-form-row-spacer" style="{spacer_style}"></div>')
                continue

            flat_row_style = (
                f"display:grid;grid-template-columns:{label_width:.0f}px {max(12.0, colon_width):.0f}px minmax(0, 1fr);"
                "column-gap:6px;align-items:start;white-space:normal"
            )
            if row_style:
                flat_row_style = f"{flat_row_style};{row_style}"
            rows_html.append(
                f'<div class="udf-form-row" style="{flat_row_style}">'
                f'<div class="udf-form-label">{cell_html[0] or "&nbsp;"}</div>'
                f'<div class="udf-form-colon">{cell_html[1] or "&nbsp;"}</div>'
                f'<div class="udf-form-value">{cell_html[2] or "&nbsp;"}</div>'
                f'</div>'
            )

        if not rows_html:
            return ""
        return f'<div class="udf-form-table">{"".join(rows_html)}</div>'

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

    def _render_udf_inline(
        self,
        element: ET.Element,
        context: UDFRenderContext,
        trim_trailing_newline: bool = False,
        paragraph_tabset: str = "",
    ) -> str:
        """Satır içi UDF düğümlerini HTML'e çevirir."""
        tag = element.tag
        if tag in ("content", "space"):
            text = self._extract_udf_text_slice(context.cdata_text, element)
            if trim_trailing_newline:
                text = self._trim_single_trailing_newline(text)
            if not text:
                if tag == "space":
                    count = max(1, int(self._safe_float(element.attrib.get("count", "1"))))
                    return "&nbsp;" * min(count, 64)
                return ""
            # UYAP'ta 40+ boşluk + arka plan rengi ile çizilmiş yatay ayraç şeritlerini tek çizgiye indirge
            if not text.strip():
                ws_count = sum(1 for ch in text if ch in (" ", "\t", "\u00a0"))
                bg_css = self._udf_argb_to_css(element.attrib.get("background"))
                sz_pt = self._safe_float(element.attrib.get("size", "0"))
                if ws_count >= 40 and bg_css and (sz_pt <= 0 or sz_pt <= 6.0):
                    bar_h = 3 if (0 < sz_pt <= 2.5) else 4
                    return (
                        f'<span class="udf-color-divider" '
                        f'style="height:{bar_h}px;background-color:{bg_css};"></span>'
                    )
            style = self._build_udf_text_style(element)
            effective_tabset = element.attrib.get("TabSet", "") or paragraph_tabset
            return self._render_udf_text_with_tabs(text, style, effective_tabset)
        if tag == "field":
            return self._render_udf_field(
                element,
                context,
                trim_trailing_newline,
                paragraph_tabset=paragraph_tabset,
            )
        if tag == "tab":
            return self._render_udf_tab(element, paragraph_tabset)
        if tag == "image":
            return self._render_udf_image(element, context, inline=True)
        if tag in ("page-break", "pagebreak"):
            return "__PAGE_BREAK__"
        return ""

    def _render_udf_image(self, element: ET.Element, context: UDFRenderContext, inline: bool = False) -> str:
        """Base64 UDF görselini HTML img olarak döndürür (udfport çoklu anahtar eşleştirmesiyle)."""
        image_data = (element.attrib.get("imageData") or "").strip()
        if not image_data:
            image_ref = (
                element.attrib.get("src")
                or element.attrib.get("path")
                or element.attrib.get("href")
                or element.attrib.get("imageRef")
                or element.attrib.get("fileName")
                or ""
            ).strip().replace("\\", "/")
            if image_ref:
                norm_ref = image_ref.lstrip("/")
                lower_ref = norm_ref.lower()
                base_ref = os.path.basename(norm_ref)
                base_lower = base_ref.lower()
                for key in (image_ref, norm_ref, lower_ref, base_ref, base_lower):
                    if key and key in context.images:
                        image_data = context.images[key]
                        break

        if not image_data:
            return ""

        safe_b64 = _sanitize_base64(image_data)
        if not safe_b64:
            return ""
        mime_type = _detect_base64_image_mime(safe_b64)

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

        return f'<img class="udf-image" src="data:{mime_type};base64,{safe_b64}" style="{";".join(style_parts)}">'

    def _render_udf_field(
        self,
        element: ET.Element,
        context: UDFRenderContext,
        trim_trailing_newline: bool = False,
        paragraph_tabset: str = "",
    ) -> str:
        """Field düğümünü (Format 1.7 <data> öncelikli) metin/stil kaybı olmadan HTML'e çevirir."""
        field_name = (element.attrib.get("fieldName") or "").strip()
        if field_name and context.data_fields and field_name in context.data_fields:
            data_val = context.data_fields[field_name]
            if data_val and "<table" in data_val.lower() and "<tr" in data_val.lower():
                return self._sanitize_udf_data_html(data_val)
            text = data_val
        else:
            text = self._extract_udf_field_text(element, context.cdata_text, context.data_fields)

        if trim_trailing_newline:
            text = self._trim_single_trailing_newline(text)
        if not text:
            return ""
        style = self._build_udf_text_style(element)
        effective_tabset = element.attrib.get("TabSet", "") or paragraph_tabset
        rendered = self._render_udf_text_with_tabs(text, style, effective_tabset)
        return rendered.replace("<span ", '<span class="udf-field" ', 1) if rendered.startswith("<span ") else rendered

    def _render_udf_tab(self, element: ET.Element, paragraph_tabset: str = "") -> str:
        """UDF <tab> düğümünü gerçek cetvel motorunun ölçeceği işaretçiye çevirir."""
        if element.attrib.get("underline") == "true":
            return (
                '<span class="udf-tab udf-tab-marker" data-tab="1" '
                'style="border-bottom:1px solid currentColor;line-height:1.05;box-sizing:border-box;">&nbsp;</span>'
            )
        return '<span class="udf-tab udf-tab-marker" data-tab="1">&nbsp;</span>'

    def _trim_single_trailing_newline(self, text: str) -> str:
        """Trim one trailing LF emitted by UDF editor so paragraph margins don't double-space."""
        if not text:
            return text
        if text.endswith("\r\n"):
            return text[:-2]
        if text.endswith("\n"):
            return text[:-1]
        return text

    def _render_udf_text_with_tabs(self, text: str, style: str, tabset: Optional[str] = None) -> str:
        """Literal \\t karakterlerini cetvel (TabSet) motoru için işaretli sekmelere çevirir."""
        if "\t" not in text:
            return f'<span style="{style}">{escape(text)}</span>'
        has_underline = "text-decoration:underline" in style.replace(" ", "").lower()
        tab_style_attr = (
            ' style="border-bottom:1px solid currentColor;line-height:1.05;box-sizing:border-box;"'
            if has_underline else ""
        )
        parts = text.split("\t")
        out = []
        for i, part in enumerate(parts):
            if i > 0:
                out.append(f'<span class="udf-tab udf-tab-marker" data-tab="1"{tab_style_attr}>&nbsp;</span>')
            if part:
                out.append(f'<span style="{style}">{escape(part)}</span>')
        return "".join(out)

    def _udf_tab_stop_width_px(self, tabset: Optional[str]) -> float:
        """Convert first UDF TabSet stop to px width for inline tab rendering."""
        first_stop_pt = self._first_udf_tab_stop(tabset)
        if first_stop_pt <= 0:
            return 0.0
        # Büyük başlık satırlarında (ör. mahkeme adı + sağ kolon) yüksek tab-stop bilgisi
        # hizayı belirliyor; bu yüzden üst sınırı gerçekçi ama güvenli bir değerde tut.
        return max(14.0, min(420.0, self._pt_to_px(first_stop_pt)))

    _UDF_SYMBOL_GLYPH_MAP = str.maketrans({
        "\uf0d8": "\u27a2",  # Wingdings 3D ok -> ➢
        "\uf0b7": "\u2022",  # Symbol nokta -> •
        "\uf0a7": "\u25aa",  # Wingdings küçük kare -> ▪
        "\uf0a8": "\u2610",  # Wingdings boş onay kutusu -> ☐
        "\uf0fe": "\u2611",  # Wingdings işaretli onay kutusu -> ☑
        "\uf0fd": "\u2612",  # Wingdings çarpılı kutu -> ☒
        "\uf0fc": "\u2713",  # Wingdings onay işareti -> ✓
        "\uf0fb": "\u2717",  # Wingdings çarpı -> ✗
        "\uf076": "\u2756",  # Wingdings elmas -> ❖
        "\uf0e0": "\u2794",  # Wingdings kalın ok -> ➔
        "\uf0be": "\u2014",  # Uzun tire -> —
        "\uf02d": "-",       # Kısa tire
        "\uf0de": "\u21d2",  # Çift ok -> ⇒
        "\uf0ae": "\u2192",  # Sağ ok -> →
        "\uf0b0": "\u00b0",  # Derece -> °
        "\uf0b1": "\u00b1",  # Artı-eksi -> ±
    })

    def _extract_udf_text_slice(self, cdata_text: str, element: ET.Element) -> str:
        """startOffset/length ile CDATA içinden metin parçası çıkarır (cdata/count fallback destekli)."""
        if "startOffset" not in element.attrib and "length" not in element.attrib:
            inline_cdata = element.attrib.get("cdata")
            if inline_cdata:
                return self._repair_udf_mojibake(inline_cdata).translate(self._UDF_SYMBOL_GLYPH_MAP)
            if element.tag == "space":
                count = max(1, int(self._safe_float(element.attrib.get("count", "1"))))
                return " " * min(count, 64)
            if element.text:
                return self._repair_udf_mojibake(element.text).translate(self._UDF_SYMBOL_GLYPH_MAP)
            return ""

        try:
            start = int(float(element.attrib.get("startOffset", "0")))
            length = int(float(element.attrib.get("length", "0")))
        except ValueError:
            return ""

        if length <= 0 or start < 0:
            # Fallback for empty space elements which might still imply a space character
            if element.tag == "space":
                count = max(1, int(self._safe_float(element.attrib.get("count", "1"))))
                return " " * min(count, 64)
            return ""

        # CDATA içinden tam kesit al (startOffset/length codepoint bazlıdır).
        text = cdata_text[start:start + length]

        # Eğer space etiketi boş gelmişse ama length > 0 ise, ham metindeki karakterleri koru
        if element.tag == "space" and not text:
            return " " * length

        # udf-cli davranışı: boş paragraf placeholder'ını ve image placeholder'ını metinden filtrele.
        # (Görseli <image> node'u zaten ayrıca çiziyoruz.)
        if text:
            text = text.replace("\u200B", "").replace("\uFFFC", "")

        # Offsets already applied; safe to repair mojibake and map PUA Wingdings/Symbol glyphs.
        if text:
            text = self._repair_udf_mojibake(text).translate(self._UDF_SYMBOL_GLYPH_MAP)

        return text

    def _repair_udf_mojibake(self, text: str) -> str:
        """Yaygın UTF-8/CP1252/Latin-1 mojibake bozulmalarını geçerli Türkçe karakterlere zarar vermeden onarır."""
        if not text:
            return text
        mojibake_markers = (
            "Ã§", "Ã¼", "Ã¶", "Ã‡", "Ãœ", "Ã–",
            "Ä±", "Ä°", "ÄŸ", "Äž", "ÅŸ", "Åž",
            "Ã¢â‚¬", "Ã‚",
        )
        if not any(marker in text for marker in mojibake_markers):
            return text
        for src_enc in ("cp1252", "latin1"):
            try:
                # strict: geçerli Türkçe Unicode karakterleri içeriyorsa asla bozma
                repaired = text.encode(src_enc, errors="strict").decode("utf-8", errors="strict")
                if repaired:
                    return repaired
            except Exception:
                continue
        return text

    def _extract_udf_field_text(
        self,
        element: ET.Element,
        cdata_text: str,
        data_fields: Optional[dict[str, str]] = None,
    ) -> str:
        """Field içeriğini önce <data> bloğu, sonra offset/length ve attribute/text fallback ile bulur."""
        if data_fields:
            field_name = (element.attrib.get("fieldName") or "").strip()
            if field_name and field_name in data_fields:
                return data_fields[field_name]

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

    def _resolve_udf_paragraph_font_size(
        self,
        paragraph: ET.Element,
        context: Optional[UDFRenderContext] = None,
    ) -> float:
        """Paragrafın gerçek satır kutusu (CSS strut) puntosunu görünür alt düğümlerden belirler."""
        visible_sizes: list[float] = []
        all_sizes: list[float] = []
        for child in self._iter_udf_paragraph_children(paragraph):
            if child.tag not in ("content", "field", "space"):
                continue
            sz = self._safe_float(child.attrib.get("size") or child.attrib.get("fontSize"))
            if sz <= 0:
                continue
            all_sizes.append(sz)
            if context is not None:
                if child.tag == "field":
                    txt = self._extract_udf_field_text(child, context.cdata_text, context.data_fields)
                else:
                    txt = self._extract_udf_text_slice(context.cdata_text, child)
                if txt and txt.strip():
                    visible_sizes.append(sz)
            else:
                visible_sizes.append(sz)

        if visible_sizes:
            return max(visible_sizes)
        if all_sizes:
            return min(all_sizes)
        return self._safe_float(paragraph.attrib.get("size") or paragraph.attrib.get("fontSize"))

    def _build_udf_block_style(
        self,
        element: ET.Element,
        context: Optional[UDFRenderContext] = None,
    ) -> str:
        """Paragraf seviyesindeki CSS stilini üretir (gerçek satır puntosu dahil)."""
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

        effective_font_pt = self._resolve_udf_paragraph_font_size(element, context)
        if effective_font_pt > 0:
            styles.append(f"font-size:{self._udf_css_font_size(effective_font_pt):.2f}pt")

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
        has_explicit_tabset = bool(self._parse_udf_tabset_attr(element.attrib.get("TabSet", "")))
        if hanging_indent_px > 0 and has_explicit_tabset:
            # Saf cetvel kuralı: 2. ve sonraki satırlar LeftIndent+Hanging, 1. satır LeftIndent+FirstLineIndent
            styles.append(f"padding-left:{left_indent_px + hanging_indent_px:.1f}px")
            styles.append(f"text-indent:{first_indent_px - hanging_indent_px:.1f}px")
        elif hanging_indent_px > 0 and self._udf_paragraph_has_leading_label(element):
            styles.append(f"padding-left:{left_indent_px + hanging_indent_px:.0f}px")
            styles.append(f"text-indent:{first_indent_px - hanging_indent_px:.0f}px")
        elif hanging_indent_px > 0:
            continuation_px = hanging_indent_px
            if self._is_udf_repeating_continuation_row(element):
                continuation_px = max(0.0, hanging_indent_px - self._pt_to_px(22.0))
            styles.append(f"padding-left:{left_indent_px + continuation_px:.0f}px")
            text_indent_px = first_indent_px - hanging_indent_px
            if text_indent_px != 0:
                styles.append(f"text-indent:{text_indent_px:.0f}px")
        else:
            if left_indent_px > 0:
                styles.append(f"padding-left:{left_indent_px:.1f}px")
            if first_indent_px != 0:
                styles.append(f"text-indent:{first_indent_px:.1f}px")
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
        """UDF paragrafları için Java 2D / UYAP Editör uyumlu varsayılan satır yüksekliği."""
        return 1.18

    def _udf_should_use_child_alignment(self, paragraph: ET.Element) -> bool:
        """Use inline alignment for petition title lines positioned with tabs."""
        if paragraph.attrib.get("Alignment") != "3":
            return False
        # Body paragraphs with first-line indent (e.g. TALEP:/CEVAP:) must keep paragraph justification.
        if self._safe_float(paragraph.attrib.get("FirstLineIndent")) > 0:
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
            return min(3.0, self._default_udf_line_height(element) * 1.01)
        if raw < 1.0:
            # UDF dosyalarında LineSpacing=0.15 gibi değerler bazı şablonlarda (özellikle 13-14pt)
            # 1 sayfaya aşırı sıkışmaya yol açabiliyor. Küçük değerlerde biraz daha genişlet.
            font_size = self._estimate_udf_paragraph_font_size(element)
            if raw <= 0.20:
                base = 1.10 if font_size >= 13.0 else 0.92
                return max(0.95, min((base + raw) * 1.01, 3.0))
            return max(0.75, min((0.82 + raw) * 1.01, 3.0))
        return max(0.75, min(raw * 1.01, 3.0))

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
        forced_label_width_px: Optional[float] = None,
    ) -> str:
        """Etiket/değer satırı için grid tabanlı blok stilini üretir."""
        label_width_px = (
            forced_label_width_px
            if forced_label_width_px is not None and forced_label_width_px > 0
            else self._udf_label_column_width_px(element, label_text, tab_count)
        )
        styles = [
            "display:grid",
            f"grid-template-columns:{label_width_px:.0f}px 10px minmax(0, 1fr)",
            "column-gap:0px",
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
        """Iki nokta ayiricisini TabSet=144pt ile birebir sol kenardan hizalar."""
        return "white-space:nowrap;text-align:left;font-weight:700"

    def _udf_label_column_width_px(
        self,
        element: ET.Element,
        label_text: str = "",
        tab_count: int = 0,
    ) -> float:
        """UDF Hanging + ilk TabSet durağından etiket kolon genişliğini tahmin eder."""
        is_structured = self._is_udf_structured_colon_row(element)
        hanging_px = self._pt_to_px(self._safe_float(element.attrib.get("Hanging")))
        has_tabset = bool((element.attrib.get("TabSet") or "").strip())
        tab_px = self._pt_to_px(self._udf_label_tab_stop_width_pt(element.attrib.get("TabSet")))
        if has_tabset and tab_px > 0:
            if tab_count > 1:
                tab_px += min(tab_count - 1, 3) * self._pt_to_px(18.0)
            return tab_px
        common_label_px = self._udf_common_legal_label_width_px(label_text)
        label_px = self._pt_to_px(144.0) if is_structured else 0.0
        if common_label_px > 0:
            label_px = max(label_px, common_label_px)
            if hanging_px > 0:
                hanging_px = max(hanging_px, common_label_px)
            if tab_px > 0:
                tab_px = max(tab_px, common_label_px)
        if tab_count > 0:
            # TabSet kullanan satirlarda kolon tabanini gereksiz sisirmeyelim.
            label_px = max(label_px, self._pt_to_px(103.0))
        # Structured label/value rows (e.g. DAVACI, DAVALI, VEKILI, KONU...) must keep
        # a stable ':' column regardless of label text length. Otherwise mixed blocks
        # where long labels appear later drift to a new column.
        if label_text and not is_structured:
            visible_label = label_text.rstrip(" ")
            trailing_spaces = max(0, len(label_text) - len(visible_label))
            trailing_space_weight = 4.0 if has_tabset else 0.0
            inferred_label_px = (
                len(visible_label) * 10.0
                + trailing_spaces * trailing_space_weight
                + self._pt_to_px(18.0)
            )
            if has_tabset and tab_px > 0:
                inferred_label_px = min(inferred_label_px, tab_px)
            elif tab_count > 0:
                # Some UDF templates do not emit TabSet metadata at all and instead use
                # one or more literal TABs to land on a shared visual ":" column.
                # Model those TABs as coarse fixed stops so long labels with one TAB and
                # short labels with two TABs can still converge to the same column.
                fallback_tab_stop_px = self._pt_to_px(72.0)
                if fallback_tab_stop_px > 0:
                    base_width_px = max(inferred_label_px - self._pt_to_px(18.0), 1.0)
                    inferred_label_px = (
                        math.ceil(base_width_px / fallback_tab_stop_px) * fallback_tab_stop_px
                        + max(tab_count - 1, 0) * fallback_tab_stop_px
                    )
            label_px = max(label_px, inferred_label_px)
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

    @staticmethod
    def _is_udf_truthy(value: Optional[str]) -> bool:
        """UDF boolean niteliklerini esnek biçimde (true/1/yes/on) değerlendirir."""
        if value is None:
            return False
        return str(value).strip().lower() in ("true", "1", "yes", "on")

    @classmethod
    def _is_udf_bold(cls, value: Optional[str]) -> bool:
        """UDF kalınlık değerini (true/1/bold/600+) değerlendirir (udfport uyumlu)."""
        if value is None:
            return False
        s = str(value).strip().lower()
        if not s:
            return False
        if s in ("true", "1", "yes", "on", "bold"):
            return True
        if s in ("false", "0", "no", "off", "normal", "regular", "plain"):
            return False
        try:
            return int(float(s)) >= 600
        except ValueError:
            return False

    def _build_udf_text_style(self, element: ET.Element) -> str:
        """Satır içi CSS stilini üretir."""
        styles = []
        text_decorations: list[str] = []
        family = element.attrib.get("family") or element.attrib.get("fontFamily")
        size = element.attrib.get("size") or element.attrib.get("fontSize")

        if family:
            safe_family = _sanitize_css_font_family(family)
            if safe_family:
                if safe_family.lower() in ("dialog", "serif", "times"):
                    safe_family = "Times New Roman"
                if safe_family.lower() == "times new roman":
                    styles.append("font-family:'Times New Roman', 'Liberation Serif', Georgia, serif")
                else:
                    styles.append(f"font-family:'{safe_family}', 'Times New Roman', 'Liberation Serif', serif")
        if size:
            css_size = self._udf_css_font_size(self._safe_float(size))
            if css_size > 0:
                styles.append(f"font-size:{css_size:.2f}pt")
        bold_val = (
            element.attrib.get("bold")
            or element.attrib.get("fontBold")
            or element.attrib.get("fontWeight")
            or element.attrib.get("weight")
        )
        if self._is_udf_bold(bold_val):
            styles.append("font-weight:700")
        italic_val = element.attrib.get("italic") or element.attrib.get("fontItalic")
        if self._is_udf_truthy(italic_val):
            styles.append("font-style:italic")
        underline_val = (
            element.attrib.get("underline")
            or element.attrib.get("underLine")
            or element.attrib.get("underlined")
            or element.attrib.get("fontUnderline")
            or element.attrib.get("textUnderline")
            or element.attrib.get("underlineStyle")
        )
        if underline_val and str(underline_val).strip().lower() not in ("false", "0", "no", "off", "none"):
            text_decorations.append("underline")
        strike_val = element.attrib.get("strike") or element.attrib.get("strikethrough")
        if self._is_udf_truthy(strike_val):
            text_decorations.append("line-through")
        if text_decorations:
            styles.append(f"text-decoration:{' '.join(text_decorations)}")
        foreground = self._udf_argb_to_css(element.attrib.get("foreground") or element.attrib.get("color"))
        background = self._udf_argb_to_css(element.attrib.get("background") or element.attrib.get("fillColor"))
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
        Dosyayı farklı kodlamalarla (UTF-16 BOM dahil) okumayı dener.
        İkili veri tespit ederse özel bir hata mesajı döner.
        """
        if not os.path.exists(self.file_path):
            return "Dosya bulunamadı."

        # 1. Önce UTF-16 / UTF-8 BOM kontrolü (UTF-16 doğal olarak \x00 baytı içerir)
        detected_utf16 = False
        try:
            with open(self.file_path, 'rb') as f:
                chunk = f.read(4096)

            if chunk.startswith((b'\xff\xfe', b'\xfe\xff')):
                detected_utf16 = True
            elif chunk.startswith(b'\xef\xbb\xbf'):
                pass
            else:
                if b'\x00' in chunk:
                    # BOM olmadan UTF-16LE/BE olabilir mi?
                    even_zeros = sum(1 for b in chunk[0::2] if b == 0)
                    odd_zeros = sum(1 for b in chunk[1::2] if b == 0)
                    half = max(1, len(chunk) // 2)
                    if (odd_zeros / half > 0.35 and even_zeros / half < 0.05) or (
                        even_zeros / half > 0.35 and odd_zeros / half < 0.05
                    ):
                        detected_utf16 = True
                    else:
                        return "Hata: Binary Content (Null bytes detected)"

                if not detected_utf16 and chunk:
                    text_chars = bytearray({7, 8, 9, 10, 12, 13, 27} | set(range(0x20, 0x100)))
                    non_printable = [b for b in chunk if b not in text_chars]
                    if len(non_printable) > len(chunk) * 0.3:
                        return "Hata: Binary Content (High non-printable density)"
        except Exception:
            pass

        # 2. Kodlama denemeleri
        encodings = (
            ['utf-16', 'utf-16-le', 'utf-16-be', 'utf-8-sig', 'utf-8']
            if detected_utf16
            else ['utf-8-sig', 'utf-8', 'windows-1254', 'iso-8859-9', 'latin5', 'utf-16']
        )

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

    def _rtf_to_html(self, rtf_text: str) -> str:
        """Render legacy RTF content to styled HTML without external dependencies."""
        if not rtf_text:
            return ""

        font_table = self._extract_rtf_font_table(rtf_text)
        color_table = self._extract_rtf_color_table(rtf_text)

        default_style = {
            "bold": False,
            "italic": False,
            "underline": False,
            "font_size_pt": 12.0,
            "font_family": "",
            "color": "",
            "align": "left",
            "uc_skip": 1,
        }
        state = dict(default_style)
        stack: list[dict[str, object]] = []
        paragraphs: list[tuple[str, list[tuple[str, dict[str, object]]]]] = []
        runs: list[tuple[str, dict[str, object]]] = []
        skip_plain_chars = 0

        def clone_style_for_run(source: dict[str, object]) -> dict[str, object]:
            return {
                "bold": bool(source.get("bold", False)),
                "italic": bool(source.get("italic", False)),
                "underline": bool(source.get("underline", False)),
                "font_size_pt": float(source.get("font_size_pt", 12.0)),
                "font_family": str(source.get("font_family", "")),
                "color": str(source.get("color", "")),
            }

        def append_text(chunk: str) -> None:
            nonlocal skip_plain_chars
            if not chunk:
                return
            if skip_plain_chars > 0:
                if len(chunk) <= skip_plain_chars:
                    skip_plain_chars -= len(chunk)
                    return
                chunk = chunk[skip_plain_chars:]
                skip_plain_chars = 0
            if not chunk:
                return
            style_snapshot = clone_style_for_run(state)
            if runs and runs[-1][1] == style_snapshot:
                runs[-1] = (runs[-1][0] + chunk, runs[-1][1])
            else:
                runs.append((chunk, style_snapshot))

        def flush_paragraph(force: bool = False) -> None:
            if runs:
                paragraphs.append((str(state.get("align", "left")), list(runs)))
                runs.clear()
                return
            if force:
                paragraphs.append((str(state.get("align", "left")), [("", clone_style_for_run(state))]))

        skip_destinations = {
            "fonttbl", "colortbl", "stylesheet", "info", "pict", "object",
            "listtable", "listoverridetable", "rsidtbl", "generator",
            "mmathPr", "themedata", "colorschememapping", "latentstyles",
            "datastore", "xmlnstbl", "pnseclvl", "fldinst",
        }
        skip_group_depth = 0
        group_depth = 0

        i = 0
        length = len(rtf_text)
        while i < length:
            ch = rtf_text[i]
            if ch == "{":
                stack.append(dict(state))
                group_depth += 1
                i += 1
                continue
            if ch == "}":
                if stack:
                    state = stack.pop()
                if skip_group_depth and group_depth <= skip_group_depth:
                    skip_group_depth = 0
                group_depth = max(0, group_depth - 1)
                i += 1
                continue
            if ch != "\\":
                if not skip_group_depth and ch not in ("\r", "\n"):
                    append_text(ch)
                i += 1
                continue

            i += 1
            if i >= length:
                break
            esc = rtf_text[i]
            if esc == "*":
                # {\*\...} yoksayılabilir hedef grubu
                if not skip_group_depth and group_depth > 0:
                    skip_group_depth = group_depth
                i += 1
                continue
            if esc in ("\\", "{", "}"):
                if not skip_group_depth:
                    append_text(esc)
                i += 1
                continue
            if esc == "'":
                if i + 2 < length:
                    hex_value = rtf_text[i + 1:i + 3]
                    if not skip_group_depth:
                        try:
                            append_text(bytes.fromhex(hex_value).decode("windows-1254", errors="ignore"))
                        except Exception:
                            pass
                    i += 3
                    continue
                i += 1
                continue

            if not esc.isalpha():
                if not skip_group_depth:
                    if esc == "~":
                        append_text("\u00A0")
                    elif esc == "_":
                        append_text("\u2011")
                    elif esc == "-":
                        append_text("\u00AD")
                i += 1
                continue

            start = i
            while i < length and rtf_text[i].isalpha():
                i += 1
            word = rtf_text[start:i]

            sign = 1
            if i < length and rtf_text[i] in ("-", "+"):
                sign = -1 if rtf_text[i] == "-" else 1
                i += 1
            num_start = i
            while i < length and rtf_text[i].isdigit():
                i += 1
            has_number = i > num_start
            number = sign * int(rtf_text[num_start:i]) if has_number else None
            if i < length and rtf_text[i] == " ":
                i += 1

            if skip_group_depth:
                continue
            if word in skip_destinations:
                if group_depth > 0:
                    skip_group_depth = group_depth
                continue

            if word in ("par", "pard"):
                flush_paragraph(force=False)
                if word == "pard":
                    state["align"] = "left"
                continue
            if word == "line":
                append_text("\n")
                continue
            if word == "tab":
                append_text("\t")
                continue
            if word == "plain":
                state["bold"] = False
                state["italic"] = False
                state["underline"] = False
                state["color"] = ""
                state["font_family"] = ""
                state["font_size_pt"] = 12.0
                continue

            if word == "b":
                state["bold"] = bool(number != 0) if has_number else True
                continue
            if word == "i":
                state["italic"] = bool(number != 0) if has_number else True
                continue
            if word in ("ul", "ulnone"):
                state["underline"] = (word == "ul") and (not has_number or number != 0)
                continue

            if word == "fs" and has_number and number is not None and number > 0:
                state["font_size_pt"] = max(6.0, float(number) / 2.0)
                continue
            if word == "f" and has_number and number is not None:
                state["font_family"] = font_table.get(number, "")
                continue
            if word == "cf" and has_number and number is not None:
                state["color"] = color_table.get(number, "")
                continue

            if word in ("ql", "qr", "qc", "qj"):
                state["align"] = {
                    "ql": "left",
                    "qr": "right",
                    "qc": "center",
                    "qj": "justify",
                }[word]
                continue
            if word == "uc" and has_number and number is not None:
                state["uc_skip"] = max(0, number)
                continue
            if word == "u" and has_number and number is not None:
                code = (number + (1 << 16)) % (1 << 16)
                append_text(chr(code))
                skip_plain_chars = int(state.get("uc_skip", 1))
                continue

        flush_paragraph(force=False)
        if not paragraphs:
            plain = self._rtf_to_plain_text(rtf_text)
            return self._wrap_html_pre(plain) if plain else ""

        body_parts: list[str] = []
        for align, paragraph_runs in paragraphs:
            run_html: list[str] = []
            for text, run_style in paragraph_runs:
                if not text:
                    continue
                css = []
                if run_style.get("bold"):
                    css.append("font-weight:700")
                if run_style.get("italic"):
                    css.append("font-style:italic")
                if run_style.get("underline"):
                    css.append("text-decoration:underline")
                if run_style.get("color"):
                    css.append(f'color:{run_style["color"]}')
                if run_style.get("font_family"):
                    safe_ff = _sanitize_css_font_family(str(run_style["font_family"]))
                    if safe_ff:
                        css.append(f"font-family:'{safe_ff}'")
                if run_style.get("font_size_pt"):
                    css.append(f'font-size:{float(run_style["font_size_pt"]):.1f}pt')
                chunk = escape(text).replace("\t", "&nbsp;&nbsp;&nbsp;&nbsp;").replace("\n", "<br>")
                if css:
                    run_html.append(f'<span style="{";".join(css)}">{chunk}</span>')
                else:
                    run_html.append(chunk)
            if not run_html:
                run_html.append("&nbsp;")
            body_parts.append(
                f'<p class="rtf-paragraph" style="text-align:{align}">{"".join(run_html)}</p>'
            )

        return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body {{ margin: 0; background: #eef3f7; }}
    .rtf-page {{
      color: #111;
      background: #fff;
      margin: 24px auto;
      width: 840px;
      min-height: 1188px;
      padding: 36px 52px;
      box-sizing: border-box;
      box-shadow: 0 8px 28px rgba(15, 23, 42, 0.14);
      border-top: 6px solid #42a5b8;
      font-family: "Times New Roman", serif;
      font-size: 12pt;
      line-height: 1.2;
      white-space: normal;
    }}
    .rtf-paragraph {{
      margin: 0 0 0.24em 0;
      white-space: pre-wrap;
      word-break: break-word;
    }}
  </style>
</head>
<body>
  <div class="rtf-page">{"".join(body_parts)}</div>
</body>
</html>"""

    def _rtf_to_plain_text(self, rtf_text: str) -> str:
        """Decode common RTF control sequences into readable plain text."""
        if not rtf_text:
            return ""

        text = rtf_text
        # Hedef gruplarını (fonttbl, colortbl, stylesheet, info, \*) temizle
        for dest in (r"\fonttbl", r"\colortbl", r"\stylesheet", r"\info", r"\*"):
            while True:
                grp = self._extract_rtf_group(text, dest)
                if not grp:
                    break
                text = text.replace(grp, "", 1)

        # Kaçışlı \{, \}, \\ karakterlerini yapısal parantez temizliğinden ÖNCE koru
        text = text.replace(r"\\", "\x00BS\x00").replace(r"\{", "\x00LB\x00").replace(r"\}", "\x00RB\x00")

        # Paragraph/line breaks first.
        text = re.sub(r"\\par[d]?", "\n", text)
        text = text.replace(r"\line", "\n")
        text = text.replace(r"\tab", "\t")

        # Hex escapes (\'hh) and unicode escapes (\uNNNN?).
        text = re.sub(
            r"\\'([0-9a-fA-F]{2})",
            lambda m: bytes.fromhex(m.group(1)).decode("windows-1254", errors="ignore"),
            text,
        )
        text = re.sub(
            r"\\u(-?\d+)\??",
            lambda m: chr((int(m.group(1)) + (1 << 16)) % (1 << 16)),
            text,
        )

        # Remove RTF groups/control words and restore escaped braces.
        text = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", text)
        text = text.replace("{", "").replace("}", "")
        text = text.replace("\x00LB\x00", "{").replace("\x00RB\x00", "}").replace("\x00BS\x00", "\\")

        # Collapse noisy blank lines but preserve paragraph intent.
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()

    def _extract_rtf_font_table(self, rtf_text: str) -> dict[int, str]:
        """Extract \\fonttbl entries as {index: family}."""
        group = self._extract_rtf_group(rtf_text, "\\fonttbl")
        if not group:
            return {}
        fonts: dict[int, str] = {}
        for match in re.finditer(r"\{\\f(\d+)(?:\\[a-zA-Z]+-?\d*)*\s+([^;{}]+);", group):
            try:
                idx = int(match.group(1))
            except ValueError:
                continue
            family = " ".join((match.group(2) or "").split()).strip()
            if family:
                fonts[idx] = family
        return fonts

    def _extract_rtf_color_table(self, rtf_text: str) -> dict[int, str]:
        """Extract \\colortbl entries as {index: rgb(...)}."""
        group = self._extract_rtf_group(rtf_text, "\\colortbl")
        if not group:
            return {}
        colors: dict[int, str] = {}
        parts = group.split(";")
        for idx, part in enumerate(parts):
            red = re.search(r"\\red(\d+)", part)
            green = re.search(r"\\green(\d+)", part)
            blue = re.search(r"\\blue(\d+)", part)
            if not (red and green and blue):
                continue
            colors[idx] = f'rgb({int(red.group(1))},{int(green.group(1))},{int(blue.group(1))})'
        return colors

    def _extract_rtf_group(self, rtf_text: str, group_control: str) -> str:
        """Return a full RTF group text like '{\\fonttbl ... }' for a target control word."""
        start = rtf_text.find("{" + group_control)
        if start < 0:
            return ""
        depth = 0
        i = start
        while i < len(rtf_text):
            ch = rtf_text[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return rtf_text[start:i + 1]
            i += 1
        return ""

    def _extract_udf_cdata_from_xml(self, content: str) -> str:
        """Standart XML parser'a ihtiyaÃ§ duymadan UDF content CDATA metnini Ã§Ä±karÄ±r."""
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
        """UDF layout bÃ¶lÃ¼mÃ¼ndeki yaygÄ±n XML dÄ±ÅŸÄ± satÄ±r kÄ±rÄ±cÄ±larÄ±nÄ± parse edilebilir hale getirir."""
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
        """Zengin UDF Ã¶nizlemesine kÄ±sa parse uyarÄ±sÄ± ekler."""
        banner = (
            '<div class="udf-warning-banner" style="max-width:840px;margin:16px auto 0;padding:10px 14px;'
            'box-sizing:border-box;border-left:4px solid #d97706;'
            'background:#fff7ed;color:#7c2d12;font:13px Arial, sans-serif;">'
            f"{escape(warning)}</div>"
        )
        if "<body>" in html:
            return html.replace("<body>", f"<body>{banner}", 1)
        return banner + html

    def _read_zip_entry_text(self, zip_file: zipfile.ZipFile, name: str) -> str:
        """ZIP iÃ§indeki bir dosyayÄ± metin olarak okumaya Ã§alÄ±ÅŸÄ±r."""
        try:
            raw = zip_file.read(name)
        except Exception as e:
            return f"Hata: {e}"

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
        """XML iÃ§eriÄŸini mÃ¼mkÃ¼nse pretty-print edip kÄ±saltÄ±r."""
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
        """UDF root altÄ±ndaki content dÃ¼ÄŸÃ¼mÃ¼nÃ¼n ham metnini dÃ¶ndÃ¼rÃ¼r."""
        content_node = root.find("./content")
        if content_node is None:
            return ""
        return content_node.text or ""

    def _extract_udf_images(self, zip_file: zipfile.ZipFile) -> dict[str, str]:
        """ZIP içindeki tüm görselleri (klasör ayrımı olmadan) Base64 veri olarak çoklu anahtarlarla hazırlar."""
        entries: dict[str, bytes] = {}
        image_exts = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")
        for name in zip_file.namelist():
            lowered = name.lower().replace("\\", "/")
            if lowered.endswith("/") or not lowered.endswith(image_exts):
                continue
            try:
                entries[name] = zip_file.read(name)
            except Exception:
                continue
        return self._extract_udf_images_from_entries(entries)

    def _extract_udf_images_from_entries(self, entries: dict[str, bytes]) -> dict[str, str]:
        """Ham dosya haritasından görsel girişlerini çoklu anahtarlarla (tam yol, küçük harf, dosya adı) Base64'e çevirir."""
        image_map: dict[str, str] = {}
        image_exts = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")
        for name, raw in entries.items():
            if not raw:
                continue
            norm = name.replace("\\", "/").lstrip("/")
            lowered = norm.lower()
            if lowered.endswith("/") or not lowered.endswith(image_exts):
                continue
            try:
                b64 = base64.b64encode(raw).decode("ascii")
            except Exception:
                continue
            base = os.path.basename(norm)
            for key in (name, norm, lowered, base, base.lower()):
                if key:
                    image_map.setdefault(key, b64)
        return image_map

    def _extract_udf_document_properties(self, zip_file: zipfile.ZipFile) -> dict[str, str]:
        """documentproperties.xml içindeki anahtar/değerleri (<entry> ve doğrudan etiketleri) okur."""
        props_name = ""
        for name in zip_file.namelist():
            if name.lower().replace("\\", "/").endswith("documentproperties.xml"):
                props_name = name
                break
        if not props_name:
            return {}
        props_xml = self._read_zip_entry_text(zip_file, props_name)
        if not props_xml or props_xml.startswith("Hata:"):
            return {}
        return self._parse_udf_document_properties_xml(props_xml)

    def _extract_udf_document_properties_from_entries(self, entries: dict[str, bytes]) -> dict[str, str]:
        """Kurtarılan ZIP girişlerinden documentproperties.xml değerlerini okur."""
        raw = entries.get("documentproperties.xml", b"")
        if not raw:
            for k, v in entries.items():
                if k.lower().replace("\\", "/").endswith("documentproperties.xml"):
                    raw = v
                    break
        if not raw:
            return {}
        return self._parse_udf_document_properties_xml(self._decode_udf_xml_bytes(raw))

    def _parse_udf_document_properties_xml(self, props_xml: str) -> dict[str, str]:
        """Java <entry key="..."> ve doğrudan XML etiket (<uyapsicil>, <uyapdogrulamakodu> vb.) biçimlerini ayrıştırır."""
        if not props_xml:
            return {}
        try:
            root = ET.fromstring(props_xml)
        except Exception:
            return {}

        props: dict[str, str] = {}
        for entry in root.findall(".//entry"):
            key = (entry.attrib.get("key") or "").strip()
            if key:
                val = (entry.text or "").strip()
                props[key] = val
                props.setdefault(key.lower(), val)

        # Doğrudan alt etiketler (udfport UdfLoader uyumlu: <uyapsicil>, <uyapdogrulamakodu>, <imzalayan>, <tarih> vb.)
        for child in root:
            tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
            if not tag or tag == "entry":
                continue
            val = (child.text or "").strip()
            if val:
                props.setdefault(tag, val)
                props.setdefault(tag.lower(), val)
        return props

    def _extract_udf_signer_names(self, zip_file: zipfile.ZipFile) -> list[str]:
        """sign.sgn / signature.p7s içindeki sertifika kişi adlarını öncelikle asn1crypto ile çıkarır."""
        try:
            sign_name = next(
                (name for name in zip_file.namelist() if name.lower().endswith((".sgn", ".p7s"))),
                "",
            )
            if not sign_name:
                return []
            raw_sig = zip_file.read(sign_name)
        except Exception:
            return []
        return self._extract_udf_signer_names_from_bytes(raw_sig)

    def _extract_udf_signer_names_from_entries(self, entries: dict[str, bytes]) -> list[str]:
        """Kurtarılan ZIP girişlerinden imza dosyasını bulup imzacı adlarını çıkarır."""
        for name, raw in entries.items():
            if name.lower().endswith((".sgn", ".p7s")) and raw:
                return self._extract_udf_signer_names_from_bytes(raw)
        return []

    def _extract_udf_signer_names_from_bytes(self, raw_sig: bytes) -> list[str]:
        """Ham imza baytlarından sertifika kişi adlarını çıkarır."""
        if not raw_sig:
            return []

        # 1. Öncelik: gerçek CMS / ASN.1 SignerInfo sertifikaları
        try:
            from .xml_parser import EYPXmlParser
            certs = EYPXmlParser()._extract_certs_from_binary(raw_sig)
            if certs:
                names: list[str] = []
                for c in certs:
                    nm = (c.get("name") or "").strip()
                    if nm and nm not in names:
                        names.append(nm)
                if names:
                    return names[:4]
        except Exception:
            pass

        # 2. Yedek: Türkçe uyumlu büyük harf isim taraması
        sig_text = raw_sig.decode("utf-8", errors="ignore")
        matches = re.findall(r"[A-ZÇĞİÖŞÜ]{2,}(?: [A-ZÇĞİÖŞÜ]{2,})+", sig_text)
        ignored = {
            "TURKIYE", "TÜRKİYE", "UYAP", "YARGITAY", "KAMU SM",
            "TUBITAK", "TÜBİTAK", "ELEKTRONIK SERTIFIKA", "ELEKTRONİK SERTİFİKA",
        }
        names = []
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
        """Ä°lk sayfada imzacÄ± isimlerini rozetiyle birlikte gÃ¶sterir."""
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
        """
        Belge zaten gövde/tablo/<data> içinde imza bloğu veya e-imza ikonu taşıyorsa
        sağ üste yapay mühür bloğu bindirilmesini engeller.
        """
        if context.data_fields and any(
            k.lower() == "imza" and (v or "").strip()
            for k, v in context.data_fields.items()
        ):
            return True

        elements_root = root.find("./elements")
        if elements_root is not None:
            # Gömülü küçük e-imza simgesi varsa (UYAP belgelerindeki imza ikonları)
            for img in elements_root.findall(".//image"):
                w = self._safe_float(img.attrib.get("width", "0"))
                h = self._safe_float(img.attrib.get("height", "0"))
                if 0 < w <= 40 and 0 < h <= 40:
                    return True

        for table in root.findall("./elements/table"):
            parts = []
            for paragraph in table.findall(".//paragraph"):
                parts.append(self._extract_udf_paragraph_plain_text(paragraph, context.cdata_text))
            text = " ".join(parts).casefold()
            if any(tok in text for tok in ("e-imza", "elektronik imza", "resmi mühür", "başkan", "üye")) or (
                "hakim" in text and "katip" in text
            ):
                return True

        # Gövde paragraflarında zaten e-imzalı imza bloğu veya mahkeme heyeti imzaları varsa çakışma yaratma
        body_low = (context.cdata_text or "").casefold()
        if (
            "e-imza" in body_low
            or "elektronik imza" in body_low
            or ("başkan" in body_low and "üye" in body_low)
            or ("hakim" in body_low and "katip" in body_low)
        ):
            return True

        return False

    def _render_udf_validation_footer(self, root: ET.Element, context: UDFRenderContext) -> str:
        """Render UYAP verification strip + client-side QR code when metadata exposes it."""
        web_id = self._extract_udf_web_id(root)
        verification_code = (
            context.document_properties.get("uyapdogrulamakodu")
            or next(
                (v for k, v in context.document_properties.items() if k.lower() == "uyapdogrulamakodu"),
                "",
            )
        ).strip()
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

        qr_svg = ""
        if verification_code:
            try:
                from ..utils.qr_svg import generate_qr_svg
                # Resmi UYAP (udf.adalet.gov.tr) QR doğrulama URL formatı (çift https:// korumasız değil)
                if verification_code.lower().startswith(("http://", "https://")):
                    qr_payload = verification_code
                else:
                    qr_payload = f"https://evrakdogrula.uyap.gov.tr/{quote(verification_code, safe='-_.~=')}"
                qr_svg = generate_qr_svg(qr_payload, quiet_zone=4)
            except Exception:
                qr_svg = ""

        return (
            '<div class="udf-validation-footer">'
            f'<div class="udf-validation-text">{text}</div>'
            f'{qr_svg}'
            '</div>'
        )

    def _extract_udf_web_id(self, root: ET.Element) -> str:
        """Read normalized webID value from content.xml."""
        web_id = root.find("./webID")
        if web_id is None:
            return ""
        raw = (web_id.attrib.get("id") or "").strip()
        return " ".join(raw.split())

    _UDF_ATTR_ALIASES = {
        "fontfamily": "family",
        "fontsize": "size",
        "fontbold": "bold",
        "fontweight": "bold",
        "weight": "bold",
        "fontitalic": "italic",
        "underline": "underline",
        "underlined": "underline",
        "fontunderline": "underline",
        "textunderline": "underline",
        "underlinestyle": "underline",
        "color": "foreground",
        "alignment": "Alignment",
        "linespacing": "LineSpacing",
        "leftindent": "LeftIndent",
        "rightindent": "RightIndent",
        "firstlineindent": "FirstLineIndent",
        "spaceabove": "SpaceAbove",
        "spacebelow": "SpaceBelow",
        "paragraphspacing": "SpaceBelow",
        "columnspan": "colspan",
        "rowspan": "rowspan",
        "verticalalignment": "align",
    }

    @classmethod
    def _normalize_udf_attr_name(cls, key: str) -> str:
        """UDF öznitelik varyantlarını kanonik adlara dönüştürür (udfport UdfStyleResolver uyumlu)."""
        if not key:
            return key
        return cls._UDF_ATTR_ALIASES.get(key.lower(), key)

    def _extract_udf_styles(self, root: ET.Element) -> dict[str, dict[str, str]]:
        """styles/style tanımlarını resolver/parent zinciri ve alt etiketleriyle birlikte çözülmüş biçimde döndürür."""
        raw_styles: dict[str, dict[str, str]] = {}
        for style in root.findall("./styles/style"):
            name = (style.attrib.get("name") or "").strip()
            if not name:
                continue
            props: dict[str, str] = {}
            for key, value in style.attrib.items():
                if key == "name" or key.startswith("FONT_ATTRIBUTE"):
                    continue
                canon_key = self._normalize_udf_attr_name(key)
                props[canon_key] = value
            # Alt etiket olarak tanımlanmış stil özellikleri (udfport UdfStyleResolver uyumlu)
            for child in style:
                ctag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
                cval = (child.text or "").strip()
                if ctag and cval:
                    props.setdefault(self._normalize_udf_attr_name(ctag), cval)
            raw_styles[name] = props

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
            parent_name = (current.get("resolver") or current.get("parent") or "").strip()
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
        """Elementlerde eksik olan stil özniteliklerini resolver/style zincirinden ve takma adlardan tamamlar."""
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

        resolved_cache: dict[str, dict[str, str]] = {}

        def resolve_style(name: str, visited: set[str] | None = None) -> dict[str, str]:
            if not name or not styles:
                return {}
            if name in resolved_cache:
                return resolved_cache[name]
            if visited is None:
                visited = set()
            if name in visited:
                return {}
            visited.add(name)

            current = styles.get(name, {})
            parent = (current.get("resolver") or current.get("parent") or "").strip()
            merged: dict[str, str] = {}
            if parent:
                merged.update(resolve_style(parent, visited))
            merged.update(current)
            resolved_cache[name] = merged
            return merged

        def apply_recursive(element: ET.Element, inherited_attrs: dict[str, str] | None = None) -> None:
            inherited_attrs = inherited_attrs or {}
            # Öğenin kendi takma adlı özniteliklerini kanonik adlara da yansıt (üzerine yazmadan)
            for key, value in list(element.attrib.items()):
                canon = self._normalize_udf_attr_name(key)
                if canon != key:
                    element.attrib.setdefault(canon, value)

            # Önce öğenin KENDİ resolver/style stili uygulanır (ebeveyn mirasından önceliklidir)
            resolver = (element.attrib.get("resolver") or element.attrib.get("style") or "").strip()
            resolved_own = resolve_style(resolver) if resolver else {}
            for key, value in resolved_own.items():
                if key in ("resolver", "parent", "style"):
                    continue
                element.attrib.setdefault(key, value)

            # Ardından hâlâ eksik kalan kalıtsal özellikler ebeveynden tamamlanır
            for key, value in inherited_attrs.items():
                element.attrib.setdefault(key, value)

            child_attrs = dict(inherited_attrs)
            for key, value in resolved_own.items():
                if key not in ("resolver", "parent", "style") and key in inheritable_keys:
                    child_attrs[key] = value
            for key, value in element.attrib.items():
                if key in inheritable_keys:
                    child_attrs[key] = value

            for child in element:
                apply_recursive(child, child_attrs)

        apply_recursive(root, {})

    def _extract_docx_text(self, document_xml: str) -> str:
        """DOCX iÃ§indeki ana metni kabaca Ã§Ä±karÄ±r."""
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
        """Bytes verisini zipfile iÃ§in file-like nesneye Ã§evirir."""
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
        """UDF metnindeki yaygın mojibake sorunlarını geçerli Türkçe harfleri bozmadan onarır."""
        if not content:
            return content

        cleaned = content.replace("\ufeff", "")
        return self._repair_udf_mojibake(cleaned)

    def _safe_float(self, value: str) -> float:
        """String sayÄ±yÄ± gÃ¼venli biÃ§imde float'a Ã§evirir."""
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    def _wrap_html_pre(self, text: str) -> str:
        """Ham metni HTML pre bloÄŸu iÃ§ine sarar."""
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
        """UDF properties bölümünden sayfa boyutunu (A4/Letter/Legal) ve kenar boşluklarını üretir."""
        page_format = root.find("./properties/pageFormat")

        # Varsayılan A4 portrait
        base_w_mm, base_h_mm = 210.0, 297.0
        padding = (
            self._pt_to_px(14.17),
            self._pt_to_px(28.35),
            self._pt_to_px(14.17),
            self._pt_to_px(42.52),
        )

        self._udf_is_landscape = False
        if page_format is not None:
            media_size = (page_format.attrib.get("mediaSizeName") or "1").strip()
            if media_size == "2":  # US Letter
                base_w_mm, base_h_mm = 215.9, 279.4
            elif media_size == "3":  # US Legal
                base_w_mm, base_h_mm = 215.9, 355.6

            orientation = (page_format.attrib.get("paperOrientation") or "1").strip()
            if orientation in ("0", "2"):
                self._udf_is_landscape = True

            def _margin_px(attr_name: str, default_px: float) -> float:
                raw = page_format.attrib.get(attr_name)
                if raw is None or not str(raw).strip():
                    return default_px
                val = self._safe_float(raw)
                # Bazı UDF üreticileri kenar boşluklarını twips olarak yazar (udfport uyumlu normalizasyon)
                if val > 200.0:
                    val = val / 20.0
                return max(0.0, self._pt_to_px(val))

            padding = (
                _margin_px("topMargin", padding[0]),
                _margin_px("rightMargin", padding[1]),
                _margin_px("bottomMargin", padding[2]),
                _margin_px("leftMargin", padding[3]),
            )

            header_offset = self._safe_float(page_format.attrib.get("headerFOffset"))
            footer_offset = self._safe_float(page_format.attrib.get("footerFOffset"))
            self._udf_header_offset_px = self._pt_to_px(header_offset) if header_offset > 0 else self._pt_to_px(20.0)
            self._udf_footer_offset_px = self._pt_to_px(footer_offset) if footer_offset > 0 else self._pt_to_px(20.0)
        else:
            self._udf_header_offset_px = self._pt_to_px(20.0)
            self._udf_footer_offset_px = self._pt_to_px(20.0)

        self._udf_padding_px = (
            float(padding[0]),
            float(padding[1]),
            float(padding[2]),
            float(padding[3]),
        )

        if self._udf_is_landscape:
            page_w, page_h = f"{base_h_mm:g}mm", f"{base_w_mm:g}mm"
        else:
            page_w, page_h = f"{base_w_mm:g}mm", f"{base_h_mm:g}mm"
        self._udf_page_size_mm = (page_w, page_h)
        return (
            f"width:{page_w};"
            f"height:{page_h};"
            f"padding:{padding[0]:.2f}px {padding[1]:.2f}px {padding[2]:.2f}px {padding[3]:.2f}px;"
        )

    def _extract_udf_data_fields(self, root: ET.Element) -> dict[str, str]:
        """Format 1.7 UDF şablonlarındaki <data> bloğundan alan değerlerini okur."""
        data_node = root.find("./data")
        if data_node is None:
            return {}
        fields: dict[str, str] = {}
        for child in data_node:
            tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
            if not tag:
                continue
            val = "".join(child.itertext())
            if val:
                val = self._repair_udf_mojibake(val)
            fields[tag] = val
        return fields

    def _sanitize_udf_data_html(self, raw_html: str) -> str:
        """<data><imza> gibi gömülü HTML tablo alanlarını beyaz-liste (allowlist) HTMLParser ile temizler."""
        sanitizer = _SafeTableHTMLSanitizer()
        try:
            sanitizer.feed(raw_html or "")
            sanitizer.close()
            cleaned = sanitizer.get_html()
        except Exception:
            cleaned = escape(raw_html or "")
        return f'<div class="udf-data-html">{cleaned}</div>'

    def _parse_udf_tabset_attr(self, tabset: Optional[str]) -> str:
        """UDF TabSet ('149.0:0:0,275.0:2:0') değerini px bazlı 'posPx:align' listesine çevirir."""
        if not tabset:
            return ""
        stops: list[tuple[float, int]] = []
        for token in str(tabset).split(","):
            token = token.strip()
            if not token:
                continue
            parts = token.split(":")
            pos_pt = self._safe_float(parts[0])
            if pos_pt <= 0:
                continue
            align = 0
            if len(parts) > 1:
                try:
                    align = int(float(parts[1]))
                except ValueError:
                    align = 0
            stops.append((self._pt_to_px(pos_pt), align))
        if not stops:
            return ""
        stops.sort(key=lambda item: item[0])
        return ",".join(f"{pos:.2f}:{align}" for pos, align in stops)

    def _extract_udf_page_number_config(self, sections: list[ET.Element]) -> dict:
        """Footer/header sayfa numarası ayarlarını JS dinamik sayfalama için JSON yapılandırmasına çevirir."""
        for section in sections:
            if not any(key.startswith("pageNumber-") for key in section.attrib):
                continue
            spec = (section.attrib.get("pageNumber-spec") or "").strip().upper()
            if spec.endswith("_0"):
                continue
            fore_str = section.attrib.get("pageNumber-foreStr", "")
            separator = section.attrib.get("pageNumber-seperator", "/")
            start_page = int(max(1, self._safe_float(section.attrib.get("startPage", "1"))))
            footer_offset_pt = self._safe_float(section.attrib.get("footerFOffset"))
            bottom_px = max(8.0, self._pt_to_px(footer_offset_pt) if footer_offset_pt > 0 else self._udf_footer_offset_px)
            alignment_code = self._udf_page_number_alignment(section)
            left_pad_px = self._udf_padding_px[3] if self._udf_padding_px != (0.0, 0.0, 0.0, 0.0) else 57.0
            right_pad_px = self._udf_padding_px[1] if self._udf_padding_px != (0.0, 0.0, 0.0, 0.0) else 57.0

            styles = ["position:absolute", f"bottom:{bottom_px:.0f}px", "z-index:4", "pointer-events:none"]
            if alignment_code == "0":
                styles.extend([f"left:{left_pad_px:.0f}px", "right:auto", "text-align:left"])
            elif alignment_code == "2":
                styles.extend(["left:auto", f"right:{right_pad_px:.0f}px", "text-align:right"])
            else:
                styles.extend(["left:0", "right:0", "text-align:center"])

            family = _sanitize_css_font_family(section.attrib.get("pageNumber-fontFace") or "")
            if family:
                styles.append(f"font-family:'{family}'")
            font_size = self._safe_float(section.attrib.get("pageNumber-fontSize"))
            if font_size > 0:
                styles.append(f"font-size:{self._udf_css_font_size(font_size):.2f}pt")
            else:
                styles.append("font-size:10pt")
            if section.attrib.get("pageNumber-fontBold") == "true":
                styles.append("font-weight:700")
            if section.attrib.get("pageNumber-fontItalic") == "true":
                styles.append("font-style:italic")
            color = (
                self._udf_argb_to_css(section.attrib.get("pageNumber-foreground"))
                or self._udf_argb_to_css(section.attrib.get("pageNumber-foreColor"))
                or self._udf_argb_to_css(section.attrib.get("pageNumber-fontColor"))
            )
            if color:
                styles.append(f"color:{color}")

            return {
                "enabled": True,
                "startPage": start_page,
                "foreStr": fore_str,
                "separator": separator,
                "styleCss": ";".join(styles),
                "bottomPx": round(bottom_px, 1),
                "heightPx": round(self._pt_to_px(font_size if font_size > 0 else 10.0) * 1.25, 1),
            }
        return {"enabled": False}

    def _render_udf_page_section(
        self,
        sections: list[ET.Element],
        page_no: int,
        context: UDFRenderContext,
    ) -> str:
        """Header/footer bÃ¶lÃ¼mlerini startPage deÄŸerine gÃ¶re Ã§izer."""
        parts = []
        prev_section_tag = context.current_section_tag
        prev_start_page = context.current_section_start_page
        for section in sections:
            if not self._udf_section_applies_to_page(section, page_no):
                continue
            context.current_section_tag = section.tag
            context.current_section_start_page = int(
                max(1, self._safe_float(section.attrib.get("startPage", "1")))
            )
            for child in section:
                rendered = self._render_udf_element(child, context)
                if rendered:
                    parts.append(rendered)
        context.current_section_tag = prev_section_tag
        context.current_section_start_page = prev_start_page
        return "".join(parts)

    def _udf_section_applies_to_page(self, section: ET.Element, page_no: int) -> bool:
        """UDF header/footer startPage kuralını uygular."""
        start_page = int(max(1, self._safe_float(section.attrib.get("startPage", "1"))))
        return page_no >= start_page

    def _udf_page_number_alignment(self, section: ET.Element) -> str:
        """Resolve page number alignment from spec/paragraph alignment when available."""
        spec = (section.attrib.get("pageNumber-spec") or "").strip().upper()
        if spec:
            if spec.endswith("_2088"):
                return "1"
            if spec.endswith("_2120"):
                return "2"
            if re.search(r"_\d{1,2}$", spec):
                return "1"

        paragraph = section.find("./paragraph")
        if paragraph is None:
            return ""
        alignment = (paragraph.attrib.get("Alignment") or "").strip()
        if alignment in {"0", "1", "2"}:
            return alignment
        return ""

    def _render_udf_page_background(self, root: ET.Element, context: UDFRenderContext) -> str:
        """Sayfa arka plan görseli veya UYAP sicil filigranı üretir."""
        bg_style = self._extract_udf_page_background_style(root)
        if bg_style:
            return f'<div class="udf-page-background" style="{bg_style}"></div>'

        watermark_text = (
            context.document_properties.get("uyapsicil")
            or next((v for k, v in context.document_properties.items() if k.lower() == "uyapsicil"), "")
        ).strip()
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
        """Sayfa arka plan görseli ve boşluklarını güvenli biçimde üretir."""
        bg_image = root.find("./properties/bgImage")
        if bg_image is None:
            return ""

        image_data = _sanitize_base64((bg_image.attrib.get("bgImageData") or "").strip())
        if not image_data:
            return ""
        mime_type = _detect_base64_image_mime(image_data)

        top = self._pt_to_px(self._safe_float(bg_image.attrib.get("bgImageUpMargin")))
        right = self._pt_to_px(self._safe_float(bg_image.attrib.get("bgImageRigtMargin")))
        bottom = self._pt_to_px(self._safe_float(bg_image.attrib.get("bgImageBottomMargin")))
        left = self._pt_to_px(self._safe_float(bg_image.attrib.get("bgImageLeftMargin")))

        return (
            f"background-image:url(data:{mime_type};base64,{image_data});"
            "background-repeat:no-repeat;"
            f"background-position:{left:.0f}px {top:.0f}px;"
            f"background-size:calc(100% - {left + right:.0f}px) calc(100% - {top + bottom:.0f}px);"
            "opacity:0.24;"
        )

    @staticmethod
    def _udf_get_attr_ci(attrs: dict[str, str], *names: str) -> str:
        """Öznitelik sözlüğünden ad listesine göre büyük/küçük harf duyarsız ilk dolu değeri döndürür."""
        if not attrs:
            return ""
        for name in names:
            val = attrs.get(name)
            if val is not None and str(val).strip() != "":
                return str(val).strip()
        lowered = {k.lower(): v for k, v in attrs.items()}
        for name in names:
            val = lowered.get(name.lower())
            if val is not None and str(val).strip() != "":
                return str(val).strip()
        return ""

    def _is_udf_border_none(self, attrs: dict[str, str]) -> bool:
        """Kenarlık değerinin görünmez (borderNone / none / 0 / borderSpec=0 / borderWidth<=0) olup olmadığını döndürür."""
        border_mode = self._udf_get_attr_ci(attrs, "border", "Border").lower()
        if border_mode in ("bordernone", "none", "0", "false"):
            return True
        raw_spec = self._udf_get_attr_ci(attrs, "borderSpec", "BorderSpec")
        if raw_spec != "" and int(self._safe_float(raw_spec)) == 0:
            return True
        raw_width = self._udf_get_attr_ci(attrs, "borderWidth", "BorderWidth")
        if raw_width != "" and self._safe_float(raw_width) <= 0.0:
            return True
        return False

    def _build_udf_table_style(self, element: ET.Element) -> str:
        """Tablo seviyesindeki CSS stilini üretir (orantılı %100 genişlik ve hizalama destekli)."""
        styles = ["width:100%", "table-layout:fixed"]
        if self._is_udf_border_none(element.attrib):
            styles.append("border:none")
        table_align = self._udf_get_attr_ci(element.attrib, "Alignment", "alignment")
        if table_align == "1":
            styles.append("margin-left:auto;margin-right:auto")
        elif table_align == "2":
            styles.append("margin-left:auto;margin-right:0")
        return ";".join(styles)

    def _build_udf_row_style(
        self,
        row: ET.Element,
        row_spans: Optional[list[float]] = None,
        row_index: int = 0,
    ) -> str:
        """Satır yüksekliği stilini üretir; UYAP rowSpans sahte yüksekliğini kullanmaz."""
        styles = []
        height = self._udf_get_attr_ci(row.attrib, "height", "Height", "rowHeight")
        height_value = self._safe_float(height)
        # UYAP bazı 1 satırlı büyük kutularda tablo genişliğini (örn. 574pt) yanlışlıkla row/@height'a yazar.
        # Makul satır yükseklikleri (<= 120pt) için min-height kullan, aşırı değerleri içeriğe bırak.
        if 0.0 < height_value <= 120.0:
            styles.append(f"min-height:{self._pt_to_px(height_value):.0f}px")
        return ";".join(styles)

    def _parse_udf_numeric_list(self, value: Optional[str]) -> list[float]:
        """Parse comma-separated numeric attributes such as columnSpans/rowSpans."""
        if not value:
            return []
        numbers: list[float] = []
        for chunk in str(value).split(","):
            chunk = chunk.strip()
            if not chunk:
                continue
            try:
                numbers.append(float(chunk))
            except ValueError:
                continue
        return numbers

    def _udf_should_use_absolute_table_width(self, column_spans: list[float]) -> bool:
        """UYAP columnSpans değerleri orantılı ağırlıktır; tabloları dar sabit genişliğe sıkıştırma."""
        return False

    def _build_udf_cell_style(self, cell: ET.Element, table_border_none: bool = False) -> str:
        """Hücre dolgu, hizalama ve kenarlık stillerini üretir (geriye dönük uyumluluk)."""
        style, _hidden = self._build_udf_cell_style_with_meta(
            cell,
            row=None,
            table=None,
            table_border_none=table_border_none,
        )
        return style

    def _build_udf_cell_style_with_meta(
        self,
        cell: ET.Element,
        row: Optional[ET.Element] = None,
        table: Optional[ET.Element] = None,
        table_border_none: bool = False,
    ) -> tuple[str, bool]:
        """Hücre dolgu, hizalama ve table->row->cell miraslı kenarlık stillerini üretir."""
        styles = []
        align = self._udf_get_attr_ci(cell.attrib, "align", "verticalAlignment", "VerticalAlignment").lower()
        if align in ("vcenter", "middle", "center", "1"):
            styles.append("vertical-align:middle")
        elif align in ("bottom", "2"):
            styles.append("vertical-align:bottom")
        else:
            styles.append("vertical-align:top")

        fill_raw = (
            self._udf_get_attr_ci(cell.attrib, "fillColor", "background")
            or (self._udf_get_attr_ci(row.attrib, "fillColor", "background") if row is not None else "")
            or (self._udf_get_attr_ci(table.attrib, "fillColor", "background") if table is not None else "")
        )
        fill_color = self._udf_argb_to_css(fill_raw)
        if fill_color:
            styles.append(f"background-color:{fill_color}")

        def _inherit_attr(*names: str) -> str:
            for node in (cell, row, table):
                if node is None:
                    continue
                val = self._udf_get_attr_ci(node.attrib, *names)
                if val != "":
                    return val
            return ""

        border_mode = _inherit_attr("border", "Border").lower()
        raw_spec = _inherit_attr("borderSpec", "BorderSpec")
        raw_width = _inherit_attr("borderWidth", "BorderWidth")
        raw_style = _inherit_attr("borderStyle", "BorderStyle")
        raw_color = _inherit_attr("borderColor", "BorderColor")

        border_hidden = (
            table_border_none
            or border_mode in ("bordernone", "none", "0", "false")
            or (raw_spec != "" and int(self._safe_float(raw_spec)) == 0)
            or (raw_width != "" and self._safe_float(raw_width) <= 0.0)
        )

        if border_hidden:
            styles.append("border:none")
        else:
            border_style = self._map_udf_border_style(raw_style)
            width_pt = self._safe_float(raw_width) if raw_width != "" else 0.75
            border_width_px = max(0.75, min(6.0, self._pt_to_px(width_pt)))
            border_color = self._udf_argb_to_css(raw_color) or "#222"
            spec = int(self._safe_float(raw_spec)) if raw_spec != "" else 15
            styles.extend(self._expand_udf_border_spec(spec, border_width_px, border_style, border_color))

        styles.append("padding:2px 5px")
        return ";".join(styles), border_hidden

    def _map_udf_border_style(self, border_style: Optional[str]) -> str:
        """UDF borderStyle değerini CSS karşılığına çevirir (borderStyle-plain dahil)."""
        key = (border_style or "").strip().lower()
        mapping = {
            "borderstyle-solid": "solid",
            "borderstyle-plain": "solid",
            "plain": "solid",
            "solid": "solid",
            "borderstyle-dotted": "dotted",
            "dotted": "dotted",
            "borderstyle-dashed": "dashed",
            "dashed": "dashed",
            "borderstyle-double": "double",
            "double": "double",
            "borderstyle-none": "none",
            "none": "none",
        }
        return mapping.get(key, "solid")

    def _expand_udf_border_spec(self, spec: int, width: float, style: str, color: str) -> list[str]:
        """Bitwise borderSpec alanını CSS kenarlıklarına açar."""
        width_str = f"{width:.2f}".rstrip("0").rstrip(".")
        css_value = f"{width_str}px {style} {color}"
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
                "BULLET_TYPE_ELLIPSE": "\u2022",
                "BULLET_TYPE_RECTANGLE": "\u25A0",
                "BULLET_TYPE_ARROW": "\u27A4",
                "BULLET_TYPE_DIAMOND": "\u25C6",
                "BULLET_TYPE_DIAMOND_2": "\u25CA",
                "BULLET_TYPE_TRIANGLE": "\u25B2",
                "BULLET_TYPE_RECTANGLE_D": "\u25A1",
            }
            return bullet_map.get(bullet_type, "\u2022")
        if paragraph.attrib.get("Numbered") == "true":
            list_id = paragraph.attrib.get("ListId", "default")
            level = self._udf_list_level(paragraph.attrib.get("ListLevel", "1"))
            override = context.list_format_overrides.get(list_id, "")
            if not override and context.pending_list_format:
                override = context.pending_list_format
                context.list_format_overrides[list_id] = override
                context.pending_list_format = ""
            if override == "bullet":
                return "\u2022"

            counter_key = (list_id, level)
            context.list_counters[counter_key] = context.list_counters.get(counter_key, 0) + 1

            # A lower-level item starts a new nested sequence under this item.
            for key in list(context.list_counters):
                key_list_id, key_level = key
                if key_list_id == list_id and key_level > level:
                    del context.list_counters[key]

            counter = context.list_counters[counter_key]
            number_type = paragraph.attrib.get("NumberType", "")
            # Some UDF producers keep effective per-level numbering style under SecListTypeLevelN.
            # Example: NumberType=NUMBER_TYPE_NUMBER_DOT + SecListTypeLevel1=NUMBER_TYPE_CHAR_SMALL_PARANTHESE
            # should render as a), b), c) for that list level.
            sec_level_key = f"SecListTypeLevel{level}"
            sec_level_type = (
                paragraph.attrib.get(sec_level_key)
                or paragraph.attrib.get("SecListTypeLevel1")
                or ""
            ).strip()
            if sec_level_type:
                number_type = sec_level_type
            if (override == "nested-alpha" and level > 1) or self._is_udf_numeric_nested_level(number_type, level):
                number_type = "NUMBER_TYPE_LOWER_LTR"
            return self._format_udf_number_marker(number_type, counter)
        return ""

    def _udf_list_level(self, list_level: str) -> int:
        """UDF ListLevel deÄŸerini gÃ¼venli biÃ§imde pozitif tamsayÄ±ya Ã§evirir."""
        try:
            return max(1, int(float(list_level)))
        except (TypeError, ValueError):
            return 1

    def _format_udf_number_marker(self, number_type: str, value: int) -> str:
        """Numaralı liste için örnek belirteç döndürür."""
        normalized = self._normalize_udf_number_type(number_type)
        if "ROMAN_BIG" in normalized:
            base = self._to_roman(value).upper()
        elif "ROMAN_SMALL" in normalized or "ROMAN_2" in normalized:
            base = self._to_roman(value).lower()
        elif "CHAR_BIG" in normalized or "UPPER_LTR" in normalized:
            base = chr(ord("A") + ((value - 1) % 26))
        elif "CHAR_SMALL" in normalized or "LOWER_LTR" in normalized:
            base = chr(ord("a") + ((value - 1) % 26))
        elif "BULLET" in normalized:
            return "\u2022"
        else:
            base = str(value)

        if "PARENTHESIS" in normalized or "PARANTHESE" in normalized:
            return f"{base})"
        if normalized.endswith("_2") and "DOT" not in normalized:
            return f"{base})"
        return f"{base}."

    def _normalize_udf_number_type(self, number_type: str) -> str:
        """Normalize known NumberType variants/typos into a consistent key."""
        normalized = (number_type or "").upper().strip()
        normalized = normalized.replace("PARENTHESIS", "PARANTHESE")
        normalized = normalized.replace("PARENTHESE", "PARANTHESE")
        normalized = normalized.replace("PARANTHESIS", "PARANTHESE")
        normalized = normalized.replace("CHARACTER", "CHAR")
        return normalized

    def _is_udf_numeric_nested_level(self, number_type: str, level: int) -> bool:
        """UYAP Ã¶rneklerinde numeric gelen alt fÄ±kralarÄ± harfli gÃ¶sterir."""
        if level <= 1:
            return False
        normalized = self._normalize_udf_number_type(number_type)
        return normalized in {
            "NUMBER_TYPE_NUMBER_DOT",
            "NUMBER_TYPE_NUMBER_DOT_2",
            "NUMBER_TYPE_NUMBER",
        }

    def _to_roman(self, value: int) -> str:
        """Pozitif sayÄ±yÄ± roma rakamÄ±na Ã§evirir."""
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
        """İşaretli ARGB tam sayıyı veya hex/rgb renk metnini CSS rengine çevirir (udfport uyumlu)."""
        if value is None or value == "":
            return ""
        text = str(value).strip()
        if not text:
            return ""
        if text.startswith("#"):
            hex_body = text[1:]
            if re.fullmatch(r"[0-9a-fA-F]{3}|[0-9a-fA-F]{6}", hex_body):
                return f"#{hex_body}"
            if re.fullmatch(r"[0-9a-fA-F]{8}", hex_body):
                # #AARRGGBB -> rgba(...)
                a = int(hex_body[0:2], 16)
                r = int(hex_body[2:4], 16)
                g = int(hex_body[4:6], 16)
                b = int(hex_body[6:8], 16)
                if a == 0:
                    return ""
                return f"rgb({r}, {g}, {b})" if a == 255 else f"rgba({r}, {g}, {b}, {a / 255:.3f})"
            return ""
        if re.fullmatch(r"rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}(?:\s*,\s*[0-9.]+)?\s*\)", text, re.IGNORECASE):
            return text
        try:
            raw = int(float(text)) & 0xFFFFFFFF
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
        """Punto deÄŸerini CSS piksele Ã§evirir."""
        return value * (96.0 / 72.0)

    def _format_hex_dump(self, data: bytes, width: int = 16) -> str:
        """Binary iÃ§eriÄŸi hex dump olarak formatlar."""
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

    @property
    def source_info(self) -> str:
        """Kaynak bilgi satırı (viewer üstünde gösterilir)."""
        if self.is_pdf or self.is_image:
            render_type = "Sayfa/Resim"
        elif self.is_signature or self.is_sig_card:
            render_type = "İmza/Sertifika"
        elif self.is_html or self.is_eml or self.is_text or self.is_xml or self.is_udf:
            render_type = "Metin/HTML"
        else:
            render_type = "Bilinmiyor"
        return (f"Kaynak: {self.attachment.relative_path} | "
                f"Tür: {self.category.upper()} | "
                f"Yöntem: [{render_type}]")
    
    @property
    def tab_title(self) -> str:
        """Sekme başlığı."""
        if self.package.package_type == "udf":
            return self.file_name
        if self.attachment == self.package.main_document:
            return "Üst Yazı"
        return f"Ek: {self.file_name}"

