package dev.jlteacher.app

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Called by the alarm of the next reminder, and by Android when alarms are lost or have to change. */
class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val alarms = Alarms(context.applicationContext)
        alarms.handlePassed()
        when (intent.action) {
            Intent.ACTION_TIMEZONE_CHANGED, Intent.ACTION_TIME_CHANGED -> alarms.recalculate()
        }
    }
}
