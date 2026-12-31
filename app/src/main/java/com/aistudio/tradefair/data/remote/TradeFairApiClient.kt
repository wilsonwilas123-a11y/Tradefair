package com.aistudio.tradefair.data.remote

import com.aistudio.tradefair.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import okhttp3.CertificatePinner
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okio.Buffer
import java.io.IOException
import java.net.URI
import java.util.UUID
import java.util.concurrent.TimeUnit

sealed interface ApiResult<out T> {
    data class Success<T>(val data: T) : ApiResult<T>
    data object NotConfigured : ApiResult<Nothing>
    data class Offline(val reason: String) : ApiResult<Nothing>
    data class Error(val code: Int, val message: String) : ApiResult<Nothing>
}

@Serializable
data class PowChallengeDto(
    val nonce: String,
    val difficulty: Int,
    @SerialName("expires_at") val expiresAt: Long,
    val mac: String,
)

@Serializable
data class TokenResponseDto(
    @SerialName("access_token") val accessToken: String,
    @SerialName("refresh_token") val refreshToken: String,
    @SerialName("signing_key") val signingKey: String? = null,
    @SerialName("signing_kid") val signingKid: String? = null,
)

@Serializable
data class RemoteSessionDto(
    val id: String,
    @SerialName("device_name") val deviceName: String? = null,
    @SerialName("ip_address") val ipAddress: String? = null,
    @SerialName("last_active_at") val lastActiveAt: String? = null,
    @SerialName("is_current") val isCurrent: Boolean = false,
)

@Serializable
data class PinVerifyResponseDto(
    val verified: Boolean = false,
)

@Serializable
data class BusinessSetupRequestDto(
    val name: String,
    val category: String,
    @SerialName("operating_type") val operatingType: String,
    val state: String,
    val city: String,
    @SerialName("shop_position") val shopPosition: String,
    @SerialName("market_name") val marketName: String? = null,
    @SerialName("street_name") val streetName: String? = null,
)

@Serializable
data class HealthProbeDto(
    val status: String = "ok",
    val version: String? = null,
)

@Serializable
data class OAuthLoginRequestDto(
    val provider: String,
    @SerialName("id_token") val idToken: String,
    @SerialName("full_name") val fullName: String? = null,
    val email: String? = null,
    @SerialName("avatar_url") val avatarUrl: String? = null,
    @SerialName("device_name") val deviceName: String? = null,
    @SerialName("country_code") val countryCode: String? = null,
)

/**
 * OkHttp client wired to TradeFair's FastAPI backend with:
 * - SSL/TLS SHA-256 public-key pinning (primary + backup pins from the build environment; see docs/ANDROID_RELEASE.md)
 * - Automatic Play Integrity challenge/init session provisioning
 * - Canonical v2 HMAC-SHA256 signing (`METHOD\nPATH\nQUERY\nNONCE\nTIMESTAMP\nSHA256_BODY_HASH`)
 * - Fresh UUIDv4 nonce, server-synced epoch timestamp, persistent device ID, and live 10-reading motion telemetry
 * - Automatic single retry after key clearing & re-attestation on 401/403
 */
class TradeFairApiClient(
    private val vault: SecureTokenVault,
    private val motionCollector: MotionTelemetryCollector,
    private val playIntegrityManager: PlayIntegrityManager,
) {
    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true }
    private val jsonMediaType = "application/json; charset=utf-8".toMediaType()
    private val clientLock = Any()

    @Volatile
    private var cachedPinHost: String = ""

    @Volatile
    private var cachedBootstrapClient: OkHttpClient = buildBootstrapClient(DEFAULT_PINNED_HOST)

    @Volatile
    private var cachedSignedClient: OkHttpClient = buildSignedClient(DEFAULT_PINNED_HOST)

    private fun resolvePinHost(baseUrl: String?): String {
        val raw = baseUrl?.trim().orEmpty()
        val parsedHost = runCatching { URI(raw).host }.getOrNull().orEmpty().trim()
        return parsedHost.ifEmpty { DEFAULT_PINNED_HOST }
    }

    private fun buildCertificatePinner(host: String): CertificatePinner {
        val builder = CertificatePinner.Builder()
        val pins = listOf(BuildConfig.SSL_CERT_PIN_PRIMARY, BuildConfig.SSL_CERT_PIN_BACKUP)
            .map { it.trim() }
            .filter { it.startsWith("sha256/") || it.startsWith("sha1/") }
        val targets = setOf(host, DEFAULT_PINNED_HOST).filter { it.isNotBlank() }
        for (target in targets) {
            for (pin in pins) {
                builder.add(target, pin)
            }
        }
        return builder.build()
    }

    private fun buildBootstrapClient(pinHost: String): OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .writeTimeout(15, TimeUnit.SECONDS)
        .certificatePinner(buildCertificatePinner(pinHost))
        .build()

    private fun buildSignedClient(pinHost: String): OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .writeTimeout(15, TimeUnit.SECONDS)
        .certificatePinner(buildCertificatePinner(pinHost))
        .addInterceptor { chain ->
            val original = chain.request()
            val path = original.url.encodedPath

            if (BackendSecurityProtocol.isAttestationInitPath(path) || path.endsWith("/health")) {
                val initReq = original.newBuilder().header("Accept", "application/json").build()
                val resp = chain.proceed(initReq)
                resp.header(BackendSecurityProtocol.HEADER_SERVER_TIME)?.toLongOrNull()?.let { ts ->
                    vault.updateServerTime(ts)
                }
                return@addInterceptor resp
            }

            val base = "${original.url.scheme}://${original.url.host}" +
                if ((original.url.scheme == "http" && original.url.port != 80) ||
                    (original.url.scheme == "https" && original.url.port != 443)
                ) ":${original.url.port}" else ""
            val bootstrapClient = bootstrapClientFor(base)

            if (vault.getDeviceSigningKeyHex().isNullOrBlank()) {
                playIntegrityManager.ensureInitialized(bootstrapClient, base)
            }

            val firstSigned = signRequest(original)
            var response: Response = chain.proceed(firstSigned)
            response.header(BackendSecurityProtocol.HEADER_SERVER_TIME)?.toLongOrNull()?.let { serverTime ->
                vault.updateServerTime(serverTime)
            }

            if ((response.code == 401 || response.code == 403) &&
                original.header(HEADER_RETRY_MARKER) == null
            ) {
                response.close()
                vault.clearDeviceSigningKey()
                val reinitOk = playIntegrityManager.reinitialize(bootstrapClient, base)
                if (reinitOk) {
                    val retriedOrigin = original.newBuilder()
                        .header(HEADER_RETRY_MARKER, "1")
                        .build()
                    response = chain.proceed(signRequest(retriedOrigin))
                    response.header(BackendSecurityProtocol.HEADER_SERVER_TIME)?.toLongOrNull()?.let { serverTime ->
                        vault.updateServerTime(serverTime)
                    }
                    return@addInterceptor response
                }
                // Re-execute cleanly if re-init did not succeed so callers receive the real status response
                return@addInterceptor chain.proceed(
                    signRequest(original.newBuilder().header(HEADER_RETRY_MARKER, "1").build())
                )
            }

            response
        }
        .build()

    private fun bootstrapClientFor(baseUrl: String?): OkHttpClient {
        ensureClientsFor(baseUrl)
        return cachedBootstrapClient
    }

    private fun signedClientFor(baseUrl: String?): OkHttpClient {
        ensureClientsFor(baseUrl)
        return cachedSignedClient
    }

    private fun ensureClientsFor(baseUrl: String?) {
        val host = resolvePinHost(baseUrl)
        if (host == cachedPinHost) return
        synchronized(clientLock) {
            if (host != cachedPinHost) {
                cachedBootstrapClient = buildBootstrapClient(host)
                cachedSignedClient = buildSignedClient(host)
                cachedPinHost = host
            }
        }
    }

    private fun signRequest(original: Request): Request {
        val path = original.url.encodedPath
        val isBootstrapAuth = BackendSecurityProtocol.isBootstrapPath(path)

        val builder = original.newBuilder()
            .header("Accept", "application/json")
            .removeHeader(HEADER_RETRY_MARKER)

        val accessToken = vault.getAccessToken()
        if (!isBootstrapAuth && !accessToken.isNullOrBlank()) {
            builder.header("Authorization", "Bearer $accessToken")
        }

        val deviceId = vault.getOrCreateDeviceId()
        val nonce = UUID.randomUUID().toString()
        val timestamp = vault.currentSyncedUnixSeconds()
        val motionJson = motionCollector.snapshotJsonArray()

        builder
            .header(BackendSecurityProtocol.HEADER_DEVICE, deviceId)
            .header(BackendSecurityProtocol.HEADER_NONCE, nonce)
            .header(BackendSecurityProtocol.HEADER_SERVER_TIME, timestamp.toString())
            .header(BackendSecurityProtocol.HEADER_MOTION, motionJson)

        val deviceKeyHex = vault.getDeviceSigningKeyHex() ?: vault.getSigningKeyHex()
        if (!deviceKeyHex.isNullOrBlank()) {
            val isMultipart = original.body?.contentType()?.type == "multipart"
            val bodyBytes = if (!isMultipart && original.body != null) {
                val buf = Buffer()
                original.body!!.writeTo(buf)
                buf.readByteArray()
            } else {
                ByteArray(0)
            }
            val sig = BackendSecurityProtocol.computeDeviceSignatureV2(
                signingKeyHex = deviceKeyHex,
                method = original.method,
                path = path,
                query = original.url.encodedQuery,
                nonce = nonce,
                timestamp = timestamp,
                bodyBytes = bodyBytes,
                isMultipart = isMultipart,
            )
            builder
                .header(BackendSecurityProtocol.HEADER_CANONICAL, "v2")
                .header(BackendSecurityProtocol.HEADER_SIGNATURE, sig)
        }

        return builder.build()
    }

    private fun baseUrl(): String? = vault.getBackendBaseUrl().takeIf { it.isNotBlank() }

    private fun apiV1(base: String, suffix: String): String =
        "${base.trimEnd('/')}/api/v1/${suffix.trimStart('/')}"

    suspend fun probeHealth(): ApiResult<HealthProbeDto> = withContext(Dispatchers.IO) {
        val base = baseUrl() ?: return@withContext ApiResult.NotConfigured
        val req = Request.Builder().url("${base.trimEnd('/')}/health").get().build()
        execute(base, req) { body ->
            if (body.isBlank()) HealthProbeDto("ok")
            else runCatching { json.decodeFromString<HealthProbeDto>(body) }.getOrDefault(HealthProbeDto("ok"))
        }
    }

    suspend fun solvePowForIdentifier(identifier: String?): String? = withContext(Dispatchers.Default) {
        val base = baseUrl() ?: return@withContext null
        val payload = if (identifier.isNullOrBlank()) "{}" else {
            json.encodeToString(mapOf("identifier" to identifier, "country_code" to "NG"))
        }
        val req = Request.Builder()
            .url(apiV1(base, "auth/pow-challenge"))
            .post(payload.toRequestBody(jsonMediaType))
            .build()
        val result = execute(base, req) { json.decodeFromString<PowChallengeDto>(it) }
        val challenge = (result as? ApiResult.Success)?.data ?: return@withContext null
        BackendSecurityProtocol.solvePowChallenge(
            nonce = challenge.nonce,
            difficulty = challenge.difficulty,
            expiresAt = challenge.expiresAt,
            mac = challenge.mac,
        )
    }

    suspend fun login(identifier: String, password: String): ApiResult<TokenResponseDto> = withContext(Dispatchers.IO) {
        val base = baseUrl() ?: return@withContext ApiResult.NotConfigured
        val powHeader = solvePowForIdentifier(identifier)
        val body = json.encodeToString(
            mapOf(
                "identifier" to identifier.trim(),
                "password" to password,
                "country_code" to "NG",
            ),
        )
        val reqBuilder = Request.Builder()
            .url(apiV1(base, "auth/login"))
            .post(body.toRequestBody(jsonMediaType))
        if (powHeader != null) {
            reqBuilder.header(BackendSecurityProtocol.HEADER_POW, powHeader)
        }
        val result = execute(base, reqBuilder.build()) { json.decodeFromString<TokenResponseDto>(it) }
        if (result is ApiResult.Success) {
            vault.saveSession(
                accessToken = result.data.accessToken,
                refreshToken = result.data.refreshToken,
                signingKeyHex = result.data.signingKey,
                signingKid = result.data.signingKid,
            )
        }
        result
    }

    suspend fun oauthLogin(
        provider: String,
        idToken: String,
        fullName: String? = null,
        email: String? = null,
        avatarUrl: String? = null,
        countryCode: String? = "NG",
    ): ApiResult<TokenResponseDto> = withContext(Dispatchers.IO) {
        val base = baseUrl() ?: return@withContext ApiResult.NotConfigured
        val oauthJson = Json { ignoreUnknownKeys = true; encodeDefaults = false; explicitNulls = false }
        val payload = OAuthLoginRequestDto(
            provider = provider,
            idToken = idToken,
            fullName = fullName?.trim()?.takeIf { it.length >= 2 },
            email = email?.trim()?.takeIf { it.isNotBlank() },
            avatarUrl = avatarUrl?.trim()?.takeIf { it.isNotBlank() },
            deviceName = SocialAuthHelper.deviceDisplayName().takeIf { it.isNotBlank() },
            countryCode = countryCode,
        )
        val req = Request.Builder()
            .url(apiV1(base, "auth/oauth/login"))
            .post(oauthJson.encodeToString(payload).toRequestBody(jsonMediaType))
            .build()
        val result = execute(base, req) { json.decodeFromString<TokenResponseDto>(it) }
        if (result is ApiResult.Success) {
            vault.saveSession(
                accessToken = result.data.accessToken,
                refreshToken = result.data.refreshToken,
                signingKeyHex = result.data.signingKey,
                signingKid = result.data.signingKid,
            )
        }
        result
    }

    suspend fun refreshSession(): Boolean = withContext(Dispatchers.IO) {
        val base = baseUrl() ?: return@withContext false
        val refresh = vault.getRefreshToken() ?: return@withContext false
        val body = json.encodeToString(mapOf("refresh_token" to refresh))
        val req = Request.Builder()
            .url(apiV1(base, "auth/refresh"))
            .post(body.toRequestBody(jsonMediaType))
            .build()
        val result = execute(base, req) { json.decodeFromString<TokenResponseDto>(it) }
        if (result is ApiResult.Success) {
            vault.saveSession(
                accessToken = result.data.accessToken,
                refreshToken = result.data.refreshToken,
                signingKeyHex = result.data.signingKey,
                signingKid = result.data.signingKid,
            )
            true
        } else {
            false
        }
    }

    suspend fun fetchSessions(): ApiResult<List<RemoteSessionDto>> = withContext(Dispatchers.IO) {
        val base = baseUrl() ?: return@withContext ApiResult.NotConfigured
        if (!vault.hasActiveBackendSession()) {
            return@withContext ApiResult.Error(401, "Not connected to a live backend session")
        }
        val req = Request.Builder().url(apiV1(base, "auth/sessions")).get().build()
        executeWithRefresh(base, req) { json.decodeFromString<List<RemoteSessionDto>>(it) }
    }

    suspend fun revokeSession(sessionId: String): ApiResult<Unit> = withContext(Dispatchers.IO) {
        val base = baseUrl() ?: return@withContext ApiResult.NotConfigured
        val req = Request.Builder().url(apiV1(base, "auth/sessions/$sessionId")).delete().build()
        executeWithRefresh(base, req) { Unit }
    }

    suspend fun logoutAll(): ApiResult<Unit> = withContext(Dispatchers.IO) {
        val base = baseUrl() ?: return@withContext ApiResult.NotConfigured
        val req = Request.Builder().url(apiV1(base, "auth/logout-all")).post("{}".toRequestBody(jsonMediaType)).build()
        val res = executeWithRefresh(base, req) { Unit }
        if (res is ApiResult.Success) {
            vault.clearSession()
        }
        res
    }

    suspend fun setSecurityPin(pin: String, currentPassword: String): ApiResult<Unit> = withContext(Dispatchers.IO) {
        val base = baseUrl() ?: return@withContext ApiResult.NotConfigured
        val body = json.encodeToString(mapOf("pin" to pin, "current_password" to currentPassword))
        val req = Request.Builder().url(apiV1(base, "auth/pin")).post(body.toRequestBody(jsonMediaType)).build()
        executeWithRefresh(base, req) { Unit }
    }

    suspend fun verifySecurityPin(pin: String): ApiResult<PinVerifyResponseDto> = withContext(Dispatchers.IO) {
        val base = baseUrl() ?: return@withContext ApiResult.NotConfigured
        val body = json.encodeToString(mapOf("pin" to pin))
        val req = Request.Builder().url(apiV1(base, "auth/pin/verify")).post(body.toRequestBody(jsonMediaType)).build()
        executeWithRefresh(base, req) { json.decodeFromString<PinVerifyResponseDto>(it) }
    }

    suspend fun requestPasswordReset(identifier: String, isPhone: Boolean, countryCode: String = "NG"): ApiResult<Unit> = withContext(Dispatchers.IO) {
        val base = baseUrl() ?: return@withContext ApiResult.NotConfigured
        val powHeader = solvePowForIdentifier(identifier)
        val body = json.encodeToString(
            mapOf(
                "identifier" to identifier.trim(),
                "identifier_type" to if (isPhone) "phone" else "email",
                "country_code" to countryCode,
            ),
        )
        val reqBuilder = Request.Builder()
            .url(apiV1(base, "auth/password/reset"))
            .post(body.toRequestBody(jsonMediaType))
        if (powHeader != null) {
            reqBuilder.header(BackendSecurityProtocol.HEADER_POW, powHeader)
        }
        execute(base, reqBuilder.build()) { Unit }
    }

    suspend fun confirmPasswordReset(token: String, newPassword: String): ApiResult<Unit> = withContext(Dispatchers.IO) {
        val base = baseUrl() ?: return@withContext ApiResult.NotConfigured
        val body = json.encodeToString(
            mapOf(
                "token" to token.trim(),
                "new_password" to newPassword,
            ),
        )
        val req = Request.Builder()
            .url(apiV1(base, "auth/password/reset/confirm"))
            .post(body.toRequestBody(jsonMediaType))
            .build()
        execute(base, req) { Unit }
    }

    suspend fun syncBusinessSetup(payload: BusinessSetupRequestDto): ApiResult<Unit> = withContext(Dispatchers.IO) {
        val base = baseUrl() ?: return@withContext ApiResult.NotConfigured
        if (!vault.hasActiveBackendSession()) return@withContext ApiResult.Offline("No active remote session")
        val body = json.encodeToString(payload)
        val req = Request.Builder()
            .url(apiV1(base, "businesses/setup"))
            .post(body.toRequestBody(jsonMediaType))
            .build()
        executeWithRefresh(base, req) { Unit }
    }

    private suspend fun <T> executeWithRefresh(base: String, request: Request, parse: (String) -> T): ApiResult<T> {
        val first = execute(base, request, parse)
        if (first is ApiResult.Error && first.code == 401 && refreshSession()) {
            return execute(base, request, parse)
        }
        return first
    }

    private fun <T> execute(base: String, request: Request, parse: (String) -> T): ApiResult<T> {
        return try {
            signedClientFor(base).newCall(request).execute().use { resp ->
                val raw = resp.body?.string().orEmpty()
                if (resp.isSuccessful) {
                    ApiResult.Success(parse(raw))
                } else {
                    ApiResult.Error(resp.code, raw.ifBlank { resp.message })
                }
            }
        } catch (e: IOException) {
            ApiResult.Offline(e.message ?: "Network unreachable")
        } catch (e: Exception) {
            ApiResult.Error(500, e.message ?: "Unexpected error")
        }
    }

    companion object {
        private const val DEFAULT_PINNED_HOST = "api.tradefair.app"
        private const val HEADER_RETRY_MARKER = "X-TF-Internal-Retried"
    }
}
