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
    fun start(context: Context, apiKey: String, options: Map<String, String>): Address {
        if (!Python.isStarted()) Python.start(AndroidPlatform(context.applicationContext))
        val python = Python.getInstance()
        val pythonOptions = python.builtins.callAttr("dict")
        options.forEach { (name, value) -> pythonOptions.callAttr("__setitem__", name, value) }
        // Chaquopy unpacks its CA certificates here
        val caBundle = File(context.filesDir, "chaquopy/cacert.pem")
        val info = python.getModule(MODULE)
            .callAttr("start", apiKey, context.filesDir.path, caBundle.path, pythonOptions)
        val port = info.callAttr("__getitem__", "port").toInt()
        return Address("http://127.0.0.1:$port/", info.callAttr("__getitem__", "token").toString())
    }

    /** Stop the server, so that the next start uses new settings. */
    fun stop() {
        if (Python.isStarted()) Python.getInstance().getModule(MODULE).callAttr("stop")
    }

    private const val MODULE = "jl_teacher.mobile"
}
