package dev.jlteacher.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.util.Log
import androidx.work.Constraints
import androidx.work.ExistingWorkPolicy
import androidx.work.ForegroundInfo
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.OutOfQuotaPolicy
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import com.chaquo.python.PyException

/** Lets Python handle the reminders that are due, also while the app is closed. */
class ReminderWorker(context: Context, parameters: WorkerParameters) : Worker(context, parameters) {
    override fun doWork(): Result = try {
        PythonServer.runReminders(applicationContext)
        Result.success()
    } catch (e: PyException) {
        Log.e("ReminderWorker", "The reminders could not be handled", e)
        if (runAttemptCount < MAX_REPETITIONS) Result.retry() else Result.failure()
    }

    /** Before Android 12, an urgent job has to show a notification while it runs. */
    override fun getForegroundInfo(): ForegroundInfo {
        val name = applicationContext.getString(R.string.work_channel)
        applicationContext.getSystemService(NotificationManager::class.java)
            .createNotificationChannel(NotificationChannel(CHANNEL, name, NotificationManager.IMPORTANCE_MIN))
        val notification = Notification.Builder(applicationContext, CHANNEL)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(name)
            .build()
        return ForegroundInfo(NOTIFICATION, notification)
    }

    companion object {
        private const val CHANNEL = "work"
        private const val NOTIFICATION = 2
        private const val MAX_REPETITIONS = 3

        /** Start a job, unless the same kind is already waiting or running. It then handles the new events, too. */
        fun start(context: Context, needsNetwork: Boolean) {
            val network = if (needsNetwork) NetworkType.CONNECTED else NetworkType.NOT_REQUIRED
            val request = OneTimeWorkRequestBuilder<ReminderWorker>()
                .setConstraints(Constraints.Builder().setRequiredNetworkType(network).build())
                .setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST)
                .build()
            val name = if (needsNetwork) "summary" else "alert"
            WorkManager.getInstance(context).enqueueUniqueWork(name, ExistingWorkPolicy.KEEP, request)
        }
    }
}
