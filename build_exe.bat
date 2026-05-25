@echo off
setlocal EnableExtensions
cd /d "%~dp0"
echo [JARWIS] Portable EXE paketi temizden derleniyor...
python -c "import PyInstaller, PyQt6.QtWebEngineWidgets, fastapi, uvicorn, psutil, websockets" >nul 2>nul
if errorlevel 1 (
  echo [HATA] Build bagimliliklari eksik. Once sunlari calistirin:
  echo   python -m pip install -r requirements.txt
  echo   python -m pip install -r requirements-stt.txt
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\clean_build_output.ps1
if errorlevel 1 (
  echo [HATA] Eski build ciktilari temizlenemedi.
  pause
  exit /b 1
)
python -m PyInstaller JarwisOmega.spec --clean --noconfirm --distpath dist_portable --workpath build_portable
if errorlevel 1 (
  echo [HATA] Derleme basarisiz.
  pause
  exit /b 1
)
copy /Y index.html index.css app.js hologram_globe.webm hologram_globe.mp4 "dist_portable\JarwisOmega\_internal\" >nul
python scripts\smoke_test.py --require-build
if errorlevel 1 (
  echo [HATA] Smoke test basarisiz. Paket yayinlanmadi.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\package_portable.ps1
if errorlevel 1 (
  echo [HATA] Portable ZIP olusturulamadi.
  pause
  exit /b 1
)
echo.
echo [OK] Yeni exe: dist_portable\JarwisOmega\JarwisOmega.exe
echo [OK] Python gerektirmeyen portable klasor: dist_portable\JarwisOmega
echo [OK] Dagitim ZIP'i: release\JarwisOmega_Portable.zip
pause
