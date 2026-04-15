package com.wallapop.monitor

import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.EditText
import android.widget.ImageButton
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat

class MainActivity : AppCompatActivity() {

    private lateinit var webView: WebView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        webView = findViewById(R.id.webView)
        setupWebView()

        // Solicitar permiso de notificaciones en Android 13+
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            requestPermissions(arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), 1)
        }

        NotificationHelper.createChannels(this)

        val serverUrl = getServerUrl()
        if (serverUrl.isEmpty()) {
            // Primera vez: mostrar diálogo de configuración
            showServerDialog(firstTime = true)
        } else {
            loadApp(serverUrl)
            startSseService(serverUrl)
        }

        findViewById<ImageButton>(R.id.btnSettings).setOnClickListener {
            showServerDialog(firstTime = false)
        }
    }

    private fun setupWebView() {
        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            loadWithOverviewMode = true
            useWideViewPort = true
            builtInZoomControls = false
            displayZoomControls = false
            setSupportZoom(false)
        }
        webView.webViewClient = object : WebViewClient() {
            // Abrir todos los enlaces dentro del WebView
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = false
        }
        webView.webChromeClient = WebChromeClient()
        // Fondo oscuro mientras carga
        webView.setBackgroundColor(0xFF0F0F0F.toInt())
    }

    private fun loadApp(serverUrl: String) {
        webView.loadUrl(serverUrl)
    }

    private fun getServerUrl(): String =
        getSharedPreferences("wallapop", MODE_PRIVATE).getString("server_url", "") ?: ""

    private fun saveServerUrl(url: String) {
        getSharedPreferences("wallapop", MODE_PRIVATE).edit()
            .putString("server_url", url).apply()
    }

    private fun showServerDialog(firstTime: Boolean) {
        val current = getServerUrl().ifEmpty { "http://192.168.1.100:8080" }
        val input = EditText(this).apply {
            setText(current)
            setPadding(48, 32, 48, 16)
            hint = getString(R.string.server_dialog_hint)
            setSingleLine(true)
        }
        AlertDialog.Builder(this)
            .setTitle(R.string.server_dialog_title)
            .setMessage(R.string.server_dialog_msg)
            .setView(input)
            .setPositiveButton(R.string.btn_connect) { _, _ ->
                val url = input.text.toString().trimEnd('/')
                if (url.isNotEmpty()) {
                    saveServerUrl(url)
                    loadApp(url)
                    startSseService(url)
                }
            }
            .apply {
                if (!firstTime) setNegativeButton(R.string.btn_cancel, null)
                else setCancelable(false)
            }
            .show()
    }

    private fun startSseService(serverUrl: String) {
        val intent = Intent(this, SseService::class.java)
            .putExtra("server_url", serverUrl)
        ContextCompat.startForegroundService(this, intent)
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (webView.canGoBack()) webView.goBack()
        else super.onBackPressed()
    }
}
