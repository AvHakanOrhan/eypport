@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo   EypPort v1.0.7 - Baslatiliyor...
echo   PySide6 Qt 6 Widgets
echo ========================================

set "PYTHON_EXE="

if exist "%~dp0.venv\Scripts\python.exe" (
    set "PYTHON_EXE="%~dp0.venv\Scripts\python.exe""
) else if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
    set "PYTHON_EXE="%LOCALAPPDATA%\Programs\Python\Python312\python.exe""
) else (
    for %%V in (3.12 3.11 3.13 3.10) do (
        if not defined PYTHON_EXE (
            py -%%V -c "import sys" >nul 2>&1
            if not errorlevel 1 set "PYTHON_EXE=py -%%V"
        )
    )
)

if not defined PYTHON_EXE (
    where python >nul 2>&1
    if not errorlevel 1 set "PYTHON_EXE=python"
)

if not defined PYTHON_EXE (
    echo [HATA] Calisan bir Python ortami bulunamadi.
    pause
    exit /b 1
)

echo Python: %PYTHON_EXE%
%PYTHON_EXE% "%~dp0main.py" %*

if errorlevel 1 (
    echo.
    echo [HATA] Uygulama basarili bir sekilde baslatilamadi veya hata vererek kapandi.
    echo Gereksinimleri kontrol edin: pip install -r requirements.txt
    pause
)
