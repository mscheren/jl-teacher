package dev.jlteacher.app

import android.content.Context
import android.content.Intent
import android.net.Uri

/** What Python can use of Android (class Shell in src/jl_teacher/shell.py). Called from background threads. */
class Shell(private val context: Context) {
    private val preferences = context.getSharedPreferences("settings", Context.MODE_PRIVATE)

    @JvmField val vault = SecretVault(preferences)
    @JvmField val alerts = Alerts(context)

    /** A setting that version 1.0 stored without encryption, or null. */
    fun old(name: String): String? = preferences.getString(name, null)

    /** Open the login page of Google in the browser, because Google does not allow it in a WebView. */
    fun browse(url: String) {
        require(url.startsWith("https://accounts.google.com/")) { "Not a login page" }
        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}
