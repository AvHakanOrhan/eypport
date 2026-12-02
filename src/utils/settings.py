"""
settings.py — Uygulama Ayar Yönetimi

Dataclass tabanlı tip-güvenli ayar sistemi.
JSON serialize/deserialize + merge + validation.
"""

import json
import os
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
            
            # Merge: sadece bilinen ve tip uyumlu alanları al
            if not isinstance(data, dict):
                return defaults
            default_dict = asdict(defaults)
            for key, value in data.items():
                if key not in default_dict or value is None:
                    continue
                expected_type = type(default_dict[key])
                if expected_type is bool:
                    if isinstance(value, bool):
                        default_dict[key] = value
                elif expected_type is int:
                    # Python'da bool, int alt sınıfıdır — bool'u reddet
                    if isinstance(value, int) and not isinstance(value, bool):
                        default_dict[key] = value
                elif expected_type is float:
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        default_dict[key] = float(value)
                elif expected_type is list:
                    if isinstance(value, list):
                        if key == "recent_files":
                            default_dict[key] = [x for x in value if isinstance(x, str)]
                        else:
                            default_dict[key] = value
                elif isinstance(value, expected_type):
                    if key == "theme" and value not in ("light", "dark"):
                        continue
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
        """Son açılan dosya listesine ekler (yol normalizasyonu ve tekilleştirme ile)."""
        if not file_path:
            return
        norm_path = os.path.normpath(file_path)
        norm_key = os.path.normcase(norm_path)
        self._settings.recent_files = [
            p for p in self._settings.recent_files
            if isinstance(p, str) and os.path.normcase(os.path.normpath(p)) != norm_key
        ]
        self._settings.recent_files.insert(0, norm_path)
        max_count = max(1, int(self._settings.max_recent_files or 10))
        self._settings.recent_files = self._settings.recent_files[:max_count]
        self.save()

    def get_recent_files(self, existing_only: bool = True) -> list[str]:
        """Son açılan dosyaları döndürür."""
        result: list[str] = []
        seen: set[str] = set()
        for raw in self._settings.recent_files:
            if not isinstance(raw, str) or not raw.strip():
                continue
            norm = os.path.normpath(raw)
            key = os.path.normcase(norm)
            if key in seen:
                continue
            if existing_only and not os.path.isfile(norm):
                continue
            seen.add(key)
            result.append(norm)
        return result

    def remove_recent_file(self, file_path: str):
        """Belirtilen dosyayı son açılanlar listesinden kaldırır."""
        if not file_path:
            return
        target_key = os.path.normcase(os.path.normpath(file_path))
        before = len(self._settings.recent_files)
        self._settings.recent_files = [
            p for p in self._settings.recent_files
            if isinstance(p, str) and os.path.normcase(os.path.normpath(p)) != target_key
        ]
        if len(self._settings.recent_files) != before:
            self.save()

    def clear_recent_files(self):
        """Tüm son açılan dosyalar listesini temizler."""
        if self._settings.recent_files:
            self._settings.recent_files = []
            self.save()
