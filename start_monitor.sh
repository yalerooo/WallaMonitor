#!/usr/bin/env bash
# ============================================================
#   Wallapop Monitor — Buscador automático de anuncios
# ============================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "============================================================"
echo "  Wallapop Monitor — Buscador automático de anuncios"
echo "============================================================"
echo ""

# ── Comprobar Python 3 ────────────────────────────────────────
if ! command -v python3 &>/dev/null; then
    echo "[ERROR] Python 3 no encontrado."
    echo ""
    echo "  Instálalo con uno de estos comandos:"
    echo "    Ubuntu/Debian : sudo apt install python3 python3-pip"
    echo "    Fedora        : sudo dnf install python3 python3-pip"
    echo "    Arch          : sudo pacman -S python python-pip"
    exit 1
fi

PYTHON_VER=$(python3 --version 2>&1)
echo "  Python detectado: $PYTHON_VER"
echo ""

# ── Comprobar notify-send (notificaciones de escritorio) ──────
if ! command -v notify-send &>/dev/null; then
    echo "[AVISO] 'notify-send' no encontrado. Las notificaciones de escritorio no funcionarán."
    echo "  Instálalo con:"
    echo "    Ubuntu/Debian : sudo apt install libnotify-bin"
    echo "    Fedora        : sudo dnf install libnotify"
    echo ""
fi

# ── Instalar dependencias ─────────────────────────────────────
if ! python3 -c "import requests" &>/dev/null; then
    echo "[*] Instalando dependencia: requests ..."
    pip3 install --user requests
    echo "[*] Dependencias instaladas."
    echo ""
fi

# ── Crear configuración si no existe ─────────────────────────
if [ ! -f "wallapop_config.json" ]; then
    echo "[*] Creando wallapop_config.json por primera vez..."
    python3 wallapop_monitor.py --setup
    echo ""
    echo "[!] Edita wallapop_config.json para ajustar tus filtros."
    echo "    Luego vuelve a ejecutar este script."
    echo ""
    exit 0
fi

# ── Menú rápido ───────────────────────────────────────────────
echo "Opciones:"
echo "  [1] Iniciar monitor (normal)"
echo "  [2] Iniciar monitor + borrar historial de anuncios vistos"
echo "  [3] Test de API (comprobar conexión)"
echo "  [4] Editar wallapop_config.json"
echo ""
read -rp "Elige una opción [1-4] o pulsa Enter para iniciar: " opcion

case "$opcion" in
    2)
        python3 wallapop_monitor.py --reset
        echo ""
        ;;
    3)
        python3 wallapop_monitor.py --test
        echo ""
        exit 0
        ;;
    4)
        if command -v xdg-open &>/dev/null; then
            xdg-open wallapop_config.json
        elif command -v gedit &>/dev/null; then
            gedit wallapop_config.json &
        elif command -v nano &>/dev/null; then
            nano wallapop_config.json
        else
            echo "[*] Abre wallapop_config.json con tu editor de texto preferido."
        fi
        exit 0
        ;;
esac

# ── Arrancar el monitor ───────────────────────────────────────
echo ""
echo "[*] Iniciando monitor. Presiona Ctrl+C para detener."
echo ""
python3 wallapop_monitor.py --config wallapop_config.json --seen seen_items.json

echo ""
echo "[*] Monitor detenido."
