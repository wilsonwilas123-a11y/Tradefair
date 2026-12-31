package com.aistudio.tradefair.data.remote

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.net.Uri
import android.os.Build
import androidx.credentials.CredentialManager
import androidx.credentials.CustomCredential
import androidx.credentials.GetCredentialRequest
import androidx.credentials.exceptions.GetCredentialCancellationException
import androidx.credentials.exceptions.GetCredentialException
import androidx.credentials.exceptions.NoCredentialException
import com.aistudio.tradefair.BuildConfig
import com.google.android.libraries.identity.googleid.GetGoogleIdOption
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential
import com.google.android.libraries.identity.googleid.GoogleIdTokenParsingException
import java.net.URLEncoder

enum class SocialProvider(val apiName: String, val displayName: String) {
    GOOGLE("google", "Google"),
    APPLE("apple", "Apple"),
}

sealed interface GoogleSignInOutcome {
    data class Success(
        val idToken: String,
        val email: String?,
        val fullName: String?,
        val avatarUrl: String?,
    ) : GoogleSignInOutcome

    data object Cancelled : GoogleSignInOutcome
    data class NotConfigured(val reason: String) : GoogleSignInOutcome
    data class Failed(val message: String) : GoogleSignInOutcome
}

object SocialAuthHelper {

    fun isGoogleConfigured(): Boolean = BuildConfig.GOOGLE_WEB_CLIENT_ID.isNotBlank()

    fun isAppleConfigured(): Boolean = BuildConfig.APPLE_CLIENT_ID.isNotBlank()

    suspend fun requestGoogleIdToken(context: Context): GoogleSignInOutcome {
        val webClientId = BuildConfig.GOOGLE_WEB_CLIENT_ID.trim()
        if (webClientId.isBlank()) {
            return GoogleSignInOutcome.NotConfigured(
                "Google Sign-In needs a Web Client ID (GOOGLE_CLIENT_ID) and an active TradeFair FastAPI backend.",
            )
        }
        val activity = context.findActivity()
            ?: return GoogleSignInOutcome.Failed("Unable to locate active screen for Google Sign-In.")

        return try {
            val credentialManager = CredentialManager.create(activity)
            val googleIdOption = GetGoogleIdOption.Builder()
                .setFilterByAuthorizedAccounts(false)
                .setServerClientId(webClientId)
                .setAutoSelectEnabled(false)
                .build()
            val request = GetCredentialRequest.Builder()
                .addCredentialOption(googleIdOption)
                .build()
            val result = credentialManager.getCredential(
                request = request,
                context = activity,
            )
            val credential = result.credential
            if (credential is CustomCredential &&
                credential.type == GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL
            ) {
                val googleCred = GoogleIdTokenCredential.createFrom(credential.data)
                GoogleSignInOutcome.Success(
                    idToken = googleCred.idToken,
                    email = googleCred.id.takeIf { it.contains("@") },
                    fullName = googleCred.displayName,
                    avatarUrl = googleCred.profilePictureUri?.toString(),
                )
            } else {
                GoogleSignInOutcome.Failed("Unexpected credential type returned by Google.")
            }
        } catch (_: GetCredentialCancellationException) {
            GoogleSignInOutcome.Cancelled
        } catch (_: NoCredentialException) {
            GoogleSignInOutcome.Failed("No Google account is signed in on this device.")
        } catch (e: GoogleIdTokenParsingException) {
            GoogleSignInOutcome.Failed(e.message ?: "Invalid Google ID token.")
        } catch (e: GetCredentialException) {
            GoogleSignInOutcome.Failed(e.message ?: "Google Sign-In could not be completed.")
        } catch (e: Exception) {
            GoogleSignInOutcome.Failed(e.message ?: "Google Sign-In failed.")
        }
    }

    fun buildAppleAuthorizeUri(backendBaseUrl: String): Uri? {
        val clientId = BuildConfig.APPLE_CLIENT_ID.trim()
        val base = backendBaseUrl.trim().trimEnd('/')
        if (clientId.isBlank() || base.isBlank()) return null
        val redirect = URLEncoder.encode("$base/api/v1/auth/oauth/apple/callback", "UTF-8")
        val encodedClient = URLEncoder.encode(clientId, "UTF-8")
        return Uri.parse(
            "https://appleid.apple.com/auth/authorize?response_type=code%20id_token" +
                "&response_mode=form_post&scope=name%20email" +
                "&client_id=$encodedClient&redirect_uri=$redirect",
        )
    }

    fun deviceDisplayName(): String = "${Build.MANUFACTURER} ${Build.MODEL}".trim()

    private tailrec fun Context.findActivity(): Activity? = when (this) {
        is Activity -> this
        is ContextWrapper -> baseContext.findActivity()
        else -> null
    }
}
