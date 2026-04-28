import os
import re
import xml.etree.ElementTree as ET
from typing import Optional, List
from .models import EYPMetadata

class EYPXmlParser:
    """
    EYP (Elektronik Yazışma Paketi) XML dosyalarını parse eden sınıf.
    Ustveri.xml, NihaiUstveri.xml ve ParafOzeti.xml dosyalarını destekler.
    """
    
    # Yaygın EYP Namespace'leri
    NAMESPACES = [
        'http://e-yazisma.gov.tr/schema/2.0',
        'http://e-yazisma.gov.tr/schema/2.1',
        'http://e-yazisma.gov.tr/schema/1.0',
        'urn:dpt:e-yazisma:schema:2.0',
        'urn:dpt:eyazisma:schema:xsd:Ustveri-1',
        'urn:dpt:eyazisma:schema:xsd:Ustveri-2',
        'urn:dpt:eyazisma:schema:xsd:Tipler-1',
        'urn:dpt:eyazisma:schema:xsd:Tipler-2',
        'urn:dpt:eyazisma:schema:xsd:BelgeImza-1',
        'urn:dpt:eyazisma:schema:xsd:NihaiUstveri-1',
        'urn:dpt:eyazisma:schema:xsd:NihaiUstveri-2',
        'urn:dpt:eyazisma:schema:xsd:PaketOzeti-1',
        'urn:dpt:eyazisma:schema:xsd:NihaiOzet-1',
    ]
    
    def parse_metadata(self, extract_path: str) -> EYPMetadata:
        """EYP paketi içindeki tüm metadata dosyalarını bulur ve parse eder."""
        metadata = EYPMetadata()
        
        # 0. İlişkileri Oku (_rels/.rels) - EYP 2.0 Standardı
        rels = self._parse_relationships(extract_path)
        metadata.rels = rels
        
        # 0.1 Core Metadata (docProps/core.xml)
        core_rel_type = "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties"
        core_path = None
        if core_rel_type in rels:
            core_path = os.path.join(extract_path, rels[core_rel_type])
        
        if not core_path or not os.path.exists(core_path):
             core_path = self._find_file_case_insensitive(extract_path, [
                os.path.join("docProps", "core.xml"),
                "core.xml"
            ])
        
        if core_path:
            self._parse_core_xml(core_path, metadata)

        # 1. Ana Üstveri Dosyasını Bul
        ustveri_rel = "http://eyazisma.dpt/iliskiler/ustveri"
        found_ustveri = None
        if ustveri_rel in rels:
            found_ustveri = os.path.join(extract_path, rels[ustveri_rel])
            
        if not found_ustveri or not os.path.exists(found_ustveri):
            found_ustveri = self._find_file_case_insensitive(extract_path, [
                os.path.join("Ustveri", "Ustveri.xml"),
                "ustveri.xml",
            ])

        if found_ustveri and os.path.exists(found_ustveri):
            self._parse_ustveri(found_ustveri, metadata)
        
        # 2. Nihai Üstveri Dosyasını Bul
        nihai_rel = "http://eyazisma.dpt/iliskiler/nihaiustveri"
        found_nihai = None
        if nihai_rel in rels:
            found_nihai = os.path.join(extract_path, rels[nihai_rel])
            
        if not found_nihai or not os.path.exists(found_nihai):
            found_nihai = self._find_file_case_insensitive(extract_path, [
                os.path.join("NihaiUstveri", "NihaiUstveri.xml"),
                "nihai_ustveri.xml"
            ])

        if found_nihai and os.path.exists(found_nihai):
            self._parse_nihai_ustveri(found_nihai, metadata)
        
        # 3. İmzalar ve Sertifikalar (Binary IMZ dosyalarından)
        # Paraflar
        paraf_imz_rel = "http://eyazisma.dpt/iliskiler/parafimzacades"
        if paraf_imz_rel in rels:
            p_imz_path = os.path.join(extract_path, rels[paraf_imz_rel])
            if os.path.exists(p_imz_path):
                metadata.paraf_certs = self._parse_imz_file(p_imz_path)
        
        # İmzalar
        imza_imz_rel = "http://eyazisma.dpt/iliskiler/imzacades"
        if imza_imz_rel in rels:
            i_imz_path = os.path.join(extract_path, rels[imza_imz_rel])
            if os.path.exists(i_imz_path):
                metadata.signer_certs = self._parse_imz_file(i_imz_path)
        
        # Mühür
        muhur_imz_rel = "http://eyazisma.dpt/iliskiler/muhurcades"
        if muhur_imz_rel in rels:
            m_imz_path = os.path.join(extract_path, rels[muhur_imz_rel])
            if os.path.exists(m_imz_path):
                metadata.sealer_certs = self._parse_imz_file(m_imz_path)
        
        # 4. İmza Bilgilerini Bul (XML)
        belge_imza_rel = "http://eyazisma.dpt/iliskiler/belgeimza"
        if belge_imza_rel in rels:
            b_imza_path = os.path.join(extract_path, rels[belge_imza_rel])
            if os.path.exists(b_imza_path):
                self._parse_belge_imza(b_imza_path, metadata)
        
        # 5. Paraf Bilgilerini Bul (XML)
        paraf_path = self._find_file_case_insensitive(extract_path, [
            os.path.join("ParafOzeti", "ParafOzeti.xml"),
            "paraf_ozeti.xml"
        ])
        if paraf_path:
            self._parse_paraf_ozeti(paraf_path, metadata)
            
        # 6. Nihai Özet Bilgilerini Bul (Hash/Digest)
        ozet_rel = "http://eyazisma.dpt/iliskiler/nihaiozet"
        ozet_path = None
        if ozet_rel in rels:
            ozet_path = os.path.join(extract_path, rels[ozet_rel])
            
        if not ozet_path or not os.path.exists(ozet_path):
            ozet_path = self._find_file_case_insensitive(extract_path, [
                os.path.join("NihaiOzet", "NihaiOzet.xml"),
                "NihaiOzet.xml"
            ])
        if ozet_path:
            self._parse_nihai_ozet(ozet_path, metadata)
            
        return metadata

    def _parse_relationships(self, extract_path: str, rels_file: str = None) -> dict:
        """_rels/.rels ve alt ilişkileri parse ederek dosya yollarını eşleştirir."""
        rels = {}
        is_root_rel = False
        if rels_file is None:
            rels_file = os.path.join(extract_path, "_rels", ".rels")
            is_root_rel = True
        
        if not os.path.exists(rels_file):
            return rels
            
        try:
            if is_root_rel:
                base_dir = extract_path
            else:
                base_dir = os.path.dirname(os.path.dirname(rels_file))
                
            tree = ET.parse(rels_file)
            root = tree.getroot()
            for rel in root.findall(".//{*}Relationship"):
                r_type = rel.get("Type")
                target = rel.get("Target")
                if r_type and target:
                    if target.startswith("/"):
                        target_path = target[1:]
                    else:
                        target_path = os.path.join(os.path.relpath(base_dir, extract_path), target)
                    
                    target_path = os.path.normpath(target_path).replace("/", os.sep)
                    if target_path.startswith("." + os.sep):
                        target_path = target_path[2:]
                    
                    rels[r_type] = target_path
                    
                    full_xml_path = os.path.join(extract_path, target_path)
                    if target_path.lower().endswith(".xml") and os.path.exists(full_xml_path):
                        xml_dir = os.path.dirname(full_xml_path)
                        xml_name = os.path.basename(full_xml_path)
                        sub_rels_path = os.path.join(xml_dir, "_rels", f"{xml_name}.rels")
                        if os.path.exists(sub_rels_path):
                            sub_rels = self._parse_relationships(extract_path, sub_rels_path)
                            rels.update(sub_rels)
        except Exception:
            pass
        return rels

    def _parse_imz_file(self, imz_path: str) -> list:
        """Binary .imz (CAdES) dosyasından sertifika bilgilerini çıkarır."""
        certs_info = []
        try:
            from cryptography.hazmat.primitives.serialization import pkcs7
            with open(imz_path, "rb") as f:
                data = f.read()
            
            try:
                certificates = pkcs7.load_der_pkcs7_certificates(data)
            except:
                certificates = pkcs7.load_pem_pkcs7_certificates(data)
            
            for cert in certificates:
                def get_cn(x509_name):
                    for attr in x509_name:
                        if attr.oid._name == "commonName": return attr.value
                    return str(x509_name)
                
                try:
                    not_before = cert.not_valid_before_utc
                    not_after = cert.not_valid_after_utc
                except AttributeError:
                    not_before = cert.not_valid_before
                    not_after = cert.not_valid_after

                certs_info.append({
                    "name": get_cn(cert.subject),
                    "issuer": get_cn(cert.issuer),
                    "serial": hex(cert.serial_number).upper().replace("0X", ""),
                    "valid_from": not_before.strftime("%d.%m.%Y"),
                    "valid_to": not_after.strftime("%d.%m.%Y")
                })
        except Exception:
            pass
        return certs_info

    def _parse_nihai_ozet(self, xml_path: str, metadata: EYPMetadata):
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            digests = {}
            for ref in root.findall(".//{*}Referans"):
                uri = ref.get("URI")
                digest = self._find_text(ref, "DigestValue")
                if uri and digest:
                    digests[uri] = digest
            metadata.digests = digests
        except Exception:
            pass

    def _parse_core_xml(self, xml_path: str, metadata: EYPMetadata):
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            subject = self._find_text(root, "subject")
            if subject:
                metadata.subject = subject
        except Exception:
            pass

    def _parse_paraf_ozeti(self, xml_path: str, metadata: EYPMetadata):
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            paraphers = []
            for paraf_node in root.findall(".//{*}Paraf"):
                p_info = {}
                ad = self._find_text(paraf_node, "Parafci/Kisi/IlkAdi") or self._find_text(paraf_node, "Parafçı/Kişi/İlkAdı")
                soyad = self._find_text(paraf_node, "Parafci/Kisi/Soyadi") or self._find_text(paraf_node, "Parafçı/Kişi/Soyadı")
                if ad:
                    p_info["name"] = f"{ad} {soyad}" if (soyad and soyad != "-") else ad
                p_info["title"] = self._find_text(paraf_node, "Parafci/Kisi/Unvan") or self._find_text(paraf_node, "Parafci/Kisi/Makam") or ""
                p_info["tckn"] = self._find_text(paraf_node, "Parafci/TCKN") or ""
                p_info["date"] = self._find_text(paraf_node, "Zaman") or ""
                if p_info.get("name"):
                    paraphers.append(p_info)
            metadata.paraphers = paraphers
        except Exception:
            pass

    def _parse_ustveri(self, xml_path: str, metadata: EYPMetadata):
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            metadata.date = self._find_text(root, "Tarih") or metadata.date
            metadata.subject = self._find_text(root, "Konu") or metadata.subject or ""
            
            # Gönderen / Olusturan Kurum
            sender = (
                self._find_text(root, "Olusturan/KurumKurulus/Adi") or 
                self._find_text(root, "Olusturan/Adi") or
                self._find_text(root, "Oluşturan/KurumKuruluş/Adı") or
                self._find_text(root, "Kurum/Adi")
            )
            if sender:
                metadata.sender = sender
                metadata.sealer_name = sender
            
            # Alıcı
            receiver = (
                self._find_text(root, "DagitimListesi/Dagitim/KurumKurulus/Adi") or 
                self._find_text(root, "Alici/Kurum/Adi") or
                self._find_text(root, "DagitimListesi/Dagitim/Adi") or
                self._find_text(root, "Alıcı/Adı")
            )
            if receiver:
                metadata.receiver = receiver
            
            # Hazırlayan / İlgili / Olusturan Kişi / İrtibat
            for tag in ["Ilgili", "Olusturan", "Hazirlayan", "İlgili", "Oluşturan", "Irtibat", "İrtibat", "Kisi", "Kişi"]:
                node = root.find(f".//{{*}}{tag}")
                if node is not None:
                    ad = (
                        self._find_text(node, "IlkAdi") or 
                        self._find_text(node, "İlkAdı") or 
                        self._find_text(node, "Kisi/IlkAdi") or 
                        self._find_text(node, "Kişi/İlkAdı") or
                        self._find_text(node, "Ad") or
                        self._find_text(node, "Adı") or
                        self._find_text(node, "Isim") or
                        self._find_text(node, "İsim")
                    )
                    soyad = (
                        self._find_text(node, "Soyadi") or 
                        self._find_text(node, "Soyadı") or 
                        self._find_text(node, "Kisi/Soyadi") or 
                        self._find_text(node, "Kişi/Soyadı") or
                        self._find_text(node, "Soyad")
                    )
                    if ad:
                        metadata.preparer_name = f"{ad} {soyad}" if (soyad and soyad != "-") else ad
                        metadata.preparer_title = (
                            self._find_text(node, "Makam") or 
                            self._find_text(node, "Unvan") or 
                            self._find_text(node, "Gorev") or 
                            self._find_text(node, "Görevi") or ""
                        )
                        metadata.preparer_tckn = self._find_text(node, "TCKN") or ""
                        break
                    else:
                        # Kişi yoksa kurum adını al
                        kurum_ad = self._find_text(node, "KurumKurulus/Adi") or self._find_text(node, "Adi") or self._find_text(node, "Adı")
                        if kurum_ad:
                            metadata.preparer_name = kurum_ad
                            break
        except Exception:
            pass
    
    def _parse_nihai_ustveri(self, xml_path: str, metadata: EYPMetadata):
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            tarih = self._find_text(root, "Tarih")
            if tarih: metadata.date = tarih
            
            sayi = self._find_text(root, "BelgeNo") or self._find_text(root, "Sayi") or self._find_text(root, "Sayı")
            if sayi: metadata.document_no = sayi
            
            imza_node = root.find(".//{*}Imza") or root.find(".//{*}Imzalayan") or root.find(".//{*}Sertifika")
            if imza_node is not None:
                ad = (
                    self._find_text(imza_node, "IlkAdi") or 
                    self._find_text(imza_node, "İlkAdı") or 
                    self._find_text(imza_node, "Kisi/IlkAdi") or 
                    self._find_text(imza_node, "Imzalayan/IlkAdi") or
                    self._find_text(imza_node, "Ad") or
                    self._find_text(imza_node, "Adı")
                )
                soyad = (
                    self._find_text(imza_node, "Soyadi") or 
                    self._find_text(imza_node, "Soyadı") or 
                    self._find_text(imza_node, "Kisi/Soyadi") or 
                    self._find_text(imza_node, "Imzalayan/Soyadi") or
                    self._find_text(imza_node, "Soyad")
                )
                if ad:
                    metadata.signer_name = f"{ad} {soyad}" if (soyad and soyad != "-") else ad
                metadata.signer_tckn = self._find_text(imza_node, "TCKN") or ""
                metadata.signer_title = (
                    self._find_text(imza_node, "Makam") or 
                    self._find_text(imza_node, "Unvan") or 
                    self._find_text(imza_node, "Gorev") or 
                    self._find_text(imza_node, "Görevi") or ""
                )
        except Exception:
            pass

    def _parse_belge_imza(self, xml_path: str, metadata: EYPMetadata):
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            # Tüm Imza düğümlerini tara
            for imza_node in root.findall(".//{*}Imza"):
                ad = (
                    self._find_text(imza_node, "Imzalayan/Kisi/IlkAdi") or 
                    self._find_text(imza_node, "IlkAdi") or 
                    self._find_text(imza_node, "İmzalayan/Kişi/İlkAdı") or
                    self._find_text(imza_node, "Ad") or
                    self._find_text(imza_node, "Adı")
                )
                soyad = (
                    self._find_text(imza_node, "Imzalayan/Kisi/Soyadi") or 
                    self._find_text(imza_node, "Soyadi") or 
                    self._find_text(imza_node, "İmzalayan/Kişi/Soyadı") or
                    self._find_text(imza_node, "Soyad") or
                    self._find_text(imza_node, "Soyadı")
                )
                if ad:
                    full_name = f"{ad} {soyad}" if (soyad and soyad != "-") else ad
                    # Eğer mevcut signer_name boşsa bunu ana imzacı yap
                    if not metadata.signer_name:
                         metadata.signer_name = full_name
                         metadata.signer_title = (
                             self._find_text(imza_node, "Makam") or 
                             self._find_text(imza_node, "Gorev") or 
                             self._find_text(imza_node, "Unvan") or 
                             self._find_text(imza_node, "Görevi") or ""
                         )
                         metadata.signer_tckn = self._find_text(imza_node, "Imzalayan/TCKN") or self._find_text(imza_node, "TCKN") or ""
                         metadata.date = (
                             self._find_text(imza_node, "Tarih") or 
                             self._find_text(imza_node, "Zaman") or 
                             metadata.date
                         )
        except Exception:
            pass

    def _find_text(self, root: ET.Element, tag_path: str) -> Optional[str]:
        """XML ağacında metin arar — Namespace ve hiyerarşi bağımsız."""
        if root is None: return None
        segments = tag_path.split('/')
        
        def _search_recursive(curr_elem: ET.Element, seg_idx: int) -> Optional[str]:
            if seg_idx >= len(segments):
                return curr_elem.text
            target = segments[seg_idx]
            for child in curr_elem:
                local_name = child.tag.split('}')[-1] if '}' in child.tag else child.tag
                if local_name == target:
                    res = _search_recursive(child, seg_idx + 1)
                    if res is not None: return res
            return None

        res = _search_recursive(root, 0)
        if res and res.strip(): return res.strip()
        
        target_tag = segments[-1]
        for elem in root.iter():
            local_name = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
            if local_name == target_tag and elem.text and elem.text.strip():
                return elem.text.strip()
        return None

    def _find_file_case_insensitive(self, base_path: str, candidates: list[str]) -> Optional[str]:
        for rel_path in candidates:
            parts = rel_path.replace("\\", "/").split("/")
            final_path = base_path
            found_full = True
            for part in parts:
                if not os.path.isdir(final_path):
                    found_full = False
                    break
                target = part.lower()
                found_part = None
                for entry in os.listdir(final_path):
                    if entry.lower() == target:
                        found_part = entry
                        break
                if found_part:
                    final_path = os.path.join(final_path, found_part)
                else:
                    found_full = False
                    break
            if found_full and os.path.exists(final_path):
                return final_path
        return None

    def _parse_imz_file(self, file_path: str) -> list[dict]:
        """Binary .imz (CAdES) dosyasından sertifika bilgilerini çıkarır."""
        try:
            with open(file_path, "rb") as f:
                content = f.read()
            return self._extract_certs_from_binary(content)
        except Exception:
            return []

    def _extract_certs_from_binary(self, data: bytes) -> list[dict]:
        """Binary CMS/PKCS7 verisinden sertifika bilgilerini çıkarır (S/MIME ve CAdES için ortak)."""
        if not data: return []
        certs_info = []
        try:
            # CMS ContentInfo olarak parse et
            content_info = cms.ContentInfo.load(data)
            signed_data = content_info['content']
            
            # Tüm sertifikaları bir haritaya koy (Serial -> Cert)
            cert_map = {}
            if 'certificates' in signed_data:
                for cert_choice in signed_data['certificates']:
                    c = cert_choice.chosen
                    serial = hex(c.serial_number).upper().replace("0X", "")
                    cert_map[serial] = c
            
            # Sadece gerçek imzalayanları (SignerInfo) işle
            if 'signer_infos' in signed_data:
                for signer_info in signed_data['signer_infos']:
                    sid = signer_info['sid']
                    target_cert = None
                    
                    if sid.name == 'issuer_and_serial_number':
                        target_serial = hex(sid.chosen['serial_number']).upper().replace("0X", "")
                        target_cert = cert_map.get(target_serial)
                    
                    if not target_cert and cert_map:
                        if len(cert_map) == 1:
                            target_cert = list(cert_map.values())[0]
                    
                    if target_cert:
                        cert = target_cert
                        # CN, O, OU, Title, SerialNumber (TCKN) ayıkla
                        details = {"cn": "", "o": "", "ou": "", "title": "", "tckn": ""}
                        for rdns in cert.subject.chosen:
                            for attr in rdns:
                                attr_type = attr['type'].native
                                val = str(attr['value'].native)
                                if attr_type == 'common_name':
                                    details["cn"] = val
                                elif attr_type == 'organization_name':
                                    details["o"] = val
                                elif attr_type == 'organizational_unit_name':
                                    details["ou"] = val
                                elif attr_type == 'title':
                                    details["title"] = val
                                elif attr_type == 'serial_number':
                                    # Türk sertifikalarında genelde TCKN buradadır (NV-XXXXXX veya doğrudan numara)
                                    details["tckn"] = val
                        
                        # İmza Zamanını Çek (SigningTime attribute varsa)
                        signing_time = ""
                        try:
                            if 'signed_attrs' in signer_info:
                                for attr in signer_info['signed_attrs']:
                                    if attr['type'].native == 'signing_time':
                                        dt = attr['values'][0].native
                                        signing_time = dt.strftime("%d.%m.%Y %H:%M:%S")
                                        break
                        except Exception: pass

                        # Issuer CN ayıkla
                        issuer_cn = ""
                        for rdns in cert.issuer.chosen:
                            for attr in rdns:
                                if attr['type'].native == 'common_name':
                                    issuer_cn = attr['value'].native
                                    break

                        try:
                            not_before = cert.not_valid_before_utc
                            not_after = cert.not_valid_after_utc
                        except (AttributeError, ValueError):
                            not_before = cert.not_valid_before
                            not_after = cert.not_valid_after

                        certs_info.append({
                            "name": details["cn"] or str(cert.subject.human_friendly),
                            "organization": details["o"],
                            "unit": details["ou"],
                            "title": details["title"],
                            "tckn": details["tckn"],
                            "issuer": issuer_cn or str(cert.issuer.human_friendly),
                            "serial": hex(cert.serial_number).upper().replace("0X", ""),
                            "valid_from": not_before.strftime("%d.%m.%Y"),
                            "valid_to": not_after.strftime("%d.%m.%Y"),
                            "date": signing_time 
                        })
        except Exception as e:
            print(f"[EYPXmlParser] Binary cert parse hatası: {e}")
        return certs_info

    def _clean_subject(self, subject: str) -> str:
        if not subject: return ""
        match = re.match(r'^(.+?)\s?\[(.+?)\]\s?\[.+?\]$', subject.strip())
        if match:
            return f"{match.group(1).strip()} - {match.group(2).strip()}"
        return subject
