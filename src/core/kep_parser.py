"""
kep_parser.py — KEP ve EML İletileri için İçerik Analizi

HTML e-posta gövdelerinden veya raw EML'den KEP üstverilerini ayıklar.
"""

import os
import email
from email import policy
import shutil
import re
import html
import mimetypes

from .models import EYPMetadata


class KEPParser:
    """KEP ve EML dosyalarından meta veri okur."""
    
    def parse_metadata(self, html_path: str) -> EYPMetadata:
        """HTML dosyasından üstveri çıkarır."""
        meta = EYPMetadata()
        meta.version = "KEP (HTML)"
        
        if not os.path.exists(html_path):
            return meta
            
        try:
            content = None
            encodings = ['utf-8', 'windows-1254', 'iso-8859-9', 'latin5']
            for enc in encodings:
                try:
                    with open(html_path, 'r', encoding=enc) as f:
                        content = f.read()
                    break
                except UnicodeDecodeError:
                    continue
            
            if not content:
                with open(html_path, 'r', encoding='utf-8', errors='replace') as f:
                    content = f.read()
            
            # Tablo yapısını (class="mailDetail") ara, yoksa tüm content içinde tr ara
            m_table = re.search(r'<table[^>]*class=[\'"]mailDetail[\'"][^>]*>(.*?)</table>', content, re.IGNORECASE | re.DOTALL)
            table_content = m_table.group(1) if m_table else content
            
            # <tr> satırlarını ayrıştır
            trs = re.findall(r'<tr[^>]*>(.*?)</tr>', table_content, re.IGNORECASE | re.DOTALL)
            
            for tr in trs:
                # <td> sütunlarını tespit et
                tds = re.findall(r'<td[^>]*>(.*?)</td>', tr, re.IGNORECASE | re.DOTALL)
                
                if len(tds) >= 2:
                    # HTML etiketlerini ve özel boşlukları temizle
                    key_text = html.unescape(re.sub(r'<[^>]+>', '', tds[0])).replace('\xa0', ' ').strip().lower()
                    val_text = html.unescape(re.sub(r'<[^>]+>', '', tds[1])).replace('\xa0', ' ').strip()
                    
                    if "nderen" in key_text or "nderici" in key_text or "from" in key_text:
                        meta.sender = val_text
                    elif "kime" in key_text or "to" in key_text or "alic" in key_text or "alc" in key_text:
                        meta.receiver = val_text
                    elif "konu" in key_text or "subject" in key_text:
                        meta.subject = val_text
                    elif "numaras" in key_text or "id" in key_text or "message-id" in key_text:
                        meta.document_no = val_text
                        meta.document_id = val_text.strip("<>")
                    elif "tarih" in key_text or "date" in key_text:
                        meta.date = val_text
                
        except Exception as e:
            print(f"[KEPParser] HTML üstveri parse hatası: {e}")
            
        return meta
        
    def parse_eml_file(self, eml_path: str, extract_dir: str) -> EYPMetadata:
        """Raw .eml dosyasını okuyarak ilgili dosyaları extract_dir'e çıkartır ve metadata döner."""
        meta = EYPMetadata()
        meta.version = "EML"
        
        try:
            with open(eml_path, 'rb') as f:
                msg = email.message_from_binary_file(f, policy=policy.default)
            
            meta.sender = msg.get('From', '')
            meta.receiver = msg.get('To', '')
            meta.subject = msg.get('Subject', '')
            meta.date = msg.get('Date', '')
            meta.document_id = msg.get('Message-ID', '').strip('<>')
            meta.document_no = meta.document_id
            
            # EML gövde ve ekleri çıkartma
            best_body_payload = None
            best_body_ext = None
            cid_map = {}  # cid stringi -> kaydedilen_dosya_adi map
            
            for part in msg.walk():
                if part.is_multipart():
                    continue
                content_type = part.get_content_type()
                filename = part.get_filename()
                payload = part.get_payload(decode=True)
                cid = part.get('Content-ID')
                
                if not payload:
                    continue
                
                # CID var ve dosya adı gelmemişse isimsiz ektir, biz isim üretmeliyiz
                if cid:
                    cid_str = cid.strip('<>')
                    if not filename:
                        ext = mimetypes.guess_extension(content_type) or '.bin'
                        safe_cid = cid_str.replace('@', '_').replace('.', '_')
                        filename = f"inline_{safe_cid}{ext}"
                    # mapping oluştur: html içindeki <img src="cid:xyz"> kodunu bu filename ile değiştireceğiz
                    cid_map[cid_str] = filename
                
                if not filename and content_type in ['text/html', 'text/plain']:
                    # HTML'e her zaman öncelik ver
                    if content_type == 'text/html':
                        best_body_payload = payload
                        best_body_ext = '.html'
                    elif content_type == 'text/plain' and not best_body_payload:
                        best_body_payload = payload
                        best_body_ext = '.txt'
                elif filename:
                    # Eki kaydet
                    filepath = os.path.join(extract_dir, filename)
                    with open(filepath, 'wb') as out_f:
                        out_f.write(payload)
            
            # Gövdeyi en sona bırakıp, resimler varsa HTML içerisindeki cid leri yama
            if best_body_payload:
                filepath = os.path.join(extract_dir, f"ana_evrak{best_body_ext}")
                
                # HTML ise ve CID bulduysak, içindeki string'i yama
                if best_body_ext == '.html' and cid_map:
                    try:
                        # Olası karakter seti ile decode et (başarısızsa default kullan)
                        charset = msg.get_content_charset() or 'utf-8'
                        html_text = best_body_payload.decode(charset, errors='replace')
                        
                        for cid_str, fnd_name in cid_map.items():
                            # cid:xyz@domain formatını dosya adı ile değiştir
                            html_text = html_text.replace(f"cid:{cid_str}", fnd_name)
                            
                        best_body_payload = html_text.encode(charset, errors='replace')
                    except Exception as e:
                        print(f"[KEPParser] CID HTML Yamalama Hatası: {e}")
                
                with open(filepath, 'wb') as out_f:
                    out_f.write(best_body_payload)
                        
        except Exception as e:
            print(f"[KEPParser] EML parse hatası: {e}")
            
        return meta
