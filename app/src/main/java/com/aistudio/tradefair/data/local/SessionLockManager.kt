package com.aistudio.tradefair.data.local

import java.security.SecureRandom
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.PBEKeySpec
import kotlin.math.ceil
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow

/**
 * Pure Kotlin port of frontend/src/utils/session-lock.ts and services/sessionLock.ts.
 *
 * Security rules:
 * - Never stores the plaintext password; only a salted PBKDF2-SHA256 hash (100k iterations).
 * - Constant-time byte comparison avoids leaking prefix match timing.
 * - Five consecutive failures trigger an escalating lockout (15m, doubling up to 24h).
 * - Twenty days without opening expires the quick unlock verifier and forces full sign-in.
 */
object SessionLockManager {
    const val RETURN_WINDOW_DAYS: Long = 20L
    const val MAX_ATTEMPTS_BEFORE_LOCK: Int = 5
    const val LOCK_BASE_MS: Long = 15L * 60L * 1000L
    const val LOCK_CAP_MS: Long = 24L * 60L * 60L * 1000L
    const val DAY_MS: Long = 24L * 60L * 60L * 1000L
    const val PBKDF2_ITERATIONS: Int = 100_000
    const val MIN_ITERATIONS: Int = 10_000
    private const val SALT_BYTES: Int = 16
    private const val HASH_BITS: Int = 256

    enum class EntryPath {
        FIRST_RUN,
        QUICK_UNLOCK,
        EXPIRED,
    }

    data class PasswordVerifier(
        val saltHex: String,
        val hashHex: String,
        val iterations: Int,
    )

    data class AttemptStatus(
        val locked: Boolean,
        val waitMs: Long,
        val triesLeft: Int,
    )

    sealed interface UnlockOutcome {
        data object Unlocked : UnlockOutcome
        data class Locked(val waitMs: Long) : UnlockOutcome
        data class Wrong(val triesLeft: Int, val lockedForMs: Long) : UnlockOutcome
        data object NeedsFullSignIn : UnlockOutcome
    }

    fun deriveVerifier(password: String, iterations: Int = PBKDF2_ITERATIONS): PasswordVerifier {
        val salt = ByteArray(SALT_BYTES)
        SecureRandom().nextBytes(salt)
        val hash = pbkdf2(password, salt, iterations)
        return PasswordVerifier(
            saltHex = salt.toHex(),
            hashHex = hash.toHex(),
            iterations = iterations,
        )
    }

    fun verifierUsable(saltHex: String, hashHex: String, iterations: Int): Boolean {
        if (iterations < MIN_ITERATIONS) return false
        if (!saltHex.matches(Regex("^[0-9a-f]{32}$"))) return false
        if (!hashHex.matches(Regex("^[0-9a-f]{64}$"))) return false
        return true
    }

    fun matchesVerifier(password: String, saltHex: String, hashHex: String, iterations: Int): Boolean {
        if (!verifierUsable(saltHex, hashHex, iterations)) return false
        val salt = saltHex.hexToBytes()
        val stored = hashHex.hexToBytes()
        val candidate = pbkdf2(password, salt, iterations)
        if (candidate.size != stored.size) return false
        var diff = 0
        for (i in candidate.indices) {
            diff = diff or (candidate[i].toInt() xor stored[i].toInt())
        }
        return diff == 0
    }

    fun entryPath(
        hasName: Boolean,
        hasVerifier: Boolean,
        lastOpenedAtMs: Long,
        nowMs: Long = System.currentTimeMillis(),
        windowDays: Long = RETURN_WINDOW_DAYS,
    ): EntryPath {
        if (!hasName || !hasVerifier) return EntryPath.FIRST_RUN
        if (lastOpenedAtMs <= 0L) return EntryPath.EXPIRED
        val elapsedMs = nowMs - lastOpenedAtMs
        if (elapsedMs < 0L) return EntryPath.EXPIRED
        if (elapsedMs > windowDays * DAY_MS) return EntryPath.EXPIRED
        return EntryPath.QUICK_UNLOCK
    }

    fun lockDurationMs(consecutiveFailures: Int): Long {
        if (consecutiveFailures < MAX_ATTEMPTS_BEFORE_LOCK) return 0L
        val over = (consecutiveFailures - MAX_ATTEMPTS_BEFORE_LOCK).coerceAtMost(10)
        val raw = LOCK_BASE_MS * 2.0.pow(over.toDouble())
        return min(raw.toLong(), LOCK_CAP_MS)
    }

    fun attemptState(failures: Int, lockedUntilMs: Long, nowMs: Long = System.currentTimeMillis()): AttemptStatus {
        if (lockedUntilMs > nowMs) {
            return AttemptStatus(
                locked = true,
                waitMs = lockedUntilMs - nowMs,
                triesLeft = 0,
            )
        }
        val safeFailures = max(0, failures)
        return AttemptStatus(
            locked = false,
            waitMs = 0L,
            triesLeft = max(0, MAX_ATTEMPTS_BEFORE_LOCK - safeFailures),
        )
    }

    fun waitMinutes(waitMs: Long): Int {
        if (waitMs <= 0L) return 0
        return max(1, ceil(waitMs / 60_000.0).toInt())
    }

    fun waitCountdown(waitMs: Long): String {
        if (waitMs <= 0L) return "0:00"
        val totalSeconds = ceil(waitMs / 1000.0).toLong()
        val hours = totalSeconds / 3600L
        val minutes = (totalSeconds % 3600L) / 60L
        val seconds = totalSeconds % 60L
        return if (hours > 0L) {
            String.format("%d:%02d:%02d", hours, minutes, seconds)
        } else {
            String.format("%d:%02d", minutes, seconds)
        }
    }

    /** "+234 •••• 8890" — only the last 4 digits are visible on the lock screen. */
    fun maskPhone(phone: String?, countryCode: String = "234"): String {
        val digits = (phone ?: "").filter(Char::isDigit)
        if (digits.length < 4) return "••••"
        val last4 = digits.takeLast(4)
        val national = when {
            digits.startsWith("00") -> digits.drop(2)
            digits.startsWith("0") -> countryCode + digits.drop(1)
            else -> digits
        }
        val hasDial = national.length > 4 && national.startsWith(countryCode)
        return if (hasDial) "+$countryCode •••• $last4" else "•••• $last4"
    }

    fun firstNameOf(fullName: String): String {
        val first = fullName.trim().split(Regex("\\s+")).firstOrNull { it.isNotBlank() }
        return first ?: "there"
    }

    fun initialsOf(fullName: String): String {
        val first = fullName.trim().split(Regex("\\s+")).firstOrNull { it.isNotBlank() }
        return first?.firstOrNull()?.uppercase() ?: "T"
    }

    private fun pbkdf2(password: String, salt: ByteArray, iterations: Int): ByteArray {
        val spec = PBEKeySpec(password.toCharArray(), salt, iterations, HASH_BITS)
        return try {
            val factory = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256")
            factory.generateSecret(spec).encoded
        } finally {
            spec.clearPassword()
        }
    }

    private fun ByteArray.toHex(): String = joinToString("") { "%02x".format(it) }

    private fun String.hexToBytes(): ByteArray {
        val clean = this
        return ByteArray(clean.length / 2) { i ->
            clean.substring(i * 2, i * 2 + 2).toInt(16).toByte()
        }
    }
}
