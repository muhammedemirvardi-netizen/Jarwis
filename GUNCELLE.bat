@echo off
cd /d "%~dp0"
echo JARWIS - Arayuz dosyalarini dist klasorune kopyalaniyor...
set "TARGET=dist_ready\JarwisOmega\_internal"
if not exist "%TARGET%" set "TARGET=dist_fixed\JarwisOmega\_internal"
if not exist "%TARGET%" set "TARGET=dist\JarwisOmega\_internal"
if exist "%TARGET%" (
  copy /Y index.html index.css app.js hologram_globe.webm hologram_globe.mp4 "%TARGET%\"
  echo OK: %TARGET% guncellendi.
) else (
  echo UYARI: PyInstaller _internal klasoru bulunamadi. Once build_exe.bat calistirin.
)
echo.
echo Simdi su dosyayi calistirin:
echo   dist_ready\JarwisOmega\JarwisOmega.exe
echo.
pause
