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
    
    def create_package_dir(self, package_id: str) -> Path:
        """
        Belirli bir paket için izole alt dizin oluşturur.
        
        Args:
            package_id: Paket tanımlayıcı (genellikle dosya adı)
            
        Returns:
            Oluşturulan alt dizin yolu
        """
        # Güvenli dosya adı oluştur
        safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in package_id)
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
        """Belirli bir paket dizinini temizler."""
        try:
            if package_dir.exists():
                shutil.rmtree(package_dir, ignore_errors=True)
                if package_dir in self._package_dirs:
                    self._package_dirs.remove(package_dir)
        except Exception as e:
            print(f"[TempManager] Paket temizleme hatası: {e}")
    
    def cleanup(self):
        """Tüm geçici dosyaları temizler (gizlilik protokolü)."""
        try:
            if self._base_dir.exists():
                shutil.rmtree(self._base_dir, ignore_errors=True)
        except Exception as e:
            print(f"[TempManager] Genel temizleme hatası: {e}")
