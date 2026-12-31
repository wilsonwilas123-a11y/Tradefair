package com.aistudio.tradefair.data.remote

import android.content.Context
import android.content.SharedPreferences
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.aistudio.tradefair.BuildConfig
import java.security.KeyStore
import java.util.UUID
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Hardware/AndroidKeyStore-backed storage (EncryptedSharedPreferences + MasterKey AES-256-GCM)
 * for TradeFair JWTs, persistent device ID, and the 32-byte Play-Integrity-issued HMAC signing key.
 */
class SecureTokenVault(context: Context) {
    private val appContext = context.applicationContext
    private val encryptedPrefs: SharedPreferences? = createEncryptedPrefs(appContext)
    private val fallbackPrefs: SharedPreferences =
        appContext.getSharedPreferences(PREFS_NAME_FALLBACK, Context.MODE_PRIVATE)
    private val backingPrefs: SharedPreferences = encryptedPrefs ?: fallbackPrefs
    private val usesEncryptedPrefs: Boolean = encryptedPrefs != null

    @Volatile
    var serverClockOffsetSeconds: Long = backingPrefs.getLong(KEY_CLOCK_OFFSET, 0L)
        private set

    fun getOrCreateDeviceId(): String {
        val existing = readSecret(KEY_DEVICE_ID)
        if (!existing.isNullOrBlank()) return existing
        val created = UUID.randomUUID().toString()
        writeSecret(KEY_DEVICE_ID, created)
        return created
    }

    fun getDeviceSigningKeyHex(): String? = readSecret(KEY_DEVICE_SIGNING_KEY)

    fun saveDeviceSigningKey(signingKeyHex: String) {
        val cleaned = signingKeyHex.trim()
        if (cleaned.isNotEmpty()) {
            writeSecret(KEY_DEVICE_SIGNING_KEY, cleaned)
        }
    }

    fun clearDeviceSigningKey() {
        backingPrefs.edit().remove(KEY_DEVICE_SIGNING_KEY).apply()
    }

    fun getAccessToken(): String? = readSecret(KEY_ACCESS_TOKEN)
    fun getRefreshToken(): String? = readSecret(KEY_REFRESH_TOKEN)
    fun getSigningKeyHex(): String? = readSecret(KEY_SIGNING_KEY)
    fun getSigningKid(): String = backingPrefs.getString(KEY_SIGNING_KID, "v1") ?: "v1"

    fun getBackendBaseUrl(): String {
        val override = backingPrefs.getString(KEY_BASE_URL, null)?.trim()
        return if (!override.isNullOrEmpty()) override.trimEnd('/')
        else BuildConfig.TRADEFAIR_API_BASE_URL.trim().trimEnd('/')
    }

    fun setBackendBaseUrl(url: String) {
        backingPrefs.edit().putString(KEY_BASE_URL, url.trim().trimEnd('/')).apply()
    }

    fun hasActiveBackendSession(): Boolean =
        !getAccessToken().isNullOrBlank() &&
            (!getDeviceSigningKeyHex().isNullOrBlank() || !getSigningKeyHex().isNullOrBlank())

    fun saveSession(
        accessToken: String,
        refreshToken: String,
        signingKeyHex: String?,
        signingKid: String? = null,
    ) {
        val editor = backingPrefs.edit()
            .putString(KEY_ACCESS_TOKEN, encodeValue(accessToken))
            .putString(KEY_REFRESH_TOKEN, encodeValue(refreshToken))
        if (!signingKeyHex.isNullOrBlank()) {
            editor.putString(KEY_SIGNING_KEY, encodeValue(signingKeyHex))
        }
        if (!signingKid.isNullOrBlank()) {
            editor.putString(KEY_SIGNING_KID, signingKid)
        }
        editor.apply()
    }

    fun updateServerTime(serverUnixSeconds: Long) {
        val localNow = System.currentTimeMillis() / 1000L
        val offset = serverUnixSeconds - localNow
        serverClockOffsetSeconds = offset
        backingPrefs.edit().putLong(KEY_CLOCK_OFFSET, offset).apply()
    }

    fun currentSyncedUnixSeconds(): Long = (System.currentTimeMillis() / 1000L) + serverClockOffsetSeconds

    fun clearSession() {
        backingPrefs.edit()
            .remove(KEY_ACCESS_TOKEN)
            .remove(KEY_REFRESH_TOKEN)
            .remove(KEY_SIGNING_KEY)
            .remove(KEY_SIGNING_KID)
            .apply()
    }

    private fun readSecret(key: String): String? {
        val stored = backingPrefs.getString(key, null) ?: return null
        return if (usesEncryptedPrefs) stored.takeIf { it.isNotBlank() } else decrypt(stored)
    }

    private fun writeSecret(key: String, value: String) {
        backingPrefs.edit().putString(key, encodeValue(value)).apply()
    }

    private fun encodeValue(plaintext: String): String =
        if (usesEncryptedPrefs) plaintext else encrypt(plaintext)

    private fun createEncryptedPrefs(context: Context): SharedPreferences? {
        return try {
            val masterKey = MasterKey.Builder(context)
                .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
                .build()
            EncryptedSharedPreferences.create(
                context,
                PREFS_NAME_ENCRYPTED,
                masterKey,
                EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
                EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
            )
        } catch (_: Exception) {
            null
        }
    }

    private fun getOrCreateKey(): SecretKey {
        val keyStore = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
        (keyStore.getKey(KEY_ALIAS, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, ANDROID_KEYSTORE)
        generator.init(
            KeyGenParameterSpec.Builder(
                KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build(),
        )
        return generator.generateKey()
    }

    private fun encrypt(plaintext: String): String {
        return try {
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
            val iv = cipher.iv
            val ct = cipher.doFinal(plaintext.toByteArray(Charsets.UTF_8))
            val combined = ByteArray(iv.size + ct.size)
            System.arraycopy(iv, 0, combined, 0, iv.size)
            System.arraycopy(ct, 0, combined, iv.size, ct.size)
            Base64.encodeToString(combined, Base64.NO_WRAP)
        } catch (_: Exception) {
            ""
        }
    }

    private fun decrypt(encoded: String?): String? {
        if (encoded.isNullOrBlank()) return null
        return try {
            val combined = Base64.decode(encoded, Base64.NO_WRAP)
            if (combined.size <= GCM_IV_LENGTH) return null
            val iv = combined.copyOfRange(0, GCM_IV_LENGTH)
            val ct = combined.copyOfRange(GCM_IV_LENGTH, combined.size)
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), GCMParameterSpec(GCM_TAG_BITS, iv))
            String(cipher.doFinal(ct), Charsets.UTF_8)
        } catch (_: Exception) {
            null
        }
    }

    companion object {
        private const val PREFS_NAME_ENCRYPTED = "tradefair_secure_vault_enc"
        private const val PREFS_NAME_FALLBACK = "tradefair_secure_vault"
        private const val KEY_ALIAS = "tradefair_vault_aes_key"
        private const val ANDROID_KEYSTORE = "AndroidKeyStore"
        private const val TRANSFORMATION = "AES/GCM/NoPadding"
        private const val GCM_IV_LENGTH = 12
        private const val GCM_TAG_BITS = 128

        private const val KEY_DEVICE_ID = "tf_device_id"
        private const val KEY_DEVICE_SIGNING_KEY = "tf_device_signing_key"
        private const val KEY_ACCESS_TOKEN = "access_token_enc"
        private const val KEY_REFRESH_TOKEN = "refresh_token_enc"
        private const val KEY_SIGNING_KEY = "signing_key_enc"
        private const val KEY_SIGNING_KID = "signing_kid"
        private const val KEY_CLOCK_OFFSET = "clock_offset_sec"
        private const val KEY_BASE_URL = "backend_base_url"
    }
}
