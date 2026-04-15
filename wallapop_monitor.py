#!/usr/bin/env python3
"""
Wallapop Monitor - Notificador automático de anuncios
=====================================================
Monitoriza Wallapop periódicamente y envía notificaciones de escritorio
cuando aparece un anuncio nuevo que cumple tus filtros.

Uso:
    python wallapop_monitor.py                          # Arranca el monitor
    python wallapop_monitor.py --setup                  # Crea config por defecto
    python wallapop_monitor.py --reset                  # Borra anuncios vistos
    python wallapop_monitor.py --test                   # Test de la API sin notificar
    python wallapop_monitor.py --config mi_config.json  # Config personalizada
"""

import json
import re
import time
import os
import sys
import platform
import argparse
import subprocess
from pathlib import Path
from datetime import datetime

try:
    import requests
except ImportError:
    print("ERROR: Falta la librería 'requests'.")
    print("Instálala con:  pip install requests")
    sys.exit(1)


# ─── Versión y constantes ────────────────────────────────────────────────────

VERSION = "1.4.0"

WEB_SEARCH_URL  = "https://es.wallapop.com/search"
API_SEARCH_URL  = "https://api.wallapop.com/api/v3/search"
ITEM_BASE_URL   = "https://es.wallapop.com/item/"

API_HEADERS = {
    "X-DeviceOS":   "0",
    "User-Agent":   (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept":        "application/json, text/plain, */*",
    "Accept-Language": "es-ES,es;q=0.9",
    "Origin":        "https://es.wallapop.com",
    "Referer":       "https://es.wallapop.com/",
}

HEADERS = {
    "Accept":          "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "User-Agent":      (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Cache-Control":   "no-cache",
    "Pragma":          "no-cache",
    "Sec-Fetch-Dest":  "document",
    "Sec-Fetch-Mode":  "navigate",
    "Sec-Fetch-Site":  "none",
    "Upgrade-Insecure-Requests": "1",
}

# Mapeo de nombres de condición en español / inglés → valores de la API
CONDITIONS_MAP = {
    "nuevo":                  "new",
    "new":                    "new",
    "como_nuevo":             "as_good_as_new",
    "como nuevo":             "as_good_as_new",
    "as_good_as_new":         "as_good_as_new",
    "en_buen_estado":         "good",
    "buen estado":            "good",
    "good":                   "good",
    "aceptable":              "fair",
    "fair":                   "fair",
    "muy_usado":              "has_given_all_it_could",
    "muy usado":              "has_given_all_it_could",
    "has_given_all_it_could": "has_given_all_it_could",
}

# Configuración por defecto — se guarda en wallapop_config.json al hacer --setup
DEFAULT_CONFIG = {
    "_comentario": "Edita este archivo para ajustar tu búsqueda y filtros.",
    "keywords":              "nintendo new 3ds",
    "extra_keywords":        ["new nintendo 3ds", "n3ds", "new 3ds xl"],
    "_ayuda_extra_keywords": "Búsquedas adicionales que se combinan con 'keywords'. Los duplicados se eliminan automáticamente.",
    "category_id":           "24200",
    "order_by":              "newest",
    "check_interval_seconds": 60,
    "latitude":              None,
    "longitude":             None,
    "_ayuda_ubicacion":      "Pon latitud y longitud para búsquedas por zona. Ej: latitude: 40.4165, longitude: -3.70256",
    "display_any_keywords":  [],
    "_ayuda_display":        "Solo se muestran anuncios cuyo título contenga alguna de estas palabras. Vacío = mostrar todo.",
    "deep_scan_playwright":  True,
    "_ayuda_deep_scan":      "Si es true, además de la API rápida también usa el navegador para encontrar anuncios editados recientemente. Más lento pero más completo.",
    "filters": {
        "_comentario_filtros": (
            "max_price/min_price en euros. "
            "conditions: nuevo, como_nuevo, en_buen_estado, aceptable, muy_usado. "
            "location_city: nombre de la ciudad (null para cualquier lugar). "
            "required_keywords: palabras que DEBEN aparecer en el título/descripción. "
            "excluded_keywords: palabras que NO deben aparecer."
        ),
        "max_price":          170,
        "min_price":          100,
        "required_keywords":  [],
        "required_any_keywords": [
            "consola", "xl", "ll", "new 3ds", "3ds xl", "3ds ll",
            "new nintendo", "n3ds"
        ],
        "excluded_keywords":  [
            "roto", "rota", "piezas", "averiado", "averiada",
            "no enciende", "no arranca", "no carga", "no cargа",
            "no lee", "no funciona", "no abre",
            "broken", "para piezas", "para repuestos",
            "fallo", "falla", "defectuoso", "defectuosa",
            "pantalla rota", "pantalla rayada", "pantalla partida",
            "bisagra", "grieta", "raspado", "golpe",
            "eshop", "codigo", "código", "dlc", "descarga",
            "2ds", "new 2ds", "new2ds"
        ],
        "conditions":         [],
        "location_city":      None,
        "max_distance_km":    None,
        "excluded_sellers":   [],
        "title_first_word_exclude": []
    },
    "notifications": {
        "desktop":      True,
        "sound":        True,
        "open_browser": False,
        "telegram": {
            "_comentario": "Pon enabled en true y rellena bot_token y chat_id para recibir mensajes de Telegram.",
            "enabled":    False,
            "bot_token":  "TU_BOT_TOKEN_AQUI",
            "chat_id":    "TU_CHAT_ID_AQUI"
        }
    }
}


# ─── Configuración ───────────────────────────────────────────────────────────

def load_config(config_path: str) -> dict:
    path = Path(config_path)
    if not path.exists():
        print(f"[!] No se encontró '{config_path}'. Creando configuración por defecto...")
        save_config(DEFAULT_CONFIG, config_path)
        print(f"[!] Edita '{config_path}' para personalizar tu búsqueda y filtros.")
        print()
    with open(path, "r", encoding="utf-8") as f:
        user_config = json.load(f)
    return _deep_merge(DEFAULT_CONFIG, user_config)


def save_config(config: dict, config_path: str) -> None:
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)


def _deep_merge(base: dict, override: dict) -> dict:
    result = base.copy()
    for key, val in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(val, dict):
            result[key] = _deep_merge(result[key], val)
        else:
            result[key] = val
    return result


# ─── Anuncios vistos ─────────────────────────────────────────────────────────

def load_seen(path: str) -> set:
    p = Path(path)
    if not p.exists():
        return set()
    with open(p, "r", encoding="utf-8") as f:
        data = json.load(f)
    return set(data.get("seen_ids", []))


def save_seen(seen: set, path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"seen_ids": list(seen), "updated": datetime.now().isoformat()}, f, indent=2)


# ─── Scraping de Wallapop ────────────────────────────────────────────────────

_NEXT_DATA_RE = re.compile(
    r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
    re.DOTALL,
)
_ITEM_LINK_RE = re.compile(
    r'href=["\']https?://es\.wallapop\.com/item/([\w-]+-?(\d{7,}))["\']',
    re.IGNORECASE,
)


def _has_playwright() -> bool:
    try:
        from playwright.sync_api import sync_playwright  # noqa
        return True
    except ImportError:
        return False


def _search_with_playwright(params: dict, debug: bool = False) -> list:
    """
    Lanza Chromium headless, navega a la página de búsqueda y extrae
    los anuncios directamente del DOM renderizado.
    Nota: solo se usa como fallback en _search_wallapop_single; la función
    principal search_wallapop usa _search_all_keywords_playwright que es más eficiente.
    """
    from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

    search_url = WEB_SEARCH_URL + "?" + "&".join(f"{k}={v}" for k, v in params.items())

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"],
        )
        ctx = browser.new_context(
            user_agent=HEADERS["User-Agent"],
            locale="es-ES",
            viewport={"width": 1280, "height": 900},
            extra_http_headers={"Accept-Language": "es-ES,es;q=0.9,en;q=0.8"},
        )
        page = ctx.new_page()

        try:
            page.goto(search_url, wait_until="domcontentloaded", timeout=30_000)
            page.wait_for_selector('a[href^="/item/"]', timeout=15_000)
        except (PWTimeout, Exception) as e:
            if debug:
                print(f"[DEBUG] Playwright nav error: {e}")

        # Scroll para cargar lazy items — máx 5 rondas, para tras 2 estancadas
        prev_count = 0
        stale = 0
        for _r in range(5):
            for sel in ['button:has-text("Cargar más")', 'walla-button[text="Cargar más"]']:
                try:
                    btn = page.locator(sel).first
                    if btn.count() > 0:
                        btn.scroll_into_view_if_needed(timeout=1_500)
                        btn.click(timeout=2_000)
                        page.wait_for_timeout(1_200)
                        break
                except Exception:
                    pass
            page.evaluate("window.scrollBy(0, window.innerHeight * 3)")
            page.wait_for_timeout(700)
            cur = page.evaluate("document.querySelectorAll('a[href^=\"/item/\"]').length")
            if debug:
                print(f"[DEBUG] Ronda {_r+1}: {cur} items en DOM")
            if cur == prev_count:
                stale += 1
                if stale >= 2:
                    break
            else:
                stale = 0
            prev_count = cur

        if debug:
            Path("debug_rendered.html").write_text(page.content(), encoding="utf-8")
            print(f"[DEBUG] DOM guardado en debug_rendered.html")

        items = _extract_items_from_page(page)
        browser.close()

    return items

_EXTRACT_ITEMS_JS = """
() => {
    const results = [];
    const seen   = new Set();
    const links  = document.querySelectorAll('a[href^="/item/"]');
    for (const link of links) {
        const href  = link.getAttribute('href') || '';
        const title = link.getAttribute('title') || link.getAttribute('aria-label') || '';
        if (!href || !title) continue;
        const slug    = href.replace('/item/', '');
        const idMatch = slug.match(/(\\d{7,})$/);
        if (!idMatch) continue;
        const id = idMatch[1];
        if (seen.has(id)) continue;
        seen.add(id);
        let price = null;
        const priceEl = link.querySelector('strong[aria-label="Item price"]');
        if (priceEl) {
            const raw = (priceEl.innerText || priceEl.textContent || '')
                .replace(/[^\\d,.]/g, '').replace(',', '.');
            const p = parseFloat(raw);
            if (!isNaN(p)) price = p;
        }
        // Buscar badges dentro del link Y en el contenedor padre de la tarjeta
        // (Wallapop a veces pone el badge fuera del <a>)
        const cardContainer = link.closest('article, li, [class*="Card"], [class*="card"], [class*="Item"]') || link.parentElement;
        const badgeSources = cardContainer ? cardContainer.querySelectorAll('wallapop-badge') : link.querySelectorAll('wallapop-badge');
        const allBadges = [...new Set([...link.querySelectorAll('wallapop-badge'), ...badgeSources])];
        const reserved = allBadges.some(b => (b.getAttribute('badge-type') || '') === 'reserved');
        const sold     = allBadges.some(b => ['sold','bump_sold','sold_reserved'].includes(b.getAttribute('badge-type') || ''));
        let image = null;
        const imgEl = link.querySelector('img');
        if (imgEl) {
            image = imgEl.getAttribute('src') || imgEl.getAttribute('data-src') || null;
            if (!image || image.startsWith('data:')) {
                const srcset = imgEl.getAttribute('srcset') || imgEl.getAttribute('data-srcset') || '';
                if (srcset) {
                    const first = srcset.trim().split(/[,\\s]+/)[0];
                    if (first && !first.startsWith('data:')) image = first;
                }
            }
            if (image && image.startsWith('data:')) image = null;
        }
        results.push({ id, title, web_slug: slug, price, image, flags: { reserved, sold } });
    }
    return results;
}
"""


def _extract_items_from_page(page) -> list:
    """Extrae items del DOM de una página Playwright ya cargada."""
    try:
        items = page.evaluate(_EXTRACT_ITEMS_JS)
        return items if items else []
    except Exception:
        return []


def _build_session():
    """Crea una sesión HTTP. Usa cloudscraper si está disponible para bypasear Cloudflare."""
    try:
        import cloudscraper
        session = cloudscraper.create_scraper(
            browser={"browser": "chrome", "platform": "windows", "mobile": False},
        )
        for k, v in HEADERS.items():
            session.headers[k] = v
        return session
    except Exception:
        pass

    session = requests.Session()
    session.headers.update(HEADERS)
    try:
        session.get("https://es.wallapop.com/", timeout=15)
    except Exception:
        pass
    return session


_session = None

ITEM_API_URL = "https://api.wallapop.com/api/v3/items"


def check_item_sold(item_id: str, web_slug: str = "") -> bool | None:
    """
    Comprueba si un anuncio concreto está vendido o reservado consultando
    la API de detalle de Wallapop.
    Retorna True (vendido/reservado), False (activo) o None (no se pudo comprobar).
    """
    slug = web_slug or item_id
    try:
        # Primero intentar con el slug numérico
        numeric = re.search(r'(\d{7,})$', slug)
        check_ids = []
        if numeric:
            check_ids.append(numeric.group(1))
        if item_id and item_id not in check_ids:
            check_ids.append(item_id)

        for cid in check_ids:
            resp = requests.get(
                f"{ITEM_API_URL}/{cid}",
                headers=API_HEADERS,
                timeout=10,
            )
            if resp.status_code == 404:
                return True   # Eliminado = ya no está disponible
            if resp.status_code == 200:
                data = resp.json()
                # Buscar dentro de la respuesta el objeto del item
                item_data = (
                    (data.get("data") or {}).get("item")
                    or data.get("item")
                    or data
                )
                return is_sold_or_reserved(item_data)
        return None
    except Exception:
        return None


def _search_with_api(config: dict, keywords: list, debug: bool = False) -> list:
    """
    Usa la API JSON de Wallapop directamente — mucho más rápido que Playwright.
    Devuelve lista de items (ya con descripción, ciudad, etc.) o [] si falla.
    """
    f = config.get("filters", {})
    seen_ids: dict = {}

    for kw in keywords:
        params: dict = {
            "source":       "search_box",
            "keywords":     kw,
            "order_by":     config.get("order_by", "newest"),
            "language":     "es_ES",
            "section_type": "organic_search_results",
        }
        if config.get("category_id"):
            params["category_ids"] = config["category_id"]
        if f.get("min_price") is not None:
            params["min_sale_price"] = f["min_price"]
        if f.get("max_price") is not None:
            params["max_sale_price"] = f["max_price"]
        if config.get("latitude") and config.get("longitude"):
            params["latitude"]  = config["latitude"]
            params["longitude"] = config["longitude"]
        if f.get("max_distance_km"):
            params["distance_in_km"] = f["max_distance_km"]
        conditions = f.get("conditions") or []
        if conditions:
            params["condition"] = ",".join(CONDITIONS_MAP.get(c.lower(), c.lower()) for c in conditions)

        try:
            resp = requests.get(API_SEARCH_URL, params=params, headers=API_HEADERS, timeout=15)
            if resp.status_code != 200:
                if debug:
                    print(f"[DEBUG] API status {resp.status_code} para kw='{kw}'")
                return []  # API bloqueada — señal para usar Playwright
            data  = resp.json()
            items = (data.get("data") or {}).get("section") or {}
            items = (items.get("payload") or {}).get("items") or []
            if debug:
                print(f"[DEBUG] API kw='{kw}': {len(items)} items")
            for item in items:
                # Usar el ID numérico del web_slug para ser compatible con la
                # extracción Playwright que también usa el número del slug.
                # Así los mismos anuncios se deduplicarán correctamente.
                slug = item.get("web_slug") or ""
                numeric_match = re.search(r'(\d{7,})$', slug)
                norm_id = numeric_match.group(1) if numeric_match else str(item.get("id") or "")
                if norm_id and norm_id not in seen_ids:
                    # Usar norm_id como id canónico
                    item["id"] = norm_id
                    # Normalizar imagen: images[].urls.medium
                    pics = item.get("images") or []
                    image = None
                    if pics:
                        first_pic = pics[0] if isinstance(pics[0], dict) else {}
                        urls_dict = first_pic.get("urls") or {}
                        image = (urls_dict.get("medium") or urls_dict.get("big")
                                 or urls_dict.get("small") or None)
                    item["image"] = image
                    # Normalizar ciudad desde location.city
                    loc = item.get("location") or {}
                    if loc.get("city") and not item.get("city"):
                        item["city"] = loc["city"]
                    # Normalizar URL desde web_slug
                    if slug and not item.get("url"):
                        item["url"] = f"https://es.wallapop.com/item/{slug}"
                    seen_ids[norm_id] = item
        except Exception as e:
            if debug:
                print(f"[DEBUG] API error kw='{kw}': {e}")
            return []  # Cualquier fallo → fallback

    return list(seen_ids.values())


def search_wallapop(config: dict, debug: bool = False) -> list:
    """
    Busca anuncios en Wallapop con uno o más keywords y devuelve resultados
    deduplicados por ID.
    Estrategia:
      1) API JSON directa (rápido, ~40 resultados más recientes por keyword)
      2) Playwright complementario (opcional, busca anuncios editados recientemente
         que la API no devuelve) — se activa si la API devuelve resultados
         y deep_scan_playwright=True en config.
      3) Si la API falla → solo Playwright
      4) Si Playwright falla → HTTP fallback
    """
    all_keywords: list[str] = [config["keywords"]]
    for kw in (config.get("extra_keywords") or []):
        if kw and kw not in all_keywords:
            all_keywords.append(kw)

    # ── 1. API directa (más rápida, devuelve descripción completa) ────
    api_results = _search_with_api(config, all_keywords, debug=debug)
    api_ok = bool(api_results)

    # ── 2. Playwright complementario ──────────────────────────────────
    # Corre siempre (aunque la API haya devuelto resultados) para capturar
    # anuncios editados recientemente que la API no incluye en 'newest'.
    # Se puede desactivar con deep_scan_playwright: false en config.
    deep_scan = config.get("deep_scan_playwright", True)
    pw_results: list = []
    if deep_scan and _has_playwright():
        try:
            pw_results = _search_all_keywords_playwright(config, all_keywords, debug=debug)
        except Exception as e:
            if debug:
                print(f"[DEBUG] Playwright complementario error: {e}")

    if api_ok or pw_results:
        # Merge: API results first (tienen descripción), luego Playwright
        seen_ids: dict = {}
        for item in api_results:
            item_id = str(item.get("id") or "")
            if item_id:
                seen_ids[item_id] = item
        for item in pw_results:
            item_id = str(item.get("id") or "")
            if item_id and item_id not in seen_ids:
                seen_ids[item_id] = item
        return list(seen_ids.values())

    if debug:
        print("[DEBUG] API y Playwright fallaron — usando HTTP fallback")

    # ── 3. HTTP fallback por keyword ──────────────────────────────────
    seen_ids2: dict = {}
    for kw in all_keywords:
        kw_config = dict(config, keywords=kw)
        partial = _search_wallapop_single(kw_config, debug=debug)
        for item in partial:
            item_id = str(item.get("id") or "")
            if item_id and item_id not in seen_ids2:
                seen_ids2[item_id] = item
    return list(seen_ids2.values())


def _search_all_keywords_playwright(config: dict, all_keywords: list, debug: bool = False) -> list:
    """
    Lanza UN solo navegador Playwright y hace todas las búsquedas de keywords
    en páginas separadas dentro del mismo contexto. Mucho más eficiente que
    lanzar un browser por keyword.
    """
    from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

    f = config.get("filters", {})
    base_params = {
        "category_ids":   config["category_id"],
        "order_by":       config.get("order_by", "newest"),
        "filters_source": "search_box",
    }
    if f.get("min_price") is not None:
        base_params["min_sale_price"] = f["min_price"]
    if f.get("max_price") is not None:
        base_params["max_sale_price"] = f["max_price"]

    seen_ids: dict = {}

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"],
        )
        for kw in all_keywords:
            params = dict(base_params, keywords=kw)
            search_url = WEB_SEARCH_URL + "?" + "&".join(f"{k}={v}" for k, v in params.items())

            ctx = browser.new_context(
                user_agent=HEADERS["User-Agent"],
                locale="es-ES",
                viewport={"width": 1280, "height": 900},
                extra_http_headers={"Accept-Language": "es-ES,es;q=0.9,en;q=0.8"},
            )
            page = ctx.new_page()

            try:
                page.goto(search_url, wait_until="domcontentloaded", timeout=30_000)
                page.wait_for_selector('a[href^="/item/"]', timeout=15_000)
            except (PWTimeout, Exception):
                pass

            # Scroll loop — max 5 rounds, exit after 2 stale rounds
            prev_count = 0
            stale = 0
            for _r in range(5):
                # Try "Cargar más" button
                for sel in ['button:has-text("Cargar más")', 'walla-button[text="Cargar más"]']:
                    try:
                        btn = page.locator(sel).first
                        if btn.count() > 0:
                            btn.scroll_into_view_if_needed(timeout=1_500)
                            btn.click(timeout=2_000)
                            page.wait_for_timeout(1_200)
                            break
                    except Exception:
                        pass
                page.evaluate("window.scrollBy(0, window.innerHeight * 3)")
                page.wait_for_timeout(700)
                cur = page.evaluate("document.querySelectorAll('a[href^=\"/item/\"]').length")
                if debug:
                    print(f"[DEBUG] kw='{kw}' ronda {_r+1}: {cur} items")
                if cur == prev_count:
                    stale += 1
                    if stale >= 2:
                        break
                else:
                    stale = 0
                prev_count = cur

            items = _extract_items_from_page(page)
            ctx.close()

            for item in items:
                item_id = str(item.get("id") or "")
                if item_id and item_id not in seen_ids:
                    seen_ids[item_id] = item

            if debug:
                print(f"[DEBUG] kw='{kw}': {len(items)} items, acumulados: {len(seen_ids)}")

        browser.close()

    return list(seen_ids.values())


def _search_wallapop_single(config: dict, debug: bool = False) -> list:
    """
    Busca anuncios en Wallapop.
    Estrategia:
      1. Playwright headless (Chromium real) — intercepta la respuesta interna de la API.
      2. Fallback: cloudscraper + parseo __NEXT_DATA__ / enlaces HTML.
    """
    global _session

    params: dict = {
        "keywords":       config["keywords"],
        "category_ids":   config["category_id"],
        "order_by":       config.get("order_by", "newest"),
        "filters_source": "search_box",
    }
    f = config.get("filters", {})
    if f.get("min_price") is not None:
        params["min_sale_price"] = f["min_price"]
    if f.get("max_price") is not None:
        params["max_sale_price"] = f["max_price"]

    # ── Intent 1: Playwright ───────────────────────────────────────────
    if _has_playwright():
        try:
            items = _search_with_playwright(params, debug=debug)
            if items:
                return items
            if debug:
                print("[DEBUG] Playwright no capturó items. Probando fallback HTML...")
        except Exception as e:
            if debug:
                print(f"[DEBUG] Playwright error: {e}")

    # ── Fallback: cloudscraper + HTML ────────────────────────────────
    if _session is None:
        _session = _build_session()

    try:
        resp = _session.get(WEB_SEARCH_URL, params=params, timeout=20)
        resp.raise_for_status()
    except requests.exceptions.ConnectionError:
        print("[ERROR] Sin conexión. Comprueba tu red.")
        return []
    except requests.exceptions.Timeout:
        print("[ERROR] Tiempo de espera agotado.")
        return []
    except requests.exceptions.HTTPError as e:
        code = e.response.status_code if e.response else "?"
        if code in (403, 429):
            _session = _build_session()
            try:
                resp = _session.get(WEB_SEARCH_URL, params=params, timeout=20)
                resp.raise_for_status()
            except Exception:
                print(f"[ERROR] HTTP {code}: Wallapop está bloqueando las peticiones.")
                return []
        else:
            print(f"[ERROR] HTTP {code} al acceder a Wallapop.")
            return []
    except Exception as e:
        print(f"[ERROR] Error inesperado: {e}")
        return []

    html = resp.text

    if debug:
        debug_path = Path("debug_response.html")
        debug_path.write_text(html, encoding="utf-8")
        print(f"[DEBUG] HTML guardado en {debug_path.resolve()} ({len(html)} bytes)")
        print(f"[DEBUG] Primeros 300 chars: {html[:300]!r}")
        print(f"[DEBUG] __NEXT_DATA__ presente: {'__NEXT_DATA__' in html}")
        print(f"[DEBUG] wallapop.com/item presente: {'wallapop.com/item' in html}")

    items = _parse_next_data(html)
    if items:
        return items

    items = _parse_html_links(html)
    if items:
        return items

    if not _has_playwright():
        print("[ERROR] No se encontraron anuncios.")
        print("  → Instala Playwright para obtener resultados completos:")
        print("    pip install playwright")
        print("    playwright install chromium")
    else:
        print("[ERROR] No se encontraron anuncios en el HTML.")
    return []


def _parse_next_data(html: str) -> list:
    """Extract items from the Next.js __NEXT_DATA__ JSON embedded in the page."""
    m = _NEXT_DATA_RE.search(html)
    if not m:
        return []
    try:
        data = json.loads(m.group(1))
    except (json.JSONDecodeError, ValueError):
        return []
    return _find_items_recursive(data)


def _looks_like_item(obj: object) -> bool:
    """Return True if obj looks like a real Wallapop listing (numeric ID required)."""
    if not isinstance(obj, dict):
        return False
    item_id = str(obj.get("id") or obj.get("itemId") or obj.get("legacyId") or "")
    has_numeric_id = bool(re.search(r'\d{6,}', item_id))
    has_title = bool(obj.get("title"))
    return has_numeric_id and has_title


def _find_items_recursive(obj: object, depth: int = 0) -> list:
    """Recursively search a JSON structure for an array of Wallapop item dicts."""
    if depth > 14:
        return []
    if isinstance(obj, list) and len(obj) >= 1:
        sample = obj[:3]
        if all(_looks_like_item(x) for x in sample):
            return obj
    if isinstance(obj, dict):
        # High-priority known keys
        for key in ("items", "searchItems", "search_objects", "objects",
                    "content", "results", "listings", "products", "data"):
            val = obj.get(key)
            if isinstance(val, list) and len(val) >= 1:
                sample = val[:3]
                if all(_looks_like_item(x) for x in sample):
                    return val
        # Recurse into all values
        for val in obj.values():
            found = _find_items_recursive(val, depth + 1)
            if found:
                return found
    if isinstance(obj, list):
        for child in obj:
            found = _find_items_recursive(child, depth + 1)
            if found:
                return found
    return []


def _parse_html_links(html: str) -> list:
    """
    Last-resort fallback: extract item IDs and slugs from raw HTML <a> links.
    Prices and conditions won't be available — price filters are skipped.
    """
    items: list = []
    seen_ids: set = set()
    for m in _ITEM_LINK_RE.finditer(html):
        slug    = m.group(1)
        item_id = m.group(2)
        if not item_id or item_id in seen_ids:
            continue
        seen_ids.add(item_id)
        title = re.sub(r'-+$', '', slug[:-(len(item_id))]).replace("-", " ").strip().title()
        items.append({"id": item_id, "title": title or slug, "web_slug": slug})
    return items


# ─── Helpers para extraer campos del anuncio ─────────────────────────────────

def get_price(item: dict) -> float | None:
    for field in ("sale_price", "price", "salePrice", "currentPrice"):
        val = item.get(field)
        if val is None:
            continue
        if isinstance(val, (int, float)):
            return float(val)
        if isinstance(val, str):
            # e.g. "150 €" or "150.00"
            cleaned = re.sub(r'[^\d.,]', '', val).replace(',', '.')
            try:
                return float(cleaned)
            except ValueError:
                pass
        if isinstance(val, dict):
            amount = (val.get("amount") or val.get("value")
                      or val.get("original_price") or val.get("numericAmount"))
            if amount is not None:
                try:
                    return float(amount)
                except (ValueError, TypeError):
                    pass
    return None


def get_condition(item: dict) -> str:
    return (
        item.get("condition")
        or item.get("item_condition")
        or (item.get("extra_info") or {}).get("condition")
        or ""
    ).lower()


def get_city(item: dict) -> str:
    loc = item.get("location") or {}
    if isinstance(loc, dict):
        return (loc.get("city") or loc.get("name") or "").strip()
    return ""


def get_url(item: dict) -> str:
    slug = item.get("web_slug", "")
    if slug:
        return f"{ITEM_BASE_URL}{slug}"
    item_id = item.get("id", "")
    return f"{ITEM_BASE_URL}{item_id}" if item_id else "https://es.wallapop.com"


def get_id(item: dict) -> str:
    return str(item.get("id") or item.get("itemId") or "")


def is_sold_or_reserved(item: dict) -> bool:
    # Formato Playwright/HTML: flags.sold / flags.reserved
    flags = item.get("flags") or {}
    if isinstance(flags, dict):
        if flags.get("sold") or flags.get("reserved") or flags.get("pending"):
            return True
    # Formato API v3: reserved.flag / sold (bool directo)
    reserved = item.get("reserved")
    if isinstance(reserved, dict) and reserved.get("flag"):
        return True
    if isinstance(reserved, bool) and reserved:
        return True
    sold = item.get("sold")
    if isinstance(sold, dict) and sold.get("flag"):
        return True
    if isinstance(sold, bool) and sold:
        return True
    return False


# ─── Filtros ─────────────────────────────────────────────────────────────────

def matches_filters(item: dict, filters: dict) -> bool:
    # Descartar vendidos/reservados
    if is_sold_or_reserved(item):
        return False

    title = " ".join((item.get("title") or "").lower().split())
    desc  = " ".join((item.get("description") or "").lower().split())
    text  = f"{title} {desc}"

    # Precio
    price = get_price(item)
    if price is not None:
        if filters.get("max_price") is not None and price > filters["max_price"]:
            return False
        if filters.get("min_price") is not None and price < filters["min_price"]:
            return False

    # Palabras obligatorias (AND: todas deben aparecer)
    for kw in (filters.get("required_keywords") or []):
        if kw.lower() not in text:
            return False

    # Palabras obligatorias OR (basta con que aparezca UNA)
    required_any = filters.get("required_any_keywords") or []
    if required_any:
        if not any(kw.lower() in text for kw in required_any):
            return False

    # Palabras excluidas
    for kw in (filters.get("excluded_keywords") or []):
        if kw.lower() in text:
            return False

    # Condición
    conditions = filters.get("conditions") or []
    if conditions:
        item_cond = get_condition(item)
        normalized = {CONDITIONS_MAP.get(c.lower(), c.lower()) for c in conditions}
        if item_cond and not any(n in item_cond for n in normalized):
            return False

    # Ciudad
    location_city = filters.get("location_city")
    if location_city:
        if location_city.lower() not in get_city(item).lower():
            return False

    # Primera palabra del título excluida
    first_word_excl = filters.get("title_first_word_exclude") or []
    if first_word_excl:
        first_word = title.split()[0] if title.split() else ""
        if any(first_word == fw.lower() for fw in first_word_excl):
            return False

    # Vendedores excluidos
    for excl in (filters.get("excluded_sellers") or []):
        seller_id   = str((item.get("user") or {}).get("id") or "").lower()
        seller_name = str((item.get("user") or {}).get("micro_name") or "").lower()
        if excl.lower() in seller_id or excl.lower() in seller_name:
            return False

    return True


# ─── Notificaciones ──────────────────────────────────────────────────────────

def notify_desktop(title: str, body: str) -> None:
    system = platform.system()
    try:
        if system == "Windows":
            _notify_windows(title, body)
        elif system == "Linux":
            _notify_linux(title, body)
        elif system == "Darwin":
            _notify_macos(title, body)
        else:
            print(f"[NOTIF] {title} — {body}")
    except Exception as e:
        print(f"[WARN] Notificación de escritorio fallida: {e}")


def _notify_windows(title: str, body: str) -> None:
    # Escapa comillas para PowerShell
    t = title.replace("'", "\\'")[:60]
    b = body.replace("'", "\\'")[:200]

    ps = (
        "[void][System.Reflection.Assembly]::LoadWithPartialName('System.Windows.Forms');"
        "[void][System.Reflection.Assembly]::LoadWithPartialName('System.Drawing');"
        "$n = New-Object System.Windows.Forms.NotifyIcon;"
        "$n.Icon = [System.Drawing.SystemIcons]::Information;"
        f"$n.BalloonTipTitle = '{t}';"
        f"$n.BalloonTipText  = '{b}';"
        "$n.BalloonTipIcon  = 'Info';"
        "$n.Visible = $true;"
        "$n.ShowBalloonTip(7000);"
        "Start-Sleep -Seconds 8;"
        "$n.Visible = $false;"
        "$n.Dispose();"
    )
    flags = 0
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        flags = subprocess.CREATE_NO_WINDOW
    subprocess.Popen(
        ["powershell", "-WindowStyle", "Hidden", "-NonInteractive", "-Command", ps],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )


def _notify_linux(title: str, body: str) -> None:
    subprocess.Popen(
        ["notify-send", "-t", "8000", "-u", "normal",
         "--app-name=Wallapop Monitor", title, body],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _notify_macos(title: str, body: str) -> None:
    script = f'display notification "{body}" with title "{title}"'
    subprocess.Popen(
        ["osascript", "-e", script],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def notify_sound() -> None:
    try:
        if platform.system() == "Windows":
            import winsound
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        else:
            print("\a", end="", flush=True)
    except Exception:
        print("\a", end="", flush=True)


def notify_telegram(token: str, chat_id: str, message: str) -> None:
    try:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        resp = requests.post(
            url,
            json={"chat_id": chat_id, "text": message, "parse_mode": "HTML"},
            timeout=10,
        )
        resp.raise_for_status()
    except Exception as e:
        print(f"[WARN] Telegram fallido: {e}")


def open_in_browser(url: str) -> None:
    try:
        import webbrowser
        webbrowser.open(url)
    except Exception:
        pass


# ─── Imágenes de un anuncio individual ───────────────────────────────────────

def get_item_images(item_id: str, web_slug: str = "") -> list[str]:
    """
    Obtiene todas las imágenes de un anuncio específico de Wallapop.
    Usa Playwright (headless Chromium) para cargar la página del artículo
    y extrae las URLs de las imágenes del DOM / red, evitando bloqueos Cloudflare.
    Devuelve lista de URLs (vacía si falla).
    """
    slug = web_slug or item_id
    if not slug:
        return []

    # ── Strategy 1: Playwright — intercept API response or scrape DOM ─
    if _has_playwright():
        try:
            from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
            page_url = f"https://es.wallapop.com/item/{slug}"
            captured: list[dict] = []

            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    headless=True,
                    args=["--disable-blink-features=AutomationControlled"],
                )
                ctx = browser.new_context(
                    user_agent=HEADERS["User-Agent"],
                    locale="es-ES",
                    viewport={"width": 1280, "height": 900},
                    extra_http_headers={"Accept-Language": "es-ES,es;q=0.9,en;q=0.8"},
                )
                page = ctx.new_page()

                # Intercept the item detail API call to get full image list
                def _on_response(resp):
                    try:
                        if "api.wallapop.com" in resp.url and "/items/" in resp.url and resp.status == 200:
                            captured.append(resp.json())
                    except Exception:
                        pass

                page.on("response", _on_response)

                try:
                    page.goto(page_url, wait_until="domcontentloaded", timeout=25_000)
                    # Wait for images to appear in the DOM
                    page.wait_for_selector('img[src*="wallapop"]', timeout=12_000)
                except (PWTimeout, Exception):
                    pass

                # Try captured API responses first
                for data in captured:
                    urls = _extract_image_urls(data)
                    if urls:
                        browser.close()
                        return urls

                # Fallback: extract <img> src attributes from the page DOM
                img_urls: list[str] = page.evaluate("""
                () => {
                    const CDN_RE = /https:\\/\\/(?:cdn\\.wallapop\\.com|images\\.wallapop\\.com)\\//i;
                    const SKIP   = /\\/users\\/|\\/avatars\\/|\\/user_|\\/images\\/13\\//i;
                    const seen   = new Set();
                    const result = [];
                    for (const img of document.querySelectorAll('img')) {
                        const candidates = [];
                        if (img.src)     candidates.push(img.src);
                        if (img.dataset.src) candidates.push(img.dataset.src);
                        const srcset = img.srcset || img.dataset.srcset || '';
                        for (const part of srcset.split(',')) {
                            const u = part.trim().split(' ')[0];
                            if (u) candidates.push(u);
                        }
                        for (const u of candidates) {
                            if (CDN_RE.test(u) && !SKIP.test(u) && !seen.has(u)) {
                                seen.add(u);
                                result.push(u);
                            }
                        }
                    }
                    return result;
                }
                """)
                browser.close()
                if img_urls:
                    return img_urls
        except Exception:
            pass

    # ── Strategy 2: Scrape item page HTML (fallback without Playwright) ─
    try:
        session = _build_session()
        page_url = f"https://es.wallapop.com/item/{slug}"
        resp = session.get(page_url, timeout=15)
        if resp.status_code == 200:
            html = resp.text
            m = _NEXT_DATA_RE.search(html)
            if m:
                try:
                    data = json.loads(m.group(1))
                    urls = _extract_image_urls(data)
                    if urls:
                        return urls
                except Exception:
                    pass
            cdn_urls = re.findall(
                r'https://(?:cdn\.wallapop\.com|images\.wallapop\.com)/[^\s"\',>]+\.(?:jpg|jpeg|png|webp)',
                html, re.IGNORECASE
            )
            cdn_urls = [u for u in cdn_urls if '/users/' not in u and '/avatars/' not in u
                        and '/user_' not in u and '/images/13/' not in u]
            seen_urls: set[str] = set()
            unique: list[str] = []
            for u in cdn_urls:
                if u not in seen_urls:
                    seen_urls.add(u)
                    unique.append(u)
            if unique:
                return unique
    except Exception:
        pass

    return []


def _extract_image_urls(data: object, depth: int = 0) -> list[str]:
    """Recursively extract image URLs from a Wallapop JSON structure."""
    if depth > 12:
        return []
    urls: list[str] = []
    if isinstance(data, dict):
        # Look for known picture-array keys
        for key in ("pictures", "images", "photos", "media", "gallery"):
            val = data.get(key)
            if isinstance(val, list):
                for pic in val:
                    if isinstance(pic, dict):
                        # API v3: images[].urls.{medium,big,small}
                        nested = pic.get("urls") or {}
                        if isinstance(nested, dict):
                            for size in ("big", "large", "medium", "small", "original"):
                                u = nested.get(size)
                                if u and isinstance(u, str) and u.startswith("http") and '/images/13/' not in u and u not in urls:
                                    urls.append(u)
                                    break
                        if not urls or urls[-1] not in (pic.get("urls") or {}).values():
                            # Legacy flat structure: pictures[].large / .medium etc.
                            for size in ("large", "original", "xlarge", "medium", "small", "thumb", "url", "src"):
                                u = pic.get(size) or pic.get("url") or pic.get("src")
                                if u and isinstance(u, str) and u.startswith("http") and '/images/13/' not in u and u not in urls:
                                    urls.append(u)
                                    break
                    elif isinstance(pic, str) and pic.startswith("http") and '/images/13/' not in pic:
                        if pic not in urls:
                            urls.append(pic)
        if urls:
            return urls
        # Skip user/seller keys to avoid picking up profile avatars
        _USER_KEYS = {"user", "seller", "owner", "buyer", "profile", "publisher", "userInfo"}
        for k, v in data.items():
            if k in _USER_KEYS:
                continue
            found = _extract_image_urls(v, depth + 1)
            if found:
                return found
    if isinstance(data, list):
        for item in data:
            found = _extract_image_urls(item, depth + 1)
            if found:
                return found
    return []


# ─── Formato de anuncio ──────────────────────────────────────────────────────

def format_item(item: dict) -> str:
    title = item.get("title") or "Sin título"
    price = get_price(item)
    price_str = f"{price:.0f} €" if price is not None else "Precio desconocido"
    city  = get_city(item) or "Sin ubicación"
    cond  = get_condition(item)
    url   = get_url(item)
    cond_str = f" | Condición: {cond}" if cond else ""
    return f"  Título : {title}\n  Precio : {price_str}\n  Ciudad : {city}{cond_str}\n  URL    : {url}"


# ─── Bucle principal ─────────────────────────────────────────────────────────

def monitor(config_path: str, seen_path: str) -> None:
    config   = load_config(config_path)
    seen     = load_seen(seen_path)
    interval = max(30, int(config.get("check_interval_seconds", 60)))
    notif    = config.get("notifications", {})

    print("=" * 60)
    print(f"  Wallapop Monitor v{VERSION}")
    print("=" * 60)
    print(f"  Búsqueda   : {config['keywords']}")
    print(f"  Categoría  : {config['category_id']}")
    print(f"  Intervalo  : {interval} s")
    f = config.get("filters", {})
    if f.get("max_price"):
        print(f"  Precio máx : {f['max_price']} €")
    if f.get("min_price"):
        print(f"  Precio mín : {f['min_price']} €")
    if f.get("excluded_keywords"):
        print(f"  Excluir KW : {f['excluded_keywords']}")
    if f.get("location_city"):
        print(f"  Ciudad     : {f['location_city']}")
    print("=" * 60)
    print("  Presiona Ctrl+C para detener.")
    print()

    first_run = (len(seen) == 0)

    while True:
        ts = datetime.now().strftime("%H:%M:%S")
        print(f"[{ts}] Comprobando...", end=" ", flush=True)

        items = search_wallapop(config)

        if not items:
            print("Sin resultados o error de API.")
            time.sleep(interval)
            continue

        new_items = []
        for item in items:
            item_id = get_id(item)
            if not item_id:
                continue
            if item_id not in seen:
                seen.add(item_id)
                if not first_run and matches_filters(item, f):
                    new_items.append(item)

        save_seen(seen, seen_path)

        if first_run:
            print(f"Base registrada: {len(seen)} anuncios. Monitorizando cambios...")
            first_run = False
        elif new_items:
            print(f"\n{'━'*60}")
            print(f"  ¡{len(new_items)} NUEVO(S) ANUNCIO(S)!")
            print(f"{'━'*60}")
            for item in new_items:
                print(format_item(item))
                print()

                title_notif = f"Wallapop: {(item.get('title') or '')[:50]}"
                price       = get_price(item)
                price_str   = f"{price:.0f} €" if price is not None else "?"
                body_notif  = f"{price_str} — {get_city(item) or 'Sin ubicación'}"

                if notif.get("desktop", True):
                    notify_desktop(title_notif, body_notif)
                if notif.get("sound", True):
                    notify_sound()
                if notif.get("open_browser", False):
                    open_in_browser(get_url(item))

                tg = notif.get("telegram", {})
                if tg.get("enabled") and tg.get("bot_token") and tg.get("chat_id"):
                    msg = (
                        "<b>🛒 Nuevo anuncio en Wallapop</b>\n\n"
                        f"<b>{item.get('title', '')}</b>\n"
                        f"{price_str} — {get_city(item)}\n"
                        f"{get_url(item)}"
                    )
                    notify_telegram(tg["bot_token"], tg["chat_id"], msg)
        else:
            print(f"Sin novedades ({len(items)} anuncios en total).")

        time.sleep(interval)


# ─── Modo test ───────────────────────────────────────────────────────────────

def run_test(config_path: str, debug: bool = False) -> None:
    config = load_config(config_path)
    if _has_playwright():
        print("[TEST] Playwright disponible — uso navegador Chromium headless.")
    else:
        print("[WARN] Playwright NO instalado. Sin él el monitor NO puede obtener resultados.")
        print("       Instálalo con:")
        print("         pip install playwright")
        print("         playwright install chromium")
        print("       O elige la opción 5 del menú del .bat para instalar automáticamente.")
    print(f"[TEST] Buscando: '{config['keywords']}'...")
    items = search_wallapop(config, debug=debug)
    if not items:
        print("[TEST] No se obtuvieron resultados. Posibles causas:")
        print("  - Sin conexión a internet")
        print("  - Wallapop ha cambiado su HTML (revisa _NEXT_DATA_RE en el script)")
        print("  - Rate limiting (espera unos minutos)")
        return

    # Determinar si tenemos precios (datos completos) o solo IDs
    prices = [get_price(i) for i in items]
    has_prices = any(p is not None for p in prices)
    if has_prices:
        print(f"[TEST] OK — {len(items)} anuncios con precio obtenidos desde __NEXT_DATA__.\n")
    else:
        print(f"[TEST] PARCIAL — {len(items)} anuncios obtenidos desde HTML (sin precio).")
        print("       Los filtros de precio no se aplicarán hasta obtener datos completos.\n")

    for item in items[:5]:
        print(format_item(item))
        print()

    print("[TEST] Estructura del primer anuncio (debug):")
    print(json.dumps(items[0], indent=2, ensure_ascii=False)[:1200])


# ─── Entry point ─────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Wallapop Monitor — Notificaciones automáticas de nuevos anuncios",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--config", default="wallapop_config.json",
                        help="Ruta al archivo de configuración (por defecto: wallapop_config.json)")
    parser.add_argument("--seen",   default="seen_items.json",
                        help="Ruta al archivo de anuncios vistos (por defecto: seen_items.json)")
    parser.add_argument("--setup",  action="store_true",
                        help="Crea/resetea el archivo de configuración y sale")
    parser.add_argument("--reset",  action="store_true",
                        help="Borra el historial de anuncios vistos")
    parser.add_argument("--test",   action="store_true",
                        help="Hace una llamada de prueba y muestra resultados")
    parser.add_argument("--debug",  action="store_true",
                        help="Guarda el HTML recibido en debug_response.html para diagnóstico")
    parser.add_argument("--install-browser", action="store_true",
                        help="Instala Playwright y el navegador Chromium y sale")
    args = parser.parse_args()

    if args.install_browser:
        import subprocess as _sp
        import sys as _sys
        print("[*] Instalando playwright...")
        _sp.check_call([_sys.executable, "-m", "pip", "install", "playwright"])
        print("[*] Instalando navegador Chromium...")
        _sp.check_call([_sys.executable, "-m", "playwright", "install", "chromium"])
        print("[*] Listo. Ahora puedes ejecutar el monitor normalmente.")
        return

    if args.setup:
        save_config(DEFAULT_CONFIG, args.config)
        print(f"[*] Configuración guardada en: {args.config}")
        print("[*] Edita el archivo para personalizar tu búsqueda.")
        return

    if args.reset:
        p = Path(args.seen)
        if p.exists():
            p.unlink()
            print(f"[*] Historial borrado: {args.seen}")
        else:
            print(f"[*] No existía historial en: {args.seen}")
        return

    if args.test:
        run_test(args.config, debug=args.debug)
        return

    try:
        monitor(args.config, args.seen)
    except KeyboardInterrupt:
        print("\n\n[*] Monitor detenido.")
        sys.exit(0)


if __name__ == "__main__":
    main()
