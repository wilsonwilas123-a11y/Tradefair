package com.aistudio.tradefair.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material.icons.filled.WarningAmber
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.aistudio.tradefair.data.local.SessionLockManager
import com.aistudio.tradefair.data.local.UserPrefs
import com.aistudio.tradefair.data.remote.ApiResult
import com.aistudio.tradefair.ui.components.SocialAuthSection
import com.aistudio.tradefair.ui.theme.MonoPriceStyle
import com.aistudio.tradefair.ui.theme.TradeFairTheme
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * Quick Password Unlock screen — matches frontend/src/screens/auth/QuickUnlockScreen.tsx.
 *
 * Strictly privacy-safe: displays only first-name greeting, initials avatar, business name,
 * and masked phone (+234 •••• 8890). Never exposes revenue, orders, stock, or debts on the lock screen.
 */
@Composable
fun QuickUnlockScreen(
    prefs: UserPrefs,
    backendBaseUrl: String = "",
    onOAuthToken: suspend (
        provider: String,
        idToken: String,
        fullName: String?,
        email: String?,
        avatarUrl: String?,
    ) -> ApiResult<Unit> = { _, _, _, _, _ -> ApiResult.NotConfigured },
    onVerifyPassword: suspend (String) -> SessionLockManager.UnlockOutcome,
    onUnlocked: () -> Unit,
    onUseAnotherAccount: () -> Unit,
) {
    BackHandler(enabled = true) { }

    val scope = rememberCoroutineScope()
    var password by remember { mutableStateOf("") }
    var revealed by remember { mutableStateOf(false) }
    var checking by remember { mutableStateOf(false) }
    var errorMessage by remember { mutableStateOf<String?>(null) }
    var showForgotDialog by remember { mutableStateOf(false) }
    var nowMs by remember { mutableLongStateOf(System.currentTimeMillis()) }

    val gate = SessionLockManager.attemptState(
        failures = prefs.lockFailures,
        lockedUntilMs = prefs.lockUntilMs,
        nowMs = nowMs,
    )

    LaunchedEffect(gate.locked) {
        while (gate.locked) {
            delay(1_000L)
            nowMs = System.currentTimeMillis()
        }
    }

    val firstName = remember(prefs.displayName) { SessionLockManager.firstNameOf(prefs.displayName) }
    val initials = remember(prefs.displayName) { SessionLockManager.initialsOf(prefs.displayName) }
    val maskedPhone = remember(prefs.phone) { SessionLockManager.maskPhone(prefs.phone) }
    val hasBusiness = prefs.businessName.isNotBlank() && prefs.accountRole != "buyer"

    val submit: () -> Unit = submit@{
        if (checking || gate.locked) return@submit
        if (password.isEmpty()) {
            errorMessage = "Enter your password to unlock."
            return@submit
        }
        checking = true
        errorMessage = null
        val typed = password
        scope.launch {
            val result = onVerifyPassword(typed)
            nowMs = System.currentTimeMillis()
            checking = false
            password = ""
            when (result) {
                SessionLockManager.UnlockOutcome.Unlocked -> onUnlocked()
                is SessionLockManager.UnlockOutcome.Locked -> {
                    val mins = SessionLockManager.waitMinutes(result.waitMs)
                    errorMessage = "Too many attempts. Try again in $mins minute${if (mins == 1) "" else "s"}."
                }
                is SessionLockManager.UnlockOutcome.Wrong -> {
                    errorMessage = if (result.lockedForMs > 0L) {
                        val mins = SessionLockManager.waitMinutes(result.lockedForMs)
                        "Too many wrong passwords. Locked for $mins minute${if (mins == 1) "" else "s"}."
                    } else {
                        val unit = if (result.triesLeft == 1) "try" else "tries"
                        "Wrong password. ${result.triesLeft} $unit left."
                    }
                }
                SessionLockManager.UnlockOutcome.NeedsFullSignIn -> onUseAnotherAccount()
            }
        }
    }

    AuthLayoutScaffold(
        showBack = false,
        title = "Welcome back, $firstName",
        subtitle = if (gate.locked) {
            val mins = SessionLockManager.waitMinutes(gate.waitMs)
            "Too many wrong guesses. Try again in $mins minute${if (mins == 1) "" else "s"}."
        } else {
            "Enter your password to unlock this device."
        },
        footer = {
            TextButton(
                onClick = onUseAnotherAccount,
                modifier = Modifier
                    .heightIn(min = 48.dp)
                    .testTag("unlock_use_another_button"),
            ) {
                Text(
                    text = "Use another account",
                    style = MaterialTheme.typography.bodyMedium.copy(
                        fontWeight = FontWeight.Medium,
                        textDecoration = TextDecoration.Underline,
                    ),
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        },
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(20.dp)) {
            // Minimal hairline identity card (matching QuickUnlockScreen.tsx)
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = TradeFairTheme.extended.field,
                border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(
                    modifier = Modifier.padding(12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Box(
                        modifier = Modifier
                            .size(42.dp)
                            .clip(CircleShape)
                            .border(1.5.dp, MaterialTheme.colorScheme.primary, CircleShape),
                        contentAlignment = Alignment.Center,
                    ) {
                        Text(
                            text = initials,
                            style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                            color = MaterialTheme.colorScheme.primary,
                        )
                    }
                    Column(
                        modifier = Modifier.weight(1f),
                        verticalArrangement = Arrangement.spacedBy(2.dp),
                    ) {
                        Text(
                            text = prefs.displayName,
                            style = MaterialTheme.typography.titleSmall.copy(
                                fontSize = 15.sp,
                                fontWeight = FontWeight.Bold,
                            ),
                            color = MaterialTheme.colorScheme.onSurface,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                        Text(
                            text = buildString {
                                if (hasBusiness) {
                                    append(prefs.businessName)
                                    append(" · ")
                                }
                                append(maskedPhone)
                            },
                            style = MaterialTheme.typography.bodySmall.copy(
                                fontSize = 12.5.sp,
                                letterSpacing = 0.3.sp,
                            ),
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                }
            }

            if (gate.locked) {
                Surface(
                    shape = RoundedCornerShape(12.dp),
                    color = TradeFairTheme.extended.warningContainer,
                    border = BorderStroke(1.dp, TradeFairTheme.extended.warning.copy(alpha = 0.4f)),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Row(
                        modifier = Modifier.padding(12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Filled.WarningAmber,
                            contentDescription = null,
                            tint = TradeFairTheme.extended.warning,
                        )
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = "Too many wrong guesses",
                                style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.Bold),
                                color = TradeFairTheme.extended.onWarningContainer,
                            )
                            Text(
                                text = "Try again in ${SessionLockManager.waitCountdown(gate.waitMs)}",
                                style = MonoPriceStyle,
                                color = TradeFairTheme.extended.onWarningContainer,
                            )
                        }
                    }
                }
            }

            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = "Password",
                        style = MaterialTheme.typography.labelLarge.copy(
                            fontSize = 13.sp,
                            fontWeight = FontWeight.SemiBold,
                        ),
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    TextButton(
                        onClick = { showForgotDialog = true },
                        modifier = Modifier
                            .heightIn(min = 48.dp)
                            .testTag("unlock_forgot_button"),
                    ) {
                        Text(
                            text = "Forgot password?",
                            style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.SemiBold),
                            color = MaterialTheme.colorScheme.primary,
                        )
                    }
                }

                OutlinedTextField(
                    value = password,
                    onValueChange = {
                        password = it
                        errorMessage = null
                    },
                    placeholder = { Text("Enter your password") },
                    singleLine = true,
                    enabled = !gate.locked && !checking,
                    isError = errorMessage != null,
                    supportingText = if (errorMessage != null) {
                        { Text(errorMessage ?: "") }
                    } else null,
                    visualTransformation = if (revealed) VisualTransformation.None else PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(
                        keyboardType = KeyboardType.Password,
                        imeAction = ImeAction.Done,
                    ),
                    keyboardActions = KeyboardActions(onDone = { submit() }),
                    leadingIcon = {
                        Icon(
                            imageVector = Icons.Filled.Lock,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    },
                    trailingIcon = {
                        IconButton(
                            onClick = { revealed = !revealed },
                            modifier = Modifier.testTag("unlock_reveal_toggle"),
                        ) {
                            Icon(
                                imageVector = if (revealed) Icons.Filled.VisibilityOff else Icons.Filled.Visibility,
                                contentDescription = if (revealed) "Hide password" else "Show password",
                            )
                        }
                    },
                    shape = RoundedCornerShape(12.dp),
                    colors = tradeFairAuthFieldColors(),
                    modifier = Modifier
                        .fillMaxWidth()
                        .testTag("unlock_password_input"),
                )
            }

            Button(
                onClick = submit,
                enabled = !gate.locked && !checking && password.isNotEmpty(),
                shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = MaterialTheme.colorScheme.primaryContainer,
                    contentColor = MaterialTheme.colorScheme.onPrimaryContainer,
                    disabledContainerColor = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.45f),
                    disabledContentColor = MaterialTheme.colorScheme.onPrimaryContainer.copy(alpha = 0.65f),
                ),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(54.dp)
                    .testTag("unlock_submit_button"),
            ) {
                if (checking) {
                    CircularProgressIndicator(
                        modifier = Modifier.size(18.dp),
                        strokeWidth = 2.dp,
                        color = MaterialTheme.colorScheme.onPrimaryContainer,
                    )
                    Spacer(Modifier.width(10.dp))
                    Text("Checking…", fontWeight = FontWeight.Bold)
                } else if (gate.locked) {
                    Text(
                        "Locked · ${SessionLockManager.waitCountdown(gate.waitMs)}",
                        fontWeight = FontWeight.Bold,
                    )
                } else {
                    Text(
                        "Unlock",
                        style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                    )
                    Spacer(Modifier.width(8.dp))
                    Icon(Icons.Filled.Lock, contentDescription = null, modifier = Modifier.size(17.dp))
                }
            }

            SocialAuthSection(
                dividerLabel = "or unlock with",
                tagPrefix = "unlock",
                backendBaseUrl = backendBaseUrl,
                enabled = !gate.locked && !checking,
                onOAuthToken = onOAuthToken,
                onAuthenticated = onUnlocked,
            )
        }
    }

    if (showForgotDialog) {
        AlertDialog(
            onDismissRequest = { showForgotDialog = false },
            title = { Text("Forgot your password?") },
            text = {
                Text(
                    "For your security, Quick Unlock cannot reveal or reset your saved password offline. " +
                        "Sign in again to set a new password. Your saved shop records stay safe on this device.",
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        showForgotDialog = false
                        onUseAnotherAccount()
                    },
                    colors = ButtonDefaults.buttonColors(
                        containerColor = MaterialTheme.colorScheme.primaryContainer,
                        contentColor = MaterialTheme.colorScheme.onPrimaryContainer,
                    ),
                ) {
                    Text("Sign in again")
                }
            },
            dismissButton = {
                TextButton(onClick = { showForgotDialog = false }) {
                    Text("Cancel")
                }
            },
        )
    }
}
