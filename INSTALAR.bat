@echo off
setlocal
cd /d "%~dp0"
title Instalador de PHR Contable
echo ============================================================
echo   PHR Contable - instalacion del servidor local
echo ============================================================
echo.
echo Como se conectaran los dispositivos a este servidor?
echo.
echo   1 = HTTPS (recomendado): cifrado y camara del celular
echo   2 = HTTP : mas simple, sin cifrado, sin camara en el celular
echo.
choice /c 12 /n /m "Elige 1 o 2: "
if errorlevel 2 (set "MODO=http") else (set "MODO=https")
echo.
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -LiteralPath '%~dp0' -Recurse -File -ErrorAction SilentlyContinue | Unblock-File -ErrorAction SilentlyContinue"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\instalar.ps1" -Modo %MODO%
