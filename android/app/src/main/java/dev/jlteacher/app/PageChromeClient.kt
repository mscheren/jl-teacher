package dev.jlteacher.app

import android.net.Uri
import android.webkit.PermissionRequest
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebView

/** Connects the page with the file chooser and the microphone. Everything else the page asks for is denied. */
class PageChromeClient(
    private val files: FileChooser,
    private val microphone: Microphone,
    private val isOwnPage: (Uri) -> Boolean,
) : WebChromeClient() {
    override fun onShowFileChooser(
        view: WebView, callback: ValueCallback<Array<Uri>>, params: FileChooserParams,
    ): Boolean {
        files.open(callback, params)
        return true
    }

    override fun onPermissionRequest(request: PermissionRequest) {
        val isAudio = request.resources.contentEquals(arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE))
        if (isAudio && isOwnPage(request.origin)) microphone.open(request) else request.deny()
    }

    override fun onPermissionRequestCanceled(request: PermissionRequest) = microphone.cancel(request)
}
