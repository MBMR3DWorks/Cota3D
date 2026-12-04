@echo off
setlocal
cd /d "%~dp0"
echo ====================================================
echo   Compilando Cota3D v1.0.1 (Portable + Instalador)
echo ====================================================

if not exist ".build_venv\Scripts\pyinstaller.exe" (
    echo [ERROR] No se encontro .build_venv. Ejecuta primero la instalacion de dependencias.
    pause
    exit /b 1
)

echo [1/3] Compilando ejecutable standalone Cota3D.exe...
".build_venv\Scripts\pyinstaller.exe" --noconfirm --clean "Cota3D.spec"
if errorlevel 1 (
    echo [ERROR] Fallo PyInstaller.
    pause
    exit /b 1
)

if not exist "release" mkdir "release"

echo [2/3] Empaquetando Cota3D_v1.0.1_Portable_Win64.zip...
powershell -NoProfile -Command "if (Test-Path '.\release\Cota3D_v1.0.1_Portable_Win64.zip') { Remove-Item -Force '.\release\Cota3D_v1.0.1_Portable_Win64.zip' }; Compress-Archive -Path '.\dist\Cota3D' -DestinationPath '.\release\Cota3D_v1.0.1_Portable_Win64.zip' -CompressionLevel Optimal"

echo [3/3] Compilando instalador con Inno Setup 6 (si esta instalado)...
set "ISCC="
if exist "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if defined ISCC (
    "%ISCC%" "Cota3D_Setup.iss"
    echo [OK] Instalador generado en release\Instalar_Cota3D_v1.0.1.exe
) else (
    echo [AVISO] Inno Setup 6 no detectado. Instala Inno Setup 6 para generar el instalador.
)

echo ====================================================
echo   LISTO! Archivos generados en la carpeta release\
echo ====================================================
pause
