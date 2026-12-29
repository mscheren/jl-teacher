package dev.jlteacher.app

import android.content.Context
import android.content.Intent
import android.net.Uri

/** What Python can use of Android (class Shell in src/jl_teacher/shell.py). Called from background threads. */
class Shell(private val context: Context) {
    @JvmField val vault = SecretVault(context.getSharedPreferences("settings", Context.MODE_PRIVATE))
    @JvmField val alerts = Alerts(context)

    /** The language of the phone as a code, for example "de". */
    fun language(): String = context.resources.configuration.locales[0].language

    /** The version of the installed app, for example "1.2.3". */
    fun version(): String = context.packageManager.getPackageInfo(context.packageName, 0).versionName.orEmpty()

    /** Open the login page of Google in the browser, because Google does not allow it in a WebView. */
    fun browse(url: String) {
        require(url.startsWith("https://accounts.google.com/")) { "Not a login page" }
        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}
