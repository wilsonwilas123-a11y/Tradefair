package com.aistudio.tradefair.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.isImeVisible
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material.icons.filled.Cancel
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.MailOutline
import androidx.compose.material.icons.filled.RadioButtonUnchecked
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Storefront
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TextFieldColors
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.aistudio.tradefair.data.remote.ApiResult
import com.aistudio.tradefair.ui.components.SocialAuthSection
import com.aistudio.tradefair.ui.components.TradeFairMark
import com.aistudio.tradefair.ui.theme.MonoPriceStyle
import com.aistudio.tradefair.ui.theme.TradeFairTheme
import kotlinx.coroutines.launch
import kotlin.math.roundToInt

private enum class AuthView { LOGIN, SIGNUP, FORGOT }
private enum class LoginMode { PHONE, EMAIL, BUSINESS_NAME }

private data class DialCountry(
    val code: String,
    val name: String,
    val dialCode: String,
    val flag: String,
)

private val AUTH_COUNTRIES = listOf(
    DialCountry("NG", "Nigeria", "234", "\uD83C\uDDF3\uD83C\uDDEC"),
    DialCountry("GH", "Ghana", "233", "\uD83C\uDDEC\uD83C\uDDED"),
    DialCountry("KE", "Kenya", "254", "\uD83C\uDDF0\uD83C\uDDEA"),
    DialCountry("ZA", "South Africa", "27", "\uD83C\uDDFF\uD83C\uDDE6"),
    DialCountry("CM", "Cameroon", "237", "\uD83C\uDDE8\uD83C\uDDF2"),
    DialCountry("BJ", "Benin", "229", "\uD83C\uDDE7\uD83C\uDDEF"),
    DialCountry("GB", "United Kingdom", "44", "\uD83C\uDDEC\uD83C\uDDE7"),
    DialCountry("US", "United States", "1", "\uD83C\uDDFA\uD83C\uDDF8"),
    DialCountry("CA", "Canada", "1", "\uD83C\uDDE8\uD83C\uDDE6"),
    DialCountry("AE", "United Arab Emirates", "971", "\uD83C\uDDE6\uD83C\uDDEA"),
    DialCountry("CN", "China", "86", "\uD83C\uDDE8\uD83C\uDDF3"),
)

private val COMMON_PASSWORDS = setOf(
    "password", "password1", "password123", "passw0rd", "12345678", "123456789",
    "1234567890", "qwerty123", "qwertyuiop", "abc12345", "abcd1234", "letmein1",
    "welcome1", "welcome123", "administrator1", "iloveyou1", "sunshine1",
    "princess1", "football1", "nigeria123", "naija123", "lagos123", "abuja123",
    "admin123", "admin1234", "root123", "test1234", "trade123", "tradefair1",
    "tradefair123", "money123", "cash123", "bank123", "banking123", "11111111",
    "22222222", "33333333", "12341234", "10203040", "qw123456", "qazwsx123",
    "asdasd123", "zxcvbnm123",
)

private fun buildFullPhone(raw: String, dialCode: String): String {
    val compact = raw.replace(Regex("[\\s\\-()]"), "")
    val national = compact.trimStart('0')
    if (compact.startsWith("+")) return compact
    if (national.startsWith(dialCode) && national.length > dialCode.length + 4) return "+$national"
    return "+$dialCode$national"
}

private fun isValidPhone(raw: String): Boolean =
    Regex("^\\+?\\d{7,15}$").matches(raw.replace(Regex("[\\s\\-()]"), ""))

private fun isValidEmail(raw: String): Boolean =
    Regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$").matches(raw)

@Composable
internal fun tradeFairAuthFieldColors(): TextFieldColors = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = MaterialTheme.colorScheme.primary,
    unfocusedBorderColor = TradeFairTheme.extended.divider,
    focusedContainerColor = TradeFairTheme.extended.field,
    unfocusedContainerColor = TradeFairTheme.extended.field,
    disabledContainerColor = MaterialTheme.colorScheme.surfaceContainerLow,
    disabledBorderColor = TradeFairTheme.extended.divider.copy(alpha = 0.6f),
)

@Composable
fun AuthScreen(
    role: String,
    initialName: String = "",
    initialEmail: String = "",
    initialPhone: String = "",
    backendBaseUrl: String = "",
    onOAuthToken: suspend (
        provider: String,
        idToken: String,
        fullName: String?,
        email: String?,
        avatarUrl: String?,
    ) -> ApiResult<Unit> = { _, _, _, _, _ -> ApiResult.NotConfigured },
    onOAuthCompleted: () -> Unit = {},
    onRequestPasswordReset: (String, Boolean, String, (Boolean, String) -> Unit) -> Unit = { _, _, _, cb -> cb(true, "Reset sent") },
    onConfirmPasswordReset: (String, String, (Boolean, String) -> Unit) -> Unit = { _, _, cb -> cb(true, "Reset confirmed") },
    onBack: () -> Unit,
    onAuthenticated: (name: String, email: String, phone: String, role: String, password: String) -> Unit,
) {
    val isBuyer = role == "buyer"
    val isEmployee = role == "employee"

    var currentView by remember(role) {
        mutableStateOf(if (isEmployee) AuthView.SIGNUP else AuthView.LOGIN)
    }
    var country by remember { mutableStateOf(AUTH_COUNTRIES.first()) }
    var showCountryPicker by remember { mutableStateOf(false) }

    var fullName by remember { mutableStateOf(initialName) }
    var email by remember { mutableStateOf(initialEmail) }
    var phone by remember { mutableStateOf(initialPhone) }
    var inviteCode by remember { mutableStateOf("") }

    BackHandler(enabled = currentView != AuthView.LOGIN && !isEmployee) {
        currentView = AuthView.LOGIN
    }

    AnimatedContent(
        targetState = currentView,
        transitionSpec = {
            val forward = targetState.ordinal >= initialState.ordinal
            (fadeIn(tween(180)) + slideInHorizontally(tween(220)) { if (forward) it / 10 else -it / 10 }) togetherWith
                (fadeOut(tween(150)) + slideOutHorizontally(tween(180)) { if (forward) -it / 12 else it / 12 })
        },
        label = "auth_view_transition",
    ) { view ->
        when (view) {
            AuthView.LOGIN -> LoginView(
                isBuyer = isBuyer,
                country = country,
                initialIdentifier = if (phone.isNotBlank()) phone else email,
                backendBaseUrl = backendBaseUrl,
                onOAuthToken = onOAuthToken,
                onOAuthCompleted = onOAuthCompleted,
                onOpenCountryPicker = { showCountryPicker = true },
                onBack = onBack,
                onSwitchToSignup = { currentView = AuthView.SIGNUP },
                onOpenForgotPassword = { currentView = AuthView.FORGOT },
                onAuthenticated = { identifier, mode, password ->
                    val resolvedEmail = if (mode == LoginMode.EMAIL) identifier else email
                    val resolvedPhone = if (mode == LoginMode.PHONE) buildFullPhone(identifier, country.dialCode) else phone
                    val resolvedName = if (mode == LoginMode.BUSINESS_NAME) identifier else fullName
                    onAuthenticated(resolvedName, resolvedEmail, resolvedPhone, role, password)
                },
            )

            AuthView.SIGNUP -> SignupView(
                isBuyer = isBuyer,
                isEmployee = isEmployee,
                country = country,
                fullName = fullName,
                onFullNameChange = { fullName = it },
                phone = phone,
                onPhoneChange = { phone = it },
                email = email,
                onEmailChange = { email = it },
                inviteCode = inviteCode,
                onInviteCodeChange = { inviteCode = it.uppercase() },
                backendBaseUrl = backendBaseUrl,
                onOAuthToken = onOAuthToken,
                onOAuthCompleted = onOAuthCompleted,
                onOpenCountryPicker = { showCountryPicker = true },
                onBack = {
                    if (!isEmployee) currentView = AuthView.LOGIN else onBack()
                },
                onSwitchToLogin = { currentView = AuthView.LOGIN },
                onAuthenticated = { password ->
                    val fullPhone = buildFullPhone(phone.trim(), country.dialCode)
                    onAuthenticated(fullName.trim(), email.trim().lowercase(), fullPhone, role, password)
                },
            )

            AuthView.FORGOT -> ForgotPasswordView(
                country = country,
                onOpenCountryPicker = { showCountryPicker = true },
                onBackToLogin = { currentView = AuthView.LOGIN },
                onRequestPasswordReset = onRequestPasswordReset,
                onConfirmPasswordReset = onConfirmPasswordReset,
            )
        }
    }

    if (showCountryPicker) {
        CountryPickerDialog(
            selected = country,
            onDismiss = { showCountryPicker = false },
            onSelect = {
                country = it
                showCountryPicker = false
            },
        )
    }
}

/**
 * Clean, quiet, human-crafted AuthLayout matching frontend/src/screens/auth/AuthLayout.tsx:
 * compact header bar, hairline back button, optional 3-step progress bar, generous whitespace,
 * direct-on-surface typography and fields, and sticky bottom link.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun AuthLayoutScaffold(
    showBack: Boolean,
    onBack: () -> Unit = {},
    signupSteps: Boolean = false,
    signupStep: Int = 2,
    headerActionLabel: String? = null,
    onHeaderAction: (() -> Unit)? = null,
    introBadge: String? = null,
    title: String,
    subtitle: String,
    footer: (@Composable () -> Unit)? = null,
    content: @Composable () -> Unit,
) {
    val keyboardVisible = WindowInsets.isImeVisible

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.surface),
    ) {
        // Minimal top header (64dp) matching AuthLayout.tsx
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .windowInsetsPadding(WindowInsets.statusBars)
                .widthIn(max = 468.dp)
                .align(Alignment.CenterHorizontally),
        ) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(min = 64.dp)
                    .padding(horizontal = 20.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    if (showBack) {
                        Surface(
                            onClick = onBack,
                            shape = RoundedCornerShape(12.dp),
                            color = TradeFairTheme.extended.field,
                            border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                            modifier = Modifier
                                .size(48.dp)
                                .testTag("auth_back_button"),
                        ) {
                            Box(contentAlignment = Alignment.Center) {
                                Icon(
                                    imageVector = Icons.AutoMirrored.Filled.ArrowBack,
                                    contentDescription = "Go back",
                                    tint = MaterialTheme.colorScheme.onSurface,
                                    modifier = Modifier.size(20.dp),
                                )
                            }
                        }
                    }

                    if (signupSteps) {
                        Text(
                            text = "Step $signupStep of 3",
                            style = MonoPriceStyle.copy(
                                fontSize = 12.sp,
                                fontWeight = FontWeight.SemiBold,
                            ),
                            color = MaterialTheme.colorScheme.primary,
                        )
                    } else {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(9.dp),
                        ) {
                            TradeFairMark(size = 38.dp)
                            Text(
                                text = "TradeFair",
                                style = MaterialTheme.typography.titleLarge.copy(
                                    fontSize = 18.sp,
                                    fontWeight = FontWeight.SemiBold,
                                ),
                                color = MaterialTheme.colorScheme.onSurface,
                                maxLines = 1,
                            )
                        }
                    }
                }

                if (headerActionLabel != null && onHeaderAction != null) {
                    Surface(
                        onClick = onHeaderAction,
                        shape = CircleShape,
                        color = TradeFairTheme.extended.field,
                        border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                        modifier = Modifier.heightIn(min = 48.dp),
                    ) {
                        Box(
                            contentAlignment = Alignment.Center,
                            modifier = Modifier.padding(horizontal = 15.dp),
                        ) {
                            Text(
                                text = headerActionLabel,
                                style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.SemiBold),
                                color = MaterialTheme.colorScheme.primary,
                                maxLines = 1,
                            )
                        }
                    }
                } else {
                    Surface(
                        shape = RoundedCornerShape(8.dp),
                        color = MaterialTheme.colorScheme.secondaryContainer,
                    ) {
                        Text(
                            text = "Lagos & Global",
                            style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.SemiBold),
                            color = MaterialTheme.colorScheme.onSecondaryContainer,
                            modifier = Modifier.padding(horizontal = 9.dp, vertical = 5.dp),
                        )
                    }
                }
            }

            if (signupSteps) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 20.dp)
                        .padding(top = 2.dp, bottom = 10.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    repeat(3) { i ->
                        Box(
                            modifier = Modifier
                                .weight(1f)
                                .height(5.dp)
                                .clip(RoundedCornerShape(3.dp))
                                .background(
                                    if (i < signupStep) MaterialTheme.colorScheme.primaryContainer
                                    else TradeFairTheme.extended.divider,
                                ),
                        )
                    }
                }
            }
        }

        // Scrollable form body directly on clean canvas
        Column(
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .imePadding()
                .padding(horizontal = 20.dp)
                .padding(top = 12.dp, bottom = 28.dp)
                .widthIn(max = 448.dp)
                .align(Alignment.CenterHorizontally),
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                if (!introBadge.isNullOrBlank()) {
                    Surface(
                        shape = RoundedCornerShape(8.dp),
                        color = MaterialTheme.colorScheme.secondaryContainer,
                    ) {
                        Text(
                            text = introBadge,
                            style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.SemiBold),
                            color = MaterialTheme.colorScheme.onSecondaryContainer,
                            modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp),
                        )
                    }
                    Spacer(Modifier.height(2.dp))
                }
                Text(
                    text = title,
                    style = MaterialTheme.typography.displayMedium.copy(
                        fontSize = 30.sp,
                        lineHeight = 35.sp,
                        fontWeight = FontWeight.Bold,
                        letterSpacing = (-0.6).sp,
                    ),
                    color = MaterialTheme.colorScheme.onSurface,
                )
                Text(
                    text = subtitle,
                    style = MaterialTheme.typography.bodyLarge.copy(
                        fontSize = 15.sp,
                        lineHeight = 22.sp,
                    ),
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            Spacer(Modifier.height(24.dp))

            content()
        }

        // Quiet sticky footer (hidden while typing)
        if (footer != null && !keyboardVisible) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .widthIn(max = 468.dp)
                    .align(Alignment.CenterHorizontally)
                    .windowInsetsPadding(WindowInsets.navigationBars),
            ) {
                HorizontalDivider(
                    color = TradeFairTheme.extended.divider,
                    thickness = 0.75.dp,
                )
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 20.dp, vertical = 14.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    footer()
                }
            }
        }
    }
}

@Composable
private fun LoginView(
    isBuyer: Boolean,
    country: DialCountry,
    initialIdentifier: String,
    backendBaseUrl: String,
    onOAuthToken: suspend (
        provider: String,
        idToken: String,
        fullName: String?,
        email: String?,
        avatarUrl: String?,
    ) -> ApiResult<Unit>,
    onOAuthCompleted: () -> Unit,
    onOpenCountryPicker: () -> Unit,
    onBack: () -> Unit,
    onSwitchToSignup: () -> Unit,
    onOpenForgotPassword: () -> Unit,
    onAuthenticated: (identifier: String, mode: LoginMode, password: String) -> Unit,
) {
    var mode by remember { mutableStateOf(LoginMode.PHONE) }
    var identifier by remember { mutableStateOf(initialIdentifier) }
    var password by remember { mutableStateOf("") }
    var showPassword by remember { mutableStateOf(false) }
    var identifierError by remember { mutableStateOf<String?>(null) }
    var passwordError by remember { mutableStateOf<String?>(null) }

    val idShake = remember { Animatable(0f) }
    val pwShake = remember { Animatable(0f) }
    val scope = rememberCoroutineScope()

    fun triggerShake(anim: Animatable<Float, *>) {
        scope.launch {
            listOf(-10f, 10f, -7f, 7f, -3f, 0f).forEach { target ->
                anim.animateTo(target, tween(42))
            }
        }
    }

    AuthLayoutScaffold(
        showBack = true,
        onBack = onBack,
        headerActionLabel = "Create account",
        onHeaderAction = onSwitchToSignup,
        introBadge = if (isBuyer) "Buyer sign in" else null,
        title = "Welcome back",
        subtitle = if (isBuyer) {
            "Sign in to continue shopping with TradeFair."
        } else {
            "Sign in to check your orders, chats, and store sales."
        },
        footer = {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.Center,
            ) {
                Text(
                    "Don't have an account? ",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                TextButton(
                    onClick = onSwitchToSignup,
                    modifier = Modifier.heightIn(min = 48.dp).testTag("auth_footer_signup"),
                ) {
                    Text(
                        "Get started free",
                        style = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.Bold),
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                }
            }
        },
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(18.dp)) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(
                    text = if (mode == LoginMode.BUSINESS_NAME) "Business name" else "Phone or email",
                    style = MaterialTheme.typography.labelLarge.copy(fontSize = 13.sp, fontWeight = FontWeight.SemiBold),
                    color = MaterialTheme.colorScheme.onSurface,
                )
                OutlinedTextField(
                    value = identifier,
                    onValueChange = { text ->
                        identifier = text
                        if (mode != LoginMode.BUSINESS_NAME) {
                            mode = if (text.contains('@')) LoginMode.EMAIL else LoginMode.PHONE
                        }
                        identifierError = null
                    },
                    placeholder = {
                        Text(
                            when (mode) {
                                LoginMode.PHONE -> if (country.code == "NG") "e.g. +234 803 412 8890" else "Phone number"
                                LoginMode.EMAIL -> "name@business.ng"
                                LoginMode.BUSINESS_NAME -> "e.g. Adaeze Cold Room"
                            },
                        )
                    },
                    leadingIcon = {
                        Icon(
                            imageVector = if (mode == LoginMode.BUSINESS_NAME) Icons.Filled.Storefront
                            else Icons.Filled.MailOutline,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    },
                    isError = identifierError != null,
                    supportingText = identifierError?.let { err -> { InlineFieldError(err) } },
                    singleLine = true,
                    shape = RoundedCornerShape(12.dp),
                    colors = tradeFairAuthFieldColors(),
                    modifier = Modifier
                        .fillMaxWidth()
                        .offset { IntOffset(idShake.value.roundToInt(), 0) }
                        .testTag("auth_email_input"),
                )

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    if (mode == LoginMode.PHONE) {
                        TextButton(
                            onClick = onOpenCountryPicker,
                            modifier = Modifier.heightIn(min = 48.dp).testTag("login_country_button"),
                        ) {
                            Text(
                                "${country.flag} +${country.dialCode}",
                                style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.SemiBold),
                                color = MaterialTheme.colorScheme.primary,
                            )
                        }
                    } else {
                        Spacer(Modifier.width(1.dp))
                    }
                    if (!isBuyer) {
                        TextButton(
                            onClick = {
                                mode = if (mode == LoginMode.BUSINESS_NAME) LoginMode.PHONE else LoginMode.BUSINESS_NAME
                                identifier = ""
                                identifierError = null
                            },
                            modifier = Modifier.heightIn(min = 48.dp).testTag("login_mode_toggle"),
                        ) {
                            Text(
                                if (mode == LoginMode.BUSINESS_NAME) "Use phone or email" else "Use business name",
                                style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.SemiBold),
                                color = MaterialTheme.colorScheme.primary,
                            )
                        }
                    }
                }
            }

            if (mode == LoginMode.PHONE && country.code != "NG") {
                AuthInfoNote("Full access is free for +234 numbers. Other numbers get limited features and can unlock everything with a subscription.")
            }
            if (mode == LoginMode.BUSINESS_NAME) {
                AuthInfoNote("Business names can repeat. Your password selects the right account.")
            }

            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = "Password",
                        style = MaterialTheme.typography.labelLarge.copy(fontSize = 13.sp, fontWeight = FontWeight.SemiBold),
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    TextButton(
                        onClick = onOpenForgotPassword,
                        modifier = Modifier.heightIn(min = 48.dp).testTag("auth_forgot_password"),
                    ) {
                        Text(
                            "Forgot password?",
                            style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.SemiBold),
                            color = MaterialTheme.colorScheme.primary,
                        )
                    }
                }
                OutlinedTextField(
                    value = password,
                    onValueChange = {
                        password = it
                        passwordError = null
                    },
                    placeholder = { Text("Enter your password") },
                    leadingIcon = {
                        Icon(
                            Icons.Filled.Lock,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    },
                    trailingIcon = {
                        IconButton(
                            onClick = { showPassword = !showPassword },
                            modifier = Modifier.testTag("auth_password_toggle"),
                        ) {
                            Icon(
                                imageVector = if (showPassword) Icons.Filled.VisibilityOff else Icons.Filled.Visibility,
                                contentDescription = if (showPassword) "Hide password" else "Show password",
                            )
                        }
                    },
                    visualTransformation = if (showPassword) VisualTransformation.None else PasswordVisualTransformation(),
                    isError = passwordError != null,
                    supportingText = passwordError?.let { err -> { InlineFieldError(err) } },
                    singleLine = true,
                    shape = RoundedCornerShape(12.dp),
                    colors = tradeFairAuthFieldColors(),
                    modifier = Modifier
                        .fillMaxWidth()
                        .offset { IntOffset(pwShake.value.roundToInt(), 0) }
                        .testTag("auth_password_input"),
                )
            }

            Button(
                onClick = {
                    val raw = identifier.trim()
                    var ok = true
                    if (raw.isEmpty()) {
                        identifierError = when (mode) {
                            LoginMode.PHONE -> "Enter your phone number."
                            LoginMode.EMAIL -> "Enter your email address."
                            LoginMode.BUSINESS_NAME -> "Enter the name of your business."
                        }
                        triggerShake(idShake)
                        ok = false
                    } else if (mode == LoginMode.EMAIL && !isValidEmail(raw)) {
                        identifierError = "Enter a valid email address."
                        triggerShake(idShake)
                        ok = false
                    } else if (mode == LoginMode.PHONE && !isValidPhone(raw)) {
                        identifierError = "Enter a valid phone number."
                        triggerShake(idShake)
                        ok = false
                    } else if (mode == LoginMode.BUSINESS_NAME && raw.length < 2) {
                        identifierError = "Enter the name of your business."
                        triggerShake(idShake)
                        ok = false
                    }

                    if (password.length < 4) {
                        passwordError = if (password.isEmpty()) "Enter your password."
                        else "Enter at least 4 characters."
                        triggerShake(pwShake)
                        ok = false
                    }

                    if (ok) onAuthenticated(raw, mode, password)
                },
                modifier = Modifier
                    .fillMaxWidth()
                    .height(54.dp)
                    .testTag("auth_submit_button"),
                shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = MaterialTheme.colorScheme.primaryContainer,
                    contentColor = MaterialTheme.colorScheme.onPrimaryContainer,
                ),
            ) {
                Text(
                    "Sign In to TradeFair",
                    style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                )
                Spacer(Modifier.width(8.dp))
                Icon(Icons.AutoMirrored.Filled.ArrowForward, contentDescription = null, modifier = Modifier.size(18.dp))
            }

            SocialAuthSection(
                dividerLabel = "or continue with",
                tagPrefix = "signin",
                backendBaseUrl = backendBaseUrl,
                onOAuthToken = onOAuthToken,
                onAuthenticated = onOAuthCompleted,
            )
        }
    }
}

@Composable
private fun SignupView(
    isBuyer: Boolean,
    isEmployee: Boolean,
    country: DialCountry,
    fullName: String,
    onFullNameChange: (String) -> Unit,
    phone: String,
    onPhoneChange: (String) -> Unit,
    email: String,
    onEmailChange: (String) -> Unit,
    inviteCode: String,
    onInviteCodeChange: (String) -> Unit,
    backendBaseUrl: String,
    onOAuthToken: suspend (
        provider: String,
        idToken: String,
        fullName: String?,
        email: String?,
        avatarUrl: String?,
    ) -> ApiResult<Unit>,
    onOAuthCompleted: () -> Unit,
    onOpenCountryPicker: () -> Unit,
    onBack: () -> Unit,
    onSwitchToLogin: () -> Unit,
    onAuthenticated: (password: String) -> Unit,
) {
    var password by remember { mutableStateOf("") }
    var passwordFocused by remember { mutableStateOf(false) }
    var showPassword by remember { mutableStateOf(false) }
    var nameError by remember { mutableStateOf<String?>(null) }
    var phoneError by remember { mutableStateOf<String?>(null) }
    var emailError by remember { mutableStateOf<String?>(null) }
    var passwordError by remember { mutableStateOf<String?>(null) }

    val pwChecks = remember(password) {
        listOf(
            "At least 8 characters" to (password.length >= 8),
            "At least one letter" to password.any { it.isLetter() },
            "At least one number" to password.any { it.isDigit() },
            "No spaces" to (password.isNotEmpty() && !password.contains(' ')),
            "Not a commonly used password" to (password.isNotEmpty() && password.lowercase() !in COMMON_PASSWORDS),
        )
    }

    AuthLayoutScaffold(
        showBack = true,
        onBack = onBack,
        signupSteps = !isEmployee,
        signupStep = 2,
        headerActionLabel = if (isEmployee) null else "Sign in",
        onHeaderAction = if (isEmployee) null else onSwitchToLogin,
        introBadge = if (isEmployee) "Staff invite" else null,
        title = when {
            isEmployee -> "Join your shop"
            isBuyer -> "Create your buyer account"
            else -> "Create your account"
        },
        subtitle = when {
            isEmployee -> "Enter the invite code shared by your business owner."
            isBuyer -> "Shop verified sellers and track every order in one place."
            else -> "Start managing your orders and daily settlements."
        },
        footer = if (isEmployee) null else {
            {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        "Already have an account? ",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    TextButton(
                        onClick = onSwitchToLogin,
                        modifier = Modifier.heightIn(min = 48.dp),
                    ) {
                        Text(
                            "Sign in",
                            style = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.Bold),
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                    }
                }
            }
        },
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(18.dp)) {
            if (isEmployee) {
                AuthFieldBlock(label = "Staff invite code") {
                    OutlinedTextField(
                        value = inviteCode,
                        onValueChange = onInviteCodeChange,
                        placeholder = { Text("TF-XXXX-XXXX") },
                        singleLine = true,
                        shape = RoundedCornerShape(12.dp),
                        colors = tradeFairAuthFieldColors(),
                        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters),
                        modifier = Modifier.fillMaxWidth().testTag("invite_code_input"),
                    )
                }
            }

            AuthFieldBlock(label = if (isBuyer) "Full Name" else "Business or Full Name") {
                OutlinedTextField(
                    value = fullName,
                    onValueChange = {
                        onFullNameChange(it)
                        nameError = null
                    },
                    placeholder = { Text(if (isBuyer) "Your full name" else "Kano Textiles Ltd.") },
                    leadingIcon = {
                        Icon(
                            Icons.Filled.Storefront,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    },
                    isError = nameError != null,
                    supportingText = nameError?.let { err -> { InlineFieldError(err) } },
                    singleLine = true,
                    shape = RoundedCornerShape(12.dp),
                    colors = tradeFairAuthFieldColors(),
                    modifier = Modifier.fillMaxWidth().testTag("auth_name_input"),
                )
            }

            AuthFieldBlock(label = "Phone Number") {
                OutlinedTextField(
                    value = phone,
                    onValueChange = {
                        onPhoneChange(it)
                        phoneError = null
                    },
                    placeholder = { Text(if (country.code == "NG") "080 1234 5678" else "Phone number") },
                    leadingIcon = {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            modifier = Modifier
                                .heightIn(min = 48.dp)
                                .clickable(onClick = onOpenCountryPicker)
                                .padding(start = 12.dp, end = 6.dp)
                                .testTag("signup_country_button"),
                        ) {
                            Text(country.flag, fontSize = 17.sp)
                            Spacer(Modifier.width(5.dp))
                            Text(
                                "+${country.dialCode}",
                                style = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.SemiBold),
                                color = MaterialTheme.colorScheme.onSurface,
                            )
                            Icon(
                                Icons.Filled.ArrowDropDown,
                                contentDescription = "Select country",
                                modifier = Modifier.size(18.dp),
                                tint = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    },
                    isError = phoneError != null,
                    supportingText = phoneError?.let { err -> { InlineFieldError(err) } },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                    shape = RoundedCornerShape(12.dp),
                    colors = tradeFairAuthFieldColors(),
                    modifier = Modifier.fillMaxWidth(),
                )
            }

            AuthFieldBlock(label = "Email Address") {
                OutlinedTextField(
                    value = email,
                    onValueChange = {
                        onEmailChange(it)
                        emailError = null
                    },
                    placeholder = { Text("name@business.ng") },
                    leadingIcon = {
                        Icon(
                            Icons.Filled.MailOutline,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    },
                    isError = emailError != null,
                    supportingText = emailError?.let { err -> { InlineFieldError(err) } },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email),
                    shape = RoundedCornerShape(12.dp),
                    colors = tradeFairAuthFieldColors(),
                    modifier = Modifier.fillMaxWidth().testTag("auth_email_input"),
                )
            }

            AuthFieldBlock(label = "Password") {
                OutlinedTextField(
                    value = password,
                    onValueChange = {
                        password = it
                        passwordError = null
                    },
                    placeholder = { Text("Create a password") },
                    leadingIcon = {
                        Icon(
                            Icons.Filled.Lock,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    },
                    trailingIcon = {
                        IconButton(
                            onClick = { showPassword = !showPassword },
                            modifier = Modifier.testTag("auth_password_toggle"),
                        ) {
                            Icon(
                                imageVector = if (showPassword) Icons.Filled.VisibilityOff else Icons.Filled.Visibility,
                                contentDescription = if (showPassword) "Hide password" else "Show password",
                            )
                        }
                    },
                    visualTransformation = if (showPassword) VisualTransformation.None else PasswordVisualTransformation(),
                    isError = passwordError != null,
                    supportingText = passwordError?.let { err -> { InlineFieldError(err) } },
                    singleLine = true,
                    shape = RoundedCornerShape(12.dp),
                    colors = tradeFairAuthFieldColors(),
                    modifier = Modifier
                        .fillMaxWidth()
                        .onFocusChanged { passwordFocused = it.isFocused }
                        .testTag("auth_password_input"),
                )
            }

            AnimatedVisibility(visible = passwordFocused || password.isNotEmpty()) {
                Surface(
                    shape = RoundedCornerShape(10.dp),
                    color = MaterialTheme.colorScheme.surface,
                    border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column(
                        modifier = Modifier.padding(12.dp),
                        verticalArrangement = Arrangement.spacedBy(7.dp),
                    ) {
                        Text(
                            "Password requirements",
                            style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.Bold),
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                        pwChecks.forEach { (label, passed) ->
                            PasswordCheckRow(
                                label = label,
                                passed = passed,
                                showStatus = password.isNotEmpty(),
                            )
                        }
                    }
                }
            }

            Button(
                onClick = {
                    var ok = true
                    if (fullName.trim().length < 2) {
                        nameError = if (isBuyer) "Enter your full name." else "Enter your business or full name."
                        ok = false
                    }
                    if (!isValidPhone(phone.trim())) {
                        phoneError = "Enter a valid phone number."
                        ok = false
                    }
                    if (!isValidEmail(email.trim())) {
                        emailError = "Enter a valid email address."
                        ok = false
                    }
                    when {
                        password.length < 8 -> {
                            passwordError = "Password must be at least 8 characters long."
                            ok = false
                        }
                        password.none { it.isLetter() } -> {
                            passwordError = "Password must contain at least one letter."
                            ok = false
                        }
                        password.none { it.isDigit() } -> {
                            passwordError = "Password must contain at least one number."
                            ok = false
                        }
                        password.contains(' ') -> {
                            passwordError = "Password must not contain spaces."
                            ok = false
                        }
                        password.lowercase() in COMMON_PASSWORDS -> {
                            passwordError = "This password is too common. Choose something less guessable."
                            ok = false
                        }
                    }
                    if (ok) onAuthenticated(password)
                },
                modifier = Modifier
                    .fillMaxWidth()
                    .height(54.dp)
                    .testTag("auth_submit_button"),
                shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = MaterialTheme.colorScheme.primaryContainer,
                    contentColor = MaterialTheme.colorScheme.onPrimaryContainer,
                ),
            ) {
                Text(
                    if (isEmployee) "Join workspace" else "Create Account",
                    style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                )
                Spacer(Modifier.width(8.dp))
                Icon(Icons.AutoMirrored.Filled.ArrowForward, contentDescription = null, modifier = Modifier.size(18.dp))
            }

            if (!isEmployee) {
                SocialAuthSection(
                    dividerLabel = "or sign up with",
                    tagPrefix = "signup",
                    backendBaseUrl = backendBaseUrl,
                    onOAuthToken = onOAuthToken,
                    onAuthenticated = onOAuthCompleted,
                )
            }
        }
    }
}

@Composable
private fun ForgotPasswordView(
    country: DialCountry,
    onOpenCountryPicker: () -> Unit,
    onBackToLogin: () -> Unit,
    onRequestPasswordReset: (String, Boolean, String, (Boolean, String) -> Unit) -> Unit,
    onConfirmPasswordReset: (String, String, (Boolean, String) -> Unit) -> Unit,
) {
    var isPhoneMode by remember { mutableStateOf(true) }
    var identifier by remember { mutableStateOf("") }
    var identifierError by remember { mutableStateOf<String?>(null) }
    var codeSent by remember { mutableStateOf(false) }
    var resetCode by remember { mutableStateOf("") }
    var newPassword by remember { mutableStateOf("") }
    var confirmError by remember { mutableStateOf<String?>(null) }
    var resetDone by remember { mutableStateOf(false) }
    var isLoading by remember { mutableStateOf(false) }
    var statusMessage by remember { mutableStateOf<String?>(null) }

    AuthLayoutScaffold(
        showBack = true,
        onBack = onBackToLogin,
        title = "Reset password",
        subtitle = "Enter your phone or email and we'll send you a verification code to reset your password.",
        footer = {
            TextButton(
                onClick = onBackToLogin,
                modifier = Modifier.heightIn(min = 48.dp),
            ) {
                Text(
                    "Back to sign in",
                    style = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.Bold),
                    color = MaterialTheme.colorScheme.onSurface,
                )
            }
        },
    ) {
        if (resetDone) {
            Surface(
                shape = RoundedCornerShape(12.dp),
                color = MaterialTheme.colorScheme.secondaryContainer,
                border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(
                    modifier = Modifier.padding(18.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Icon(
                        Icons.Filled.CheckCircle,
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.size(34.dp),
                    )
                    Text(
                        "Password reset successful",
                        style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                        color = MaterialTheme.colorScheme.onSecondaryContainer,
                    )
                    Text(
                        "Your password has been securely updated. You can now sign in with your new password.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSecondaryContainer,
                    )
                    Button(
                        onClick = onBackToLogin,
                        modifier = Modifier.fillMaxWidth().height(50.dp),
                        shape = RoundedCornerShape(12.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = MaterialTheme.colorScheme.primaryContainer,
                            contentColor = MaterialTheme.colorScheme.onPrimaryContainer,
                        ),
                    ) {
                        Text("Sign in now", fontWeight = FontWeight.Bold)
                    }
                }
            }
        } else if (codeSent) {
            Column(verticalArrangement = Arrangement.spacedBy(18.dp)) {
                AuthInfoNote("Enter the reset code sent to your ${if (isPhoneMode) "phone" else "email"} and choose a new password.")
                if (statusMessage != null) {
                    Surface(
                        shape = RoundedCornerShape(8.dp),
                        color = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.5f),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(
                            text = statusMessage!!,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onPrimaryContainer,
                            modifier = Modifier.padding(12.dp),
                        )
                    }
                }
                AuthFieldBlock(label = "Reset code") {
                    OutlinedTextField(
                        value = resetCode,
                        onValueChange = {
                            resetCode = it.uppercase()
                            confirmError = null
                        },
                        placeholder = { Text("Enter code (e.g. 123456)") },
                        singleLine = true,
                        shape = RoundedCornerShape(12.dp),
                        colors = tradeFairAuthFieldColors(),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                AuthFieldBlock(label = "New password") {
                    OutlinedTextField(
                        value = newPassword,
                        onValueChange = {
                            newPassword = it
                            confirmError = null
                        },
                        visualTransformation = PasswordVisualTransformation(),
                        isError = confirmError != null,
                        supportingText = confirmError?.let { err -> { InlineFieldError(err) } },
                        singleLine = true,
                        shape = RoundedCornerShape(12.dp),
                        colors = tradeFairAuthFieldColors(),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                Button(
                    onClick = {
                        val code = resetCode.trim()
                        if (code.length < 4 || newPassword.length < 8) {
                            confirmError = "Enter the reset code and a password of at least 8 characters."
                        } else {
                            isLoading = true
                            confirmError = null
                            onConfirmPasswordReset(code, newPassword) { success, msg ->
                                isLoading = false
                                if (success) {
                                    resetDone = true
                                } else {
                                    confirmError = msg
                                }
                            }
                        }
                    },
                    enabled = !isLoading,
                    modifier = Modifier.fillMaxWidth().height(54.dp),
                    shape = RoundedCornerShape(12.dp),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = MaterialTheme.colorScheme.primaryContainer,
                        contentColor = MaterialTheme.colorScheme.onPrimaryContainer,
                    ),
                ) {
                    Text(
                        if (isLoading) "Updating password..." else "Set new password",
                        style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                    )
                }
            }
        } else {
            Column(verticalArrangement = Arrangement.spacedBy(18.dp)) {
                Surface(
                    shape = RoundedCornerShape(14.dp),
                    color = MaterialTheme.colorScheme.surface,
                    border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Row(modifier = Modifier.padding(4.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        listOf(true to "Phone", false to "Email").forEach { (phoneOpt, label) ->
                            val selected = isPhoneMode == phoneOpt
                            Surface(
                                onClick = {
                                    isPhoneMode = phoneOpt
                                    identifier = ""
                                    identifierError = null
                                },
                                shape = RoundedCornerShape(10.dp),
                                color = if (selected) MaterialTheme.colorScheme.primaryContainer else Color.Transparent,
                                modifier = Modifier.weight(1f).height(48.dp),
                            ) {
                                Box(contentAlignment = Alignment.Center) {
                                    Text(
                                        label,
                                        style = MaterialTheme.typography.titleSmall.copy(
                                            fontWeight = if (selected) FontWeight.Bold else FontWeight.SemiBold,
                                        ),
                                        color = if (selected) MaterialTheme.colorScheme.onPrimaryContainer
                                        else MaterialTheme.colorScheme.onSurface,
                                    )
                                }
                            }
                        }
                    }
                }

                AuthFieldBlock(label = if (isPhoneMode) "Phone Number" else "Email Address") {
                    OutlinedTextField(
                        value = identifier,
                        onValueChange = {
                            identifier = it
                            identifierError = null
                        },
                        placeholder = {
                            Text(
                                if (isPhoneMode) (if (country.code == "NG") "080 1234 5678" else "Phone number")
                                else "name@business.ng",
                            )
                        },
                        leadingIcon = {
                            if (isPhoneMode) {
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    modifier = Modifier
                                        .heightIn(min = 48.dp)
                                        .clickable(onClick = onOpenCountryPicker)
                                        .padding(start = 12.dp, end = 6.dp),
                                ) {
                                    Text(country.flag, fontSize = 17.sp)
                                    Spacer(Modifier.width(4.dp))
                                    Text("+${country.dialCode}", style = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.SemiBold))
                                    Icon(Icons.Filled.ArrowDropDown, contentDescription = "Select country", modifier = Modifier.size(18.dp))
                                }
                            } else {
                                Icon(Icons.Filled.MailOutline, contentDescription = null)
                            }
                        },
                        isError = identifierError != null,
                        supportingText = identifierError?.let { err -> { InlineFieldError(err) } },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(
                            keyboardType = if (isPhoneMode) KeyboardType.Phone else KeyboardType.Email,
                        ),
                        shape = RoundedCornerShape(12.dp),
                        colors = tradeFairAuthFieldColors(),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }

                Button(
                    onClick = {
                        val raw = identifier.trim()
                        var ok = true
                        if (raw.isEmpty()) {
                            identifierError = if (isPhoneMode) "Enter your phone number." else "Enter your email address."
                            ok = false
                        } else if (isPhoneMode && !isValidPhone(raw)) {
                            identifierError = "Enter a valid phone number."
                            ok = false
                        } else if (!isPhoneMode && !isValidEmail(raw)) {
                            identifierError = "Enter a valid email address."
                            ok = false
                        }

                        if (ok) {
                            isLoading = true
                            identifierError = null
                            val targetId = if (isPhoneMode) buildFullPhone(raw, country.dialCode) else raw
                            onRequestPasswordReset(targetId, isPhoneMode, country.code) { success, msg ->
                                isLoading = false
                                if (success) {
                                    codeSent = true
                                    statusMessage = msg
                                } else {
                                    identifierError = msg
                                }
                            }
                        }
                    },
                    enabled = !isLoading,
                    modifier = Modifier.fillMaxWidth().height(54.dp),
                    shape = RoundedCornerShape(12.dp),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = MaterialTheme.colorScheme.primaryContainer,
                        contentColor = MaterialTheme.colorScheme.onPrimaryContainer,
                    ),
                ) {
                    Text(
                        if (isLoading) "Sending reset code..." else "Send Reset Code",
                        style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                    )
                    Spacer(Modifier.width(8.dp))
                    Icon(Icons.AutoMirrored.Filled.ArrowForward, contentDescription = null, modifier = Modifier.size(18.dp))
                }
            }
        }
    }
}

@Composable
private fun AuthFieldBlock(
    label: String,
    content: @Composable () -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelLarge.copy(fontSize = 13.sp, fontWeight = FontWeight.SemiBold),
            color = MaterialTheme.colorScheme.onSurface,
        )
        content()
    }
}

@Composable
private fun InlineFieldError(message: String) {
    Row(
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Icon(
            Icons.Filled.Warning,
            contentDescription = null,
            tint = MaterialTheme.colorScheme.error,
            modifier = Modifier.size(14.dp),
        )
        Text(
            text = message,
            color = MaterialTheme.colorScheme.error,
            style = MaterialTheme.typography.bodySmall,
        )
    }
}

@Composable
private fun AuthInfoNote(text: String) {
    Row(
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalAlignment = Alignment.Top,
        modifier = Modifier.fillMaxWidth(),
    ) {
        Icon(
            Icons.Filled.Info,
            contentDescription = null,
            tint = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.size(16.dp).padding(top = 2.dp),
        )
        Text(
            text = text,
            style = MaterialTheme.typography.bodySmall.copy(lineHeight = 18.sp),
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
private fun PasswordCheckRow(
    label: String,
    passed: Boolean,
    showStatus: Boolean,
) {
    val scale by animateFloatAsState(
        targetValue = if (passed && showStatus) 1.06f else 1f,
        animationSpec = spring(dampingRatio = Spring.DampingRatioMediumBouncy),
        label = "pw_check_scale",
    )
    val tint = when {
        !showStatus -> MaterialTheme.colorScheme.onSurfaceVariant
        passed -> MaterialTheme.colorScheme.primary
        else -> MaterialTheme.colorScheme.error
    }
    Row(
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Icon(
            imageVector = when {
                !showStatus -> Icons.Filled.RadioButtonUnchecked
                passed -> Icons.Filled.CheckCircle
                else -> Icons.Filled.Cancel
            },
            contentDescription = null,
            tint = tint,
            modifier = Modifier.size(16.dp).scale(scale),
        )
        Text(
            text = label,
            style = MaterialTheme.typography.bodySmall,
            color = tint,
        )
    }
}

@Composable
private fun CountryPickerDialog(
    selected: DialCountry,
    onDismiss: () -> Unit,
    onSelect: (DialCountry) -> Unit,
) {
    var query by remember { mutableStateOf("") }
    val filtered = remember(query) {
        val q = query.trim()
        if (q.isEmpty()) AUTH_COUNTRIES
        else AUTH_COUNTRIES.filter {
            it.name.contains(q, ignoreCase = true) ||
                it.dialCode.contains(q) ||
                it.code.contains(q, ignoreCase = true)
        }
    }

    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Surface(
            shape = RoundedCornerShape(20.dp),
            color = MaterialTheme.colorScheme.surface,
            tonalElevation = 6.dp,
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 32.dp)
                .widthIn(max = 460.dp)
                .heightIn(max = 520.dp),
        ) {
            Column(modifier = Modifier.fillMaxWidth()) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(start = 18.dp, end = 8.dp, top = 12.dp, bottom = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text(
                        "Select country code",
                        style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    IconButton(onClick = onDismiss) {
                        Icon(Icons.Filled.Close, contentDescription = "Close")
                    }
                }
                OutlinedTextField(
                    value = query,
                    onValueChange = { query = it },
                    placeholder = { Text("Search country or code…") },
                    leadingIcon = { Icon(Icons.Filled.Search, contentDescription = null) },
                    singleLine = true,
                    shape = RoundedCornerShape(12.dp),
                    colors = tradeFairAuthFieldColors(),
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 8.dp),
                )
                HorizontalDivider(color = TradeFairTheme.extended.divider)
                LazyColumn(modifier = Modifier.fillMaxWidth().weight(1f)) {
                    items(filtered, key = { it.code }) { item ->
                        val isSelected = item.code == selected.code
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { onSelect(item) }
                                .background(
                                    if (isSelected) MaterialTheme.colorScheme.secondaryContainer.copy(alpha = 0.55f)
                                    else MaterialTheme.colorScheme.surface,
                                )
                                .padding(horizontal = 18.dp, vertical = 14.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            Text(item.flag, fontSize = 20.sp)
                            Text(
                                item.name,
                                style = MaterialTheme.typography.bodyMedium.copy(
                                    fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Normal,
                                ),
                                color = MaterialTheme.colorScheme.onSurface,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                                modifier = Modifier.weight(1f),
                            )
                            Text(
                                "+${item.dialCode}",
                                style = MonoPriceStyle,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            if (isSelected) {
                                Icon(
                                    Icons.Filled.Check,
                                    contentDescription = "Selected",
                                    tint = MaterialTheme.colorScheme.primary,
                                    modifier = Modifier.size(18.dp),
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}
