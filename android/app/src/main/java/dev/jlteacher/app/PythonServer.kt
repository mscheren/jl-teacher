package dev.jlteacher.app

import android.content.Context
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
        val app = context.applicationContext
        if (!Python.isStarted()) Python.start(AndroidPlatform(app))
        // Chaquopy unpacks its CA certificates here
        val caBundle = File(app.filesDir, "chaquopy/cacert.pem")
        val info = Python.getInstance().getModule("jl_teacher.mobile")
            .callAttr("start", app.filesDir.path, caBundle.path, Shell(app))
        val port = info.callAttr("__getitem__", "port").toInt()
        return Address("http://127.0.0.1:$port/", info.callAttr("__getitem__", "token").toString())
    }
}
