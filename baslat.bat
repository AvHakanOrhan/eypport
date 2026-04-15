@echo off
echo ========================================
echo   EYP-Bak v1.0 - Baslatiliyor...
echo   PySide6 Qt 6 Widgets
echo ========================================
py main.py %*
if errorlevel 1 (
    echo.
    echo [HATA] Uygulama basarili bir sekilde baslatilamadi veya hata vererek kapandi.
    echo Gereksinimleri kontrol edin: pip install -r requirements.txt
)
pause
