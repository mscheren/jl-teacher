package dev.jlteacher.app

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import android.util.Log
import androidx.core.content.edit
import java.security.GeneralSecurityException
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * User settings in the private preferences of the app. The API key is encrypted with a key that never leaves the
 * Android Keystore.
 */
class SettingsStore(context: Context) {
    private val preferences = context.getSharedPreferences("settings", Context.MODE_PRIVATE)

    /** The Gemini API key, or null if none is stored or it can no longer be decrypted. */
    var apiKey: String?
        get() = preferences.getString(API_KEY, null)?.let(::decrypt)
        set(value) = preferences.edit { putString(API_KEY, value?.let(::encrypt)) }

    /** Model for everything except the recognition of speech; empty for the defaults of the Python app. */
    var model: String
        get() = preferences.getString(MODEL, "").orEmpty()
        set(value) = preferences.edit { putString(MODEL, value) }

    /** Reasoning effort for the image recognition, one of [EFFORTS], or [NO_EFFORT] for all functions. */
    var effort: String
        get() = preferences.getString(EFFORT, DEFAULT_EFFORT) ?: DEFAULT_EFFORT
        set(value) = preferences.edit { putString(EFFORT, value) }

    /** Values for `options` of jl_teacher.mobile.start(), keys as in .env.example. */
    fun options(): Map<String, String> = buildMap {
        if (effort == NO_EFFORT) FUNCTIONS.forEach { put("REASONING_EFFORT_$it", "") }
        else put("REASONING_EFFORT_RECOGNITION", effort)
        if (model.isNotEmpty()) FUNCTIONS.forEach { put("GEMINI_MODEL_$it", model) }
    }

    private fun encrypt(plain: String): String {
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, secretKey())
        return Base64.encodeToString(cipher.iv + cipher.doFinal(plain.toByteArray()), Base64.NO_WRAP)
    }

    private fun decrypt(stored: String): String? = try {
        val bytes = Base64.decode(stored, Base64.NO_WRAP)
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.DECRYPT_MODE, secretKey(), GCMParameterSpec(TAG_BITS, bytes, 0, IV_BYTES))
        String(cipher.doFinal(bytes, IV_BYTES, bytes.size - IV_BYTES))
    } catch (e: GeneralSecurityException) {
        Log.w("SettingsStore", "Stored API key cannot be decrypted, it has to be entered again", e)
        null
    }

    private fun secretKey(): SecretKey {
        val keyStore = KeyStore.getInstance(PROVIDER).apply { load(null) }
        (keyStore.getKey(KEY_ALIAS, null) as? SecretKey)?.let { return it }
        val spec = KeyGenParameterSpec
            .Builder(KEY_ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .build()
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, PROVIDER).apply { init(spec) }.generateKey()
    }

    companion object {
        val EFFORTS = listOf("low", "medium", "high")
        const val NO_EFFORT = "off"  // for models that reject the option
        private val FUNCTIONS = listOf("RECOGNITION", "CHAT", "CORRECTION", "CONVERSATION")
        private const val DEFAULT_EFFORT = "medium"
        private const val API_KEY = "api_key"
        private const val MODEL = "model"
        private const val EFFORT = "effort"
        private const val PROVIDER = "AndroidKeyStore"
        private const val KEY_ALIAS = "settings"
        private const val TRANSFORMATION = "AES/GCM/NoPadding"
        private const val IV_BYTES = 12
        private const val TAG_BITS = 128
    }
}
