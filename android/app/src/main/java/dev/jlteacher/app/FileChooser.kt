package dev.jlteacher.app

import android.content.ActivityNotFoundException
import android.net.Uri
import android.webkit.ValueCallback
import android.webkit.WebChromeClient.FileChooserParams
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.FileProvider
import java.io.File

/**
 * File inputs of the page: the camera app for inputs with `capture`, otherwise the file picker.
 *
 * Create it in onCreate(), as activity results have to be registered before the activity is started.
 */
class FileChooser(private val activity: ComponentActivity) {
    private var pending: ValueCallback<Array<Uri>>? = null
    private var photo: Uri? = null
    private val photoDir = File(activity.cacheDir, "photos")

    private val takePicture = activity.registerForActivityResult(ActivityResultContracts.TakePicture()) { taken ->
        finish(if (taken) listOfNotNull(photo) else emptyList())
    }
    private val pickOne = activity.registerForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        finish(listOfNotNull(uri))
    }
    private val pickSeveral = activity.registerForActivityResult(ActivityResultContracts.GetMultipleContents()) {
        finish(it)
    }

    fun open(callback: ValueCallback<Array<Uri>>, params: FileChooserParams) {
        finish(emptyList())  // the page only gets answers for the latest request
        pending = callback
        val type = if (params.acceptTypes.any { it.startsWith("image/") }) IMAGES else ANY
        try {
            when {
                params.isCaptureEnabled -> takePicture.launch(newPhoto().also { photo = it })
                params.mode == FileChooserParams.MODE_OPEN_MULTIPLE -> pickSeveral.launch(type)
                else -> pickOne.launch(type)
            }
        } catch (_: ActivityNotFoundException) {
            Toast.makeText(activity, R.string.no_camera, Toast.LENGTH_LONG).show()
            finish(emptyList())
        }
    }

    /** Delete photos of earlier sessions; the app keeps the uploaded copies in its database. */
    fun deleteOldPhotos() {
        photoDir.listFiles()?.forEach { it.delete() }
    }

    private fun newPhoto(): Uri {
        photoDir.mkdirs()
        val file = File(photoDir, "photo_${System.currentTimeMillis()}.jpg")
        return FileProvider.getUriForFile(activity, "${activity.packageName}.files", file)
    }

    private fun finish(uris: List<Uri>) {
        pending?.onReceiveValue(if (uris.isEmpty()) null else uris.toTypedArray())
        pending = null
    }

    private companion object {
        const val IMAGES = "image/*"
        const val ANY = "*/*"
    }
}
