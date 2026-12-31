package com.aistudio.tradefair.data.remote

import android.content.Context
import com.aistudio.tradefair.BuildConfig
import com.google.android.play.core.integrity.IntegrityManagerFactory
import com.google.android.play.core.integrity.IntegrityTokenRequest
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

@Serializable
private data class AuthChallengeResponseDto(
    val nonce: String,
    val expires_in: Int = 120,
)

@Serializable
private data class AuthInitRequestDto(
    val nonce: String,
)

@Serializable
private data class AuthInitResponseDto(
    val signing_key: String,
    val device_id: String? = null,
)

/**
 * Orchestrates Play Integrity device session initialization:
 * 1. `GET /auth/challenge` -> single-use Redis challenge nonce (120s TTL)
 * 2. Request Play Integrity token bound to that exact `nonce`
 * 3. `POST /auth/init` (`X-Play-Integrity`, `X-TF-Device`, `nonce`) -> store
 *    32-byte hex signing key inside Keystore-backed [SecureTokenVault].
 */
class PlayIntegrityManager(
    context: Context,
    private val vault: SecureTokenVault,
) {
    private val appContext = context.applicationContext
    private val integrityManager = IntegrityManagerFactory.create(appContext)
    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true }
    private val jsonMediaType = "application/json; charset=utf-8".toMediaType()
    private val initLock = Any()

    fun ensureInitialized(bootstrapClient: OkHttpClient, baseUrl: String): Boolean {
        if (!vault.getDeviceSigningKeyHex().isNullOrBlank()) return true
        return synchronized(initLock) {
            if (!vault.getDeviceSigningKeyHex().isNullOrBlank()) return@synchronized true
            performInitFlow(bootstrapClient, baseUrl)
        }
    }

    fun reinitialize(bootstrapClient: OkHttpClient, baseUrl: String): Boolean {
        return synchronized(initLock) {
            vault.clearDeviceSigningKey()
            performInitFlow(bootstrapClient, baseUrl)
        }
    }

    private fun performInitFlow(bootstrapClient: OkHttpClient, baseUrl: String): Boolean {
        val cleanBase = baseUrl.trim().trimEnd('/')
        if (cleanBase.isBlank()) return false

        val nonce = fetchChallengeNonce(bootstrapClient, cleanBase) ?: return false
        val integrityToken = requestPlayIntegrityTokenBlocking(nonce) ?: return false
        val deviceId = vault.getOrCreateDeviceId()

        val payload = json.encodeToString(AuthInitRequestDto(nonce = nonce))
        val initRequest = Request.Builder()
            .url("$cleanBase/auth/init")
            .post(payload.toRequestBody(jsonMediaType))
            .header("Accept", "application/json")
            .header(BackendSecurityProtocol.HEADER_PLAY_INTEGRITY, integrityToken)
            .header(BackendSecurityProtocol.HEADER_DEVICE, deviceId)
            .build()

        return try {
            bootstrapClient.newCall(initRequest).execute().use { resp ->
                resp.header(BackendSecurityProtocol.HEADER_SERVER_TIME)?.toLongOrNull()?.let { ts ->
                    vault.updateServerTime(ts)
                }
                if (!resp.isSuccessful) return false
                val raw = resp.body?.string().orEmpty()
                val parsed = json.decodeFromString<AuthInitResponseDto>(raw)
                if (parsed.signing_key.isBlank()) return false
                vault.saveDeviceSigningKey(parsed.signing_key)
                true
            }
        } catch (_: Exception) {
            false
        }
    }

    private fun fetchChallengeNonce(bootstrapClient: OkHttpClient, cleanBase: String): String? {
        val req = Request.Builder()
            .url("$cleanBase/auth/challenge")
            .get()
            .header("Accept", "application/json")
            .build()
        return try {
            bootstrapClient.newCall(req).execute().use { resp ->
                resp.header(BackendSecurityProtocol.HEADER_SERVER_TIME)?.toLongOrNull()?.let { ts ->
                    vault.updateServerTime(ts)
                }
                if (!resp.isSuccessful) return null
                val raw = resp.body?.string().orEmpty()
                json.decodeFromString<AuthChallengeResponseDto>(raw).nonce.takeIf { it.isNotBlank() }
            }
        } catch (_: Exception) {
            null
        }
    }

    private fun requestPlayIntegrityTokenBlocking(nonce: String): String? {
        var tokenResult: String? = null
        val latch = CountDownLatch(1)
        val reqBuilder = IntegrityTokenRequest.builder().setNonce(nonce)
        if (BuildConfig.GOOGLE_CLOUD_PROJECT_NUMBER > 0L) {
            reqBuilder.setCloudProjectNumber(BuildConfig.GOOGLE_CLOUD_PROJECT_NUMBER)
        }
        integrityManager.requestIntegrityToken(reqBuilder.build())
            .addOnSuccessListener { response ->
                tokenResult = response.token()
                latch.countDown()
            }
            .addOnFailureListener {
                tokenResult = null
                latch.countDown()
            }
        return try {
            latch.await(15, TimeUnit.SECONDS)
            tokenResult?.takeIf { it.isNotBlank() }
        } catch (_: InterruptedException) {
            Thread.currentThread().interrupt()
            null
        }
    }
}
