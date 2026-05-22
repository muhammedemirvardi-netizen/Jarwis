@echo off
title JARWIS Local-Link v7.0
color 0B
echo.
echo  ==========================================
echo    JARWIS OMEGA v7.0 — Local-Link Server
echo  ==========================================
echo.

cd /d "%~dp0"

echo [*] Starting Local-Link on http://127.0.0.1:8888
echo [*] JarwisOmega.exe zaten sunucuyu kendi icinde baslatir.
echo [*] Bu bat sadece ayri sunucu testi icindir.
echo.

python main_link.py

pause
