package dev.jlteacher.app

import android.content.Context
import android.util.Log
import androidx.work.Constraints
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import com.chaquo.python.PyException

/** Synchronizes the sessions after the user left the app, because Android can end the app at any time then. */
class SyncWorker(context: Context, parameters: WorkerParameters) : Worker(context, parameters) {
    override fun doWork(): Result {
        val isDone = try {
            PythonServer.synchronize(applicationContext)
        } catch (e: PyException) {
            Log.e("SyncWorker", "The sessions could not be synchronized", e)
            false
        }
        return if (isDone) Result.success() else if (runAttemptCount < MAX_REPETITIONS) Result.retry() else Result.failure()
    }

    companion object {
        private const val MAX_REPETITIONS = 3

        /** Start a job as soon as there is a network, unless one is already waiting or running. */
        fun start(context: Context) {
            val request = OneTimeWorkRequestBuilder<SyncWorker>()
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork("sync", ExistingWorkPolicy.KEEP, request)
        }
    }
}
