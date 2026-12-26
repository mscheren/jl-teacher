package dev.jlteacher.app

import android.Manifest.permission.POST_NOTIFICATIONS
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager.PERMISSION_GRANTED
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import android.provider.Settings
import androidx.core.content.ContextCompat

/** Notifications of the learning focus and what prevents them (class AlertPlatform in src/jl_teacher/alerts.py). */
class Alerts(private val context: Context) {
    private val notifications = context.getSystemService(NotificationManager::class.java)

    init {
        val name = context.getString(R.string.focus_channel)
        val channel = NotificationChannel(CHANNEL, name, NotificationManager.IMPORTANCE_DEFAULT)
        notifications.createNotificationChannel(channel)
    }

    fun schedule(events: String, isExact: Boolean) = Alarms(context).replace(events, isExact)

    /** A new notification replaces the last one. */
    fun show(reportId: Int, title: String, text: String, isPublic: Boolean) {
        val hidden = builder(reportId).setContentTitle(context.getString(R.string.focus_hidden)).build()
        val notification = builder(reportId)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(Notification.BigTextStyle().bigText(text))
            .setVisibility(if (isPublic) Notification.VISIBILITY_PUBLIC else Notification.VISIBILITY_PRIVATE)
            .setPublicVersion(hidden)
            .build()
        notifications.notify(NOTIFICATION, notification)
    }

    fun problems(): Array<String> = listOfNotNull(
        "notifications".takeUnless { areAllowed() },
        "exact".takeUnless { Alarms(context).canBeExact() },
        "battery".takeUnless { power().isIgnoringBatteryOptimizations(context.packageName) },
    ).toTypedArray()

    /** Android shows this question only until the user has refused it twice. */
    fun ask() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return
        if (ContextCompat.checkSelfPermission(context, POST_NOTIFICATIONS) != PERMISSION_GRANTED) question?.invoke()
    }

    fun open(problem: String) {
        val app = Uri.fromParts("package", context.packageName, null)
        val intent = when {
            problem == "notifications" -> Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
            problem == "exact" && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S ->
                Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, app)
            else -> Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, app)
        }
        context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    private fun areAllowed() = notifications.areNotificationsEnabled() &&
        notifications.getNotificationChannel(CHANNEL)?.importance != NotificationManager.IMPORTANCE_NONE

    private fun power() = context.getSystemService(PowerManager::class.java)

    private fun builder(reportId: Int): Notification.Builder {
        val intent = Intent(context, MainActivity::class.java).putExtra(MainActivity.FOCUS_ID, reportId)
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        return Notification.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_notification)
            .setColor(context.getColor(R.color.accent))
            .setContentIntent(PendingIntent.getActivity(context, 0, intent, flags))
            .setAutoCancel(true)
    }

    companion object {
        /** Asks the user for the permission. Set by the activity, which has to show the question. */
        @Volatile var question: (() -> Unit)? = null

        private const val CHANNEL = "focus"
        private const val NOTIFICATION = 1
    }
}
