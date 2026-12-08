@echo off
setlocal
cd /d "%~dp0"
echo ============================================================
echo   Construyendo PHR-Contable-Setup.exe
echo ============================================================
echo.

call :buscar
if defined ISCC goto compilar

echo Inno Setup no esta instalado. Instalandolo con winget (gratis)...
winget install -e --id JRSoftware.InnoSetup --silent --accept-package-agreements --accept-source-agreements
call :buscar
if defined ISCC goto compilar

echo.
echo No se pudo instalar Inno Setup automaticamente.
echo Descargalo de https://jrsoftware.org/isdl.php , instalalo y vuelve a ejecutar este archivo.
pause
exit /b 1

:compilar
echo Usando: %ISCC%
"%ISCC%" "%~dp0PHR-Contable-Setup.iss"
if errorlevel 1 (
  echo.
  echo ERROR al compilar. Revisa el mensaje de arriba.
  pause
  exit /b 1
)
echo.
echo LISTO: %~dp0Output\PHR-Contable-Setup.exe
explorer "%~dp0Output"
pause
exit /b 0

:buscar
set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
exit /b 0
