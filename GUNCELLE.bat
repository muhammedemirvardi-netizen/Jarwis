@echo off
setlocal EnableExtensions
cd /d "%~dp0"
echo JARWIS - Arayuz dosyalari guncelleniyor...
set "TARGET=dist_portable\JarwisOmega\_internal"
if not exist "%TARGET%" (
  echo [HATA] dist_portable paketi bulunamadi. Once build_exe.bat calistirin.
  pause
  exit /b 1
)
copy /Y index.html index.css app.js hologram_globe.webm hologram_globe.mp4 hologram_globe_mini.gif "%TARGET%\"
python scripts\smoke_test.py --require-build
if errorlevel 1 (
  echo [HATA] Guncelleme sonrasi paket dogrulamasi basarisiz.
  pause
  exit /b 1
)
echo OK: %TARGET% guncellendi.
echo.
echo Simdi su dosyayi calistirin:
echo   dist_portable\JarwisOmega\JarwisOmega.exe
echo.
pause
