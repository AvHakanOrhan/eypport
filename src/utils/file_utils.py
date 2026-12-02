"""
file_utils.py — Dosya ve Loglama Araçları

Dosya bilgisi, boyut formatlama, loglama altyapısı.
"""

import os
import logging
import zipfile
from pathlib import Path
from datetime import datetime
import email.utils

from .paths import logs_dir


def setup_logging(app_name: str = "EypPort") -> logging.Logger:
    """Uygulama loglama altyapısını kurar (handler sızıntısı olmadan)."""
    logger = logging.getLogger(app_name)
    logger.setLevel(logging.DEBUG)

    if logger.handlers:
        return logger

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
    """Dosya uzantısını küçük harfle döndürür. .rels gibi gizli dosya isimlerini de uzantı sayar."""
    path = Path(file_path)
    ext = path.suffix.lower()
    # Eğer suffix boşsa ve dosya ismi '.' ile başlıyorsa, ismi uzantı kabul et
    if not ext and path.name.startswith('.'):
        return path.name.lower()
    return ext


def get_mime_category(file_path: str) -> str:
    """Dosya uzantısına göre kategori döndürür."""
    if is_udf_like_zip(file_path):
        return 'udf'

    ext = get_file_extension(file_path)
    categories = {
        '.pdf': 'pdf',
        '.tif': 'image', '.tiff': 'image',
        '.jpg': 'image', '.jpeg': 'image', '.png': 'image',
        '.doc': 'document', '.docx': 'document',
        '.udf': 'udf',
        '.xml': 'xml',
        '.rels': 'xml',
        '.imz': 'signature',
        '.p7s': 'signature',
        '.p7m': 'signature',
        '.txt': 'text',
        '.html': 'html', '.htm': 'html',
        '.eml': 'eml',
    }
    return categories.get(ext, 'generic')


def is_udf_like_zip(file_path: str) -> bool:
    """Uzantı .zip olsa bile içeriği doğrudan UDF paketi mi kontrol eder."""
    lowered = file_path.lower()
    if lowered.endswith(".udf"):
        return True
    if not lowered.endswith(".zip"):
        return False
    if not zipfile.is_zipfile(file_path):
        return False

    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            names = [
                name.lower().replace("\\", "/")
                for name in zf.namelist()
                if not name.endswith("/")
            ]
    except Exception:
        return False

    basenames = {Path(name).name for name in names}
    if "content.xml" not in basenames:
        return False

    # EYP paketlerinin içinde de XML bulunur; kökte content.xml olan UDF kapsayıcısını seç.
    has_root_content = any(name == "content.xml" for name in names)
    has_udf_marker = bool(
        basenames.intersection({"sign.sgn", "signature.sgn", "sign.p7s", "signature.p7s", "documentproperties.xml"})
    )
    return has_root_content and (has_udf_marker or len(names) == 1)


_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def safe_filename(name: str) -> str:
    """Dosya adını güvenli karakterlere dönüştürür (kontrol karakteri ve Windows ayrılmış ad korumalı)."""
    if not name:
        return ""
    invalid_chars = '<>:"/\\|?*'
    cleaned = "".join("_" if (ch in invalid_chars or ord(ch) < 32) else ch for ch in str(name))
    cleaned = cleaned.strip().rstrip(". ")
    if not cleaned:
        return ""
    stem, ext = os.path.splitext(cleaned)
    if stem.upper() in _WINDOWS_RESERVED:
        cleaned = f"_{stem}{ext}"
    return cleaned


def format_eyp_date(date_str: str) -> str:
    """
    EYP veya EML tarih formatını yerel saat dilimine çevirerek kullanıcı dostu formata çevirir.
    Örnek: 2026-04-10T09:27:29Z -> 10.04.2026 12.27 (UTC+3)
    """
    if not date_str or date_str == "—":
        return "—"
    
    dt = None
    try:
        # 1. ISO-8601 (EYP Standart) dene
        clean_date = date_str.strip().replace('Z', '+00:00')
        dt = datetime.fromisoformat(clean_date)
    except Exception:
        try:
            # 2. RFC 2822 (EML/Email Standart) dene
            dt = email.utils.parsedate_to_datetime(date_str)
        except Exception:
            pass

    if dt:
        if dt.tzinfo is not None:
            dt = dt.astimezone()
        return dt.strftime("%d.%m.%Y %H.%M")
    
    # 3. Fallback: Manuel parçalama dene (2026-04-10T09:27...)
    try:
        if 'T' in date_str:
            parts = date_str.split('T')
            date_part = parts[0]
            time_part = parts[1][:5].replace(':', '.')
            y, m, d = date_part.split('-')
            return f"{d}.{m}.{y} {time_part}"
    except Exception:
        pass

    return date_str

