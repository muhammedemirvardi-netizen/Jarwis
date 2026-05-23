@echo off
cd /d "%~dp0"
echo [JARWIS] PyInstaller ile yeniden derleniyor...
python -m PyInstaller JarwisOmega.spec --noconfirm --distpath dist_fixed --workpath build_fixed
if errorlevel 1 (
  echo [HATA] Derleme basarisiz.
  pause
  exit /b 1
)
echo.
echo [OK] Yeni exe: dist_fixed\JarwisOmega\JarwisOmega.exe
echo Arayuz dosyalari _internal klasorune kopyalandi.
pause
