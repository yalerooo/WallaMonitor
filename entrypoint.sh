#!/bin/sh
# Entrypoint para Fly.io.
# El volumen /data persiste entre deploys; /app es solo lectura (imagen Docker).
# Aquí se enlazan los archivos de estado al volumen y se carga la config.

set -e

DATA_DIR=/data

# ── 1. Crear archivos de estado si no existen en el volumen ──────────────────
for f in seen_items.json recent_items.json; do
    [ -f "$DATA_DIR/$f" ] || echo "[]" > "$DATA_DIR/$f"
done

# ── 2. Cargar wallapop_config.json ───────────────────────────────────────────
# Prioridad: archivo en volumen > variable WALLAPOP_CONFIG > ejemplo del repo
if [ ! -f "$DATA_DIR/wallapop_config.json" ]; then
    if [ -n "$WALLAPOP_CONFIG" ]; then
        echo "$WALLAPOP_CONFIG" > "$DATA_DIR/wallapop_config.json"
        echo "[entrypoint] Config cargada desde secret WALLAPOP_CONFIG"
    else
        cp /app/wallapop_config.example.json "$DATA_DIR/wallapop_config.json"
        echo "[entrypoint] AVISO: usando config de ejemplo. Sube tu config con: fly secrets set WALLAPOP_CONFIG='\$(cat wallapop_config.json)'"
    fi
fi

# ── 3. Sobreescribir deep_scan_playwright si se fuerza API-only ──────────────
if [ "$FORCE_API_ONLY" = "1" ]; then
    python3 -c "
import json, sys
path = '$DATA_DIR/wallapop_config.json'
with open(path) as f:
    cfg = json.load(f)
if cfg.get('deep_scan_playwright', True):
    cfg['deep_scan_playwright'] = False
    with open(path, 'w') as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    print('[entrypoint] deep_scan_playwright desactivado (FORCE_API_ONLY=1)')
"
fi

# ── 4. Enlazar archivos del volumen al directorio de trabajo ─────────────────
for f in wallapop_config.json seen_items.json recent_items.json; do
    rm -f "/app/$f"
    ln -s "$DATA_DIR/$f" "/app/$f"
done

# ── 5. Arrancar el servidor ──────────────────────────────────────────────────
exec python -m uvicorn web_app:app --host 0.0.0.0 --port 8080
