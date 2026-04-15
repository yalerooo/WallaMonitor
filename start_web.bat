@echo off
chcp 65001 >nul
title Wallapop Monitor — Web

echo ============================================================
echo   Wallapop Monitor — Interfaz Web
echo ============================================================
echo.

:: ── Detectar Python ──────────────────────────────────────────
set PYTHON_CMD=
python --version >nul 2>&1
if %errorlevel% equ 0 set PYTHON_CMD=python & goto :python_ok
py --version >nul 2>&1
if %errorlevel% equ 0 set PYTHON_CMD=py & goto :python_ok

echo [ERROR] Python no encontrado en el PATH.
pause
exit /b 1
:python_ok
for /f "tokens=*" %%v in ('%PYTHON_CMD% --version 2^>^&1') do echo   Python: %%v

:: ── Instalar dependencias ─────────────────────────────────────
echo [*] Comprobando dependencias...
%PYTHON_CMD% -m pip install -q requests cloudscraper "fastapi>=0.104" "uvicorn[standard]"

:: ── Playwright ────────────────────────────────────────────────
%PYTHON_CMD% -c "import playwright" >nul 2>&1
if %errorlevel% neq 0 (
    echo [*] Instalando playwright...
    %PYTHON_CMD% -m pip install playwright
)
%PYTHON_CMD% -c "from playwright.sync_api import sync_playwright; p=sync_playwright().start(); b=p.chromium.launch(headless=True); b.close(); p.stop()" >nul 2>&1
if %errorlevel% neq 0 (
    echo [*] Instalando navegador Chromium...
    %PYTHON_CMD% -m playwright install chromium
)

:: ── Configuración inicial ─────────────────────────────────────
if not exist "wallapop_config.json" (
    %PYTHON_CMD% wallapop_monitor.py --setup >nul
)

:: ── Abrir navegador y arrancar servidor ───────────────────────
echo.
echo [*] Servidor web: http://localhost:8080
echo [*] Presiona Ctrl+C para detener.
echo.
start "" "http://localhost:8080"
%PYTHON_CMD% -m uvicorn web_app:app --host 0.0.0.0 --port 8080

pause
