"""
msix.py — MSIX / Microsoft Store Paketleme Algılama

Uygulamanın Microsoft Store (MSIX) konteyneri içinde çalışıp
çalışmadığını Windows AppModel API veya ortam değişkenleriyle tespit eder.
"""

from __future__ import annotations

import os
import sys


def is_msix_packaged() -> bool:
    """Uygulama MSIX (Microsoft Store) paketi içinde mi çalışıyor?"""
    if sys.platform != "win32":
        return False

    if os.environ.get("APPX_PACKAGE_FULL_NAME") or os.environ.get("PACKAGE_FAMILY_NAME"):
        return True

    try:
        import ctypes

        length = ctypes.c_uint32(0)
        rc = ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)

        APPMODEL_ERROR_NO_PACKAGE = 15700
        ERROR_INSUFFICIENT_BUFFER = 122

        if rc == APPMODEL_ERROR_NO_PACKAGE:
            return False
        if rc in (0, ERROR_INSUFFICIENT_BUFFER):
            return True
    except Exception:
        return False

    return False
