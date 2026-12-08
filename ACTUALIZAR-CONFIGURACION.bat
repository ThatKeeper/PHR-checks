@echo off
cd /d "%~dp0"
echo 1/2 Actualizando la configuracion de red del servidor (IP principal)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\phr.ps1" ip
echo.
echo 2/2 Renovando y comprobando el certificado (se pedira permiso de administrador)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\phr.ps1" certificado
