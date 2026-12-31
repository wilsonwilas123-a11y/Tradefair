package com.aistudio.tradefair.ui.components

import android.content.Intent
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.aistudio.tradefair.R
import com.aistudio.tradefair.data.remote.ApiResult
import com.aistudio.tradefair.data.remote.GoogleSignInOutcome
import com.aistudio.tradefair.data.remote.SocialAuthHelper
import com.aistudio.tradefair.data.remote.SocialProvider
import com.aistudio.tradefair.ui.theme.TradeFairTheme
import kotlinx.coroutines.launch

/** Official 4-color Google "G" mark drawn on a 24x24 vector grid (mirrors AuthShared.tsx). */
@Composable
fun GoogleBrandIcon(
    modifier: Modifier = Modifier,
    size: Dp = 20.dp,
) {
    val bluePath = remember {
        PathParser().parsePathString(
            "M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z",
        ).toPath()
    }
    val greenPath = remember {
        PathParser().parsePathString(
            "M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z",
        ).toPath()
    }
    val yellowPath = remember {
        PathParser().parsePathString(
            "M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z",
        ).toPath()
    }
    val redPath = remember {
        PathParser().parsePathString(
            "M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z",
        ).toPath()
    }

    Canvas(modifier = modifier.size(size)) {
        withTransform({
            scale(scaleX = this.size.width / 24f, scaleY = this.size.height / 24f, pivot = Offset.Zero)
        }) {
            drawPath(bluePath, color = Color(0xFF4285F4))
            drawPath(greenPath, color = Color(0xFF34A853))
            drawPath(yellowPath, color = Color(0xFFFBBC05))
            drawPath(redPath, color = Color(0xFFEA4335))
        }
    }
}

/** Crisp Apple silhouette mark drawn on a 24x24 vector grid, tinted to match light/dark theme. */
@Composable
fun AppleBrandIcon(
    modifier: Modifier = Modifier,
    size: Dp = 20.dp,
    tint: Color = MaterialTheme.colorScheme.onSurface,
) {
    val applePath = remember {
        PathParser().parsePathString(
            "M17.05 20.28c-.98.95-2.05.8-3.08.35-1.09-.46-2.09-.48-3.24 0-1.44.62-2.2.44-3.06-.35C2.79 15.25 3.51 7.59 9.05 7.31c1.35.07 2.29.74 3.08.8 1.18-.24 2.31-.93 3.57-.84 1.51.12 2.65.72 3.4 1.8-3.12 1.87-2.38 5.98.48 7.13-.57 1.5-1.31 2.99-2.54 4.09l.01-.01zM12.03 7.25c-.15-2.23 1.66-4.07 3.74-4.25.29 2.58-2.34 4.5-3.74 4.25z",
        ).toPath()
    }

    Canvas(modifier = modifier.size(size)) {
        withTransform({
            scale(scaleX = this.size.width / 24f, scaleY = this.size.height / 24f, pivot = Offset.Zero)
        }) {
            drawPath(applePath, color = tint)
        }
    }
}

/**
 * Shared social sign-in/sign-up/unlock section matching TradeFair's Emerald/Citrus-Gold theme
 * and backed by real Jetpack Credential Manager + FastAPI `/api/v1/auth/oauth/login`.
 */
@Composable
fun SocialAuthSection(
    dividerLabel: String,
    tagPrefix: String,
    backendBaseUrl: String,
    onOAuthToken: suspend (
        provider: String,
        idToken: String,
        fullName: String?,
        email: String?,
        avatarUrl: String?,
    ) -> ApiResult<Unit>,
    onAuthenticated: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var activeProvider by remember { mutableStateOf<SocialProvider?>(null) }
    var dialogTitle by remember { mutableStateOf<String?>(null) }
    var dialogBody by remember { mutableStateOf<String?>(null) }

    fun handleGoogleTap() {
        if (!enabled || activeProvider != null) return
        if (backendBaseUrl.isBlank()) {
            dialogTitle = context.getString(R.string.social_auth_backend_needed_title)
            dialogBody = "Set your TradeFair FastAPI server URL (TRADEFAIR_API_BASE_URL) and Google Web Client ID (GOOGLE_CLIENT_ID) to sign in with Google, or continue with your email/phone and password."
            return
        }
        if (!SocialAuthHelper.isGoogleConfigured()) {
            dialogTitle = context.getString(R.string.social_auth_google_config_title)
            dialogBody = "Google Sign-In requires GOOGLE_CLIENT_ID to be set in your environment at build time. You can continue immediately with your phone, email, or Quick Unlock password."
            return
        }
        activeProvider = SocialProvider.GOOGLE
        scope.launch {
            when (val cred = SocialAuthHelper.requestGoogleIdToken(context)) {
                is GoogleSignInOutcome.Success -> {
                    when (
                        val apiRes = onOAuthToken(
                            SocialProvider.GOOGLE.apiName,
                            cred.idToken,
                            cred.fullName,
                            cred.email,
                            cred.avatarUrl,
                        )
                    ) {
                        is ApiResult.Success -> {
                            activeProvider = null
                            onAuthenticated()
                        }
                        ApiResult.NotConfigured -> {
                            activeProvider = null
                            dialogTitle = context.getString(R.string.social_auth_backend_needed_title)
                            dialogBody = "Set your TradeFair FastAPI server URL in Security Center to complete Google sign-in."
                        }
                        is ApiResult.Offline -> {
                            activeProvider = null
                            dialogTitle = "Connection unavailable"
                            dialogBody = "Could not reach TradeFair server (${apiRes.reason})."
                        }
                        is ApiResult.Error -> {
                            activeProvider = null
                            dialogTitle = "Google sign-in failed"
                            dialogBody = apiRes.message
                        }
                    }
                }
                GoogleSignInOutcome.Cancelled -> {
                    activeProvider = null
                }
                is GoogleSignInOutcome.NotConfigured -> {
                    activeProvider = null
                    dialogTitle = context.getString(R.string.social_auth_google_config_title)
                    dialogBody = cred.reason
                }
                is GoogleSignInOutcome.Failed -> {
                    activeProvider = null
                    dialogTitle = "Google sign-in failed"
                    dialogBody = cred.message
                }
            }
        }
    }

    fun handleAppleTap() {
        if (!enabled || activeProvider != null) return
        val uri = SocialAuthHelper.buildAppleAuthorizeUri(backendBaseUrl)
        if (uri == null) {
            dialogTitle = context.getString(R.string.social_auth_apple_config_title)
            dialogBody = if (backendBaseUrl.isBlank()) {
                "Sign in with Apple requires your FastAPI server URL (TRADEFAIR_API_BASE_URL) and APPLE_CLIENT_ID configured. Use Google or your password to continue."
            } else {
                "Sign in with Apple requires APPLE_CLIENT_ID to be configured on this build and backend."
            }
            return
        }
        runCatching {
            context.startActivity(Intent(Intent.ACTION_VIEW, uri))
        }.onFailure {
            dialogTitle = "Browser unavailable"
            dialogBody = "Open a browser to continue with Apple Sign-In."
        }
    }

    Column(
        modifier = modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            HorizontalDivider(
                modifier = Modifier.weight(1f),
                color = TradeFairTheme.extended.divider,
            )
            Text(
                text = dividerLabel,
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 1,
            )
            HorizontalDivider(
                modifier = Modifier.weight(1f),
                color = TradeFairTheme.extended.divider,
            )
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            SocialAuthButton(
                label = if (activeProvider == SocialProvider.GOOGLE) "Connecting…" else stringResource(R.string.social_google),
                contentDescription = stringResource(R.string.cd_continue_with_google),
                isLoading = activeProvider == SocialProvider.GOOGLE,
                enabled = enabled && activeProvider == null,
                onClick = ::handleGoogleTap,
                modifier = Modifier
                    .weight(1f)
                    .testTag("${tagPrefix}_google_button"),
                icon = { GoogleBrandIcon(size = 19.dp) },
            )
            SocialAuthButton(
                label = if (activeProvider == SocialProvider.APPLE) "Connecting…" else stringResource(R.string.social_apple),
                contentDescription = stringResource(R.string.cd_continue_with_apple),
                isLoading = activeProvider == SocialProvider.APPLE,
                enabled = enabled && activeProvider == null,
                onClick = ::handleAppleTap,
                modifier = Modifier
                    .weight(1f)
                    .testTag("${tagPrefix}_apple_button"),
                icon = {
                    AppleBrandIcon(
                        size = 19.dp,
                        tint = MaterialTheme.colorScheme.onSurface,
                    )
                },
            )
        }
    }

    if (dialogTitle != null && dialogBody != null) {
        AlertDialog(
            onDismissRequest = {
                dialogTitle = null
                dialogBody = null
            },
            title = { Text(dialogTitle ?: "") },
            text = { Text(dialogBody ?: "") },
            confirmButton = {
                Button(
                    onClick = {
                        dialogTitle = null
                        dialogBody = null
                    },
                    colors = ButtonDefaults.buttonColors(
                        containerColor = MaterialTheme.colorScheme.primary,
                        contentColor = MaterialTheme.colorScheme.onPrimary,
                    ),
                ) {
                    Text("Got it")
                }
            },
            dismissButton = {
                TextButton(
                    onClick = {
                        dialogTitle = null
                        dialogBody = null
                    },
                ) {
                    Text("Close")
                }
            },
        )
    }
}

@Composable
private fun SocialAuthButton(
    label: String,
    contentDescription: String,
    isLoading: Boolean,
    enabled: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    icon: @Composable () -> Unit,
) {
    Surface(
        onClick = onClick,
        enabled = enabled,
        shape = RoundedCornerShape(12.dp),
        color = TradeFairTheme.extended.field,
        border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
        modifier = modifier
            .heightIn(min = 52.dp)
            .semantics { this.contentDescription = contentDescription },
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 12.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.Center,
        ) {
            if (isLoading) {
                CircularProgressIndicator(
                    modifier = Modifier.size(17.dp),
                    strokeWidth = 2.dp,
                    color = MaterialTheme.colorScheme.primary,
                )
            } else {
                icon()
            }
            Spacer(Modifier.width(9.dp))
            Text(
                text = label,
                style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.SemiBold),
                color = MaterialTheme.colorScheme.onSurface,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}
