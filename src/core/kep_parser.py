import os
import re
import html
import email
from email import policy
from email.utils import getaddresses
from urllib.parse import quote
import mimetypes
from .models import EYPPackage, EYPMetadata, EYPAttachment
from ..utils.file_utils import get_mime_category, safe_filename
from ..utils.temp_manager import TempManager


def _sanitize_eml_html(raw_html: str) -> str:
    """EML gövdesindeki potansiyel XSS (script/iframe/event handler/javascript:) öğelerini temizler."""
    if not raw_html:
        return ""
    cleaned = re.sub(
        r"(?is)<\s*(script|iframe|object|embed|applet|base|meta\s+[^>]*http-equiv\s*=\s*['\"]?refresh)[^>]*>.*?<\s*/\s*\1\s*>",
        "",
        raw_html,
    )
    cleaned = re.sub(
        r"(?is)<\s*(script|iframe|object|embed|applet|base|meta\s+[^>]*http-equiv\s*=\s*['\"]?refresh)[^>]*/?\s*>",
        "",
        cleaned,
    )
    # Tırnaklı veya tırnaksız tüm on*= olay dinleyicilerini kaldır
    cleaned = re.sub(
        r"""(?is)\s+on[a-z0-9_-]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'=<>`]+)""",
        "",
        cleaned,
    )
    # javascript: / vbscript: / data:text/html URL şemalarını etkisizleştir
    cleaned = re.sub(
        r"""(?is)(href|src|action|formaction)\s*=\s*(["']?)\s*(?:javascript|vbscript|data\s*:\s*text/html)\s*:""",
        r'\1=\2#blocked:',
        cleaned,
    )
    return cleaned


class KEPParser:
    """EML dosyalarını (KEP İletilerini) parse eder ve EYPPackage modeline dönüştürür."""

    @staticmethod
    def parse_eml_file(file_path: str, extract_dir: str = None) -> EYPMetadata:
        """
        EML dosyasını ayrıştırır ve üstveri (Metadata) döner.
        Dosyalar extract_dir içine çıkartılır.
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"EML dosyası bulunamadı: {file_path}")

        if not extract_dir:
            extract_dir = str(TempManager.instance().create_package_dir("eml"))

        os.makedirs(extract_dir, exist_ok=True)

        try:
            with open(file_path, 'rb') as f:
                msg = email.message_from_binary_file(f, policy=policy.default)

            meta = EYPMetadata()
            meta.version = "EML"
            meta.sender = str(msg.get('from', ''))

            raw_addrs = msg.get_all('to', []) + msg.get_all('cc', [])
            all_receivers = []
            for disp_name, addr in getaddresses([str(r) for r in raw_addrs if r]):
                formatted = f"{disp_name} <{addr}>".strip() if disp_name and addr else (addr or disp_name).strip()
                if formatted and formatted not in all_receivers:
                    all_receivers.append(formatted)

            meta.receivers = all_receivers
            meta.receiver = all_receivers[0] if all_receivers else str(msg.get('to', ''))
            meta.subject = str(msg.get('subject', ''))
            meta.date = str(msg.get('date', ''))
            meta.document_id = str(msg.get('message-id', ''))

            best_body_payload = None
            best_body_ext = ".html"
            best_body_charset = "utf-8"
            cid_map: dict[str, str] = {}

            def _iter_parts_shallow(node):
                """message/rfc822 eklerinin içine inmeden yalnızca asıl iletinin MIME parçalarını gezer."""
                yield node
                if node.get_content_type() == "message/rfc822":
                    return
                if node.is_multipart():
                    for sub in node.get_payload() or []:
                        yield from _iter_parts_shallow(sub)

            for part in _iter_parts_shallow(msg):
                if part.is_multipart() and part.get_content_type() != "message/rfc822":
                    continue

                content_type = part.get_content_type()
                disposition = (part.get_content_disposition() or "").lower()
                filename = part.get_filename()
                cid = part.get('Content-ID')

                # 1. Ekli EML (message/rfc822) — isimsiz bile olsa ek olarak çıkar
                if content_type == 'message/rfc822':
                    try:
                        sub_payload = part.get_payload()
                        if isinstance(sub_payload, list) and sub_payload:
                            payload = sub_payload[0].as_bytes()
                        elif hasattr(sub_payload, "as_bytes"):
                            payload = sub_payload.as_bytes()
                        else:
                            payload = part.get_payload(decode=True) or b""
                        if not filename or "AttachedMimeMessage" in filename:
                            filename = "Ekli İleti (Asıl Mesaj).eml"
                    except Exception:
                        payload = b""
                else:
                    payload = part.get_payload(decode=True)

                # 2. S/MIME İmza Kontrolü
                if content_type in ('application/pkcs7-signature', 'application/x-pkcs7-signature') or (
                    filename and filename.lower().endswith('.p7s')
                ):
                    try:
                        if payload:
                            from .xml_parser import EYPXmlParser
                            parser = EYPXmlParser()
                            certs = parser._extract_certs_from_binary(payload)
                            if certs:
                                meta.signer_certs.extend(certs)
                                if not meta.signer_name:
                                    meta.signer_name = certs[0].get("name", "")
                                    meta.signer_title = "KEP S/MIME İmzacı"
                    except Exception as e:
                        print(f"[KEPParser] SMIME parse hatası: {e}")

                if payload is None:
                    continue

                # 3. Ana gövde mi (text/html veya text/plain, attachment değil ve dosya adı yok)?
                is_body_candidate = (
                    not filename
                    and disposition != "attachment"
                    and content_type in ("text/html", "text/plain")
                )
                if is_body_candidate:
                    part_charset = part.get_content_charset() or "utf-8"
                    if content_type == "text/html" and payload:
                        best_body_payload = payload
                        best_body_ext = ".html"
                        best_body_charset = part_charset
                    elif content_type == "text/plain" and payload and not best_body_payload:
                        best_body_payload = payload
                        best_body_ext = ".txt"
                        best_body_charset = part_charset
                    continue

                # 4. Satır içi (CID) görsel/kaynak eşleşmesi
                if cid and not filename:
                    cid_str = cid.strip('<>')
                    ext = mimetypes.guess_extension(content_type) or '.bin'
                    safe_cid = re.sub(r'[^A-Za-z0-9_-]', '_', cid_str)
                    filename = f"inline_{safe_cid}{ext}"

                if not filename:
                    continue

                clean_name = safe_filename(os.path.basename(filename)) or "ek_dosya.bin"
                filepath = os.path.join(extract_dir, clean_name)
                if os.path.exists(filepath):
                    stem, ext = os.path.splitext(clean_name)
                    idx = 1
                    while os.path.exists(filepath):
                        filepath = os.path.join(extract_dir, f"{stem}_{idx}{ext}")
                        idx += 1
                if cid:
                    cid_map[cid.strip('<>')] = os.path.basename(filepath)

                if payload:
                    with open(filepath, 'wb') as out_f:
                        out_f.write(payload)

            # Gövdeyi (İleti Metni) güvenli biçimde kaydet
            if best_body_payload and len(best_body_payload.strip()) > 0:
                body_filename = f"İleti Metni{best_body_ext}"
                filepath = os.path.join(extract_dir, body_filename)

                if best_body_ext == '.html':
                    try:
                        html_text = best_body_payload.decode(best_body_charset, errors='replace')
                    except LookupError:
                        html_text = best_body_payload.decode('utf-8', errors='replace')
                    if cid_map:
                        for cid_str, fnd_name in cid_map.items():
                            safe_url = html.escape(quote(fnd_name, safe="._-"), quote=True)
                            html_text = html_text.replace(f"cid:{cid_str}", safe_url)
                    html_text = _sanitize_eml_html(html_text)
                    best_body_payload = html_text.encode('utf-8', errors='replace')

                with open(filepath, 'wb') as f:
                    f.write(best_body_payload)

            return meta

        except Exception as e:
            print(f"[KEPParser] EML parse hatası: {e}")
            raise e
            
    @staticmethod
    def parse_metadata(kep_html_path: str) -> EYPMetadata:
        """HTML tabanlı KEP iletisinden (ana_evrak.html) üstveri çıkarır."""
        meta = EYPMetadata()
        meta.version = "KEP (HTML)"

        if not kep_html_path or not os.path.exists(kep_html_path):
            return meta

        content = None
        for enc in ("utf-8", "windows-1254", "iso-8859-9", "latin5"):
            try:
                with open(kep_html_path, "r", encoding=enc) as f:
                    content = f.read()
                break
            except UnicodeDecodeError:
                continue

        if not content:
            return meta

        def _extract_field(pattern: str) -> str:
            m = re.search(pattern, content, re.IGNORECASE | re.DOTALL)
            if not m:
                return ""
            raw = re.sub(r"<[^>]+>", " ", m.group(1))
            return " ".join(html.unescape(raw).split()).strip()

        meta.sender = _extract_field(r"Gönderen\s*:?\s*</td>\s*<td[^>]*>(.*?)</td>")
        receiver = _extract_field(r"Alıcı\s*:?\s*</td>\s*<td[^>]*>(.*?)</td>")
        if receiver:
            meta.receiver = receiver
            meta.receivers = [r.strip() for r in receiver.split(",") if r.strip()]
        meta.subject = _extract_field(r"Konu\s*:?\s*</td>\s*<td[^>]*>(.*?)</td>")
        meta.date = _extract_field(r"Tarih\s*:?\s*</td>\s*<td[^>]*>(.*?)</td>")
        return meta
