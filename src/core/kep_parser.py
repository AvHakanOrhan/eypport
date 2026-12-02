import os
import re
import html
import email
from email import policy
import mimetypes
from .models import EYPPackage, EYPMetadata, EYPAttachment
from ..utils.file_utils import get_mime_category, safe_filename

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
            import tempfile
            extract_dir = tempfile.mkdtemp(prefix="eypport_eml_")
        
        if not os.path.exists(extract_dir):
            os.makedirs(extract_dir, exist_ok=True)
        
        try:
            with open(file_path, 'rb') as f:
                msg = email.message_from_binary_file(f, policy=policy.default)

            meta = EYPMetadata()
            meta.version = "EML"
            meta.sender = str(msg.get('from', ''))
            to_list = msg.get_all('to', [])
            cc_list = msg.get_all('cc', [])
            all_receivers = []
            for r in (to_list + cc_list):
                if r: all_receivers.extend([x.strip() for x in str(r).split(",")])
            
            meta.receivers = all_receivers
            meta.receiver = all_receivers[0] if all_receivers else str(msg.get('to', ''))
            meta.subject = str(msg.get('subject', ''))
            meta.date = str(msg.get('date', ''))
            meta.document_id = str(msg.get('message-id', ''))
            
            best_body_payload = None
            best_body_ext = ".html"
            cid_map = {} 

            # Eklentileri ve gövdeyi tara
            for part in msg.walk():
                content_type = part.get_content_type()
                filename = part.get_filename()
                payload = part.get_payload(decode=True)
                cid = part.get('Content-ID')
                
                # S/MIME İmza Kontrolü (MIME tipi veya dosya uzantısı ile)
                if content_type in ['application/pkcs7-signature', 'application/x-pkcs7-signature'] or (filename and filename.lower().endswith('.p7s')):
                    try:
                        # İmza verisini geçici olarak kaydet ve analiz et
                        from .xml_parser import EYPXmlParser
                        parser = EYPXmlParser()
                        certs = parser._extract_certs_from_binary(payload)
                        if certs:
                            meta.signer_certs.extend(certs)
                            # İlk sertifikayı ana imzacı yap
                            if not meta.signer_name:
                                meta.signer_name = certs[0].get("name")
                                meta.signer_title = "KEP S/MIME İmzacı"
                    except Exception as e:
                        print(f"[KEPParser] SMIME parse hatası: {e}")

                if payload is None and content_type != 'message/rfc822':
                    continue
                
                # CID/Resim eşleşmesi
                if cid:
                    cid_str = cid.strip('<>')
                    if not filename:
                        ext = mimetypes.guess_extension(content_type) or '.bin'
                        safe_cid = cid_str.replace('@', '_').replace('.', '_')
                        filename = f"inline_{safe_cid}{ext}"
                    cid_map[cid_str] = filename
                
                if not filename:
                    if content_type == 'text/html' and payload:
                        best_body_payload = payload
                        best_body_ext = '.html'
                    elif content_type == 'text/plain' and payload and not best_body_payload:
                        best_body_payload = payload
                        best_body_ext = '.txt'
                else:
                    if content_type == 'message/rfc822':
                        try:
                            payload = part.get_payload(0).as_bytes()
                            # Daha anlamlı bir isim verelim
                            if not filename or "AttachedMimeMessage" in filename:
                                filename = "Ekli İleti (Asıl Mesaj).eml"
                        except Exception: payload = b""
                    
                    clean_name = safe_filename(os.path.basename(filename)) or "ek_dosya.bin"
                    filepath = os.path.join(extract_dir, clean_name)
                    # Aynı isimli ek varsa üzerine yazmayı önle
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
            
            # Gövdeyi (İleti Metni) kaydet
            if best_body_payload and len(best_body_payload.strip()) > 0:
                body_filename = f"İleti Metni{best_body_ext}"
                filepath = os.path.join(extract_dir, body_filename)
                
                if best_body_ext == '.html' and cid_map:
                    try:
                        charset = msg.get_content_charset() or 'utf-8'
                        html_text = best_body_payload.decode(charset, errors='replace')
                        for cid_str, fnd_name in cid_map.items():
                            html_text = html_text.replace(f"cid:{cid_str}", fnd_name)
                        best_body_payload = html_text.encode(charset, errors='replace')
                    except Exception: pass
                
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
