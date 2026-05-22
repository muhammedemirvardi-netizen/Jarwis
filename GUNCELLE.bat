@echo off
cd /d "%~dp0"
echo JARWIS - Arayuz dosyalarini dist klasorune kopyalaniyor...
if exist "dist\JarwisOmega\_internal" (
  copy /Y index.html index.css app.js hologram_globe.webm hologram_globe.mp4 "dist\JarwisOmega\_internal\"
  echo OK: dist\JarwisOmega\_internal guncellendi.
) else (
  echo UYARI: dist\JarwisOmega\_internal bulunamadi. Once build_exe.bat calistirin.
)
echo.
echo Simdi su dosyayi calistirin:
echo   dist\JarwisOmega\JarwisOmega.exe
echo.
pause
