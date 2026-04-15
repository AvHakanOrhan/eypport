"""
file_utils.py — Dosya ve Loglama Araçları

Dosya bilgisi, boyut formatlama, loglama altyapısı.
"""

import os
import logging
from pathlib import Path
from datetime import datetime

from .paths import logs_dir


def setup_logging(app_name: str = "EYP-Bak") -> logging.Logger:
    """Uygulama loglama altyapısını kurar."""
    logger = logging.getLogger(app_name)
    logger.setLevel(logging.DEBUG)
    
    # Dosya handler
    log_file = logs_dir() / f"{app_name.lower()}_{datetime.now():%Y%m%d}.log"
    file_handler = logging.FileHandler(log_file, encoding='utf-8')
    file_handler.setLevel(logging.DEBUG)
    
    # Konsol handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    
    # Format
    fmt = logging.Formatter(
        '[%(asctime)s] %(levelname)-8s %(name)s: %(message)s',
        datefmt='%H:%M:%S'
    )
    file_handler.setFormatter(fmt)
    console_handler.setFormatter(fmt)
    
    if not logger.handlers:
        logger.addHandler(file_handler)
        logger.addHandler(console_handler)
    
    return logger


def format_file_size(size_bytes: int) -> str:
    """Dosya boyutunu okunabilir formata çevirir."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.2f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"


def get_file_extension(file_path: str) -> str:
    """Dosya uzantısını küçük harfle döndürür."""
    return Path(file_path).suffix.lower()


def get_mime_category(file_path: str) -> str:
    """Dosya uzantısına göre kategori döndürür."""
    ext = get_file_extension(file_path)
    categories = {
        '.pdf': 'pdf',
        '.tif': 'image', '.tiff': 'image',
        '.jpg': 'image', '.jpeg': 'image', '.png': 'image',
        '.doc': 'document', '.docx': 'document',
        '.udf': 'udf',
        '.xml': 'xml',
        '.txt': 'text',
    }
    return categories.get(ext, 'generic')


def safe_filename(name: str) -> str:
    """Dosya adını güvenli karakterlere dönüştürür."""
    invalid_chars = '<>:"/\\|?*'
    for ch in invalid_chars:
        name = name.replace(ch, '_')
    return name.strip()
