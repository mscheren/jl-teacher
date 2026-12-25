package dev.jlteacher.app

import android.Manifest.permission.RECORD_AUDIO
import android.content.pm.PackageManager.PERMISSION_GRANTED
import android.webkit.PermissionRequest
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.ContextCompat

/**
 * Microphone for recordings of the page. The user is asked for the Android permission at the first recording.
 *
 * Create it in onCreate(), as activity results have to be registered before the activity is started.
 */
class Microphone(private val activity: ComponentActivity) {
    private var pending: PermissionRequest? = null

    private val askUser = activity.registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        answer(granted)
    }

    fun open(request: PermissionRequest) {
        answer(false)  // the page only gets answers for the latest request
        pending = request
        if (ContextCompat.checkSelfPermission(activity, RECORD_AUDIO) == PERMISSION_GRANTED) answer(true)
        else askUser.launch(RECORD_AUDIO)
    }

    /** The page no longer waits for an answer. */
    fun cancel(request: PermissionRequest) {
        if (pending == request) pending = null
    }

    private fun answer(granted: Boolean) {
        pending?.run { if (granted) grant(arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE)) else deny() }
        pending = null
    }
}
