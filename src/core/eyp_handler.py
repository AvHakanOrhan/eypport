"""
eyp_handler.py — EYP Dosya Açma ve Ayrıştırma

EYP paketini ZIP olarak çıkartır, dosyaları kategorize eder
ve metadata ile birlikte EYPPackage nesnesi oluşturur.
"""

import zipfile
import os
import shutil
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

    MAX_ZIP_FILES = 2500
    MAX_ZIP_TOTAL_BYTES = 512 * 1024 * 1024  # 512 MB açılmış boyut üst sınırı

    def __init__(self):
        self._xml_parser = EYPXmlParser()
        self._kep_parser = KEPParser()
        self._validator = EYPValidator()
        self._temp_manager = TempManager.instance()

    @classmethod
    def _safe_extract_zip(cls, zip_ref: zipfile.ZipFile, dest_dir: str):
        """ZIP içeriğini Zip Slip, sembolik bağ ve Zip Bomb saldırılarına karşı güvenli çıkarır."""
        dest_real = os.path.realpath(dest_dir)
        os.makedirs(dest_real, exist_ok=True)
        infos = zip_ref.infolist()
        if len(infos) > cls.MAX_ZIP_FILES:
            raise ValueError(f"ZIP paketi çok fazla dosya içeriyor ({len(infos)} > {cls.MAX_ZIP_FILES})")

        total_written = 0
        for info in infos:
            # Sembolik bağ (symlink) girişlerini atla
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                continue

            member_name = info.filename.replace("\\", "/")
            if not member_name or member_name.startswith("/"):
                member_name = member_name.lstrip("/")
            if not member_name:
                continue

            target_path = os.path.realpath(os.path.join(dest_real, member_name))
            if not (target_path == dest_real or target_path.startswith(dest_real + os.sep)):
                continue

            if info.is_dir():
                os.makedirs(target_path, exist_ok=True)
                continue

            os.makedirs(os.path.dirname(target_path), exist_ok=True)
            with zip_ref.open(info, "r") as src, open(target_path, "wb") as dst:
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    total_written += len(chunk)
                    if total_written > cls.MAX_ZIP_TOTAL_BYTES:
                        raise ValueError("ZIP açılmış boyutu güvenlik sınırını aşıyor (Zip Bomb koruması)")
                    dst.write(chunk)

    def open_package(self, eyp_path: str) -> EYPPackage:
        """
        EYP/KEP/EML/UDF/IMZ paketini açar ve tam analiz yapar.
        """
        eyp_path = os.path.abspath(eyp_path)

        # 1. Dosya kontrolü
        if not os.path.exists(eyp_path):
            raise FileNotFoundError(f"Dosya bulunamadı: {eyp_path}")

        lower_path = eyp_path.lower()
        is_eml = lower_path.endswith('.eml')
        is_udf = lower_path.endswith('.udf')
        is_imz = lower_path.endswith('.imz')
        is_zip = zipfile.is_zipfile(eyp_path)
        is_package = (
            lower_path.endswith('.eyp') or
            lower_path.endswith('.zip') or
            is_imz or
            is_udf
        )

        if not is_eml and not (is_package and (is_zip or is_udf or is_imz)):
            raise ValueError("Geçerli bir EYP/IMZ/UDF veya EML dosyası değil")

        # 2. Paket kimliği ve geçici dizin
        file_name = os.path.basename(eyp_path)
        package_id = Path(file_name).stem
        extract_path = self._temp_manager.create_package_dir(package_id)

        try:
            # 3. ZIP, EML, UDF veya bağımsız IMZ çıkartma
            package = EYPPackage(
                file_path=eyp_path,
                file_name=file_name,
                extract_path=str(extract_path),
                total_size_bytes=os.path.getsize(eyp_path),
            )

            if is_eml:
                package.package_type = "eml"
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
                        except Exception:
                            pass

                # EML direkt XML barındırıyorsa (üstveri.xml vb.) onları da işle
                try:
                    self._xml_parser.parse_metadata(str(extract_path), package.metadata)
                except Exception:
                    pass

                package.is_valid = None
                package.signature_status = f"KEP/EML | {package.metadata.sender or 'Bilinmiyor'}"
            elif is_udf and not is_zip:
                # Standart (ZIP olmayan) UDF dosyası - Doğrudan kopyala
                dest = os.path.join(extract_path, file_name)
                shutil.copy2(eyp_path, dest)
                package.package_type = "udf"
                package.signature_status = "Bağımsız UDF Belgesi"
                package.is_valid = None
            elif is_imz and not is_zip:
                # Bağımsız CAdES / PKCS#7 .imz dosyası
                dest = os.path.join(extract_path, file_name)
                shutil.copy2(eyp_path, dest)
                package.package_type = "imz"
                certs = self._xml_parser._parse_imz_file(dest)
                if certs:
                    package.metadata.signer_certs = certs
                    package.metadata.signer_name = certs[0].get("name", "")
                    package.metadata.signer_title = certs[0].get("title", "")
                    package.signature_status = f"CAdES İmza Dosyası · İmzacı: {package.metadata.signer_name or 'Bilinmiyor'}"
                else:
                    package.signature_status = "Bağımsız İmza Dosyası (.imz)"
                package.is_valid = None
            else:
                with zipfile.ZipFile(eyp_path, 'r') as zip_ref:
                    self._safe_extract_zip(zip_ref, str(extract_path))

                # 5. KEP / UDF / EYP tespiti ve Metadata oku
                kep_html_path = None
                has_eyp_markers = False
                for root_dir, _, files in os.walk(extract_path):
                    for file in files:
                        fl = file.lower()
                        if fl == 'ana_evrak.html' and not kep_html_path:
                            kep_html_path = os.path.join(root_dir, file)
                        if fl in ('ustveri.xml', 'nihaiustveri.xml', 'paketozeti.xml', 'nihaiozet.xml', '.rels'):
                            has_eyp_markers = True

                if is_udf and not has_eyp_markers:
                    package.package_type = "udf"
                    package.signature_status = "UDF Paketi"
                    package.is_valid = None
                elif kep_html_path and not has_eyp_markers:
                    package.package_type = "kep"
                    package.metadata = self._kep_parser.parse_metadata(kep_html_path)
                    package.is_valid = None
                    package.signature_status = f"KEP (HTML) | {package.metadata.sender or 'Bilinmiyor'}"
                elif has_eyp_markers:
                    package.package_type = "eyp"
                    try:
                        package.metadata = self._xml_parser.parse_metadata(str(extract_path))
                    except Exception:
                        pass
                elif "kep" in file_name.lower():
                    # EYP XML işareti olmayan, sadece PDF barındıran UYAP-KEP paketleri
                    package.package_type = "kep"
                    package.metadata = self._kep_parser.parse_metadata("")
                    package.is_valid = None
                    package.signature_status = "KEP (Sadece Belge) | Üstveri Yok"
                else:
                    package.package_type = "eyp"
                    try:
                        package.metadata = self._xml_parser.parse_metadata(str(extract_path))
                    except Exception:
                        pass

            # 6. Dosyaları kategorize et
            self._categorize_files(package, str(extract_path))

            # 7. Hash doğrulama
            self._validator.validate_package(package)

            # 8. Detached P7S/IMZ Kontrolü (paraf/mühür dosyalarını imzacıya karıştırmadan)
            for root, _, files in os.walk(extract_path):
                for f in files:
                    fl = f.lower()
                    if not (fl.endswith(".p7s") or fl.endswith(".imz")):
                        continue
                    try:
                        with open(os.path.join(root, f), "rb") as sig_f:
                            sig_data = sig_f.read()
                        certs = self._xml_parser._extract_certs_from_binary(sig_data)
                        if not certs:
                            continue
                        if "paraf" in fl:
                            if not package.metadata.paraf_certs:
                                package.metadata.paraf_certs.extend(certs)
                        elif "muhur" in fl or "mühür" in fl or "seal" in fl:
                            if not package.metadata.sealer_certs:
                                package.metadata.sealer_certs.extend(certs)
                        else:
                            if not package.metadata.signer_certs:
                                package.metadata.signer_certs.extend(certs)
                    except Exception:
                        pass

            return package
        except Exception:
            self._temp_manager.cleanup_package(extract_path)
            raise

    def _categorize_files(self, package: EYPPackage, extract_path: str):
        """Paket içindeki dosyaları ana belge ve eklere ayırır."""
        seen_rel_paths = set()

        def _set_main_doc(new_main: EYPAttachment):
            """Mevcut ana belge eziliyorsa eski belgeyi eklere düşürür (kaybolmasını önler)."""
            old_main = package.main_document
            if old_main is not None and old_main is not new_main:
                if old_main not in package.attachments:
                    package.attachments.append(old_main)
            if new_main in package.attachments:
                package.attachments.remove(new_main)
            package.main_document = new_main

        for root, dirs, files in os.walk(extract_path):
            # Göreceli yol içinde _inner_ ile başlayan dizinleri (EML içindeki paketler) atla.
            rel_root = os.path.relpath(root, extract_path)
            rel_parts = [] if rel_root == "." else rel_root.replace("\\", "/").split("/")
            if any(part.startswith("_inner_") for part in rel_parts):
                continue

            for file_name in files:
                lower_name = file_name.lower()

                # 1. Teknik dosyaları gizle (bağımsız .imz paketi hariç)
                if package.package_type == "imz":
                    hide_exts = ['.xml', '.psmdcp', '.rels']
                else:
                    hide_exts = ['.xml', '.imz', '.psmdcp', '.rels', '.p7s']
                if any(lower_name.endswith(ext) for ext in hide_exts):
                    continue

                full_path = os.path.join(root, file_name)
                rel_path = os.path.relpath(full_path, extract_path)
                rel_lower = rel_path.lower().replace("\\", "/")

                # 2. Göreceli yola göre mükerrer kontrolü (farklı klasörlerdeki aynı isimli ekleri koru)
                if rel_lower in seen_rel_paths:
                    continue
                seen_rel_paths.add(rel_lower)

                size = os.path.getsize(full_path) if os.path.exists(full_path) else 0
                category = get_mime_category(full_path)

                attachment = EYPAttachment(
                    name=file_name,
                    path=full_path,
                    relative_path=rel_path,
                    size_bytes=size,
                    category=category,
                )

                package.all_files.append(attachment)

                # Bağımsız IMZ paketi
                if package.package_type == "imz":
                    if lower_name.endswith(".imz") and package.main_document is None:
                        _set_main_doc(attachment)
                    else:
                        package.attachments.append(attachment)
                    continue

                # KEP veya EML ise ana_evrak veya İleti Metni ana evraktır
                tr_lower = file_name.replace("İ", "i").replace("I", "ı").lower()
                is_main_file = lower_name in ["ana_evrak.html", "ana_evrak.pdf", "ustyazi.pdf", "ust_yazi.pdf"]
                if not is_main_file:
                    is_main_file = "ileti metni" in tr_lower

                if package.package_type in ["kep", "eml"]:
                    if is_main_file and package.main_document is None:
                        _set_main_doc(attachment)
                    elif is_main_file and lower_name in ["ana_evrak.html", "ana_evrak.pdf"]:
                        _set_main_doc(attachment)
                    else:
                        package.attachments.append(attachment)
                    continue

                # UDF ise .udf dosyası ana evraktır
                if package.package_type == "udf":
                    if lower_name.endswith(".udf") and package.main_document is None:
                        _set_main_doc(attachment)
                    else:
                        package.attachments.append(attachment)
                    continue

                # ── EYP Mantığı ──
                # 0. İlişki Üzerinden Tespit (EYP 2.0 Standardı)
                ust_yazi_rel = "http://eyazisma.dpt/iliskiler/ustyazi"
                if package.metadata.rels.get(ust_yazi_rel):
                    rel_target = package.metadata.rels[ust_yazi_rel].replace("\\", "/").lstrip("/").lower()
                    if rel_lower == rel_target:
                        _set_main_doc(attachment)
                        continue

                # 1. Tam eşleşme veya spesifik klasör: ustyazi.pdf veya UstYazi/ klasörü
                if lower_name in ["ustyazi.pdf", "ust_yazi.pdf"]:
                    _set_main_doc(attachment)
                    continue
                elif "ustyazi/" in rel_lower and lower_name.endswith(".pdf") and package.main_document is None:
                    _set_main_doc(attachment)
                    continue
                # 2. Üstveri klasöründeki ilk PDF (Bazen buraya da konur)
                elif "ustveri/" in rel_lower and lower_name.endswith(".pdf") and package.main_document is None:
                    _set_main_doc(attachment)
                    continue
                # 3. Root dizindeki ilk PDF (başka ana belge bulunamadıysa)
                elif (os.path.dirname(rel_path) in (".", "")) and lower_name.endswith(".pdf") and package.main_document is None:
                    _set_main_doc(attachment)
                    continue

                # 4. Ana belge dışındaki tüm kullanıcı dosyalarını (kök dizindekiler dahil) eklere ekle
                if "ustveri" not in rel_lower and attachment is not package.main_document:
                    package.attachments.append(attachment)

        # ── 7. Ekleri Sırala ──
        def sort_key(att: EYPAttachment):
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
