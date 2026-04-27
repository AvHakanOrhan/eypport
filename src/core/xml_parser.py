"""
xml_parser.py — EYP XML Metadata Ayrıştırıcı

ustveri.xml ve nihai_ustveri.xml dosyalarını parse eder.
Namespace-aware XML okuma ile EYP 2.0 şemasını destekler.

EYP 2.0 Standart Tag'leri:
  - <eyp:Gonderici><eyp:Kurum> — Gönderen kurum (DETSİS kodlu)
  - <eyp:Alici><eyp:Kurum> — Alıcı kurum (DETSİS kodlu)
  - <eyp:BelgeId> — UUID formatında belge kimliği
  - <eyp:Sayi> — Evrak sayısı
  - <eyp:Konu> — Evrak konusu
  - <eyp:Tarih> — Oluşturulma tarihi
  - <eyp:Ivedilik> — Acele/Günlü/Normal
"""

import os
import re
import xml.etree.ElementTree as ET
from typing import Optional
from .models import EYPMetadata


class EYPXmlParser:
    """E-Yazışma Paketi XML üstveri ayrıştırıcısı."""
    
    # EYP namespace'leri
    NAMESPACES = [
        'http://e-yazisma.gov.tr/schema/2.0',
        'http://e-yazisma.gov.tr/schema/1.0',
        'urn:dpt:e-yazisma:schema:2.0',
        'urn:dpt:eyazisma:schema:xsd:Ustveri-1',
        'urn:dpt:eyazisma:schema:xsd:Ustveri-2',
        'urn:dpt:eyazisma:schema:xsd:Tipler-1',
        'urn:dpt:eyazisma:schema:xsd:Tipler-2',
        'urn:dpt:eyazisma:schema:xsd:NihaiUstveri-1',
        'urn:dpt:eyazisma:schema:xsd:NihaiUstveri-2',
    ]
    
    def parse_metadata(self, extract_path: str) -> EYPMetadata:
        """
        Üstveri + Nihai üstveri XML dosyalarını okuyup EYPMetadata döndürür.
        
        Esnek Arama Mantığı:
        1. Ustveri/Ustveri.xml veya ustveri.xml (case-insensitive)
        2. nihai_ustveri.xml (case-insensitive)
        """
        metadata = EYPMetadata()
        
        # 1. Ana Üstveri Dosyasını Bul
        # Öncelik sırası: Ustveri/Ustveri.xml -> ustveri.xml -> *(1)_dosyabilgileriV1.xml*
        ustveri_candidates = [
            os.path.join("Ustveri", "Ustveri.xml"),
            "ustveri.xml",
        ]
        
        found_ustveri = self._find_file_case_insensitive(extract_path, ustveri_candidates)
        
        # Eğer spesifik adaylar bulunamazsa, root'ta ustveri içeren herhangi bir xml ara
        if not found_ustveri:
            for f in os.listdir(extract_path):
                if f.lower().endswith(".xml") and "ustveri" in f.lower():
                    found_ustveri = os.path.join(extract_path, f)
                    break

        if found_ustveri and os.path.exists(found_ustveri):
            self._parse_ustveri(found_ustveri, metadata)
        
        # 2. Nihai Üstveri Dosyasını Bul
        nihai_candidates = [
            os.path.join("NihaiUstveri", "NihaiUstveri.xml"),
            "nihai_ustveri.xml"
        ]
        found_nihai = self._find_file_case_insensitive(extract_path, nihai_candidates)
        
        # Fallback: Dizinde 'nihai' ve 'ustveri' geçen herhangi bir xml ara
        if not found_nihai:
            for root, dirs, files in os.walk(extract_path):
                for f in files:
                    if f.lower().endswith(".xml") and "nihai" in f.lower() and "ustveri" in f.lower():
                        found_nihai = os.path.join(root, f)
                        break
                if found_nihai: break

        if found_nihai and os.path.exists(found_nihai):
            self._parse_nihai_ustveri(found_nihai, metadata)
        
        # 3. Ek Detaylarını Bul (dosyaBilgileriV1.xml veya benzeri)
        ek_detay_path = self._find_file_case_insensitive(extract_path, [
            os.path.join("Ekler", "dosyaBilgileriV1.xml"),
            "dosyaBilgileriV1.xml"
        ])
        # Bulunamazsa pakette herhangi bir "dosyabilgileri" içeren xml'i ara
        if not ek_detay_path:
            for rd, _, fls in os.walk(extract_path):
                for f in fls:
                    if f.lower().endswith(".xml") and "dosyabilgileri" in f.lower():
                        ek_detay_path = os.path.join(rd, f)
                        break
                if ek_detay_path:
                    break
        
        if ek_detay_path:
            self._parse_dosya_bilgileri(ek_detay_path, metadata)
        
        return metadata

    def _parse_dosya_bilgileri(self, xml_path: str, metadata: EYPMetadata):
        """dosyaBilgileriV1.xml (veya benzeri) dosyasını parse eder.
        
        <dava> köklü UYAP formatını da destekler:
          - birim/adi       → mahkeme adı
          - dosyabilgileri/dosyano, dosyatur
          - taraflar/taraf  → ad + rol listesi
        """
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            
            root_local = root.tag.split('}')[-1] if '}' in root.tag else root.tag
            
            if root_local.lower() == "dava":
                # ── UYAP Dosya Bilgileri Formatı (<dava> köklü) ──
                birim_adi = self._find_text(root, "birim/adi")
                if birim_adi:
                    metadata.dava_mahkeme = birim_adi
                
                dosya_no = self._find_text(root, "dosyabilgileri/dosyano")
                if dosya_no:
                    metadata.dava_dosya_no = dosya_no
                
                dosya_tur = self._find_text(root, "dosyabilgileri/dosyatur")
                if dosya_tur:
                    metadata.dava_turu = dosya_tur
                
                taraflar = []
                for taraf in root.findall(".//taraf"):
                    ad_elem  = taraf.find("tarafadi")
                    rol_elem = taraf.find("tarafrolu")
                    ad  = ad_elem.text.strip()  if ad_elem  is not None and ad_elem.text  else ""
                    rol = rol_elem.text.strip() if rol_elem is not None and rol_elem.text else ""
                    if ad:
                        taraflar.append((ad, rol))
                metadata.dava_taraflar = taraflar
            else:
                # ── Standart dosyaBilgileriV1.xml formatı ──
                if not metadata.document_no:
                    metadata.document_no = self._find_text(root, "BelgeNo") or ""
                if not metadata.subject:
                    metadata.subject = self._clean_subject(self._find_text(root, "Konu") or "")
                
        except Exception as e:
            print(f"[XMLParser] dosyaBilgileri okuma hatasi: {e}")


    def _find_file_case_insensitive(self, base_path: str, candidates: list[str]) -> Optional[str]:
        """Dizinde büyük/küçük harf duyarsız dosya arar."""
        for rel_path in candidates:
            # Parçalara ayır (klasör yapısı için)
            parts = rel_path.replace("\\", "/").split("/")
            current_dir = base_path
            found_full = True
            
            final_path = base_path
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
    
    def _parse_ustveri(self, xml_path: str, metadata: EYPMetadata):
        """ustveri.xml dosyasını parse eder."""
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            
            # ── Versiyon Tespiti ──
            # Namespace içindeki versiyon bilgisini yakalamaya çalış
            root_tag = root.tag
            if '}' in root_tag:
                ns = root_tag.split('}')[0].strip('{')
                if 'xsd:Ustveri-1' in ns:
                    metadata.version = "1.3"
                elif 'schema/2.0' in ns:
                    metadata.version = "2.0"
                elif 'schema/2.1' in ns:
                    metadata.version = "2.1"
                elif 'schema/1.0' in ns:
                    metadata.version = "1.0"
                else:
                    # Bilinmeyen ama 2.0'a benziyorsa
                    if 'e-yazisma' in ns:
                        metadata.version = "2.x"
            
            # ══ İvedilik (Urgency) Mapping ══════════════
            # EYP 2.0+: ACL (Acele), NRM (Normal)
            # EYP 1.3:  IVD (İvedi), CIV (Çok İvedi)
            raw_urgency = self._find_text(root, "Ivedilik") or "Normal"
            urgency_map = {
                "NRM": "Normal",
                "ACL": "Acele",
                "IVD": "İvedi",
                "İVD": "İvedi",
                "CIV": "Çok İvedi",
                "CİV": "Çok İvedi",
                "GUN": "Günlü",
                "GÜN": "Günlü"
            }
            metadata.urgency = urgency_map.get(raw_urgency.upper(), raw_urgency)

            # ══ Belge Bilgileri ══════════════════════════
            metadata.document_id = self._find_text(root, "BelgeId") or ""
            
            # ── Sayı (Evrak Sayısı) ──
            # EYP 2.0'da <Sayi> tag'i kullanılır, eski sürümlerde <BelgeNo>
            metadata.document_no = (
                self._find_text(root, "Sayi") or 
                self._find_text(root, "BelgeNo") or 
                self._find_text(root, "EvrakNo") or
                ""
            )
            
            # ── Konu ──
            metadata.subject = self._clean_subject(self._find_text(root, "Konu") or "")
            
            # ── İvedilik ──
            metadata.urgency = self._find_text(root, "Ivedilik") or "Normal"
            
            # ── Tarih (nihai_ustveri yoksa buradan alınır) ──
            metadata.date = self._find_text(root, "Tarih") or ""
            
            # ══════════════════════════════════════════════
            # GÖNDERİCİ (Gönderen Kurum)
            # EYP 2.0: <Gonderici><Kurum><Ad> ve <DETSISKodu>
            # Eski:    <Olusturan><Kurum><Adi>
            # ══════════════════════════════════════════════
            sender_parts = []
            
            # EYP 2.0 Gonderici yapısı
            gonderici_kurum_ad = (
                self._find_text(root, "Gonderici/Kurum/Ad") or
                self._find_text(root, "Gonderici/Kurum/Adi") or
                self._find_text(root, "Gönderici/Kurum/Ad") or
                self._find_text(root, "Gönderici/Kurum/Adi")
            )
            
            # Fallback: Olusturan yapısı (eski veya kurumsal EYP)
            if not gonderici_kurum_ad:
                gonderici_kurum_ad = (
                    self._find_text(root, "Olusturan/Kurum/Adi") or
                    self._find_text(root, "Olusturan/Kurum/Ad") or
                    self._find_text(root, "Olusturan/KurumKurulus/Adi") or
                    self._find_text(root, "Olusturan/KurumKurulus/Ad") or
                    # Gerçek Şahıs Gönderen (Örn: Noterlik azilnamesi bazen şahıs odaklı olabilir)
                    self._find_text(root, "Olusturan/GercekSahis/Kisi/IlkAdi") or
                    self._find_text(root, "Olusturan/GerçekŞahıs/Kişi/İlkAdı")
                )
                if "GercekSahis" in str(ET.tostring(root)) or "GerçekŞahıs" in str(ET.tostring(root)):
                     gs_ad = self._find_text(root, "Olusturan/GercekSahis/Kisi/IlkAdi") or self._find_text(root, "Olusturan/GerçekŞahıs/Kişi/İlkAdı")
                     gs_soyad = self._find_text(root, "Olusturan/GercekSahis/Kisi/Soyadi") or self._find_text(root, "Olusturan/GerçekŞahıs/Kişi/Soyadı")
                     if gs_ad and gs_soyad:
                         gonderici_kurum_ad = f"{gs_ad} {gs_soyad}"

            
            if gonderici_kurum_ad:
                sender_parts.append(gonderici_kurum_ad)
            
            # Birim adı
            gonderici_birim = (
                self._find_text(root, "Gonderici/BirimAdi") or
                self._find_text(root, "Gönderici/BirimAdi") or
                self._find_text(root, "Olusturan/BirimAdi")
            )
            if gonderici_birim:
                sender_parts.append(gonderici_birim)
            
            # Kişi adı
            gonderici_kisi = (
                self._find_text(root, "Gonderici/Adi") or
                self._find_text(root, "Gönderici/Adi") or
                self._find_text(root, "Olusturan/Adi")
            )
            if gonderici_kisi:
                soyadi = (
                    self._find_text(root, "Gonderici/Soyadi") or
                    self._find_text(root, "Gönderici/Soyadi") or
                    self._find_text(root, "Olusturan/Soyadi")
                )
                if soyadi:
                    gonderici_kisi += f" {soyadi}"
                sender_parts.append(gonderici_kisi)
            
            metadata.sender = " / ".join(sender_parts) if sender_parts else ""
            
            # Gönderici DETSİS Kodu
            metadata.sender_detsis = (
                self._find_text(root, "Gonderici/Kurum/DETSISKodu") or
                self._find_text(root, "Gönderici/Kurum/DETSISKodu") or
                self._find_text(root, "Olusturan/Kurum/DETSISKodu") or
                ""
            )
            
            # ══════════════════════════════════════════════
            # ALICI ve DAĞITIM LİSTESİ
            # ══════════════════════════════════════════════
            
            # 1. Tekil Alıcı (Alici Tag'i)
            alici_parts = []
            alici_kurum_ad = (
                self._find_text(root, "Alici/Kurum/Ad") or
                self._find_text(root, "Alici/Kurum/Adi") or
                self._find_text(root, "Alıcı/Kurum/Ad") or
                self._find_text(root, "Alıcı/Kurum/Adi") or
                self._find_text(root, "Alici/KurumKurulus/Ad") or
                self._find_text(root, "Alici/KurumKurulus/Adi") or
                self._find_text(root, "Alıcı/KurumKurulus/Ad") or
                self._find_text(root, "Alıcı/KurumKurulus/Adi") or
                self._find_text(root, "Alici/TuzelSahis/Adi") or
                self._find_text(root, "Alıcı/TuzelSahis/Adi")
            )
            if alici_kurum_ad:
                alici_parts.append(alici_kurum_ad)
            
            alici_birim = self._find_text(root, "Alici/BirimAdi") or self._find_text(root, "Alıcı/BirimAdi")
            if alici_birim:
                alici_parts.append(alici_birim)
                
            alici_kisi = self._find_text(root, "Alici/Adi") or self._find_text(root, "Alıcı/Adi")
            if alici_kisi:
                al_soyadi = self._find_text(root, "Alici/Soyadi") or self._find_text(root, "Alıcı/Soyadi")
                if al_soyadi: alici_kisi += f" {al_soyadi}"
            metadata.receiver = " / ".join(alici_parts) if alici_parts else ""
            
            # DETSİS + Birim Kodu Aggregation
            kkk = (
                self._find_text(root, "Alici/Kurum/DETSISKodu") or 
                self._find_text(root, "Alıcı/Kurum/DETSISKodu") or 
                self._find_text(root, "Alici/KurumKurulus/KKK") or
                self._find_text(root, "Alıcı/KurumKurulus/KKK") or ""
            )
            birim_kkk = (
                self._find_text(root, "Alici/KurumKurulus/BirimKKK") or 
                self._find_text(root, "Alıcı/KurumKurulus/BirimKKK") or ""
            )
            
            if kkk and birim_kkk and kkk != birim_kkk:
                metadata.receiver_detsis = f"{kkk} / {birim_kkk}"
            else:
                metadata.receiver_detsis = kkk or ""

            # 2. Dağıtım Listesi (DagitimListesi Tag'i - Çoklu Alıcı)
            try:
                # DagitimListesi içindeki tüm Dagitim düğümlerini bul
                # Namespace-independent arama için iter() kullanabiliriz
                dagitim_list = []
                
                # Tüm bilinen namespace'ler için Dagitim düğümlerini topla
                for ns in self.NAMESPACES:
                    for dagitim_node in root.findall(f".//{{{ns}}}Dagitim"):
                        # Bu düğümden isim çıkar
                        parts = []
                        # Kurum / Kuruluş / Tüzel Şahıs
                        # Namespace karmaşasını aşmak için local-name bazlı arama yapalım
                        ad = (
                            self._find_text(dagitim_node, "Kurum/Ad") or 
                            self._find_text(dagitim_node, "Kurum/Adi") or
                            self._find_text(dagitim_node, "KurumKurulus/Ad") or 
                            self._find_text(dagitim_node, "KurumKurulus/Adi") or
                            self._find_text(dagitim_node, "TuzelSahis/Adi") or
                            self._find_text(dagitim_node, "TüzelŞahıs/Adi")
                        )
                        
                        # Eğer yukarıdaki spesifik yollar bulamazsa, düğümün altındaki herhangi bir Ad/Adi etiketini al
                        if not ad:
                            # {*} tag'i lxml'de veya bazi ET sürümlerinde çalışır, 
                            # alternatif olarak tüm çocukları gezelim
                            for child in dagitim_node.iter():
                                local_name = child.tag.split('}')[-1] if '}' in child.tag else child.tag
                                if local_name in ['Ad', 'Adi'] and child.text:
                                    ad = child.text.strip()
                                    break
                                    
                        if ad: parts.append(ad)
                        
                        # Birim
                        birim = self._find_text(dagitim_node, "BirimAdi")
                        if birim: parts.append(birim)
                        
                        # Gerçek Şahıs
                        gs_ad = self._find_text(dagitim_node, "GercekSahis/Kisi/IlkAdi") or self._find_text(dagitim_node, "GerçekŞahıs/Kişi/İlkAdı")
                        gs_soyad = self._find_text(dagitim_node, "GercekSahis/Kisi/Soyadi") or self._find_text(dagitim_node, "GerçekŞahıs/Kişi/Soyadı")
                        if gs_ad:
                            name = f"{gs_ad} {gs_soyad}" if gs_soyad else gs_ad
                            parts.append(name)
                        
                        # Eğer bir şey bulduysak ekle (DETSIS + Birim Kodu da ekleyelim)
                        kkk = self._find_text(dagitim_node, "Kurum/DETSISKodu") or self._find_text(dagitim_node, "KurumKurulus/KKK")
                        birim_kkk = self._find_text(dagitim_node, "KurumKurulus/BirimKKK")
                        
                        full_name = " / ".join(parts)
                        detsis_info = ""
                        if kkk:
                            if birim_kkk and kkk != birim_kkk:
                                detsis_info = f"{kkk} / {birim_kkk}"
                            else:
                                detsis_info = kkk
                        
                        if detsis_info:
                            full_name += f" ({detsis_info})"
                            
                        if full_name and full_name not in dagitim_list:
                            dagitim_list.append(full_name)
                
                # Eğer DagitimListesi boşsa (veya namespace bulamadıysa) direkt tag arama yapalım
                if not dagitim_list:
                    for node in root.iter():
                        local_name = node.tag.split('}')[-1] if '}' in node.tag else node.tag
                        if local_name == "Dagitim":
                            # ... (aynı mantık ama XPath yerine manuel çocuk arama gerekebilir)
                            # Şimdilik namespace yeterli olmalı
                            pass
                
                metadata.receivers = dagitim_list
                
                # Eğer tekil alıcı boşsa dağıtım listesinin ilki olsun
                if not metadata.receiver and dagitim_list:
                    metadata.receiver = dagitim_list[0]
                    
            except Exception as e:
                print(f"[XMLParser] DagitimListesi parse hatasi: {e}")
            
            # ══════════════════════════════════════════════
            # İMZALAYAN
            # ══════════════════════════════════════════════
            metadata.signer_name = (
                self._find_text(root, "Imzalayan/Adi") or
                self._find_text(root, "İmzalayan/Adi") or
                ""
            )
            metadata.signer_title = (
                self._find_text(root, "Imzalayan/Unvan") or
                self._find_text(root, "İmzalayan/Unvan") or
                ""
            )
            
            # ── KEP Adresi ──
            metadata.kep_address = self._find_text(root, "KEPAdresi") or ""
            
        except Exception as e:
            print(f"[XMLParser] ustveri.xml okuma hatasi: {e}")
    
    def _parse_nihai_ustveri(self, xml_path: str, metadata: EYPMetadata):
        """
        nihai_ustveri.xml dosyasını parse eder.
        
        EYP 2.0 Farkı: Tarih bilgisi imza süreçlerinden sonra 
        nihai_ustveri.xml'e yazılır, bu yüzden en güncel tarih burada.
        """
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            
            # Nihai tarih (öncelikli — varsa ustveri.xml'deki tarihi geçersiz kılar)
            tarih = self._find_text(root, "Tarih")
            if tarih:
                metadata.date = tarih
            
            # Nihai sayı
            sayi = self._find_text(root, "Sayi") or self._find_text(root, "BelgeNo") or self._find_text(root, "EvrakNo")
            if sayi:
                metadata.document_no = sayi
                
        except Exception as e:
            print(f"[XMLParser] nihai_ustveri.xml okuma hatasi: {e}")
    
    def _find_text(self, root: ET.Element, tag_path: str) -> Optional[str]:
        """
        XML ağacında metin arar — namespace-aware.
        
        3 aşamalı arama stratejisi:
        1. Literal (namespace'siz) arama
        2. Bilinen namespace'lerle Clark notation arama
        3. Recursive tag ismi eşleştirme (son çare)
        """
        segments = tag_path.split('/')
        
        # 1. Doğrudan arama (namespace'siz)
        xpath = ".//" + "/".join(segments)
        elem = root.find(xpath)
        if elem is not None and elem.text:
            return elem.text.strip()
        
        # 2. Namespace ile arama
        for ns_uri in self.NAMESPACES:
            ns_segments = []
            for part in segments:
                ns_segments.append(f"{{{ns_uri}}}{part}")
            
            xpath = ".//" + "/".join(ns_segments)
            elem = root.find(xpath)
            if elem is not None and elem.text:
                return elem.text.strip()
        
        # 3. Recursive tag arama (yalnızca tek segment için)
        if len(segments) == 1:
            target_tag = segments[0]
            for elem in root.iter():
                local_name = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
                if local_name == target_tag and elem.text and elem.text.strip():
                    return elem.text.strip()
        
        return None

    def _clean_subject(self, subject: str) -> str:
        """
        Konu satırındaki gereksiz tekrarları temizler.
        Örn: 'Mahkeme [2026/102] [Mahkeme-ID-...] ' -> 'Mahkeme - 2026/102'
        """
        if not subject:
            return ""
            
        # Pattern: İsim [Yıl/Sayı] [UzunID]
        # Örn: Trabzon 3. İş Mahkemesi [2026/102] [Trabzon 3. İş Mahkemesi-5002638943532-0-2026/102]
        match = re.match(r'^(.+?)\s?\[(.+?)\]\s?\[.+?\]$', subject.strip())
        if match:
            name = match.group(1).strip()
            number = match.group(2).strip()
            return f"{name} - {number}"
            
        return subject
