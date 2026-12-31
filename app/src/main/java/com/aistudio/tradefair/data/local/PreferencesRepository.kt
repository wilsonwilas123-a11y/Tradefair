package com.aistudio.tradefair.data.local

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import com.aistudio.tradefair.ui.theme.ThemePreference
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map

private val Context.tradeFairDataStore: DataStore<Preferences> by preferencesDataStore(name = "tradefair_prefs")

data class UserPrefs(
    val hasCompletedIntro: Boolean = false,
    val isSignedIn: Boolean = false,
    val guestMode: Boolean = false,
    val accountRole: String = "business", // buyer, business, employee
    val buyerMode: Boolean = false,
    val displayName: String = "Adebayo Okafor",
    val email: String = "adebayo@lekkimart.ng",
    val phone: String = "+234 803 412 8890",
    val location: String = "Ikeja, Lagos",
    val businessName: String = "Lekki Roasters & Supply",
    val businessType: String = "Both",
    val businessCategory: String = "Provisions/Grocery",
    val businessState: String = "Lagos",
    val businessLga: String = "Ikeja LGA",
    val shopPosition: String = "Inside Market",
    val marketOrStreet: String = "Computer Village",
    val hasEmployees: Boolean = true,
    val employeeCount: Int = 3,
    val themePreference: ThemePreference = ThemePreference.LIGHT,
    val localeCode: String = "en",
    val voiceReadAloud: Boolean = true,
    val payoutBankName: String = "GTBank",
    val payoutAccountNumber: String = "0123456789",
    val payoutAccountName: String = "Lekki Roasters & Supply",
    val lockVerifierSalt: String = "",
    val lockVerifierHash: String = "",
    val lockVerifierIterations: Int = SessionLockManager.PBKDF2_ITERATIONS,
    val lockLastOpenedAtMs: Long = 0L,
    val lockFailures: Int = 0,
    val lockUntilMs: Long = 0L,
    val securityPinSalt: String = "",
    val securityPinHash: String = "",
    val securityPinIterations: Int = SessionLockManager.PBKDF2_ITERATIONS,
) {
    val hasQuickUnlock: Boolean
        get() = SessionLockManager.verifierUsable(lockVerifierSalt, lockVerifierHash, lockVerifierIterations)

    val hasSecurityPin: Boolean
        get() = SessionLockManager.verifierUsable(securityPinSalt, securityPinHash, securityPinIterations)
}

class PreferencesRepository(private val context: Context) {
    private object Keys {
        val HAS_INTRO = booleanPreferencesKey("has_completed_intro")
        val SIGNED_IN = booleanPreferencesKey("is_signed_in")
        val GUEST_MODE = booleanPreferencesKey("guest_mode")
        val ROLE = stringPreferencesKey("account_role")
        val BUYER_MODE = booleanPreferencesKey("buyer_mode")
        val DISPLAY_NAME = stringPreferencesKey("display_name")
        val EMAIL = stringPreferencesKey("email")
        val PHONE = stringPreferencesKey("phone")
        val LOCATION = stringPreferencesKey("location")
        val BIZ_NAME = stringPreferencesKey("biz_name")
        val BIZ_TYPE = stringPreferencesKey("biz_type")
        val BIZ_CATEGORY = stringPreferencesKey("biz_category")
        val BIZ_STATE = stringPreferencesKey("biz_state")
        val BIZ_LGA = stringPreferencesKey("biz_lga")
        val SHOP_POSITION = stringPreferencesKey("shop_position")
        val MARKET_OR_STREET = stringPreferencesKey("market_or_street")
        val HAS_EMPLOYEES = booleanPreferencesKey("has_employees")
        val EMPLOYEE_COUNT = intPreferencesKey("employee_count")
        val THEME = stringPreferencesKey("theme_pref")
        val LOCALE = stringPreferencesKey("locale_code")
        val VOICE_TTS = booleanPreferencesKey("voice_tts")
        val BANK_NAME = stringPreferencesKey("payout_bank")
        val BANK_ACCT = stringPreferencesKey("payout_acct")
        val BANK_HOLDER = stringPreferencesKey("payout_holder")
        val LOCK_SALT = stringPreferencesKey("lock_verifier_salt")
        val LOCK_HASH = stringPreferencesKey("lock_verifier_hash")
        val LOCK_ITER = intPreferencesKey("lock_verifier_iter")
        val LOCK_LAST_OPEN = longPreferencesKey("lock_last_open_ms")
        val LOCK_FAILURES = intPreferencesKey("lock_failures")
        val LOCK_UNTIL = longPreferencesKey("lock_until_ms")
        val PIN_SALT = stringPreferencesKey("security_pin_salt")
        val PIN_HASH = stringPreferencesKey("security_pin_hash")
        val PIN_ITER = intPreferencesKey("security_pin_iter")
    }

    val prefsFlow: Flow<UserPrefs> = context.tradeFairDataStore.data.map { p ->
        UserPrefs(
            hasCompletedIntro = p[Keys.HAS_INTRO] ?: false,
            isSignedIn = p[Keys.SIGNED_IN] ?: false,
            guestMode = p[Keys.GUEST_MODE] ?: false,
            accountRole = p[Keys.ROLE] ?: "business",
            buyerMode = p[Keys.BUYER_MODE] ?: false,
            displayName = p[Keys.DISPLAY_NAME] ?: "Adebayo Okafor",
            email = p[Keys.EMAIL] ?: "adebayo@lekkimart.ng",
            phone = p[Keys.PHONE] ?: "+234 803 412 8890",
            location = p[Keys.LOCATION] ?: "Ikeja, Lagos",
            businessName = p[Keys.BIZ_NAME] ?: "Lekki Roasters & Supply",
            businessType = p[Keys.BIZ_TYPE] ?: "Both",
            businessCategory = p[Keys.BIZ_CATEGORY] ?: "Provisions/Grocery",
            businessState = p[Keys.BIZ_STATE] ?: "Lagos",
            businessLga = p[Keys.BIZ_LGA] ?: "Ikeja LGA",
            shopPosition = p[Keys.SHOP_POSITION] ?: "Inside Market",
            marketOrStreet = p[Keys.MARKET_OR_STREET] ?: "Computer Village",
            hasEmployees = p[Keys.HAS_EMPLOYEES] ?: true,
            employeeCount = p[Keys.EMPLOYEE_COUNT] ?: 3,
            themePreference = ThemePreference.fromKey(p[Keys.THEME]),
            localeCode = p[Keys.LOCALE] ?: "en",
            voiceReadAloud = p[Keys.VOICE_TTS] ?: true,
            payoutBankName = p[Keys.BANK_NAME] ?: "GTBank",
            payoutAccountNumber = p[Keys.BANK_ACCT] ?: "0123456789",
            payoutAccountName = p[Keys.BANK_HOLDER] ?: "Lekki Roasters & Supply",
            lockVerifierSalt = p[Keys.LOCK_SALT] ?: "",
            lockVerifierHash = p[Keys.LOCK_HASH] ?: "",
            lockVerifierIterations = p[Keys.LOCK_ITER] ?: SessionLockManager.PBKDF2_ITERATIONS,
            lockLastOpenedAtMs = p[Keys.LOCK_LAST_OPEN] ?: 0L,
            lockFailures = p[Keys.LOCK_FAILURES] ?: 0,
            lockUntilMs = p[Keys.LOCK_UNTIL] ?: 0L,
            securityPinSalt = p[Keys.PIN_SALT] ?: "",
            securityPinHash = p[Keys.PIN_HASH] ?: "",
            securityPinIterations = p[Keys.PIN_ITER] ?: SessionLockManager.PBKDF2_ITERATIONS,
        )
    }

    suspend fun completeIntro(asGuest: Boolean = false) {
        context.tradeFairDataStore.edit {
            it[Keys.HAS_INTRO] = true
            if (asGuest) {
                it[Keys.GUEST_MODE] = true
            }
        }
    }

    suspend fun signIn(
        name: String,
        email: String,
        phone: String,
        role: String,
        verifier: SessionLockManager.PasswordVerifier? = null,
        nowMs: Long = System.currentTimeMillis(),
    ) {
        context.tradeFairDataStore.edit {
            it[Keys.HAS_INTRO] = true
            it[Keys.SIGNED_IN] = true
            it[Keys.GUEST_MODE] = false
            it[Keys.DISPLAY_NAME] = name.ifBlank { "Adebayo Okafor" }
            it[Keys.EMAIL] = email.ifBlank { "trader@tradefair.ng" }
            it[Keys.PHONE] = phone.ifBlank { "+234 803 412 8890" }
            it[Keys.ROLE] = role
            it[Keys.BUYER_MODE] = (role == "buyer")
            if (verifier != null) {
                it[Keys.LOCK_SALT] = verifier.saltHex
                it[Keys.LOCK_HASH] = verifier.hashHex
                it[Keys.LOCK_ITER] = verifier.iterations
                it[Keys.LOCK_LAST_OPEN] = nowMs
                it[Keys.LOCK_FAILURES] = 0
                it[Keys.LOCK_UNTIL] = 0L
            }
        }
    }

    suspend fun saveLockVerifier(
        verifier: SessionLockManager.PasswordVerifier,
        nowMs: Long = System.currentTimeMillis(),
    ) {
        context.tradeFairDataStore.edit {
            it[Keys.SIGNED_IN] = true
            it[Keys.GUEST_MODE] = false
            it[Keys.LOCK_SALT] = verifier.saltHex
            it[Keys.LOCK_HASH] = verifier.hashHex
            it[Keys.LOCK_ITER] = verifier.iterations
            it[Keys.LOCK_LAST_OPEN] = nowMs
            it[Keys.LOCK_FAILURES] = 0
            it[Keys.LOCK_UNTIL] = 0L
        }
    }

    suspend fun touchLastOpened(nowMs: Long = System.currentTimeMillis()) {
        context.tradeFairDataStore.edit {
            it[Keys.LOCK_LAST_OPEN] = nowMs
        }
    }

    suspend fun recordFailedUnlock(failures: Int, lockedUntilMs: Long) {
        context.tradeFairDataStore.edit {
            it[Keys.LOCK_FAILURES] = failures
            it[Keys.LOCK_UNTIL] = lockedUntilMs
        }
    }

    suspend fun resetUnlockAttempts(nowMs: Long = System.currentTimeMillis()) {
        context.tradeFairDataStore.edit {
            it[Keys.LOCK_FAILURES] = 0
            it[Keys.LOCK_UNTIL] = 0L
            it[Keys.LOCK_LAST_OPEN] = nowMs
        }
    }

    suspend fun clearLock() {
        context.tradeFairDataStore.edit {
            it.remove(Keys.LOCK_SALT)
            it.remove(Keys.LOCK_HASH)
            it.remove(Keys.LOCK_ITER)
            it.remove(Keys.LOCK_LAST_OPEN)
            it.remove(Keys.LOCK_FAILURES)
            it.remove(Keys.LOCK_UNTIL)
        }
    }

    suspend fun saveSecurityPin(verifier: SessionLockManager.PasswordVerifier) {
        context.tradeFairDataStore.edit {
            it[Keys.PIN_SALT] = verifier.saltHex
            it[Keys.PIN_HASH] = verifier.hashHex
            it[Keys.PIN_ITER] = verifier.iterations
        }
    }

    suspend fun signOut() {
        context.tradeFairDataStore.edit {
            it[Keys.SIGNED_IN] = false
            it[Keys.GUEST_MODE] = false
            it.remove(Keys.LOCK_SALT)
            it.remove(Keys.LOCK_HASH)
            it.remove(Keys.LOCK_ITER)
            it.remove(Keys.LOCK_LAST_OPEN)
            it.remove(Keys.LOCK_FAILURES)
            it.remove(Keys.LOCK_UNTIL)
        }
    }

    suspend fun setBuyerMode(buyerMode: Boolean) {
        context.tradeFairDataStore.edit { it[Keys.BUYER_MODE] = buyerMode }
    }

    suspend fun setLocation(location: String) {
        context.tradeFairDataStore.edit { it[Keys.LOCATION] = location }
    }

    suspend fun setTheme(preference: ThemePreference) {
        context.tradeFairDataStore.edit { it[Keys.THEME] = preference.storageKey }
    }

    suspend fun setLocale(localeCode: String) {
        context.tradeFairDataStore.edit { it[Keys.LOCALE] = localeCode }
    }

    suspend fun setVoiceReadAloud(enabled: Boolean) {
        context.tradeFairDataStore.edit { it[Keys.VOICE_TTS] = enabled }
    }

    suspend fun updateBusinessProfile(
        name: String,
        type: String,
        category: String,
        state: String,
        lga: String,
        shopPosition: String,
        marketOrStreet: String,
        hasEmployees: Boolean,
        employeeCount: Int,
    ) {
        context.tradeFairDataStore.edit {
            it[Keys.BIZ_NAME] = name
            it[Keys.BIZ_TYPE] = type
            it[Keys.BIZ_CATEGORY] = category
            it[Keys.BIZ_STATE] = state
            it[Keys.BIZ_LGA] = lga
            it[Keys.SHOP_POSITION] = shopPosition
            it[Keys.MARKET_OR_STREET] = marketOrStreet
            it[Keys.HAS_EMPLOYEES] = hasEmployees
            it[Keys.EMPLOYEE_COUNT] = employeeCount
            it[Keys.LOCATION] = "$marketOrStreet, $state"
            it[Keys.BUYER_MODE] = false
            it[Keys.ROLE] = "business"
        }
    }

    suspend fun updatePayoutAccount(bank: String, accountNumber: String, accountName: String) {
        context.tradeFairDataStore.edit {
            it[Keys.BANK_NAME] = bank
            it[Keys.BANK_ACCT] = accountNumber
            it[Keys.BANK_HOLDER] = accountName
        }
    }
}
