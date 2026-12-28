package dev.jlteacher.app

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.util.Log
import android.webkit.WebResourceResponse
import android.webkit.WebView
import androidx.core.content.IntentCompat
import org.json.JSONObject

/** Text or an image from the share menu of another app. The page asks the user before it is stored (share-sheet.js). */
class SharedContent(private val activity: Activity) {
    @Volatile
    private var image: Image? = null  // read by the thread of the WebView
    private var pending: JSONObject? = null  // not shown yet

    private class Image(val uri: Uri, val type: String?)  // the type that the other app claims

    /** Take over the content of an intent. Returns false if it contains none. */
    fun take(intent: Intent): Boolean {
        val isOld = intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0
        if (intent.action != Intent.ACTION_SEND || isOld) return false
        val stream = IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
        val isImage = intent.type?.startsWith("image/") == true && stream != null && isForeign(stream)
        image = stream?.takeIf { isImage }?.let { Image(it, intent.type) }
        pending = JSONObject()
            .put("image", if (isImage) PATH else JSONObject.NULL)
            .put("text", intent.getCharSequenceExtra(Intent.EXTRA_TEXT)?.take(MAX_TEXT)?.toString().orEmpty())
            .put("subject", intent.getStringExtra(Intent.EXTRA_SUBJECT)?.take(MAX_TEXT).orEmpty())
        return true
    }

    /** Hand the content over to the page, as soon as it is loaded. */
    fun show(web: WebView) {
        val content = pending ?: return
        web.evaluateJavascript("window.jlTeacher ? window.jlTeacher.share($content) : false") { shown ->
            if (shown == "true" && pending === content) pending = null
        }
    }

    /** The image as the answer to a request of the page. */
    fun response(): WebResourceResponse = try {
        val shared = image ?: throw IllegalStateException("No image was shared")
        val resolver = activity.applicationContext.contentResolver
        // never another type, because the page could run a document with its own rights
        val type = TYPES[resolver.getType(shared.uri)] ?: TYPES[shared.type] ?: UNSUPPORTED
        val headers = mapOf("X-Content-Type-Options" to "nosniff")
        WebResourceResponse(type, null, 200, "OK", headers, resolver.openInputStream(shared.uri))
    } catch (e: Exception) {  // the image belongs to another app, which can throw anything
        Log.e("SharedContent", "The shared image cannot be read", e)
        WebResourceResponse("text/plain", null, 404, "Not Found", emptyMap(), null)
    }

    /** Files of this app are refused, because the other app may not be allowed to read them. */
    private fun isForeign(uri: Uri) =
        uri.scheme == "content" && uri.authority?.substringAfterLast('@')?.startsWith(activity.packageName) == false

    companion object {
        const val PATH = "/shared/image"
        private const val MAX_TEXT = 10_000  // characters, the user can shorten the text to the limit of the page
        private const val UNSUPPORTED = "application/octet-stream"
        private val TYPES = mapOf(
            "image/png" to "image/png",
            "image/jpeg" to "image/jpeg",
            "image/jpg" to "image/jpeg",
            "image/webp" to "image/webp",
        )
    }
}
