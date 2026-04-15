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
    ]
    
    def parse_metadata(self, extract_path: str) -> EYPMetadata:
        """
        Üstveri + Nihai üstveri XML dosyalarını okuyup EYPMetadata döndürür.
        
        EYP 2.0 mantığı:
        1. Önce ustveri.xml okunur (ana metadata)
        2. nihai_ustveri.xml varsa, tarih ve sayı oradan güncellenir
           (imza süreçlerinden sonra eklenen nihai bilgi)
        
        Args:
            extract_path: Çıkartılmış paket dizini
            
        Returns:
            Doldurulmuş EYPMetadata nesnesi
        """
        metadata = EYPMetadata()
        
        # 1. ustveri.xml — Ana metadata
        ustveri_path = os.path.join(extract_path, "ustveri.xml")
        if os.path.exists(ustveri_path):
            self._parse_ustveri(ustveri_path, metadata)
        
        # 2. nihai_ustveri.xml — Nihai bilgi (tarih önceliği burada)
        # EYP 2.0: Tarih bilgisi imza süreçlerinden sonra nihai_ustveri.xml'e yazılır
        nihai_path = os.path.join(extract_path, "nihai_ustveri.xml")
        if os.path.exists(nihai_path):
            self._parse_nihai_ustveri(nihai_path, metadata)
        
        return metadata
    
    def _parse_ustveri(self, xml_path: str, metadata: EYPMetadata):
        """ustveri.xml dosyasını parse eder."""
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            
            # ── BelgeId (UUID) ──
            metadata.document_id = self._find_text(root, "BelgeId") or ""
            
            # ── Sayı (Evrak Sayısı) ──
            # EYP 2.0'da <Sayi> tag'i kullanılır, eski sürümlerde <BelgeNo>
            metadata.document_no = (
                self._find_text(root, "Sayi") or 
                self._find_text(root, "BelgeNo") or 
                ""
            )
            
            # ── Konu ──
            metadata.subject = self._find_text(root, "Konu") or ""
            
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
            
            # Fallback: Olusturan yapısı (eski EYP)
            if not gonderici_kurum_ad:
                gonderici_kurum_ad = (
                    self._find_text(root, "Olusturan/Kurum/Adi") or
                    self._find_text(root, "Olusturan/Kurum/Ad")
                )
            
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
            # ALICI (Alıcı Kurum)
            # EYP 2.0: <Alici><Kurum><Ad> ve <DETSISKodu>
            # ══════════════════════════════════════════════
            receiver_parts = []
            
            alici_kurum_ad = (
                self._find_text(root, "Alici/Kurum/Ad") or
                self._find_text(root, "Alici/Kurum/Adi") or
                self._find_text(root, "Alıcı/Kurum/Ad") or
                self._find_text(root, "Alıcı/Kurum/Adi")
            )
            if alici_kurum_ad:
                receiver_parts.append(alici_kurum_ad)
            
            alici_birim = (
                self._find_text(root, "Alici/BirimAdi") or
                self._find_text(root, "Alıcı/BirimAdi")
            )
            if alici_birim:
                receiver_parts.append(alici_birim)
            
            alici_kisi = (
                self._find_text(root, "Alici/Adi") or
                self._find_text(root, "Alıcı/Adi")
            )
            if alici_kisi:
                receiver_parts.append(alici_kisi)
            
            metadata.receiver = " / ".join(receiver_parts) if receiver_parts else ""
            
            # Alıcı DETSİS Kodu
            metadata.receiver_detsis = (
                self._find_text(root, "Alici/Kurum/DETSISKodu") or
                self._find_text(root, "Alıcı/Kurum/DETSISKodu") or
                ""
            )
            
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
            sayi = self._find_text(root, "Sayi") or self._find_text(root, "BelgeNo")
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
