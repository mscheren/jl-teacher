package dev.jlteacher.app

import android.os.Bundle
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.EditText
import android.widget.Spinner
import androidx.activity.ComponentActivity
import androidx.activity.enableEdgeToEdge

/** API key, model and reasoning effort. Finishes with RESULT_OK after saving. */
class SettingsActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        setContentView(R.layout.settings)
        findViewById<android.view.View>(R.id.root).padForSystemBarsAndKeyboard()

        val store = SettingsStore(this)
        val key = findViewById<EditText>(R.id.api_key)
        val model = findViewById<EditText>(R.id.model)
        val effort = findViewById<Spinner>(R.id.effort)
        // The stored key is never shown again
        if (store.apiKey != null) key.setHint(R.string.api_key_saved)
        val efforts = listOf(SettingsStore.NO_EFFORT) + SettingsStore.EFFORTS
        effort.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, efforts)
        if (savedInstanceState == null) {
            model.setText(store.model)
            effort.setSelection(efforts.indexOf(store.effort))
        }

        findViewById<Button>(R.id.save).setOnClickListener {
            val entered = key.text.toString().trim()
            if (entered.isEmpty() && store.apiKey == null) {
                key.error = getString(R.string.api_key_missing)
                return@setOnClickListener
            }
            if (entered.isNotEmpty()) store.apiKey = entered
            store.model = model.text.toString().trim()
            store.effort = effort.selectedItem as String
            setResult(RESULT_OK)
            finish()
        }
    }
}
