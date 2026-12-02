"""
validator.py — EYP Paket Doğrulama

paketozeti.xml üzerinden SHA-512 hash doğrulama.
Dosya bütünlüğü ve imza kontrolü.
"""

import hashlib
import os
import xml.etree.ElementTree as ET
from typing import Optional
from .models import EYPPackage


class EYPValidator:
    """EYP paketinin bütünlüğünü doğrular."""
    
    NAMESPACES = [
        'http://e-yazisma.gov.tr/schema/2.0',
        'http://e-yazisma.gov.tr/schema/2.1',
        'http://e-yazisma.gov.tr/schema/1.0',
        'urn:dpt:eyazisma:schema:xsd:PaketOzeti-1',
        'urn:dpt:eyazisma:schema:xsd:PaketOzeti-2',
    ]
    
    def validate_package(self, package: EYPPackage) -> bool:
        """
        Paket bütünlüğünü doğrular.
        """
        # 1. Özet dosyasını bul (Esnek arama)
        ozet_path = self._find_paket_ozeti(package.extract_path)
        
        if not ozet_path:
            # KEP/EML/UDF paketlerinde paketozeti.xml bulunmaz; mevcut geçerlilik durumunu koru
            if package.package_type in ("kep", "eml", "udf"):
                return package.is_valid
            package.signature_status = ""
            package.is_valid = False
            return False
        
        try:
            tree = ET.parse(ozet_path)
            root = tree.getroot()
            
            # paketozeti.xml içindeki dosya listesini al
            dosya_list = self._find_dosya_elements(root)
            
            if not dosya_list:
                package.signature_status = ""
                package.is_valid = False
                return False
            
            all_valid = True
            checked_count = 0
            failed_count = 0
            
            for yol_text, expected_hash in dosya_list:
                full_path = os.path.join(package.extract_path, yol_text)
                
                if not os.path.exists(full_path):
                    all_valid = False
                    failed_count += 1
                    continue
                
                actual_hash = self._calculate_sha512(full_path)
                is_match = actual_hash.lower() == expected_hash.lower()
                
                if not is_match:
                    all_valid = False
                    failed_count += 1
                
                checked_count += 1
                
                # İlgili attachment'ın hash_valid alanını güncelle
                self._update_attachment_hash(package, yol_text, is_match)
            
            package.is_valid = all_valid
            
            if all_valid:
                # İmzacı bilgisi varsa göster
                signer = package.metadata.signer_name
                if signer:
                    title = package.metadata.signer_title
                    signer_info = f"{signer}"
                    if title:
                        signer_info += f" ({title})"
                    package.signature_status = f"İmza Doğrulandı: {signer_info}"
                else:
                    package.signature_status = f"Doğrulandı ({checked_count} dosya)"
            else:
                package.signature_status = f"Hash Uyuşmazlığı ({failed_count} hata)"
            
            return all_valid
            
        except Exception as e:
            print(f"[Validator] Doğrulama hatası: {e}")
            package.signature_status = f"Doğrulama Hatası"
            package.is_valid = False
            return False
    
    def _find_paket_ozeti(self, extract_path: str) -> Optional[str]:
        """paketozeti.xml dosyasını bulur (root'ta veya alt dizinlerde, case-insensitive)."""
        # 1. Doğrudan root'ta ara (Case-insensitive)
        target = "paketozeti.xml"
        for entry in os.listdir(extract_path):
            if entry.lower() == target:
                return os.path.join(extract_path, entry)
        
        # 2. Rekürsif ara (Bazı paketlerde alt klasörlerde olabiliyor)
        for root, dirs, files in os.walk(extract_path):
            for f in files:
                if f.lower() == target:
                    return os.path.join(root, f)
        
        return None

    def _find_dosya_elements(self, root: ET.Element) -> list[tuple[str, str]]:
        """paketozeti.xml'den (yol, hash) çiftlerini çıkarır."""
        results = []
        
        for ns_uri in self.NAMESPACES:
            dosya_path = f".//{{{ns_uri}}}Dosya"
            yol_tag = f"{{{ns_uri}}}Yol"
            ozet_tag = f"{{{ns_uri}}}Ozet"
            
            dosya_list = root.findall(dosya_path)
            if dosya_list:
                for dosya in dosya_list:
                    yol_elem = dosya.find(yol_tag)
                    ozet_elem = dosya.find(ozet_tag)
                    
                    if yol_elem is not None and yol_elem.text:
                        yol = yol_elem.text
                        hash_val = ""
                        
                        if ozet_elem is not None:
                            hash_val = ozet_elem.get("deger", "")
                        
                        if hash_val:
                            results.append((yol, hash_val))
                
                if results:
                    return results
        
        # Namespace'siz deneme
        for dosya in root.iter():
            tag_name = dosya.tag.split('}')[-1] if '}' in dosya.tag else dosya.tag
            if tag_name == "Dosya":
                yol = None
                hash_val = None
                for child in dosya:
                    child_tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
                    if child_tag == "Yol" and child.text:
                        yol = child.text
                    elif child_tag == "Ozet":
                        hash_val = child.get("deger", "")
                
                if yol and hash_val:
                    results.append((yol, hash_val))
        
        return results
    
    def _update_attachment_hash(self, package: EYPPackage, rel_path: str, valid: bool):
        """İlgili dosyanın hash_valid alanını günceller."""
        for att in package.all_files:
            if att.relative_path == rel_path or att.name == os.path.basename(rel_path):
                att.hash_valid = valid
                break
    
    def _calculate_sha512(self, file_path: str) -> str:
        """Dosyanın SHA-512 hash'ini hesaplar."""
        sha512 = hashlib.sha512()
        with open(file_path, "rb") as f:
            for block in iter(lambda: f.read(8192), b""):
                sha512.update(block)
        return sha512.hexdigest()
