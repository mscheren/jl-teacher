package dev.jlteacher.app

import android.Manifest.permission.POST_NOTIFICATIONS
import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.res.Configuration
import android.net.Uri
import android.os.Bundle
import android.util.Log
import android.view.Gravity
import android.view.View
import android.webkit.CookieManager
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import com.chaquo.python.PyException
import java.util.concurrent.Executors

/** Shows the web app, which runs in this process, in a WebView. */
class MainActivity : ComponentActivity() {
    private lateinit var container: FrameLayout
    private lateinit var web: WebView
    @Volatile
    private var address: PythonServer.Address? = null  // also read by the thread of the WebView
    private var fragment: String? = null
    private val shared = SharedContent(this)
    private val question = { runOnUiThread { if (!isDestroyed) askUser.launch(POST_NOTIFICATIONS) } }
    private val askUser = registerForActivityResult(ActivityResultContracts.RequestPermission()) {
        web.evaluateJavascript("window.jlTeacher && window.jlTeacher.updateAlertProblems()", null)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        fragment = if (savedInstanceState == null) focusFragment(intent) else savedInstanceState.getString(FRAGMENT)
        if (savedInstanceState == null) shared.take(intent)
        Alerts.question = question
        container = FrameLayout(this).apply { padForSystemBarsAndKeyboard() }
        setContentView(container)
        web = createWebView()
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() = goBack()
        })
        startServer()
    }

    /** The user tapped a notification or shared something while the app is open. */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        if (shared.take(intent) && web.url != null) shared.show(web)
        val target = focusFragment(intent) ?: return
        if (web.url == null) fragment = target else web.evaluateJavascript("location.hash = '$target'", null)
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putString(FRAGMENT, web.url?.substringAfter('#', ""))
    }

    /** The theme of the system changed: the page stays open and follows it (static/js/theme.js). */
    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        enableEdgeToEdge()  // colour of the system bar icons
        window.setBackgroundDrawableResource(R.color.panel)
    }

    /** Another app covers this one: the page stops recording and playing (static/js/shell.js). */
    override fun onStop() {
        web.evaluateJavascript("window.jlTeacher && window.jlTeacher.pause()", null)
        if (address != null) worker.execute { if (hasStorage()) SyncWorker.start(applicationContext) }
        super.onStop()
    }

    override fun onDestroy() {
        if (Alerts.question === question) Alerts.question = null
        web.destroy()
        super.onDestroy()
    }

    @SuppressLint("SetJavaScriptEnabled")  // only pages of the app's own server are loaded
    private fun createWebView() = WebView(this).apply {
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.allowFileAccess = false
        settings.allowContentAccess = false
        settings.mediaPlaybackRequiresUserGesture = false  // answers of the conversation partner are played at once
        val files = FileChooser(this@MainActivity).also { it.deleteOldPhotos() }
        val export = SessionExport(this@MainActivity) { address }
        webChromeClient = PageChromeClient(files, Microphone(this@MainActivity), ::isOwnPage)
        webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                if (!isOwnPage(request.url)) {
                    if (request.hasGesture() && request.url.scheme == "https") openBrowser(request.url)
                    return true
                }
                val isExport = request.url.path == SessionExport.PATH
                if (isExport) export.start()
                return isExport
            }

            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest) =
                if (isOwnPage(request.url) && request.url.path == SharedContent.PATH) shared.response() else null

            override fun onPageFinished(view: WebView, url: String) = shared.show(view)
        }
    }

    private fun isOwnPage(url: Uri): Boolean {
        val own = Uri.parse(address?.url ?: return false)
        return url.scheme == own.scheme && url.authority == own.authority
    }

    private fun openBrowser(url: Uri) {
        try {
            startActivity(Intent(Intent.ACTION_VIEW, url))
        } catch (_: ActivityNotFoundException) {
            Toast.makeText(this, R.string.no_browser, Toast.LENGTH_LONG).show()
        }
    }

    private fun startServer() {
        show(ProgressBar(this), FrameLayout.LayoutParams.WRAP_CONTENT)
        worker.execute {
            try {
                val address = PythonServer.start(applicationContext)
                runOnUiThread { if (!isDestroyed) open(address) }
            } catch (e: PyException) {
                runOnUiThread { if (!isDestroyed) showError(e) }
            }
        }
    }

    private fun hasStorage() = try {
        PythonServer.hasStorage(applicationContext)
    } catch (e: PyException) {
        Log.e("MainActivity", "The storage is unknown", e)
        false
    }

    private fun open(address: PythonServer.Address) {
        this.address = address
        val cookie = "${address.cookie}; HttpOnly; SameSite=Strict; Path=/"
        CookieManager.getInstance().setCookie(address.url, cookie) {
            show(web, FrameLayout.LayoutParams.MATCH_PARENT)
            web.loadUrl(if (fragment.isNullOrEmpty()) address.url else "${address.url}#$fragment")
            fragment = null
        }
    }

    private fun showError(error: PyException) {
        show(
            TextView(this).apply {
                text = getString(R.string.start_failed, error.message)
                setTextIsSelectable(true)
                setPadding(48, 48, 48, 48)
            },
            FrameLayout.LayoutParams.MATCH_PARENT,
        )
    }

    private fun show(view: View, size: Int) {
        container.removeAllViews()
        container.addView(view, FrameLayout.LayoutParams(size, size, Gravity.CENTER))
    }

    /** The page closes its sheet, drawer or session (static/js/shell.js); with nothing left the app closes. */
    private fun goBack() {
        web.evaluateJavascript("window.jlTeacher ? window.jlTeacher.back() : false") { handled ->
            if (handled != "true") finish()
        }
    }

    /** The address of the learning focus that a notification belongs to, null for other starts of the app. */
    private fun focusFragment(intent: Intent): String? =
        intent.getIntExtra(FOCUS_ID, 0).takeIf { it > 0 }?.let { "/focus/$it" }

    companion object {
        /** Number of the learning focus to open */
        const val FOCUS_ID = "focus_id"
        private const val FRAGMENT = "fragment"

        // One thread for all activity instances: two starts never overlap
        private val worker = Executors.newSingleThreadExecutor()!!
    }
}
