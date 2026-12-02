"""
temp_manager.py — Geçici Dizin Yaşam Döngüsü Yönetimi

Her EYP paketi için izole geçici alt dizin oluşturur.
Uygulama kapanışında gizlilik protokolü gereği temizlik yapar.
"""

import tempfile
import shutil
import os
import atexit
from pathlib import Path


class TempManager:
    """EYP paketleri için geçici dizin yönetimi."""
    
    _instance = None
    
    def __init__(self, prefix: str = "eypport_"):
        self._base_dir = Path(tempfile.mkdtemp(prefix=prefix))
        self._package_dirs: list[Path] = []
        
        # Uygulama kapanışında otomatik temizlik
        atexit.register(self.cleanup)
    
    @classmethod
    def instance(cls) -> 'TempManager':
        """Singleton erişim."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance
    
    @property
    def base_dir(self) -> Path:
        """Ana geçici dizin."""
        return self._base_dir
    
    _WINDOWS_RESERVED_NAMES = {
        "CON", "PRN", "AUX", "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }

    def create_package_dir(self, package_id: str) -> Path:
        """
        Belirli bir paket için izole alt dizin oluşturur.
        """
        raw_id = (package_id or "").strip()
        safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in raw_id).strip("_.")
        if not safe_id or safe_id.upper() in self._WINDOWS_RESERVED_NAMES:
            safe_id = f"pkg_{safe_id}" if safe_id else "pkg"
        safe_id = safe_id[:64]

        pkg_dir = self._base_dir / safe_id

        # Zaten varsa, numaralandır
        counter = 1
        original = pkg_dir
        while pkg_dir.exists():
            pkg_dir = original.parent / f"{original.name}_{counter}"
            counter += 1

        pkg_dir.mkdir(parents=True, exist_ok=True)
        self._package_dirs.append(pkg_dir)
        return pkg_dir

    def cleanup_package(self, package_dir: Path):
        """Belirli bir paket dizinini yalnızca _base_dir içindeyse temizler."""
        try:
            target = Path(package_dir).resolve()
            base_resolved = self._base_dir.resolve()
            # Güvenlik: asla _base_dir dışındaki veya kendisi olan bir dizini silme
            if target == base_resolved or base_resolved not in target.parents:
                return
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)
            self._package_dirs = [p for p in self._package_dirs if p.resolve() != target]
        except Exception as e:
            print(f"[TempManager] Paket temizleme hatası: {e}")
    
    def cleanup(self):
        """Tüm geçici dosyaları temizler (gizlilik protokolü)."""
        try:
            if self._base_dir.exists():
                shutil.rmtree(self._base_dir, ignore_errors=True)
        except Exception as e:
            print(f"[TempManager] Genel temizleme hatası: {e}")
