# Wallapop Monitor

Monitor automático de anuncios de Wallapop con interfaz web. Busca anuncios según tus keywords y filtros, te avisa cuando aparece algo nuevo, y elimina automáticamente de la vista los anuncios vendidos.

## Características

- **Búsqueda dual**: API directa de Wallapop + Playwright (para anuncios editados recientemente)
- **Filtros avanzados**: precio, condición, ciudad, distancia, palabras clave requeridas/excluidas
- **Interfaz web** en tiempo real (SSE) con lightbox de imágenes
- **Detección de vendidos**: los anuncios vendidos desaparecen del grid automáticamente
- **Notificaciones**: escritorio, sonido y Telegram (opcional)
- **Docker ready**: imagen basada en Playwright oficial

## Inicio rápido

### Opción A — Local (Windows / Linux)

**1. Clona el repositorio e instala dependencias:**
```bash
git clone https://github.com/TU_USUARIO/wallapop-monitor.git
cd wallapop-monitor
pip install -r requirements.txt
playwright install chromium
```

**2. Crea tu configuración:**
```bash
cp wallapop_config.example.json wallapop_config.json
# Edita wallapop_config.json con tus keywords y filtros
```

**3. Arranca:**

- **Windows:** haz doble clic en `start_web.bat`
- **Linux/Mac:**
  ```bash
  chmod +x start_monitor.sh
  ./start_monitor.sh
  ```
- **Manual:**
  ```bash
  python -m uvicorn web_app:app --host 0.0.0.0 --port 8080
  ```

Abre [http://localhost:8080](http://localhost:8080) en el navegador.

---

### Opción B — Docker

**1. Crea los archivos de estado (necesarios para los volúmenes):**
```bash
cp wallapop_config.example.json wallapop_config.json
echo '[]' > seen_items.json
echo '[]' > recent_items.json
# Edita wallapop_config.json
```

**2. Arranca con Docker Compose:**
```bash
docker compose up -d
```

Para cambiar el puerto:
```bash
PORT=9000 docker compose up -d
```

Para ver los logs:
```bash
docker compose logs -f
```

---

## Configuración

Edita `wallapop_config.json` (copia de `wallapop_config.example.json`):

| Campo | Descripción |
|---|---|
| `keywords` | Búsqueda principal |
| `extra_keywords` | Búsquedas adicionales (se combinan) |
| `check_interval_seconds` | Segundos entre escaneos (mín. 30) |
| `filters.min_price` / `max_price` | Rango de precio en € (`null` = sin límite) |
| `filters.required_any_keywords` | El anuncio debe contener al menos una |
| `filters.excluded_keywords` | Anuncios con estas palabras son ignorados |
| `filters.title_first_word_exclude` | Ignora anuncios cuya primera palabra sea esta |
| `filters.conditions` | `nuevo`, `como_nuevo`, `en_buen_estado`, `aceptable`, `muy_usado` |
| `latitude` / `longitude` | Coordenadas para búsqueda por zona |
| `filters.max_distance_km` | Distancia máxima desde las coordenadas |
| `deep_scan_playwright` | `true` = escaneo complementario con Playwright |
| `notifications.telegram` | Notificaciones por Telegram (ver abajo) |

### Telegram

1. Crea un bot con [@BotFather](https://t.me/BotFather) y copia el token
2. Obtén tu `chat_id` (p. ej. con [@userinfobot](https://t.me/userinfobot))
3. En `wallapop_config.json`:
```json
"telegram": {
  "enabled": true,
  "bot_token": "123456:ABC-DEF...",
  "chat_id": "987654321"
}
```

---

## Estructura del proyecto

```
wallapop_monitor.py          # Lógica de búsqueda y filtros
web_app.py                   # Servidor FastAPI + SSE
templates/index.html         # Interfaz web
wallapop_config.example.json # Plantilla de configuración
requirements.txt             # Dependencias Python
Dockerfile                   # Imagen Docker
docker-compose.yml           # Compose con volúmenes y healthcheck
start_web.bat                # Launcher Windows
start_monitor.bat            # Launcher Windows (alternativo)
start_monitor.sh             # Launcher Linux/Mac
```

## Requisitos

- Python 3.10+
- Playwright (Chromium)
- Ver `requirements.txt` para el resto de dependencias

## Licencia

MIT
