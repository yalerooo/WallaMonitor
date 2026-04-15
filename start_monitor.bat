@echo off
chcp 65001 >nul
title Wallapop Monitor

echo ============================================================
echo   Wallapop Monitor — Buscador automático de anuncios
echo ============================================================
echo.

:: ── Comprobar Python ─────────────────────────────────────────
set PYTHON_CMD=
python --version >nul 2>&1
if %errorlevel% equ 0 set PYTHON_CMD=python & goto :python_ok
py --version >nul 2>&1
if %errorlevel% equ 0 set PYTHON_CMD=py & goto :python_ok

echo [ERROR] Python no encontrado en el PATH.
echo.
echo   Descarga e instala Python desde: https://www.python.org/downloads/
echo   Asegurate de marcar "Add Python to PATH" durante la instalacion.
echo.
pause
exit /b 1

:python_ok

for /f "tokens=*" %%v in ('%PYTHON_CMD% --version 2^>^&1') do echo   Python detectado: %%v
echo.

:: ── Instalar dependencias ─────────────────────────────────────
%PYTHON_CMD% -c "import requests" >nul 2>&1
if %errorlevel% equ 0 goto :deps_ok
echo [*] Instalando dependencia: requests ...
%PYTHON_CMD% -m pip install requests
if %errorlevel% neq 0 (
    echo [ERROR] No se pudo instalar 'requests'. Prueba manualmente: pip install requests
    pause
    exit /b 1
)
echo [*] Dependencias instaladas correctamente.
echo.
:deps_ok

:: ── Instalar cloudscraper si falta ───────────────────────────
%PYTHON_CMD% -c "import cloudscraper" >nul 2>&1
if %errorlevel% equ 0 goto :cscraper_ok
echo [*] Instalando cloudscraper (bypass Cloudflare) ...
%PYTHON_CMD% -m pip install cloudscraper
if %errorlevel% neq 0 echo [AVISO] No se pudo instalar cloudscraper.
:cscraper_ok

:: ── Instalar Playwright si falta ─────────────────────────────
%PYTHON_CMD% -c "import playwright" >nul 2>&1
if %errorlevel% equ 0 goto :pw_lib_ok
echo [*] Instalando playwright ...
%PYTHON_CMD% -m pip install playwright
if %errorlevel% neq 0 (
    echo [AVISO] No se pudo instalar playwright.
    goto :pw_done
)
:pw_lib_ok

:: ── Instalar Chromium si falta ───────────────────────────────
%PYTHON_CMD% -c "from playwright.sync_api import sync_playwright; p=sync_playwright().start(); b=p.chromium.launch(headless=True); b.close(); p.stop()" >nul 2>&1
if %errorlevel% equ 0 goto :pw_done
echo [*] Instalando navegador Chromium (solo la primera vez, ~130 MB) ...
%PYTHON_CMD% -m playwright install chromium
:pw_done

:: ── Crear configuración si no existe ─────────────────────────
if not exist "wallapop_config.json" (
    echo [*] Creando wallapop_config.json por primera vez...
    %PYTHON_CMD% wallapop_monitor.py --setup
    echo.
    echo [!] Edita el archivo wallapop_config.json para ajustar tus filtros.
    echo     Luego vuelve a ejecutar este script.
    echo.
    pause
    exit /b 0
)

:: ── Menú rápido ───────────────────────────────────────────────
echo Opciones:
echo   [1] Iniciar monitor (normal)
echo   [2] Iniciar monitor + borrar historial de anuncios vistos
echo   [3] Test (comprobar que la conexion funciona)
echo   [4] Abrir wallapop_config.json para editar
echo   [5] Instalar navegador Chromium (necesario la primera vez)
echo.
set /p opcion="Elige una opción [1-4] o pulsa Enter para iniciar: "

if "%opcion%"=="2" (
    %PYTHON_CMD% wallapop_monitor.py --reset
    echo.
)
if "%opcion%"=="3" (
    %PYTHON_CMD% wallapop_monitor.py --test
    echo.
    pause
    exit /b 0
)
if "%opcion%"=="4" (
    start notepad wallapop_config.json
    exit /b 0
)
if "%opcion%"=="5" (
    %PYTHON_CMD% wallapop_monitor.py --install-browser
    echo.
    pause
    exit /b 0
)

:: ── Arrancar el monitor ───────────────────────────────────────
echo.
echo [*] Iniciando monitor. Presiona Ctrl+C para detener.
echo.
%PYTHON_CMD% wallapop_monitor.py --config wallapop_config.json --seen seen_items.json

echo.
echo [*] Monitor detenido.
pause
