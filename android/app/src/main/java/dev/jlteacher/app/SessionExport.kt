package dev.jlteacher.app

import android.content.ActivityNotFoundException
import android.net.Uri
import android.provider.DocumentsContract
import android.util.Log
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.time.LocalDate
import kotlin.concurrent.thread

/**
 * Saves the export of all sessions to a file that the user chooses, because a WebView cannot download files.
 *
 * Create it in onCreate(), as activity results have to be registered before the activity is started.
 */
class SessionExport(private val activity: ComponentActivity, private val address: () -> PythonServer.Address?) {
    private val createFile = activity.registerForActivityResult(ActivityResultContracts.CreateDocument(TYPE)) { uri ->
        if (uri != null) save(uri)
    }

    fun start() {
        try {
            createFile.launch("jl-teacher-${LocalDate.now()}.db")
        } catch (_: ActivityNotFoundException) {
            report(R.string.export_failed)
        }
    }

    private fun save(target: Uri) {
        val server = address()
        val resolver = activity.applicationContext.contentResolver
        thread {
            val message = try {
                download(server ?: throw IOException("The server does not run")) { source ->
                    val file = resolver.openOutputStream(target, "wt") ?: throw IOException("No access to $target")
                    file.use { source.copyTo(it) }
                }
                R.string.export_saved
            } catch (e: Exception) {  // the storage can belong to another app, which can throw anything
                Log.e(TAG, "Export failed", e)
                runCatching { DocumentsContract.deleteDocument(resolver, target) }  // incomplete
                R.string.export_failed
            }
            activity.runOnUiThread { report(message) }
        }
    }

    private fun download(server: PythonServer.Address, read: (java.io.InputStream) -> Unit) {
        val connection = URL(server.url.trimEnd('/') + PATH).openConnection() as HttpURLConnection
        try {
            connection.setRequestProperty("Cookie", server.cookie)
            if (connection.responseCode != HttpURLConnection.HTTP_OK) {
                throw IOException("Status ${connection.responseCode}")
            }
            connection.inputStream.use(read)
        } finally {
            connection.disconnect()
        }
    }

    private fun report(message: Int) =
        Toast.makeText(activity.applicationContext, message, Toast.LENGTH_LONG).show()

    companion object {
        const val PATH = "/api/export"
        private const val TYPE = "application/octet-stream"
        private const val TAG = "SessionExport"
    }
}
