#!/usr/bin/env python3
"""
Wallapop Monitor — Interfaz Web
================================
Servidor FastAPI que expone el monitor con UI web y notificaciones
en el navegador via Server-Sent Events.

Uso directo:
    python web_app.py
    # o
    uvicorn web_app:app --host 0.0.0.0 --port 8080

Con Docker:
    docker compose up --build
"""

import json
import asyncio
import threading
import queue
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from datetime import datetime
from typing import AsyncGenerator

try:
    from fastapi import FastAPI, Body
    from fastapi.responses import HTMLResponse, StreamingResponse
    from fastapi.middleware.cors import CORSMiddleware
except ImportError:
    print("ERROR: Falta fastapi. Instálalo con: pip install fastapi uvicorn[standard]")
    sys.exit(1)

# Importar funciones del monitor principal
sys.path.insert(0, str(Path(__file__).parent))
from wallapop_monitor import (
    load_config, save_config, load_seen, save_seen,
    search_wallapop, matches_filters, is_sold_or_reserved,
    get_id, get_price, get_city, get_url, get_condition,
    get_item_images, check_item_sold,
    DEFAULT_CONFIG,
)

# ─── App ──────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(_app: FastAPI):
    global recent_items
    # Restore last known match items from disk
    if RECENT_PATH.exists():
        try:
            recent_items = json.loads(RECENT_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    # Auto-restart monitor if it was running when server last stopped
    if AUTOSTART_PATH.exists():
        try:
            data = json.loads(AUTOSTART_PATH.read_text(encoding="utf-8"))
            if data.get("autostart"):
                state._stop.clear()
                state.running = True
                state.thread  = threading.Thread(target=_monitor_loop, daemon=True)
                state.thread.start()
        except Exception:
            pass
    yield


app = FastAPI(title="Wallapop Monitor", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)

CONFIG_PATH    = Path("wallapop_config.json")
SEEN_PATH      = Path("seen_items.json")
AUTOSTART_PATH = Path("monitor_autostart.json")
RECENT_PATH    = Path("recent_items.json")

# ─── SSE pub/sub ──────────────────────────────────────────────

_subscribers: list[queue.Queue] = []
_subscribers_lock = threading.Lock()


def broadcast(event_type: str, data: dict) -> None:
    msg = f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
    with _subscribers_lock:
        dead = []
        for q in _subscribers:
            try:
                q.put_nowait(msg)
            except queue.Full:
                dead.append(q)
        for q in dead:
            _subscribers.remove(q)


# ─── Monitor state ────────────────────────────────────────────

class _State:
    running          = False
    thread: threading.Thread | None = None
    last_check: str | None = None
    total_seen       = 0
    matches_found    = 0
    last_scan_count  = 0
    last_scan_items: list = []
    _stop            = threading.Event()


state        = _State()
recent_items: list[dict] = []   # últimos 50 anuncios encontrados


def _log(msg: str, level: str = "info") -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    broadcast("log", {"ts": ts, "msg": msg, "level": level})
    print(f"[{ts}] [{level.upper()}] {msg}")


def _monitor_loop() -> None:
    config   = load_config(str(CONFIG_PATH))
    seen     = load_seen(str(SEEN_PATH))
    interval = max(30, int(config.get("check_interval_seconds", 60)))
    filters  = config.get("filters", {})
    first_run = len(seen) == 0
    state.total_seen = len(seen)

    _log(f"Monitor iniciado | búsqueda: '{config['keywords']}' | intervalo: {interval}s")

    while not state._stop.is_set():
        scan_start = time.monotonic()
        state.last_check = datetime.now().isoformat()
        _log("Comprobando Wallapop…")

        try:
            items = search_wallapop(config)
        except Exception as exc:
            _log(f"Error en búsqueda: {exc}", "error")
            state._stop.wait(interval)
            continue

        if not items:
            _log("Sin resultados o error de conexión.", "warn")
            state._stop.wait(interval)
            continue

        pre_scan_seen = set(seen)
        ts_now = datetime.now().strftime("%H:%M:%S")
        all_scan_entries: list[dict] = []
        new_matched_entries: list[dict] = []
        display_kws = [k.lower() for k in (config.get("display_any_keywords") or [])]

        for item in items:
            item_id = get_id(item)
            if not item_id:
                continue
            is_new_item = item_id not in pre_scan_seen
            is_match    = not first_run and matches_filters(item, filters)
            if is_new_item:
                seen.add(item_id)
            price     = get_price(item)
            price_str = f"{price:.0f} €" if price is not None else "?"

            # Skip sold/reserved items entirely (never show, but still track)
            if is_sold_or_reserved(item):
                if not is_new_item:
                    # Was previously visible — tell the browser to remove the card
                    broadcast("remove_item", {"id": item_id})
                continue

            # Hard exclusions — never show items matching these filters
            _title_l = " ".join((item.get("title") or "").lower().split())
            _desc_l  = " ".join((item.get("description") or "").lower().split())
            _text_l  = f"{_title_l} {_desc_l}"
            if any(kw.lower() in _text_l for kw in (filters.get("excluded_keywords") or [])):
                continue
            _excl1 = filters.get("title_first_word_exclude") or []
            if _excl1:
                _fw = _title_l.split()[0] if _title_l.split() else ""
                if any(_fw == x.lower() for x in _excl1):
                    continue

            # Display filter: skip items that don’t contain any display keyword
            # (matches always pass through so notifications work correctly)
            if display_kws and not is_match:
                title_low = " ".join((item.get("title") or "").lower().split())
                if not any(kw in title_low for kw in display_kws):
                    continue

            entry = {
                "id":          item_id,
                "title":       item.get("title", "Sin título"),
                "description": (item.get("description") or "")[:300],
                "price":       price,
                "price_str":   price_str,
                "city":        get_city(item) or "",
                "condition":   get_condition(item),
                "url":         get_url(item),
                "image":       item.get("image") or None,
                "ts":          ts_now,
                "is_new":      is_new_item and not first_run,
                "is_match":    is_match,
            }
            all_scan_entries.append(entry)
            if is_new_item and is_match:
                new_matched_entries.append(entry)

        save_seen(seen, str(SEEN_PATH))
        state.total_seen       = len(seen)
        state.last_scan_count  = len(all_scan_entries)
        state.last_scan_items  = all_scan_entries

        # Broadcast every item in this scan to the browser
        for entry in all_scan_entries:
            broadcast("scan_item", entry)

        # ── Comprobar items de recent_items que no aparecieron en este scan ──
        # Pueden haber sido vendidos/eliminados desde que se publicaron.
        if not first_run and recent_items:
            scanned_ids = {e["id"] for e in all_scan_entries}
            to_remove: list[str] = []
            for ri in list(recent_items):
                ri_id = ri.get("id", "")
                if ri_id and ri_id not in scanned_ids:
                    slug = (ri.get("url") or "").replace("https://es.wallapop.com/item/", "")
                    sold = check_item_sold(ri_id, slug)
                    if sold is True:   # vendido, reservado o eliminado
                        to_remove.append(ri_id)
            for rid in to_remove:
                recent_items[:] = [r for r in recent_items if r.get("id") != rid]
                broadcast("remove_item", {"id": rid})
                _log(f"Anuncio eliminado/vendido: {rid}", "warn")
            if to_remove:
                try:
                    RECENT_PATH.write_text(json.dumps(recent_items, ensure_ascii=False), encoding="utf-8")
                except Exception:
                    pass

        if first_run:
            _log(f"Base registrada: {len(seen)} anuncios ({len(all_scan_entries)} en este escaneo). Monitorizando…")
            first_run = False
        elif new_matched_entries:
            state.matches_found += len(new_matched_entries)
            for entry in new_matched_entries:
                recent_items.insert(0, entry)
                if len(recent_items) > 50:
                    recent_items.pop()
                _log(f"¡Nuevo anuncio! {entry['title']} — {entry['price_str']}", "match")
                broadcast("new_item", entry)
            try:
                RECENT_PATH.write_text(json.dumps(recent_items, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
        else:
            new_count = sum(1 for e in all_scan_entries if e["is_new"])
            _log(f"Sin coincidencias nuevas ({len(all_scan_entries)} anuncios, {new_count} nuevos).")

        state._stop.wait(max(5, interval - int(time.monotonic() - scan_start)))

    _log("Monitor detenido.")
    state.running = False


# ─── Endpoints ────────────────────────────────────────────────
@app.get("/sw.js")
async def service_worker():
    from fastapi.responses import Response
    js = """
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = e.notification.data && e.notification.data.url;
  if (url) e.waitUntil(clients.openWindow(url));
});
"""
    return Response(content=js, media_type="application/javascript",
                   headers={"Service-Worker-Allowed": "/"})
@app.get("/", response_class=HTMLResponse)
async def index():
    return HTMLResponse(
        (Path(__file__).parent / "templates" / "index.html").read_text(encoding="utf-8")
    )


@app.get("/api/status")
async def get_status():
    return {
        "running":          state.running,
        "last_check":       state.last_check,
        "total_seen":       state.total_seen,
        "matches_found":    state.matches_found,
        "last_scan_count":  state.last_scan_count,
    }


@app.get("/api/scan_items")
async def get_scan_items():
    return state.last_scan_items


@app.get("/api/items")
async def get_items():
    # Historical items are never "new" — only real-time SSE events carry that flag
    return [{**item, "is_new": False} for item in recent_items]


@app.get("/api/item_images/{item_id}")
async def item_images(item_id: str, slug: str = ""):
    """Devuelve todas las imágenes de un anuncio específico (carga bajo demanda)."""
    images = await asyncio.to_thread(get_item_images, item_id, slug)
    return {"images": images}


@app.get("/api/config")
async def get_config():
    return load_config(str(CONFIG_PATH))


@app.post("/api/config")
async def set_config(body: dict = Body(...)):
    save_config(body, str(CONFIG_PATH))
    return {"ok": True}


@app.post("/api/start")
async def start():
    if state.running:
        return {"ok": False, "msg": "Ya está corriendo"}
    AUTOSTART_PATH.write_text(json.dumps({"autostart": True}), encoding="utf-8")
    state._stop.clear()
    state.running = True
    state.thread  = threading.Thread(target=_monitor_loop, daemon=True)
    state.thread.start()
    return {"ok": True}


@app.post("/api/stop")
async def stop():
    AUTOSTART_PATH.write_text(json.dumps({"autostart": False}), encoding="utf-8")
    state._stop.set()
    return {"ok": True}


@app.post("/api/reset")
async def reset():
    if SEEN_PATH.exists():
        SEEN_PATH.unlink()
    state.total_seen = 0
    _log("Historial de anuncios borrado.")
    return {"ok": True}


@app.get("/events")
async def sse_events():
    client_q: queue.Queue = queue.Queue(maxsize=200)
    with _subscribers_lock:
        _subscribers.append(client_q)

    async def generator() -> AsyncGenerator[str, None]:
        yield ": connected\n\n"
        _idle_ticks = 0
        try:
            while True:
                try:
                    msg = client_q.get_nowait()
                    yield msg
                except queue.Empty:
                    await asyncio.sleep(0.2)
                    _idle_ticks += 1
                    if _idle_ticks >= 100:  # ~20 s
                        _idle_ticks = 0
                        yield ": ping\n\n"
        except (asyncio.CancelledError, GeneratorExit):
            pass
        finally:
            with _subscribers_lock:
                if client_q in _subscribers:
                    _subscribers.remove(client_q)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ─── Entry point ─────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080, log_level="warning")
