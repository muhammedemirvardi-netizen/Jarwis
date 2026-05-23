@echo off
cd /d "%~dp0"
echo [JARWIS] PyInstaller ile yeniden derleniyor...
python -m PyInstaller JarwisOmega.spec --noconfirm --distpath dist_ready --workpath build_ready
if errorlevel 1 (
  echo [HATA] Derleme basarisiz.
  pause
  exit /b 1
)
echo.
echo [OK] Yeni exe: dist_ready\JarwisOmega\JarwisOmega.exe
echo Arayuz dosyalari _internal klasorune kopyalandi.
pause
