"""
validator.py — EYP Paket Doğrulama

paketozeti.xml ve EYP 2.0 NihaiOzet.xml üzerinden SHA-512 / SHA-256 özet (hash) doğrulama.
Dosya bütünlüğü kontrolü (kriptografik sertifika zinciri doğrulaması değildir).
"""

import base64
import hashlib
import os
import xml.etree.ElementTree as ET
from typing import Optional
from .models import EYPPackage


class EYPValidator:
    """EYP paketinin dosya bütünlüğünü (SHA-512/SHA-256 özetleri) doğrular."""

    NAMESPACES = [
        'http://e-yazisma.gov.tr/schema/2.0',
        'http://e-yazisma.gov.tr/schema/2.1',
        'http://e-yazisma.gov.tr/schema/1.0',
        'urn:dpt:eyazisma:schema:xsd:PaketOzeti-1',
        'urn:dpt:eyazisma:schema:xsd:PaketOzeti-2',
    ]

    def validate_package(self, package: EYPPackage) -> bool:
        """
        Paket dosya bütünlüğünü (paketozeti.xml veya NihaiOzet.xml) doğrular.
        """
        if not package.extract_path or not os.path.isdir(package.extract_path):
            package.signature_status = "Paket dizini bulunamadı"
            package.is_valid = False
            return False

        # 1. Özet dosyasını bul: Önce paketozeti.xml, yoksa EYP 2.0 NihaiOzet.xml
        ozet_path = self._find_summary_file(package.extract_path, "paketozeti.xml")
        nihai_ozet_path = None if ozet_path else self._find_summary_file(package.extract_path, "nihaiozet.xml")

        if not ozet_path and not nihai_ozet_path:
            # KEP/EML/UDF/IMZ paketlerinde özet XML bulunmayabilir — doğrulanmış gibi göstermeyelim
            if package.package_type in ("kep", "eml", "udf", "imz"):
                package.is_valid = None
                return False
            package.signature_status = "Özet dosyası bulunamadı (Doğrulanmadı)"
            package.is_valid = None
            return False

        try:
            summary_path = ozet_path or nihai_ozet_path
            base_root = self._resolve_package_root(package.extract_path, summary_path)

            tree = ET.parse(summary_path)
            root = tree.getroot()

            if ozet_path:
                # (yol, expected_hash, algorithm)
                dosya_list = self._find_dosya_elements(root)
            else:
                dosya_list = self._find_nihai_ozet_elements(root)

            if not dosya_list:
                package.signature_status = "Özet listesi boş (Doğrulanmadı)"
                package.is_valid = None
                return False

            all_valid = True
            checked_count = 0
            failed_count = 0
            used_algos: set[str] = set()

            for yol_text, expected_hash, algo in dosya_list:
                full_path = self._resolve_safe_path(base_root, yol_text)
                if not full_path or not os.path.isfile(full_path):
                    all_valid = False
                    failed_count += 1
                    self._update_attachment_hash(package, yol_text, False)
                    continue

                resolved_algo = algo or self._infer_algorithm(expected_hash)
                used_algos.add(resolved_algo.upper())

                is_match = self._verify_file_digest(full_path, expected_hash, resolved_algo)
                if not is_match:
                    all_valid = False
                    failed_count += 1

                checked_count += 1
                self._update_attachment_hash(package, yol_text, is_match)

            package.is_valid = all_valid

            if all_valid:
                algo_label = "/".join(sorted(used_algos)) if used_algos else "SHA-512"
                signer = (package.metadata.signer_name or "").strip()
                if signer:
                    title = (package.metadata.signer_title or "").strip()
                    signer_info = f"{signer} ({title})" if title else signer
                    package.signature_status = f"Bütünlük Doğrulandı ({algo_label}, {checked_count} dosya) · İmzacı: {signer_info}"
                else:
                    package.signature_status = f"Bütünlük Doğrulandı ({algo_label}, {checked_count} dosya)"
            else:
                package.signature_status = f"Bütünlük Hatası ({failed_count} uyuşmazlık)"

            return all_valid

        except Exception as e:
            print(f"[Validator] Doğrulama hatası: {e}")
            package.signature_status = "Doğrulama Hatası"
            package.is_valid = False
            return False

    @staticmethod
    def _resolve_package_root(extract_path: str, summary_path: str) -> str:
        """Özet XML'in ait olduğu paket kök dizinini (iç içe EYP dahil) belirler."""
        extract_real = os.path.realpath(extract_path)
        parent_dir = os.path.dirname(os.path.realpath(summary_path))
        parent_name = os.path.basename(parent_dir).lower()

        if parent_name in ("paketozeti", "nihaiozet"):
            candidate = os.path.dirname(parent_dir)
        else:
            candidate = parent_dir

        if candidate == extract_real or candidate.startswith(extract_real + os.sep):
            return candidate
        return extract_real

    @staticmethod
    def _resolve_safe_path(base_root: str, raw_rel_path: str) -> Optional[str]:
        """
        Yol geçişi (Path Traversal) ve UNC yollarına karşı güvenli yol çözümlemesi.
        EYP 2.0'daki baştaki '/' karakterini (örn: '/UstYazi/ustyazi.pdf') kök-göreceli olarak işler.
        """
        if not raw_rel_path:
            return None
        cleaned = raw_rel_path.strip()
        if not cleaned:
            return None

        # UNC yollarını (\\server\share veya //server/share) reddet
        if cleaned.startswith("\\\\") or cleaned.startswith("//"):
            return None

        # URL/drive önekli mutlak yolları reddet (örn. C:\..., file://...)
        if ":" in cleaned.split("/")[0].split("\\")[0]:
            return None

        # Geçerli OPC/EYP kök-göreceli baştaki '/' işaretini soy
        rel_norm = cleaned.lstrip("/").replace("/", os.sep).replace("\\", os.sep)
        if not rel_norm:
            return None

        base_real = os.path.realpath(base_root)
        candidate = os.path.realpath(os.path.join(base_real, rel_norm))
        if not candidate.startswith(base_real + os.sep):
            return None

        if os.path.exists(candidate):
            return candidate

        # Case-insensitive dosya sistemi/ZIP eşleşmesi fallback
        parts = [p for p in rel_norm.split(os.sep) if p and p != "."]
        if any(p == ".." for p in parts):
            return None
        curr = base_real
        for part in parts:
            if not os.path.isdir(curr):
                return None
            target_l = part.lower()
            matched = None
            try:
                for entry in os.listdir(curr):
                    if entry.lower() == target_l:
                        matched = entry
                        break
            except OSError:
                return None
            if not matched:
                return None
            curr = os.path.join(curr, matched)

        resolved = os.path.realpath(curr)
        if resolved.startswith(base_real + os.sep):
            return resolved
        return None

    def _find_summary_file(self, extract_path: str, target_lower: str) -> Optional[str]:
        """Özet XML dosyasını önce kökte, sonra alt dizinlerde (case-insensitive) bulur."""
        try:
            for entry in os.listdir(extract_path):
                full = os.path.join(extract_path, entry)
                if entry.lower() == target_lower and os.path.isfile(full):
                    return full
        except OSError:
            return None

        for root, _, files in os.walk(extract_path):
            for f in files:
                if f.lower() == target_lower:
                    return os.path.join(root, f)

        return None

    def _find_dosya_elements(self, root: ET.Element) -> list[tuple[str, str, str]]:
        """paketozeti.xml'den (yol, hash, algo) üçlülerini çıkarır."""
        results: list[tuple[str, str, str]] = []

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
                        yol = yol_elem.text.strip()
                        hash_val = ""
                        algo = ""
                        if ozet_elem is not None:
                            hash_val = (ozet_elem.get("deger") or ozet_elem.text or "").strip()
                            algo = self._parse_algo_attr(ozet_elem.get("algoritma") or ozet_elem.get("Algorithm") or "")

                        if yol and hash_val:
                            results.append((yol, hash_val, algo))

                if results:
                    return results

        # Namespace'siz deneme
        for dosya in root.iter():
            tag_name = dosya.tag.split('}')[-1] if '}' in dosya.tag else dosya.tag
            if tag_name == "Dosya":
                yol = None
                hash_val = None
                algo = ""
                for child in dosya:
                    child_tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
                    if child_tag == "Yol" and child.text:
                        yol = child.text.strip()
                    elif child_tag == "Ozet":
                        hash_val = (child.get("deger") or child.text or "").strip()
                        algo = self._parse_algo_attr(child.get("algoritma") or child.get("Algorithm") or "")

                if yol and hash_val:
                    results.append((yol, hash_val, algo))

        return results

    def _find_nihai_ozet_elements(self, root: ET.Element) -> list[tuple[str, str, str]]:
        """EYP 2.0 NihaiOzet.xml içindeki <Referans> düğümlerinden (yol, hash, algo) çıkarır."""
        results: list[tuple[str, str, str]] = []
        for ref in root.iter():
            tag_name = ref.tag.split('}')[-1] if '}' in ref.tag else ref.tag
            if tag_name not in ("Referans", "Reference"):
                continue
            uri = (ref.get("URI") or "").strip()
            if not uri:
                continue
            digest_val = ""
            algo = ""
            for child in ref.iter():
                c_tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
                if c_tag == "DigestValue" and child.text:
                    digest_val = child.text.strip()
                elif c_tag == "DigestMethod":
                    algo = self._parse_algo_attr(child.get("Algorithm") or "")
            if digest_val:
                results.append((uri, digest_val, algo))
        return results

    @staticmethod
    def _parse_algo_attr(attr_val: str) -> str:
        low = (attr_val or "").lower()
        if "sha512" in low or "sha-512" in low:
            return "sha512"
        if "sha384" in low or "sha-384" in low:
            return "sha384"
        if "sha256" in low or "sha-256" in low:
            return "sha256"
        if "sha1" in low or "sha-1" in low:
            return "sha1"
        return ""

    @staticmethod
    def _infer_algorithm(expected_hash: str) -> str:
        cleaned = (expected_hash or "").strip()
        # Hex uzunluk kontrolü
        if all(c in "0123456789abcdefABCDEF" for c in cleaned):
            n = len(cleaned)
            if n == 128:
                return "sha512"
            if n == 96:
                return "sha384"
            if n == 64:
                return "sha256"
            if n == 40:
                return "sha1"
        # Base64 decode uzunluk kontrolü
        try:
            raw = base64.b64decode(cleaned, validate=True)
            if len(raw) == 64:
                return "sha512"
            if len(raw) == 48:
                return "sha384"
            if len(raw) == 32:
                return "sha256"
            if len(raw) == 20:
                return "sha1"
        except Exception:
            pass
        return "sha512"

    def _verify_file_digest(self, file_path: str, expected_hash: str, algo: str) -> bool:
        """Dosya özetini hem hex hem base64 formatlarına karşı kontrol eder."""
        expected_clean = (expected_hash or "").strip()
        if not expected_clean:
            return False

        hasher = hashlib.new(algo if algo in ("sha512", "sha384", "sha256", "sha1") else "sha512")
        with open(file_path, "rb") as f:
            for block in iter(lambda: f.read(65536), b""):
                hasher.update(block)

        actual_hex = hasher.hexdigest().lower()
        if actual_hex == expected_clean.lower():
            return True

        actual_b64 = base64.b64encode(hasher.digest()).decode("ascii")
        if actual_b64 == expected_clean:
            return True

        return False

    def _update_attachment_hash(self, package: EYPPackage, rel_path: str, valid: bool):
        """İlgili dosyanın hash_valid alanını göreceli yola göre kesin eşleştirerek günceller."""
        norm_target = rel_path.strip().lstrip("/").replace("\\", "/").lower()

        # 1. Kesin göreceli yol eşleşmesi
        for att in package.all_files:
            att_rel = (att.relative_path or "").strip().lstrip("/").replace("\\", "/").lower()
            if att_rel == norm_target or att_rel.endswith("/" + norm_target):
                att.hash_valid = valid
                return

        # 2. Yalnızca benzersiz dosya adı varsa basename fallback
        target_base = os.path.basename(norm_target)
        matches = [att for att in package.all_files if att.name.lower() == target_base]
        if len(matches) == 1:
            matches[0].hash_valid = valid

    def _calculate_sha512(self, file_path: str) -> str:
        """Dosyanın SHA-512 hash'ini hesaplar."""
        sha512 = hashlib.sha512()
        with open(file_path, "rb") as f:
            for block in iter(lambda: f.read(65536), b""):
                sha512.update(block)
        return sha512.hexdigest()
