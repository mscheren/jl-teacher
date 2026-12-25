package dev.jlteacher.app

import android.view.View
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat

/**
 * Keep the content of a view clear of the system bars, the camera cutout and the keyboard.
 *
 * Use it on a container, not on a WebView: a WebView ignores its own padding for the page content.
 */
fun View.padForSystemBarsAndKeyboard() {
    ViewCompat.setOnApplyWindowInsetsListener(this) { view, insets ->
        val space = insets.getInsets(
            WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or
                WindowInsetsCompat.Type.ime(),
        )
        view.setPadding(space.left, space.top, space.right, space.bottom)
        WindowInsetsCompat.CONSUMED
    }
}
