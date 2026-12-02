import os
import re
import xml.etree.ElementTree as ET
from typing import Optional, List
try:
    from asn1crypto import cms
except ImportError:
    cms = None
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
    
    def parse_metadata(self, extract_path: str, metadata: Optional[EYPMetadata] = None) -> EYPMetadata:
        """EYP paketi içindeki tüm metadata dosyalarını bulur ve parse eder."""
        if metadata is None:
            metadata = EYPMetadata()
        
        # 0. İlişkileri Oku (_rels/.rels) - EYP 2.0 Standardı
        rels = self._parse_relationships(extract_path)
        if rels:
            metadata.rels.update(rels)
        
        # 0.1 Core Metadata (docProps/core.xml)
        core_rel_type = "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties"
        core_path = None
        if core_rel_type in rels:
            core_path = self._resolve_safe_path(extract_path, rels[core_rel_type])
        
        if not core_path or not os.path.exists(core_path):
             core_path = self._find_file_case_insensitive(extract_path, [
                os.path.join("docProps", "core.xml"),
                "core.xml"
            ])
        
        if core_path:
            self._parse_core_xml(core_path, metadata)
        else:
            # 0.2 OPC Core Properties Taraması (.psmdcp dosyaları)
            ps_dir = os.path.join(extract_path, "package", "services", "metadata", "core-properties")
            if os.path.isdir(ps_dir):
                for f in os.listdir(ps_dir):
                    if f.lower().endswith(".psmdcp"):
                        self._parse_core_xml(os.path.join(ps_dir, f), metadata)
                        break

        # 1. Ana Üstveri Dosyasını Bul
        ustveri_rel = "http://eyazisma.dpt/iliskiler/ustveri"
        found_ustveri = None
        if ustveri_rel in rels:
            found_ustveri = self._resolve_safe_path(extract_path, rels[ustveri_rel])
            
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
            found_nihai = self._resolve_safe_path(extract_path, rels[nihai_rel])
            
        if not found_nihai or not os.path.exists(found_nihai):
            found_nihai = self._find_file_case_insensitive(extract_path, [
                os.path.join("NihaiUstveri", "NihaiUstveri.xml"),
                "nihai_ustveri.xml",
                "nihaiustveri.xml",
                os.path.join("Ustveri", "NihaiUstveri.xml")
            ])

        if found_nihai and os.path.exists(found_nihai):
            self._parse_nihai_ustveri(found_nihai, metadata)
        
        # 3. İmzalar ve Sertifikalar (Binary IMZ dosyalarından)
        # Paraflar
        paraf_imz_rel = "http://eyazisma.dpt/iliskiler/parafimzacades"
        if paraf_imz_rel in rels:
            p_imz_path = self._resolve_safe_path(extract_path, rels[paraf_imz_rel])
            if p_imz_path and os.path.exists(p_imz_path):
                metadata.paraf_certs = self._parse_imz_file(p_imz_path)
        
        # İmzalar
        imza_imz_rel = "http://eyazisma.dpt/iliskiler/imzacades"
        if imza_imz_rel in rels:
            i_imz_path = self._resolve_safe_path(extract_path, rels[imza_imz_rel])
            if i_imz_path and os.path.exists(i_imz_path):
                metadata.signer_certs = self._parse_imz_file(i_imz_path)
        
        # Mühür
        muhur_imz_rel = "http://eyazisma.dpt/iliskiler/muhurcades"
        if muhur_imz_rel in rels:
            m_imz_path = self._resolve_safe_path(extract_path, rels[muhur_imz_rel])
            if m_imz_path and os.path.exists(m_imz_path):
                metadata.sealer_certs = self._parse_imz_file(m_imz_path)
        
        # 4. İmza Bilgilerini Bul (XML)
        belge_imza_rel = "http://eyazisma.dpt/iliskiler/belgeimza"
        if belge_imza_rel in rels:
            b_imza_path = self._resolve_safe_path(extract_path, rels[belge_imza_rel])
            if b_imza_path and os.path.exists(b_imza_path):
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
            ozet_path = self._resolve_safe_path(extract_path, rels[ozet_rel])
            
        if not ozet_path or not os.path.exists(ozet_path):
            ozet_path = self._find_file_case_insensitive(extract_path, [
                os.path.join("NihaiOzet", "NihaiOzet.xml"),
                "NihaiOzet.xml"
            ])
        if ozet_path:
            self._parse_nihai_ozet(ozet_path, metadata)
            
        return metadata

    @staticmethod
    def _resolve_safe_path(extract_path: str, target_rel: str) -> Optional[str]:
        """Hedef yolun extract_path sınırları içinde kaldığını doğrular (Path Traversal / UNC koruması)."""
        if not target_rel:
            return None
        cleaned = target_rel.strip()
        if not cleaned or cleaned.startswith("\\\\") or cleaned.startswith("//"):
            return None
        first_seg = cleaned.split("/")[0].split("\\")[0]
        if ":" in first_seg:
            return None
        rel_norm = cleaned.lstrip("/").replace("/", os.sep).replace("\\", os.sep)
        base_real = os.path.realpath(extract_path)
        candidate = os.path.realpath(os.path.join(base_real, rel_norm))
        if candidate == base_real or candidate.startswith(base_real + os.sep):
            return candidate
        return None

    def _parse_relationships(self, extract_path: str, rels_file: str = None, visited: Optional[set[str]] = None) -> dict:
        """_rels/.rels ve alt ilişkileri döngü ve yol geçişi korumasıyla parse eder."""
        rels = {}
        is_root_rel = False
        if rels_file is None:
            rels_file = os.path.join(extract_path, "_rels", ".rels")
            is_root_rel = True

        if visited is None:
            visited = set()

        if not os.path.exists(rels_file):
            return rels

        rels_real = os.path.realpath(rels_file)
        extract_real = os.path.realpath(extract_path)
        if not rels_real.startswith(extract_real + os.sep):
            return rels
        if rels_real in visited:
            return rels
        visited.add(rels_real)

        try:
            if is_root_rel:
                base_dir = extract_real
            else:
                base_dir = os.path.dirname(os.path.dirname(rels_real))

            tree = ET.parse(rels_real)
            root = tree.getroot()
            for rel in root.findall(".//{*}Relationship"):
                r_type = rel.get("Type")
                target = rel.get("Target")
                target_mode = (rel.get("TargetMode") or "").strip().lower()
                if not r_type or not target or target_mode == "external":
                    continue
                target_clean = target.strip()
                if target_clean.startswith(("http://", "https://", "file:", "\\\\", "//")):
                    continue

                if target_clean.startswith("/"):
                    candidate = os.path.join(extract_real, target_clean.lstrip("/").replace("/", os.sep))
                else:
                    candidate = os.path.join(base_dir, target_clean.replace("/", os.sep))

                full_target = os.path.realpath(candidate)
                if not full_target.startswith(extract_real + os.sep):
                    continue

                rel_target = os.path.relpath(full_target, extract_real)
                rels[r_type] = rel_target

                if rel_target.lower().endswith(".xml") and os.path.isfile(full_target):
                    xml_dir = os.path.dirname(full_target)
                    xml_name = os.path.basename(full_target)
                    sub_rels_path = os.path.join(xml_dir, "_rels", f"{xml_name}.rels")
                    if os.path.exists(sub_rels_path):
                        sub_rels = self._parse_relationships(extract_real, sub_rels_path, visited)
                        rels.update(sub_rels)
        except Exception:
            pass
        return rels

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
            
            # Dublin Core & OPC Tags
            # created -> date, identifier -> doc_id, creator -> sender, subject -> subject
            # category -> category, contentType -> content_type, version -> version, revision -> revision
            tags_map = {
                "created": "date",
                "identifier": "document_id",
                "creator": "sender",
                "subject": "subject",
                "category": "category",
                "contentType": "content_type",
                "version": "version",
                "revision": "revision"
            }
            
            for xml_tag, meta_field in tags_map.items():
                val = self._find_text(root, xml_tag)
                if val:
                    # Mevcut değer boşsa veya "Belirtilmedi" ise ata
                    current_val = getattr(metadata, meta_field, "")
                    if not current_val or current_val == "Belirtilmedi":
                        setattr(metadata, meta_field, val)
        except Exception:
            pass

    def _parse_paraf_ozeti(self, xml_path: str, metadata: EYPMetadata):
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            paraphers = []
            for paraf_node in root.findall(".//{*}Paraf"):
                p_info = {}
                ad = (
                    self._find_text(paraf_node, "Parafci/Kisi/IlkAdi")
                    or self._find_text(paraf_node, "Parafçı/Kişi/İlkAdı")
                    or self._find_text(paraf_node, "IlkAdi")
                    or self._find_text(paraf_node, "İlkAdı")
                    or ""
                )
                soyad = (
                    self._find_text(paraf_node, "Parafci/Kisi/Soyadi")
                    or self._find_text(paraf_node, "Parafçı/Kişi/Soyadı")
                    or self._find_text(paraf_node, "Soyadi")
                    or self._find_text(paraf_node, "Soyadı")
                    or ""
                )
                ikinci_ad = (
                    self._find_text(paraf_node, "Parafci/Kisi/IkinciAdi")
                    or self._find_text(paraf_node, "Parafçı/Kişi/İkinciAdı")
                    or ""
                )
                if ad:
                    full_name = ad
                    if ikinci_ad:
                        full_name += f" {ikinci_ad}"
                    if soyad and soyad != "-":
                        full_name += f" {soyad}"
                    p_info["name"] = full_name
                p_info["title"] = (
                    self._find_text(paraf_node, "Parafci/Kisi/Unvan")
                    or self._find_text(paraf_node, "Parafci/Kisi/Makam")
                    or self._find_text(paraf_node, "Unvan")
                    or ""
                )
                p_info["tckn"] = self._find_text(paraf_node, "Parafci/TCKN") or self._find_text(paraf_node, "TCKN") or ""
                p_info["date"] = self._find_text(paraf_node, "Zaman") or self._find_text(paraf_node, "Tarih") or ""
                if p_info.get("name"):
                    paraphers.append(p_info)
            metadata.paraphers = paraphers
        except Exception:
            pass

    def _parse_ustveri(self, xml_path: str, metadata: EYPMetadata):
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            
            # 1. Genel Bilgiler
            metadata.document_id = self._find_text(root, "BelgeId") or metadata.document_id
            metadata.date = self._find_text(root, "Tarih") or metadata.date
            metadata.subject = self._find_text(root, "Konu") or metadata.subject or ""
            metadata.urgency = self._find_text(root, "Ivedilik") or metadata.urgency or "Normal"
            sec_val = self._find_text(root, "GuvenlikKodu") or self._find_text(root, "GüvenlikKodu")
            if sec_val:
                metadata.security_category = sec_val
            elif not metadata.security_category:
                metadata.security_category = "YOK"
            
            # 2. Gönderen / Olusturan Kurum
            olusturan = root.find(".//{*}Olusturan")
            if olusturan is not None:
                sender = (
                    self._find_text(olusturan, "Adi") or 
                    self._find_text(olusturan, "KurumKurulus/Adi") or
                    self._find_text(olusturan, "Kurum/Adi")
                )
                if sender:
                    metadata.sender = sender
                    metadata.sealer_name = sender
                
                metadata.kep_address = self._find_text(olusturan, "KepAdresi") or metadata.kep_address
                metadata.sender_detsis = (
                    self._find_text(olusturan, "KKK")
                    or self._find_text(olusturan, "KurumKurulus/KKK")
                    or metadata.sender_detsis
                )

            # 3. Alıcı (DagitimListesi)
            receivers = []
            for dagitim_node in root.findall(".//{*}Dagitim"):
                ad = self._find_text(dagitim_node, "IlkAdi") or self._find_text(dagitim_node, "İlkAdı") or self._find_text(dagitim_node, "GercekSahis/Kisi/IlkAdi")
                soyad = self._find_text(dagitim_node, "Soyadi") or self._find_text(dagitim_node, "Soyadı") or self._find_text(dagitim_node, "GercekSahis/Kisi/Soyadi")
                ikinci_ad = self._find_text(dagitim_node, "IkinciAdi") or self._find_text(dagitim_node, "İkinciAdı") or self._find_text(dagitim_node, "GercekSahis/Kisi/IkinciAdi") or ""
                
                if ad:
                    full_name = ad
                    if ikinci_ad: full_name += f" {ikinci_ad}"
                    if soyad and soyad != "-": full_name += f" {soyad}"
                    r_name = full_name
                else:
                    r_name = self._find_text(dagitim_node, "Adi") or \
                             self._find_text(dagitim_node, "KurumKurulus/Adi") or \
                             self._find_text(dagitim_node, "Kurum/Adi") or \
                             self._find_text(dagitim_node, "TuzelSahis/Adi")
                
                if r_name and r_name not in receivers:
                    receivers.append(r_name)
            
            if receivers:
                metadata.receiver = receivers[0]
                metadata.receivers = receivers
                
                # İlk alıcının ek bilgilerini (varsa) sakla
                first_node = root.find(".//{*}Dagitim")
                if first_node is not None:
                    metadata.receiver_tckn = self._find_text(first_node, "TCKN") or metadata.receiver_tckn
                    metadata.receiver_address = self._find_text(first_node, "Adres") or metadata.receiver_address

            # 4. İlgiler
            interests = []
            for ilgi_node in root.findall(".//{*}Ilgi"):
                id_val = ""
                id_elem = ilgi_node.find(".//{*}Id")
                if id_elem is not None:
                    id_val = id_elem.get("Value") or ""
                
                interests.append({
                    "date": self._find_text(ilgi_node, "Tarih") or "",
                    "no": self._find_text(ilgi_node, "BelgeNo") or "",
                    "label": self._find_text(ilgi_node, "Ad") or "",
                    "id": id_val
                })
            if interests:
                metadata.interests = interests

            # 5. SDP ve Doğrulama
            metadata.sdp_code = self._find_text(root, "AnaSdp/Kod") or self._find_text(root, "Kod") or metadata.sdp_code
            metadata.sdp_name = self._find_text(root, "AnaSdp/Ad") or self._find_text(root, "AnaSdp/Adi") or metadata.sdp_name
            metadata.verification_url = (
                self._find_text(root, "DogrulamaAdresi")
                or self._find_text(root, "DoğrulamaAdresi")
                or metadata.verification_url
            )
            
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
                        self._find_text(node, "Soyad") or ""
                    )
                    ikinci_ad = (
                        self._find_text(node, "IkinciAdi") or 
                        self._find_text(node, "İkinciAdı") or 
                        self._find_text(node, "Kisi/IkinciAdi") or 
                        self._find_text(node, "Kişi/İkinciAdı") or ""
                    )
                    if ad:
                        full_name = ad
                        if ikinci_ad: full_name += f" {ikinci_ad}"
                        if soyad and soyad != "-": full_name += f" {soyad}"
                        metadata.preparer_name = full_name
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
            
            # Tüm Imza düğümlerini ara (EYP 2.0 hiyerarşisi: BelgeImzalar/Imza veya Imzalayan)
            imza_nodes = (
                root.findall(".//{*}Imza")
                or root.findall(".//{*}Imzalayan")
                or root.findall(".//{*}BelgeImza")
            )

            for imza_node in imza_nodes:
                ad = (
                    self._find_text(imza_node, "IlkAdi") or 
                    self._find_text(imza_node, "İlkAdı") or 
                    self._find_text(imza_node, "Kisi/IlkAdi") or 
                    self._find_text(imza_node, "Imzalayan/IlkAdi") or
                    self._find_text(imza_node, "Imzalayan/Kisi/IlkAdi") or
                    self._find_text(imza_node, "Ad") or
                    self._find_text(imza_node, "Adı")
                )
                soyad = (
                    self._find_text(imza_node, "Soyadi") or 
                    self._find_text(imza_node, "Soyadı") or 
                    self._find_text(imza_node, "Kisi/Soyadi") or 
                    self._find_text(imza_node, "Imzalayan/Soyadi") or
                    self._find_text(imza_node, "Imzalayan/Kisi/Soyadi") or
                    self._find_text(imza_node, "Soyad")
                )
                ikinci_ad = (
                    self._find_text(imza_node, "IkinciAdi") or 
                    self._find_text(imza_node, "İkinciAdı") or 
                    self._find_text(imza_node, "Kisi/IkinciAdi") or 
                    self._find_text(imza_node, "Imzalayan/IkinciAdi") or
                    self._find_text(imza_node, "Imzalayan/Kisi/IkinciAdi") or ""
                )
                if ad:
                    full_name = ad
                    if ikinci_ad: full_name += f" {ikinci_ad}"
                    if soyad and soyad != "-": full_name += f" {soyad}"
                    
                    if not metadata.signer_name or metadata.signer_name == "Belirtilmedi":
                        metadata.signer_name = full_name
                        metadata.signer_tckn = self._find_text(imza_node, "TCKN") or self._find_text(imza_node, "Kisi/TCKN") or ""
                        metadata.signer_title = (
                            self._find_text(imza_node, "Unvan") or 
                            self._find_text(imza_node, "Kisi/Unvan") or
                            self._find_text(imza_node, "Makam") or 
                            self._find_text(imza_node, "Gorev") or 
                            self._find_text(imza_node, "Görevi") or ""
                        )
                        break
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
                ikinci_ad = (
                    self._find_text(imza_node, "Imzalayan/Kisi/IkinciAdi") or 
                    self._find_text(imza_node, "IkinciAdi") or 
                    self._find_text(imza_node, "İmzalayan/Kişi/İkinciAdı") or ""
                )
                if ad:
                    full_name = ad
                    if ikinci_ad: full_name += f" {ikinci_ad}"
                    if soyad and soyad != "-": full_name += f" {soyad}"
                    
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
        """XML ağacında metin arar — Namespace bağımsız, çok parçalı yollarda hiyerarşiyi korur."""
        if root is None or not tag_path:
            return None
        segments = [s for s in tag_path.split('/') if s]
        if not segments:
            return None

        def _local(tag: str) -> str:
            return tag.split('}')[-1] if '}' in tag else tag

        def _search_recursive(curr_elem: ET.Element, seg_idx: int) -> Optional[str]:
            if seg_idx >= len(segments):
                return curr_elem.text.strip() if curr_elem.text and curr_elem.text.strip() else None
            target = segments[seg_idx]
            for child in curr_elem:
                if _local(child.tag) == target:
                    res = _search_recursive(child, seg_idx + 1)
                    if res is not None:
                        return res
            return None

        # 1. Doğrudan root altından eşleştir
        res = _search_recursive(root, 0)
        if res:
            return res

        # 2. Çok parçalı yol (örn. "AnaSdp/Kod"): ağaçta herhangi bir <AnaSdp> altında <Kod> ara,
        # ama ilgisiz başka bir daldaki <Kod> etiketine asla düşme.
        if len(segments) > 1:
            first_seg = segments[0]
            for elem in root.iter():
                if _local(elem.tag) == first_seg:
                    res = _search_recursive(elem, 1)
                    if res:
                        return res
            return None

        # 3. Tek parçalı etiket adı: tüm alt düğümlerde ara
        target_tag = segments[0]
        for elem in root.iter():
            if _local(elem.tag) == target_tag and elem.text and elem.text.strip():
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
        global cms
        if not data: return []
        
        # Eğer başta yüklenemediyse (runtime'da yüklendiyse) tekrar dene
        if cms is None:
            try:
                from asn1crypto import cms as cms_mod
                cms = cms_mod
            except ImportError:
                return []
                
        certs_info = []
        try:
            # CMS ContentInfo olarak parse et
            content_info = cms.ContentInfo.load(data)
            if content_info['content_type'].native != 'signed_data':
                return certs_info
            signed_data = content_info['content']
            
            # Tüm sertifikaları (issuer DER, serial_int) ve SKI anahtarlarıyla eşle
            cert_map = {}
            ski_map = {}
            if 'certificates' in signed_data and signed_data['certificates']:
                for cert_choice in signed_data['certificates']:
                    if getattr(cert_choice, 'name', None) != 'certificate':
                        continue
                    c = cert_choice.chosen
                    serial_int = int(c.serial_number)
                    issuer_der = c.issuer.dump()
                    cert_map[(issuer_der, serial_int)] = c
                    try:
                        if c.key_identifier:
                            ski_map[c.key_identifier] = c
                    except Exception:
                        pass
            
            # Sadece gerçek imzalayanları (SignerInfo) kesin eşleşmeyle işle
            if 'signer_infos' in signed_data and signed_data['signer_infos']:
                for signer_info in signed_data['signer_infos']:
                    sid = signer_info['sid']
                    target_cert = None
                    
                    if sid.name == 'issuer_and_serial_number':
                        raw_serial = sid.chosen['serial_number']
                        serial_val = int(raw_serial.native if hasattr(raw_serial, 'native') else raw_serial)
                        issuer_der = sid.chosen['issuer'].dump()
                        target_cert = cert_map.get((issuer_der, serial_val))
                    elif sid.name == 'subject_key_identifier':
                        raw_ski = sid.chosen
                        ski_val = raw_ski.native if hasattr(raw_ski, 'native') else bytes(raw_ski)
                        target_cert = ski_map.get(ski_val)
                    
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
                        
                        # İmza Zamanını Çek (SigningTime attribute varsa — yerel saat dilimine çevir)
                        signing_time = ""
                        try:
                            if 'signed_attrs' in signer_info:
                                for attr in signer_info['signed_attrs']:
                                    if attr['type'].native == 'signing_time':
                                        dt = attr['values'][0].native
                                        if getattr(dt, "tzinfo", None) is not None:
                                            dt = dt.astimezone()
                                        signing_time = dt.strftime("%d.%m.%Y %H:%M:%S")
                                        break
                        except Exception:
                            pass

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
