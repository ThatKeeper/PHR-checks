@echo off
setlocal
cd /d "%~dp0"
title PHR Consultas
rem ============================================================
rem  PHR Consultas - UN solo archivo para todo:
rem   - Primera vez: instala el servidor (llama a INSTALAR.bat).
rem   - Despues: abre el panel (abrir, copias, actualizar, celulares...).
rem ============================================================
if not exist "%~dp0.env" (
  call "%~dp0INSTALAR.bat"
  exit /b
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -LiteralPath '%~dp0windows' -File -ErrorAction SilentlyContinue | Unblock-File -ErrorAction SilentlyContinue"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\phr.ps1" menu
