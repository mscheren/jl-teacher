package dev.jlteacher.app

import android.content.Context
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File

/** The shared Python app (src/jl_teacher/mobile.py). All calls block, so use a background thread. */
object PythonServer {
    /** Where the app is served, and the token that every request needs as cookie. */
    data class Address(val url: String, val token: String) {
        val cookie get() = "jl_token=$token"
    }

    /** Start the server, or return the address of the running one. */
    fun start(context: Context): Address {
        val info = checkNotNull(call("start", context.applicationContext))
        val port = info.callAttr("__getitem__", "port").toInt()
        return Address("http://127.0.0.1:$port/", info.callAttr("__getitem__", "token").toString())
    }

    /** Handle the reminders that are due. The server is not needed for this. */
    fun runReminders(context: Context) {
        call("run_reminders", context.applicationContext)
    }

    /** True if the app is running and synchronizes its sessions with a storage. */
    fun hasStorage(context: Context) = checkNotNull(call("has_storage", context.applicationContext)).toBoolean()

    /** Synchronize the sessions. The server is not needed for this. Returns false if it has to be repeated. */
    fun synchronize(context: Context) = checkNotNull(call("synchronize", context.applicationContext)).toBoolean()

    private fun call(function: String, app: Context): PyObject? {
        synchronized(this) { if (!Python.isStarted()) Python.start(AndroidPlatform(app)) }
        // Chaquopy unpacks its CA certificates here
        val caBundle = File(app.filesDir, "chaquopy/cacert.pem")
        return Python.getInstance().getModule("jl_teacher.mobile")
            .callAttr(function, app.filesDir.path, caBundle.path, Shell(app))
    }
}
