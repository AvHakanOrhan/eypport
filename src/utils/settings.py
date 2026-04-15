"""
settings.py — Uygulama Ayar Yönetimi

Dataclass tabanlı tip-güvenli ayar sistemi.
JSON serialize/deserialize + merge + validation.
"""

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

from .paths import config_dir


@dataclass
class AppSettings:
    """Uygulama genelinde kullanılan ayarlar."""
    
    # Tema
    theme: str = "light"                    # "light" | "dark"
    
    # Pencere
    window_width: int = 1300
    window_height: int = 900
    window_x: int = -1                      # -1 = otomatik
    window_y: int = -1
    window_maximized: bool = False
    
    # Panel genişlikleri
    metadata_panel_width: int = 360
    
    # Son açılan dosyalar  
    recent_files: list = field(default_factory=list)
    max_recent_files: int = 10
    
    # Görüntüleme
    default_zoom: float = 1.0
    pdf_render_dpi: int = 150
    
    # Genel
    last_open_directory: str = ""
    language: str = "tr"


class SettingsManager:
    """Ayarları JSON dosyasına kaydeder/yükler."""
    
    _instance: Optional['SettingsManager'] = None
    
    def __init__(self):
        self._settings_path = config_dir() / 'settings.json'
        self._settings = self._load()
    
    @classmethod
    def instance(cls) -> 'SettingsManager':
        """Singleton erişim."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance
    
    @property
    def settings(self) -> AppSettings:
        return self._settings
    
    def _load(self) -> AppSettings:
        """JSON'dan ayarları yükler, eksik alanları varsayılanla doldurur."""
        defaults = AppSettings()
        
        if not self._settings_path.exists():
            return defaults
        
        try:
            with open(self._settings_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # Merge: sadece bilinen alanları al
            default_dict = asdict(defaults)
            for key, value in data.items():
                if key in default_dict:
                    # Tip uyumluluğu kontrolü
                    expected_type = type(default_dict[key])
                    if isinstance(value, expected_type) or value is None:
                        default_dict[key] = value
            
            return AppSettings(**default_dict)
            
        except (json.JSONDecodeError, Exception) as e:
            print(f"[Settings] Ayar dosyası okunamadı: {e}")
            return defaults
    
    def save(self):
        """Ayarları JSON'a kaydeder."""
        try:
            self._settings_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._settings_path, 'w', encoding='utf-8') as f:
                json.dump(asdict(self._settings), f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"[Settings] Ayar dosyası yazılamadı: {e}")
    
    def add_recent_file(self, file_path: str):
        """Son açılan dosya listesine ekler."""
        # Varsa kaldır (en başa eklemek için)
        if file_path in self._settings.recent_files:
            self._settings.recent_files.remove(file_path)
        
        # En başa ekle
        self._settings.recent_files.insert(0, file_path)
        
        # Limit uygula
        max_count = self._settings.max_recent_files
        self._settings.recent_files = self._settings.recent_files[:max_count]
        
        self.save()
