package com.aistudio.tradefair.data.remote

import android.os.Build
import android.os.Debug
import java.net.URLDecoder
import java.net.URLEncoder
import java.security.MessageDigest
import java.security.SecureRandom
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/**
 * Exact Kotlin port of TradeFair's backend security protocols:
 * - backend/app/core/request_signing.py (Canonical v2 HMAC-SHA256 + X-TF-Motion + X-TF-Device)
 * - backend/app/core/proof_of_work.py (Hashcash-style SHA-256 leading-zero-bits puzzle)
 */
object BackendSecurityProtocol {
    const val HEADER_TIMESTAMP = "X-TF-Timestamp"
    const val HEADER_NONCE = "X-TF-Nonce"
    const val HEADER_SIGNATURE = "X-TF-Signature"
    const val HEADER_CANONICAL = "X-TF-Canonical"
    const val HEADER_SERVER_TIME = "X-TF-Server-Time"
    const val HEADER_MOTION = "X-TF-Motion"
    const val HEADER_DEVICE = "X-TF-Device"
    const val HEADER_POW = "X-TF-PoW"
    const val HEADER_PLAY_INTEGRITY = "X-Play-Integrity"

    private const val MULTIPART_MARKER = "multipart"
    private val SENSITIVE_WRITE_PATTERNS = listOf(
        Regex("/businesses/[^/]+/payout-account$"),
        Regex("/businesses/[^/]+/sales$"),
        Regex("/marketplace/orders$"),
    )

    private val BOOTSTRAP_SUFFIXES = setOf(
        "/auth/register",
        "/auth/login",
        "/auth/oauth/login",
        "/auth/refresh",
        "/auth/password/reset",
        "/auth/password/reset/confirm",
        "/auth/pow-challenge",
    )

    private val ATTESTATION_INIT_SUFFIXES = setOf(
        "/auth/challenge",
        "/auth/init",
    )

    fun isBootstrapPath(path: String): Boolean =
        BOOTSTRAP_SUFFIXES.any { path.trimEnd('/').endsWith(it) }

    fun isAttestationInitPath(path: String): Boolean =
        ATTESTATION_INIT_SUFFIXES.any { path.trimEnd('/').endsWith(it) }

    fun isSensitiveWrite(method: String, path: String): Boolean {
        val m = method.uppercase()
        if (m !in setOf("POST", "PUT", "PATCH", "DELETE")) return false
        return SENSITIVE_WRITE_PATTERNS.any { it.containsMatchIn(path) }
    }

    fun randomNonceHex(bytes: Int = 16): String {
        val buf = ByteArray(bytes)
        SecureRandom().nextBytes(buf)
        return buf.toHex()
    }

    fun sha256Hex(bytes: ByteArray): String =
        MessageDigest.getInstance("SHA-256").digest(bytes).toHex()

    fun canonicalQuery(rawQuery: String?): String {
        if (rawQuery.isNullOrEmpty()) return ""
        val pairs = rawQuery.split("&")
            .filter { it.isNotEmpty() }
            .map { part ->
                val idx = part.indexOf('=')
                if (idx >= 0) {
                    URLDecoder.decode(part.substring(0, idx), "UTF-8") to
                        URLDecoder.decode(part.substring(idx + 1), "UTF-8")
                } else {
                    URLDecoder.decode(part, "UTF-8") to ""
                }
            }
            .sortedWith(compareBy({ it.first }, { it.second }))
        return pairs.joinToString("&") { (k, v) -> "${rfc3986Encode(k)}=${rfc3986Encode(v)}" }
    }

    fun canonicalRequestV2(
        method: String,
        path: String,
        query: String?,
        timestamp: Long,
        nonce: String,
        bodyBytes: ByteArray,
        isMultipart: Boolean = false,
        motion: String = "",
        device: String = "",
    ): String {
        val bodyHash = sha256Hex(if (isMultipart) MULTIPART_MARKER.toByteArray(Charsets.UTF_8) else bodyBytes)
        val lines = mutableListOf(
            method.uppercase(),
            path,
            canonicalQuery(query),
            timestamp.toString(),
            nonce,
            bodyHash,
        )
        if (motion.isNotEmpty()) lines.add(motion)
        if (device.isNotEmpty()) lines.add(device)
        return lines.joinToString("\n")
    }

    fun computeSignatureV2(
        signingKeyHex: String,
        method: String,
        path: String,
        query: String?,
        timestamp: Long,
        nonce: String,
        bodyBytes: ByteArray,
        isMultipart: Boolean = false,
        motion: String = "",
        device: String = "",
    ): String {
        val canonical = canonicalRequestV2(
            method = method,
            path = path,
            query = query,
            timestamp = timestamp,
            nonce = nonce,
            bodyBytes = bodyBytes,
            isMultipart = isMultipart,
            motion = motion,
            device = device,
        )
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(signingKeyHex.hexToBytes(), "HmacSHA256"))
        return mac.doFinal(canonical.toByteArray(Charsets.UTF_8)).toHex()
    }

    /**
     * Canonical v2 Device HMAC string matching `security_middleware.py`:
     * `METHOD\nPATH\nQUERY\nNONCE\nTIMESTAMP\nSHA256_BODY_HASH`
     */
    fun canonicalDeviceRequestV2(
        method: String,
        path: String,
        query: String?,
        nonce: String,
        timestamp: Long,
        bodyBytes: ByteArray,
        isMultipart: Boolean = false,
    ): String {
        val bodyHash = sha256Hex(if (isMultipart) MULTIPART_MARKER.toByteArray(Charsets.UTF_8) else bodyBytes)
        return listOf(
            method.uppercase(),
            path,
            query.orEmpty(),
            nonce,
            timestamp.toString(),
            bodyHash,
        ).joinToString("\n")
    }

    fun computeDeviceSignatureV2(
        signingKeyHex: String,
        method: String,
        path: String,
        query: String?,
        nonce: String,
        timestamp: Long,
        bodyBytes: ByteArray,
        isMultipart: Boolean = false,
    ): String {
        val canonical = canonicalDeviceRequestV2(
            method = method,
            path = path,
            query = query,
            nonce = nonce,
            timestamp = timestamp,
            bodyBytes = bodyBytes,
            isMultipart = isMultipart,
        )
        val keyBytes = if (signingKeyHex.length % 2 == 0 && signingKeyHex.all { it in '0'..'9' || it in 'a'..'f' || it in 'A'..'F' }) {
            signingKeyHex.hexToBytes()
        } else {
            signingKeyHex.toByteArray(Charsets.UTF_8)
        }
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(keyBytes, "HmacSHA256"))
        return mac.doFinal(canonical.toByteArray(Charsets.UTF_8)).toHex()
    }

    /** Basic zero-permission device-integrity claim ("v1.<strong_signal_count>"). */
    fun deviceIntegritySignalCount(): Int {
        var count = 0
        if (Debug.isDebuggerConnected() || Debug.waitingForDebugger()) count += 1
        val isGenericEmulator = Build.FINGERPRINT.startsWith("generic") ||
            Build.MODEL.contains("Emulator", ignoreCase = true) ||
            Build.MODEL.contains("Android SDK built for x86", ignoreCase = true)
        if (isGenericEmulator) count += 1
        if (Build.TAGS?.contains("test-keys") == true) count += 1
        return count.coerceIn(0, 9)
    }

    fun deviceClaimHeader(): String = "v1.${deviceIntegritySignalCount()}"

    /** Formats a minimal motion-absent-safe claim header when motion sampling isn't active. */
    fun syntheticQuietMotionHeader(timestamp: Long, nonce: String): String {
        val digest = sha256Hex("still:$timestamp:$nonce".toByteArray(Charsets.UTF_8)).take(16)
        return "v1.$digest.1.0"
    }

    fun leadingZeroBits(digest: ByteArray): Int {
        var bits = 0
        for (b in digest) {
            val unsigned = b.toInt() and 0xFF
            if (unsigned == 0) {
                bits += 8
                continue
            }
            var mask = 0x80
            while ((unsigned and mask) == 0 && mask > 0) {
                bits += 1
                mask = mask shr 1
            }
            break
        }
        return bits
    }

    /**
     * Solves a TradeFair PoW challenge on a background dispatcher:
     * find counter >= 0 where SHA256("<nonce>:<counter>") has >= difficulty leading zero bits.
     */
    fun solvePowChallenge(
        nonce: String,
        difficulty: Int,
        expiresAt: Long,
        mac: String,
        maxIterations: Long = 2_000_000L,
    ): String? {
        val md = MessageDigest.getInstance("SHA-256")
        var counter = 0L
        while (counter < maxIterations) {
            md.reset()
            val digest = md.digest("$nonce:$counter".toByteArray(Charsets.UTF_8))
            if (leadingZeroBits(digest) >= difficulty) {
                return "$nonce:$counter:$difficulty:$expiresAt:$mac"
            }
            counter += 1L
        }
        return null
    }

    private fun rfc3986Encode(value: String): String =
        URLEncoder.encode(value, "UTF-8")
            .replace("+", "%20")
            .replace("*", "%2A")
            .replace("%7E", "~")

    private fun ByteArray.toHex(): String = joinToString("") { "%02x".format(it) }

    private fun String.hexToBytes(): ByteArray =
        ByteArray(length / 2) { i -> substring(i * 2, i * 2 + 2).toInt(16).toByte() }
}
