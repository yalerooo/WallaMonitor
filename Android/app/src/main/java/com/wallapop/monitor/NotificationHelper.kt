package com.wallapop.monitor

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat

object NotificationHelper {

    const val CHANNEL_SERVICE = "wallapop_service"
    const val CHANNEL_ITEMS   = "wallapop_items"

    /** Crea los canales de notificación (llamar una sola vez al iniciar la app). */
    fun createChannels(context: Context) {
        val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        nm.createNotificationChannel(
            NotificationChannel(
                CHANNEL_SERVICE,
                context.getString(R.string.channel_service_name),
                NotificationManager.IMPORTANCE_LOW
            ).apply { description = context.getString(R.string.channel_service_desc) }
        )
        nm.createNotificationChannel(
            NotificationChannel(
                CHANNEL_ITEMS,
                context.getString(R.string.channel_items_name),
                NotificationManager.IMPORTANCE_HIGH
            ).apply { description = context.getString(R.string.channel_items_desc) }
        )
    }

    /**
     * Muestra una notificación de "nuevo anuncio".
     * Al pulsar abre el anuncio en el navegador si hay URL disponible.
     */
    fun showItemNotification(
        context: Context,
        id: String,
        title: String,
        price: String,
        city: String,
        url: String
    ) {
        // ID de notificación estable: últimos 8 dígitos del id del anuncio
        val notifId = Math.abs(id.hashCode()) % 99_999

        // Texto secundario: precio + ciudad si están disponibles
        val parts = listOfNotNull(
            price.takeIf { it.isNotEmpty() },
            city.takeIf  { it.isNotEmpty() }
        )
        val text = parts.joinToString(" · ").ifEmpty { "Ver anuncio" }

        // Intent para abrir la URL en el navegador al pulsar la notificación
        val contentIntent = if (url.isNotEmpty()) {
            PendingIntent.getActivity(
                context,
                notifId,
                Intent(Intent.ACTION_VIEW, Uri.parse(url)),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
            )
        } else {
            PendingIntent.getActivity(
                context,
                notifId,
                Intent(context, MainActivity::class.java),
                PendingIntent.FLAG_IMMUTABLE
            )
        }

        val notif = NotificationCompat.Builder(context, CHANNEL_ITEMS)
            .setContentTitle(title)
            .setContentText(text)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentIntent(contentIntent)
            .setAutoCancel(true)
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .build()

        try {
            NotificationManagerCompat.from(context).notify(notifId, notif)
        } catch (_: SecurityException) {
            // El usuario no concedió permiso POST_NOTIFICATIONS — ignorar
        }
    }
}
