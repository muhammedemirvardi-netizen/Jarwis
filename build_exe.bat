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
copy /Y index.html index.css app.js mobile.html mobile.css mobile.js automation_templates.json hologram_globe.webm hologram_globe.mp4 hologram_globe_mini.gif "dist_portable\JarwisOmega\_internal\" >nul
python scripts\smoke_test.py --require-build
if errorlevel 1 (
  echo [HATA] Smoke test basarisiz. Paket yayinlanmadi.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_installer.ps1
if errorlevel 1 (
  echo [HATA] Installer EXE olusturulamadi.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$root=(Resolve-Path '.').Path; foreach($name in 'build_portable','dist_portable','build_installer_payload','build_installer_bootstrap','build_installer.sed'){ $p=Join-Path $root $name; if(Test-Path -LiteralPath $p){ Remove-Item -LiteralPath $p -Recurse -Force } }"
if errorlevel 1 (
  echo [HATA] Gecici build dosyalari temizlenemedi.
  pause
  exit /b 1
)
echo.
echo [OK] Tek dosya installer: release\JarwisOmega_Setup.exe
echo [OK] Gecici build klasorleri temizlendi. Kullaniciya sadece bu EXE verilir.
pause
