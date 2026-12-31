package com.aistudio.tradefair.ui.theme

import android.app.Activity
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.platform.LocalView
import androidx.core.view.WindowCompat

enum class ThemePreference(val storageKey: String, val label: String) {
    LIGHT("light", "Light"),
    DARK("dark", "Dark"),
    SYSTEM("system", "System default");

    companion object {
        fun fromKey(key: String?): ThemePreference =
            entries.firstOrNull { it.storageKey == key } ?: LIGHT
    }
}

val LocalTradeFairExtendedColors = staticCompositionLocalOf { LightExtendedColors }

object TradeFairTheme {
    val extended: TradeFairExtendedColors
        @Composable
        @ReadOnlyComposable
        get() = LocalTradeFairExtendedColors.current
}

@Composable
fun TradeFairAppTheme(
    preference: ThemePreference = ThemePreference.LIGHT,
    forceDarkStatusBarHeader: Boolean = false,
    content: @Composable () -> Unit,
) {
    val systemDark = isSystemInDarkTheme()
    val useDark = when (preference) {
        ThemePreference.LIGHT -> false
        ThemePreference.DARK -> true
        ThemePreference.SYSTEM -> systemDark
    }
    val colorScheme = if (useDark) DarkColorScheme else LightColorScheme
    val extended = if (useDark) DarkExtendedColors else LightExtendedColors

    val view = LocalView.current
    if (!view.isInEditMode) {
        SideEffect {
            val window = (view.context as? Activity)?.window ?: return@SideEffect
            WindowCompat.getInsetsController(window, view).apply {
                isAppearanceLightStatusBars = !useDark && !forceDarkStatusBarHeader
                isAppearanceLightNavigationBars = !useDark
            }
        }
    }

    CompositionLocalProvider(LocalTradeFairExtendedColors provides extended) {
        MaterialTheme(
            colorScheme = colorScheme,
            typography = TradeFairTypography,
            shapes = TradeFairShapes,
            content = content,
        )
    }
}
