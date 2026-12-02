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
from .kep_parser import KEPParser
from .validator import EYPValidator
from ..utils.temp_manager import TempManager
from ..utils.file_utils import get_mime_category


class EYPHandler:
    """EYP paketini açar, analiz eder ve doğrular."""
    
    def __init__(self):
        self._xml_parser = EYPXmlParser()
        self._kep_parser = KEPParser()
        self._validator = EYPValidator()
        self._temp_manager = TempManager.instance()
    
    @staticmethod
    def _safe_extract_zip(zip_ref: zipfile.ZipFile, dest_dir: str):
        """ZIP içeriğini yol geçişi (Zip Slip) saldırılarına karşı güvenli çıkarır."""
        dest_real = os.path.realpath(dest_dir)
        os.makedirs(dest_real, exist_ok=True)
        for info in zip_ref.infolist():
            target_path = os.path.realpath(os.path.join(dest_real, info.filename))
            if not (target_path == dest_real or target_path.startswith(dest_real + os.sep)):
                continue
            zip_ref.extract(info, dest_real)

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
        
        is_eml = eyp_path.lower().endswith('.eml')
        is_udf = eyp_path.lower().endswith('.udf')
        is_package = (
            eyp_path.lower().endswith('.eyp') or 
            eyp_path.lower().endswith('.zip') or 
            eyp_path.lower().endswith('.imz') or
            is_udf
        )
        
        if not is_eml and not (is_package and (zipfile.is_zipfile(eyp_path) or is_udf)):
            raise ValueError("Geçerli bir EYP/IMZ/UDF veya EML dosyası değil")
        
        # 2. Paket kimliği ve geçici dizin
        file_name = os.path.basename(eyp_path)
        package_id = Path(file_name).stem
        extract_path = self._temp_manager.create_package_dir(package_id)
        
        # 3. ZIP veya EML çıkartma
        package = EYPPackage(
            file_path=eyp_path,
            file_name=file_name,
            extract_path=str(extract_path),
            total_size_bytes=os.path.getsize(eyp_path),
        )
        
        if is_eml:
            package.package_type = "kep"
            package.metadata = self._kep_parser.parse_eml_file(eyp_path, str(extract_path))
            
            # EML içindeki EYP veya ZIP paketlerini bul ve içindeki metadatayı da çek
            for f in os.listdir(extract_path):
                if f.lower().endswith('.eyp') or f.lower().endswith('.zip'):
                    try:
                        inner_path = os.path.join(extract_path, f)
                        inner_extract = os.path.join(extract_path, f"_inner_{f}")
                        if zipfile.is_zipfile(inner_path):
                            with zipfile.ZipFile(inner_path, 'r') as inner_zip:
                                self._safe_extract_zip(inner_zip, inner_extract)
                            # İç paketin metadatasını mevcut metadata ile birleştir
                            self._xml_parser.parse_metadata(inner_extract, package.metadata)
                    except Exception: pass

            # EML direkt XML barındırıyorsa (üstveri.xml vb.) onları da işle
            try:
                self._xml_parser.parse_metadata(str(extract_path), package.metadata)
            except Exception: pass
            
            package.is_valid = True
            package.signature_status = f"KEP/EML | {package.metadata.sender or 'Bilinmiyor'}"
        elif is_udf and not zipfile.is_zipfile(eyp_path):
            # Standart (ZIP olmayan) UDF dosyası - Doğrudan kopyala
            dest = os.path.join(extract_path, file_name)
            import shutil
            shutil.copy2(eyp_path, dest)
            package.package_type = "udf"
            package.signature_status = "Standalone UDF"
            package.is_valid = True
        else:
            with zipfile.ZipFile(eyp_path, 'r') as zip_ref:
                self._safe_extract_zip(zip_ref, str(extract_path))
            
            # 5. KEP tespiti ve Metadata oku
            kep_html_path = None
            for root_dir, _, files in os.walk(extract_path):
                for file in files:
                    if file.lower() == 'ana_evrak.html':
                        kep_html_path = os.path.join(root_dir, file)
                        break
                if kep_html_path:
                    break
                    
            if kep_html_path:
                package.package_type = "kep"
                package.metadata = self._kep_parser.parse_metadata(kep_html_path)
                package.is_valid = True
                package.signature_status = f"KEP (HTML) | {package.metadata.sender or 'Bos'}"
            elif "kep" in file_name.lower():
                # HTML tablosu olmayan, sadece PDF barındıran zayıf UYAP-KEP paketleri
                package.package_type = "kep"
                package.metadata = self._kep_parser.parse_metadata("") # Bos meta
                package.is_valid = True
                package.signature_status = "KEP (Sadece Belge) | Üstveri (Metadata) Yok"
            elif is_udf:
                package.package_type = "udf"
                package.signature_status = "UDF Paketi"
                package.is_valid = True
            else:
                package.package_type = "eyp"
                try:
                    package.metadata = self._xml_parser.parse_metadata(str(extract_path))
                except Exception:
                    # Metadata okunamasa da devam et (boş meta)
                    pass
        
        
        # 6. Dosyaları kategorize et
        self._categorize_files(package, str(extract_path))
        
        # 7. Hash doğrulama
        self._validator.validate_package(package)
        
        # 8. Detached P7S Kontrolü (KEP/EML veya bazı EYP'ler için)
        if not package.metadata.signer_certs:
            for root, _, files in os.walk(extract_path):
                for f in files:
                    if f.lower().endswith(".p7s") or f.lower().endswith(".imz"):
                        try:
                            with open(os.path.join(root, f), "rb") as sig_f:
                                sig_data = sig_f.read()
                                certs = self._xml_parser._extract_certs_from_binary(sig_data)
                                if certs:
                                    # Eğer imzalayan yoksa ekle
                                    if not package.metadata.signer_certs:
                                        package.metadata.signer_certs.extend(certs)
                        except Exception: pass
        
        return package
    
    def _categorize_files(self, package: EYPPackage, extract_path: str):
        """Paket içindeki dosyaları ana belge ve eklere ayırır."""
        seen_filenames = set()
        
        for root, dirs, files in os.walk(extract_path):
            # _inner_ ile başlayan dizinleri (EML içindeki paketler) atla.
            # Bunlar ağaç yapısında hiyerarşik olarak gösterileceği için ana listede mükerrerlik yaratmasın.
            if "_inner_" in root:
                continue
                
            for file_name in files:
                lower_name = file_name.lower()
                
                # 1. Teknik dosyaları gizle (XML, IMZ, PSMDCP, RELS vb.)
                # Bunlar zaten kartta/üstveride gösteriliyor
                hide_exts = ['.xml', '.imz', '.psmdcp', '.rels', '.p7s']
                if any(lower_name.endswith(ext) for ext in hide_exts):
                    continue
                
                # 2. Mükerrer dosya kontrolü (Özellikle EML içindeki EYP'ler için)
                if lower_name in seen_filenames:
                    continue
                seen_filenames.add(lower_name)

                full_path = os.path.join(root, file_name)
                rel_path = os.path.relpath(full_path, extract_path)
                
                # Dosya bilgisi
                size = os.path.getsize(full_path) if os.path.exists(full_path) else 0
                category = get_mime_category(full_path)
                
                attachment = EYPAttachment(
                    name=file_name,
                    path=full_path,
                    relative_path=rel_path,
                    size_bytes=size,
                    category=category,
                )
                
                # Tüm dosyalar listesine ekle
                package.all_files.append(attachment)
                
                # Ana belge tespiti (Üst Yazı)
                lower_name = file_name.lower()
                rel_lower = rel_path.lower().replace("\\", "/")
                
                # KEP veya EML ise ana_evrak veya İleti Metni ana evraktır
                is_main_file = lower_name in ["ana_evrak.html", "ana_evrak.pdf", "ustyazi.pdf", "ust_yazi.pdf"]
                if not is_main_file:
                    # Türkçe karakterli 'İleti Metni' kontrolü (Hem büyük İ hem küçük i için)
                    is_main_file = "ileti metni" in lower_name or "İleti Metni" in file_name
                
                if package.package_type in ["kep", "eml"] and is_main_file:
                    package.main_document = attachment
                    continue
                
                if package.package_type in ["kep", "eml"]:
                    package.attachments.append(attachment)
                    continue

                # UDF ise .udf dosyası ana evraktır
                if package.package_type == "udf":
                    if lower_name.endswith(".udf"):
                        package.main_document = attachment
                    else:
                        package.attachments.append(attachment)
                    continue
                
                # ── EYP Mantığı ──
                # 0. İlişki Üzerinden Tespit (EYP 2.0 Standardı)
                ust_yazi_rel = "http://eyazisma.dpt/iliskiler/ustyazi"
                if package.metadata.rels.get(ust_yazi_rel):
                    rel_target = package.metadata.rels[ust_yazi_rel].lower()
                    if rel_lower == rel_target or rel_lower == rel_target.lstrip(os.sep):
                        package.main_document = attachment
                        continue

                # 1. Tam eşleşme veya spesifik klasör: ustyazi.pdf veya UstYazi/ klasörü
                if lower_name in ["ustyazi.pdf", "ust_yazi.pdf"]:
                    package.main_document = attachment
                elif "ustyazi/" in rel_lower and lower_name.endswith(".pdf") and package.main_document is None:
                    package.main_document = attachment
                # 2. Üstveri klasöründeki ilk PDF (Bazen buraya da konur)
                elif "ustveri/" in rel_lower and lower_name.endswith(".pdf") and package.main_document is None:
                    package.main_document = attachment
                # 3. Root dizindeki ilk PDF (başka ana belge bulunamadıysa)
                elif (os.path.dirname(rel_path) == "." or os.path.dirname(rel_path) == "") and lower_name.endswith(".pdf") and \
                      package.main_document is None:
                    package.main_document = attachment
                
                # 4. Ekler klasöründeki dosyalar
                if self._is_attachment_folder(root, extract_path):
                    # Eğer bu dosya henüz main_document olarak seçilmediyse ek olarak ekle
                    if attachment != package.main_document:
                        package.attachments.append(attachment)
                # 5. Alt dizindeki XML olmayan diğer dosyalar (ama Ustveri'de değilse) -> ek
                elif (not os.path.dirname(rel_path) == "" and 
                      not lower_name.endswith('.xml') and
                      "ustveri" not in rel_lower and
                      attachment != package.main_document):
                    package.attachments.append(attachment)
        
        # ── 7. Ekleri Sırala ──
        # PDF ve UDF'yi başa çek, sonra diğerleri (alfabetik)
        def sort_key(att: EYPAttachment):
            # Öncelik sırası: 0=PDF, 1=UDF, 2=Diğer
            if att.category == 'pdf':
                prio = 0
            elif att.category == 'udf':
                prio = 1
            else:
                prio = 2
            return (prio, att.name.lower())
            
        package.attachments.sort(key=sort_key)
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
