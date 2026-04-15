"""
eyp_handler.py — EYP Dosya Açma ve Ayrıştırma

EYP paketini ZIP olarak çıkartır, dosyaları kategorize eder
ve metadata ile birlikte EYPPackage nesnesi oluşturur.
"""

import zipfile
import os
from pathlib import Path
from typing import Optional

from .models import EYPPackage, EYPAttachment, EYPMetadata
from .xml_parser import EYPXmlParser
from .validator import EYPValidator
from ..utils.temp_manager import TempManager
from ..utils.file_utils import get_mime_category


class EYPHandler:
    """EYP paketini açar, analiz eder ve doğrular."""
    
    def __init__(self):
        self._xml_parser = EYPXmlParser()
        self._validator = EYPValidator()
        self._temp_manager = TempManager.instance()
    
    def open_package(self, eyp_path: str) -> EYPPackage:
        """
        EYP paketini açar ve tam analiz yapar.
        
        Args:
            eyp_path: .eyp dosya yolu
            
        Returns:
            Analiz edilmiş EYPPackage nesnesi
            
        Raises:
            ValueError: Geçersiz dosya formatı
            zipfile.BadZipFile: Bozuk ZIP dosyası
        """
        eyp_path = os.path.abspath(eyp_path)
        
        # 1. Dosya kontrolü
        if not os.path.exists(eyp_path):
            raise FileNotFoundError(f"Dosya bulunamadı: {eyp_path}")
        
        if not zipfile.is_zipfile(eyp_path):
            raise ValueError("Geçerli bir EYP (ZIP) dosyası değil")
        
        # 2. Paket kimliği ve geçici dizin
        file_name = os.path.basename(eyp_path)
        package_id = Path(file_name).stem
        extract_path = self._temp_manager.create_package_dir(package_id)
        
        # 3. ZIP çıkartma
        with zipfile.ZipFile(eyp_path, 'r') as zip_ref:
            zip_ref.extractall(str(extract_path))
        
        # 4. Paket nesnesini oluştur
        package = EYPPackage(
            file_path=eyp_path,
            file_name=file_name,
            extract_path=str(extract_path),
            total_size_bytes=os.path.getsize(eyp_path),
        )
        
        # 5. XML metadata oku
        package.metadata = self._xml_parser.parse_metadata(str(extract_path))
        
        # 6. Dosyaları kategorize et
        self._categorize_files(package, str(extract_path))
        
        # 7. Hash doğrulama
        self._validator.validate_package(package)
        
        return package
    
    def _categorize_files(self, package: EYPPackage, extract_path: str):
        """Paket içindeki dosyaları ana belge ve eklere ayırır."""
        
        for root, dirs, files in os.walk(extract_path):
            for file_name in files:
                full_path = os.path.join(root, file_name)
                rel_path = os.path.relpath(full_path, extract_path)
                
                # Dosya bilgisi
                size = os.path.getsize(full_path) if os.path.exists(full_path) else 0
                category = get_mime_category(file_name)
                
                attachment = EYPAttachment(
                    name=file_name,
                    path=full_path,
                    relative_path=rel_path,
                    size_bytes=size,
                    category=category,
                )
                
                # Tüm dosyalar listesine ekle
                package.all_files.append(attachment)
                
                # Ana belge tespiti
                lower_name = file_name.lower()
                is_root_level = (root == extract_path)
                
                if lower_name == "ustyazi.pdf":
                    package.main_document = attachment
                elif (is_root_level and lower_name.endswith(".pdf") and 
                      package.main_document is None):
                    # Fallback: root dizindeki ilk PDF
                    package.main_document = attachment
                elif self._is_attachment_folder(root, extract_path):
                    # Ekler klasöründeki dosyalar
                    package.attachments.append(attachment)
                elif (not is_root_level and 
                      not lower_name.endswith('.xml') and
                      lower_name != "ustyazi.pdf"):
                    # Alt dizindeki XML olmayan diğer dosyalar → ek
                    package.attachments.append(attachment)
        
        package.attachment_count = len(package.attachments)
    
    def _is_attachment_folder(self, current_dir: str, extract_root: str) -> bool:
        """Dizinin ekler klasörü olup olmadığını kontrol eder."""
        rel = os.path.relpath(current_dir, extract_root).lower()
        attachment_indicators = ['ekler', 'attachments', 'ek', 'belgeler']
        return any(indicator in rel for indicator in attachment_indicators)
    
    def close_package(self, package: EYPPackage):
        """Paket kaynıklarını temizler."""
        if package.extract_path:
            extract_dir = Path(package.extract_path)
            self._temp_manager.cleanup_package(extract_dir)
