import hashlib
import os
import xml.etree.ElementTree as ET
from typing import Dict
from .models import EYPPackage

class EYPValidator:
    def __init__(self):
        pass

    def validate_hashes(self, package: EYPPackage, extract_path: str) -> bool:
        """
        Validates SHA-512 hashes of all files against paketozeti.xml.
        """
        ozet_path = os.path.join(extract_path, "paketozeti.xml")
        if not os.path.exists(ozet_path):
            package.signature_status = "Missing paketozeti.xml"
            return False

        try:
            tree = ET.parse(ozet_path)
            root = tree.getroot()
            
            # NS handling for paketozeti
            ns_uri = 'http://e-yazisma.gov.tr/schema/2.0'
            
            # Clark notation paths
            dosya_path = f".//{{{ns_uri}}}Dosya"
            yol_path = f"{{{ns_uri}}}Yol"
            ozet_path_tag = f"{{{ns_uri}}}Ozet"
            
            dosya_list = root.findall(dosya_path)
            if not dosya_list:
                package.signature_status = "No files found in summary"
                package.is_valid = False
                return False

            all_valid = True
            
            # Iterate over files in the summary
            for dosya in dosya_list:
                yol_elem = dosya.find(yol_path)
                ozet_elem = dosya.find(ozet_path_tag)
                
                if yol_elem is not None and ozet_elem is not None:
                    rel_path = yol_elem.text
                    expected_hash = ozet_elem.get("deger")
                    
                    full_path = os.path.join(extract_path, rel_path)
                    if not os.path.exists(full_path):
                        all_valid = False
                        continue
                    
                    actual_hash = self._calculate_sha512(full_path)
                    if actual_hash.lower() != expected_hash.lower():
                        all_valid = False
                else:
                    # If we found a Dosya but it's missing Yol or Ozet, it's invalid
                    all_valid = False
            
            package.is_valid = all_valid
            package.signature_status = "Verified" if all_valid else "Hash Mismatch"
            return all_valid

        except Exception as e:
            print(f"Validation error: {e}")
            package.signature_status = "Validation Error"
            return False

    def _calculate_sha512(self, file_path: str) -> str:
        sha512_hash = hashlib.sha512()
        with open(file_path, "rb") as f:
            for byte_block in iter(lambda: f.read(4096), b""):
                sha512_hash.update(byte_block)
        return sha512_hash.hexdigest()
