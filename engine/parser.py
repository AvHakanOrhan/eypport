import zipfile
import os
import xml.etree.ElementTree as ET
from typing import List, Optional
from .models import EYPPackage, EYPMetadata, Attachment

class EYPParser:
    NS = {
        'ey': 'http://e-yazisma.gov.tr/schema/2.0',
        # Add other namespaces if necessary
    }

    def __init__(self, temp_dir: str):
        self.temp_dir = temp_dir

    def parse(self, eyp_path: str) -> EYPPackage:
        if not zipfile.is_zipfile(eyp_path):
            raise ValueError("Not a valid EYP (ZIP) file")

        package_id = os.path.basename(eyp_path).split('.')[0]
        extract_path = os.path.join(self.temp_dir, package_id)
        
        with zipfile.ZipFile(eyp_path, 'r') as zip_ref:
            zip_ref.extractall(extract_path)

        package = EYPPackage(path=eyp_path)
        
        # 1. Parse Metadata
        package.metadata = self._parse_metadata(extract_path)
        
        # 2. Identify Files
        self._identify_files(package, extract_path)
        
        return package

    def _parse_metadata(self, extract_path: str) -> EYPMetadata:
        metadata = EYPMetadata()
        
        # Paths to search (Standard EYP 2.0)
        ustveri_path = os.path.join(extract_path, "ustveri.xml")
        nihai_path = os.path.join(extract_path, "nihai_ustveri.xml")

        if os.path.exists(ustveri_path):
            try:
                tree = ET.parse(ustveri_path)
                root = tree.getroot()
                
                # Note: Simple find might fail if namespaces are strict.
                # We'll try common tags.
                metadata.document_id = self._find_text(root, ".//BelgeId") or ""
                metadata.document_no = self._find_text(root, ".//BelgeNo") or ""
                metadata.subject = self._find_text(root, ".//Konu") or ""
                metadata.urgency = self._find_text(root, ".//Ivedilik") or "Normal"
                
                # Sender
                sender_name = self._find_text(root, ".//Olusturan/Adi") or \
                             self._find_text(root, ".//Olusturan/Soyadi") or ""
                metadata.sender = sender_name
                
                # Receiver (Can be multiple, taking first for summary)
                receiver_name = self._find_text(root, ".//Alıcı/Adi") or \
                               self._find_text(root, ".//Alıcı/BirimAdi") or \
                               self._find_text(root, ".//Alıcı/Kurum/Adi") or ""
                metadata.receiver = receiver_name
                
            except Exception as e:
                print(f"Error parsing ustveri.xml: {e}")

        if os.path.exists(nihai_path):
            try:
                tree = ET.parse(nihai_path)
                root = tree.getroot()
                metadata.date = self._find_text(root, ".//Tarih") or metadata.date
            except:
                pass

        return metadata

    def _identify_files(self, package: EYPPackage, extract_path: str):
        # Look for main document (usually ustyazi.pdf or root pdf)
        for root, dirs, files in os.walk(extract_path):
            for file in files:
                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, extract_path)
                
                if file.lower() == "ustyazi.pdf" or (file.lower().endswith(".pdf") and root == extract_path):
                    package.main_document = Attachment(name=file, path=full_path)
                elif "ekler" in root.lower() or "attachments" in root.lower():
                    package.attachments.append(Attachment(name=file, path=full_path))
                elif not package.main_document and file.lower().endswith(".pdf"):
                     # Fallback for main doc if not named ustyazi
                     package.main_document = Attachment(name=file, path=full_path)

    def _find_text(self, root, xpath: str) -> Optional[str]:
        """
        Finds text in XML with support for namespaces. 
        Automatically applies Clark notation to xpath segments.
        """
        # 1. Try literal find first
        elem = root.find(xpath)
        if elem is not None:
            return elem.text
        
        # 2. Try with registered namespaces
        for ns_val in self.NS.values():
            # Apply namespace to each segment of the path
            # Example: ".//Olusturan/Adi" -> ".//{uri}Olusturan/{uri}Adi"
            segments = []
            for part in xpath.split('/'):
                if not part or part == '.' or part == '..':
                    segments.append(part)
                else:
                    segments.append(f"{{{ns_val}}}{part}")
            
            ns_xpath = "/".join(segments)
            elem = root.find(ns_xpath)
            if elem is not None:
                return elem.text
                
        return None
