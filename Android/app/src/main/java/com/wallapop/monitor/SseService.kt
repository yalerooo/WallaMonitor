package com.wallapop.monitor

import android.app.Notification
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.os.IBinder
import androidx.core.app.NotificationCompat
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Foreground service que mantiene una conexión SSE con el servidor Wallapop Monitor
 * y muestra notificaciones cuando aparece un anuncio nuevo (evento "new_item").
 *
 * Protocolo SSE esperado:
 *   event: new_item
 *   data: {"id":"...", "title":"...", "price_str":"...", "url":"...", "city":"..."}
 */
class SseService : Service() {

    private val running = AtomicBoolean(false)
    private var sseThread: Thread? = null
    private var serverUrl: String = ""

    // ── Lifecycle ────────────────────────────────────────────────────────────

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        // Leer URL del intent o recuperar la guardada (por si Android reinicia el servicio)
        val urlFromIntent = intent?.getStringExtra("server_url").orEmpty()
        if (urlFromIntent.isNotEmpty()) {
            serverUrl = urlFromIntent
            prefs().edit().putString("server_url", serverUrl).apply()
        } else if (serverUrl.isEmpty()) {
            serverUrl = prefs().getString("server_url", "").orEmpty()
        }

        // Iniciar como foreground service con notificación persistente
        startForeground(FOREGROUND_ID, buildForegroundNotification())

        // Arrancar hilo SSE si no está corriendo
        if (serverUrl.isNotEmpty() && !running.getAndSet(true)) {
            sseThread = Thread(::sseLoop, "wallapop-sse").apply {
                isDaemon = true
                start()
            }
        }

        return START_STICKY
    }

    override fun onDestroy() {
        running.set(false)
        sseThread?.interrupt()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    // ── SSE loop ─────────────────────────────────────────────────────────────

    private fun sseLoop() {
        while (running.get()) {
            var conn: HttpURLConnection? = null
            try {
                conn = (URL("$serverUrl/events").openConnection() as HttpURLConnection).apply {
                    requestMethod = "GET"
                    setRequestProperty("Accept", "text/event-stream")
                    setRequestProperty("Cache-Control", "no-cache")
                    connectTimeout = 15_000
                    readTimeout    = 0          // sin timeout: SSE es stream infinito
                }
                conn.connect()

                if (conn.responseCode != 200) {
                    // Servidor respondió con error — esperar y reintentar
                    Thread.sleep(RETRY_DELAY_MS)
                    continue
                }

                val reader = BufferedReader(InputStreamReader(conn.inputStream))
                var eventType = ""
                val dataBuffer = StringBuilder()

                reader.forEachLine { line ->
                    when {
                        line.startsWith("event:") ->
                            eventType = line.removePrefix("event:").trim()

                        line.startsWith("data:") ->
                            dataBuffer.append(line.removePrefix("data:").trim())

                        line.isEmpty() && dataBuffer.isNotEmpty() -> {
                            handleEvent(eventType, dataBuffer.toString())
                            eventType = ""
                            dataBuffer.clear()
                        }
                    }
                }
            } catch (_: InterruptedException) {
                // Parada intencionada
                break
            } catch (_: Exception) {
                // Desconexión — esperar antes de reconectar
                if (running.get()) Thread.sleep(RETRY_DELAY_MS)
            } finally {
                conn?.disconnect()
            }
        }
    }

    // ── Event handling ───────────────────────────────────────────────────────

    private fun handleEvent(eventType: String, data: String) {
        if (eventType != "new_item") return
        try {
            val json = JSONObject(data)
            val id       = json.optString("id", System.currentTimeMillis().toString())
            val title    = json.optString("title", "Nuevo anuncio")
            val price    = json.optString("price_str", json.optString("price", ""))
            val url      = json.optString("url", "")
            val city     = json.optString("city", "")
            NotificationHelper.showItemNotification(this, id, title, price, city, url)
        } catch (_: Exception) { /* JSON malformado — ignorar */ }
    }

    // ── Foreground notification ──────────────────────────────────────────────

    private fun buildForegroundNotification(): Notification {
        val pi = PendingIntent.getActivity(
            this, 0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE
        )
        return NotificationCompat.Builder(this, NotificationHelper.CHANNEL_SERVICE)
            .setContentTitle(getString(R.string.service_notif_title))
            .setContentText(getString(R.string.service_notif_text))
            .setSmallIcon(R.drawable.ic_notification)
            .setContentIntent(pi)
            .setOngoing(true)
            .setSilent(true)
            .build()
    }

    private fun prefs() = getSharedPreferences("wallapop", Context.MODE_PRIVATE)

    companion object {
        private const val FOREGROUND_ID   = 1
        private const val RETRY_DELAY_MS  = 8_000L
    }
}
