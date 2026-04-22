"""
paths.py — Ortam Yol Çözümleme (Dev vs. PyInstaller)

TifPro mimarisinden alınan kritik modül.
sys.frozen kontrolü ile hem geliştirme hem de paketlenmiş
ortamda sorunsuz çalışmayı garanti eder.
"""

import sys
import os
from pathlib import Path


def is_frozen() -> bool:
    """PyInstaller ile paketlenmiş mi kontrol eder."""
    return getattr(sys, 'frozen', False)


def bundle_root() -> Path:
    """
    Salt okunur kaynak dosyaların kök dizini.
    
    Dev:    Proje kökü (EypPort/)
    Frozen: sys._MEIPASS (PyInstaller geçici dizin)
    """
    if is_frozen():
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent.parent


def user_data_dir() -> Path:
    """
    Yazılabilir kullanıcı veri dizini.
    
    Dev:    Proje kökü (EypPort/)
    Frozen: %LOCALAPPDATA%/EypPort/
    """
    if is_frozen():
        base = Path(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')))
        data_dir = base / 'EypPort'
    else:
        data_dir = bundle_root()
    
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def config_dir() -> Path:
    """Yapılandırma dosyaları dizini (config/)."""
    d = user_data_dir() / 'config'
    d.mkdir(parents=True, exist_ok=True)
    return d


def logs_dir() -> Path:
    """Log dosyaları dizini (logs/)."""
    d = user_data_dir() / 'logs'
    d.mkdir(parents=True, exist_ok=True)
    return d


def resources_dir() -> Path:
    """Harici kaynaklar dizini (resources/)."""
    return bundle_root() / 'resources'


def assets_dir() -> Path:
    """Uygulama görselleri dizini (src/assets/)."""
    return bundle_root() / 'src' / 'assets'


def lucide_dir() -> Path:
    """Lucide SVG ikonları dizini."""
    return resources_dir() / 'lucide'
