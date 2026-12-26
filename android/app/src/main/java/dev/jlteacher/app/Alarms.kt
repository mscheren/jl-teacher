package dev.jlteacher.app

import android.app.AlarmManager
import android.app.PendingIntent
import android.app.usage.UsageStatsManager
import android.app.usage.UsageStatsManager.STANDBY_BUCKET_RARE
import android.content.Context
import android.content.Intent
import android.os.Build
import org.json.JSONArray

/** The next events of the reminders up to an alert, calculated by Python and kept over restarts. One has an alarm. */
class Alarms(private val context: Context) {
    /** `time` in milliseconds since 1970 */
    private data class Event(val time: Long, val canWaitForNetwork: Boolean)

    private val preferences = context.getSharedPreferences("alarms", Context.MODE_PRIVATE)
    private val manager = context.getSystemService(AlarmManager::class.java)

    /** Set new events, a JSON list of [time, canWaitForNetwork]. */
    fun replace(events: String, isExact: Boolean) = synchronized(LOCK) {
        preferences.edit().putString(EVENTS, events).putBoolean(IS_EXACT, isExact).commit()
        setAlarm(stored())
    }

    /** Start a job for the events that have passed and set the alarm for the next one. */
    fun handlePassed() = synchronized(LOCK) {
        val (passed, next) = stored().partition { it.time <= System.currentTimeMillis() }
        if (passed.isNotEmpty()) {
            ReminderWorker.start(context, needsNetwork = passed.all { it.canWaitForNetwork })
            val rest = JSONArray(next.map { JSONArray(listOf(it.time, it.canWaitForNetwork)) })
            preferences.edit().putString(EVENTS, rest.toString()).commit()
        }
        setAlarm(next)
    }

    /** The clock has changed: calculate the events again, if there are any. */
    fun recalculate() {
        if (synchronized(LOCK) { stored() }.isNotEmpty()) ReminderWorker.start(context, needsNetwork = false)
    }

    fun canBeExact() = Build.VERSION.SDK_INT < Build.VERSION_CODES.S || manager.canScheduleExactAlarms()

    private fun stored(): List<Event> {
        val events = JSONArray(preferences.getString(EVENTS, "[]"))
        return List(events.length()) { events.getJSONArray(it).run { Event(getLong(0), getBoolean(1)) } }
    }

    private fun setAlarm(events: List<Event>) {
        val intent = PendingIntent.getBroadcast(
            context, 0, Intent(context, ReminderReceiver::class.java), PendingIntent.FLAG_IMMUTABLE,
        )
        val time = (if (isRarelyUsed()) events.lastOrNull() else events.firstOrNull())?.time
        when {
            time == null -> manager.cancel(intent)
            preferences.getBoolean(IS_EXACT, false) && canBeExact() ->
                manager.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, time, intent)
            else -> manager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, time, intent)
        }
    }

    /** Android then delays a second alarm by an hour or a day. The run for the alert also creates the summary. */
    private fun isRarelyUsed() = Build.VERSION.SDK_INT >= Build.VERSION_CODES.P &&
        context.getSystemService(UsageStatsManager::class.java).appStandbyBucket >= STANDBY_BUCKET_RARE

    private companion object {
        const val EVENTS = "events"
        const val IS_EXACT = "is_exact"
        val LOCK = Any()
    }
}
