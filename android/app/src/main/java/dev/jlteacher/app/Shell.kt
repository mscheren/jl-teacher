package dev.jlteacher.app

import android.content.Context

/** What Python can use of Android (class Shell in src/jl_teacher/shell.py). Called from background threads. */
class Shell(context: Context) {
    private val preferences = context.getSharedPreferences("settings", Context.MODE_PRIVATE)

    @JvmField val vault = SecretVault(preferences)
    @JvmField val alerts = Alerts(context)

    /** A setting that version 1.0 stored without encryption, or null. */
    fun old(name: String): String? = preferences.getString(name, null)
}
