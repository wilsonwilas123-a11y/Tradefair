package com.aistudio.tradefair.ui.theme

import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Immutable
import androidx.compose.ui.graphics.Color

// Faithful port of frontend/src/theme/colors.ts (TradeFair Stitch Design System)
val BrandEmerald = Color(0xFF005F37)
val BrandEmeraldDeep = Color(0xFF003B21)
val BrandEmeraldMid = Color(0xFF005F37)
val BrandEmeraldBright = Color(0xFF0F7A4A)
val BrandEmeraldInk = Color(0xFF004D2C)
val BrandPulseGreen = Color(0xFF00E676)
val BrandGold = Color(0xFFB45309)
val BrandCoral = Color(0xFF8B363D)
val BrandElectricGreen = Color(0xFF00D96F)
val BrandCitrusGold = Color(0xFFFDE400)
val BrandOnCitrusGold = Color(0xFF201C00)
val BrandOnEmeraldHero = Color(0xFF00210B)
val BrandHeroSparkStart = Color(0xFF7CD9A0)

val LightColorScheme = lightColorScheme(
    primary = Color(0xFF005F37),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFF0F7A4A),
    onPrimaryContainer = Color(0xFFFFFFFF),
    secondary = Color(0xFF44664F),
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFE8F4E8),
    onSecondaryContainer = Color(0xFF143521),
    tertiary = Color(0xFF8B363D),
    onTertiary = Color(0xFFFFFFFF),
    tertiaryContainer = Color(0xFFFFE6E6),
    onTertiaryContainer = Color(0xFF5F131E),
    background = Color(0xFFFFFFFF),
    onBackground = Color(0xFF181D19),
    surface = Color(0xFFFFFFFF),
    onSurface = Color(0xFF181D19),
    surfaceVariant = Color(0xFFEAEFE8),
    onSurfaceVariant = Color(0xFF4B544D),
    surfaceDim = Color(0xFFEDF2EB),
    surfaceBright = Color(0xFFFFFFFF),
    surfaceContainerLowest = Color(0xFFFFFFFF),
    surfaceContainerLow = Color(0xFFF3F8F4),
    surfaceContainer = Color(0xFFEAEFE8),
    surfaceContainerHigh = Color(0xFFE2E8E1),
    surfaceContainerHighest = Color(0xFFD8DFD7),
    outline = Color(0xFF6F7A70),
    outlineVariant = Color(0xFFD5DDD6),
    inverseSurface = Color(0xFF181D19),
    inverseOnSurface = Color(0xFFF3F8F4),
    inversePrimary = Color(0xFF7CD9A0),
    error = Color(0xFFBA1A1A),
    onError = Color(0xFFFFFFFF),
    errorContainer = Color(0xFFFFDAD6),
    onErrorContainer = Color(0xFF93000A),
)

val DarkColorScheme = darkColorScheme(
    primary = Color(0xFF7CD9A0),
    onPrimary = Color(0xFF00391F),
    primaryContainer = Color(0xFF0F7A4A),
    onPrimaryContainer = Color(0xFFFFFFFF),
    secondary = Color(0xFFAACFB4),
    onSecondary = Color(0xFF153723),
    secondaryContainer = Color(0xFF2C4E39),
    onSecondaryContainer = Color(0xFFD4FADD),
    tertiary = Color(0xFFFFB3B5),
    onTertiary = Color(0xFF5F131E),
    tertiaryContainer = Color(0xFFAA4D54),
    onTertiaryContainer = Color(0xFFFFE6E6),
    background = Color(0xFF101511),
    onBackground = Color(0xFFDFE4DD),
    surface = Color(0xFF101511),
    onSurface = Color(0xFFDFE4DD),
    surfaceVariant = Color(0xFF1C211D),
    onSurfaceVariant = Color(0xFFBECABE),
    surfaceDim = Color(0xFF0A0F0C),
    surfaceBright = Color(0xFF262B27),
    surfaceContainerLowest = Color(0xFF0A0F0C),
    surfaceContainerLow = Color(0xFF181D19),
    surfaceContainer = Color(0xFF1C211D),
    surfaceContainerHigh = Color(0xFF262B27),
    surfaceContainerHighest = Color(0xFF313632),
    outline = Color(0xFF88948A),
    outlineVariant = Color(0xFF3F4941),
    inverseSurface = Color(0xFFDFE4DD),
    inverseOnSurface = Color(0xFF181D19),
    inversePrimary = Color(0xFF005F37),
    error = Color(0xFFFFB4AB),
    onError = Color(0xFF690005),
    errorContainer = Color(0xFF93000A),
    onErrorContainer = Color(0xFFFFDAD6),
)

@Immutable
data class TradeFairExtendedColors(
    val subtle: Color,
    val field: Color,
    val divider: Color,
    val success: Color,
    val onSuccess: Color,
    val warning: Color,
    val onWarning: Color,
    val warningContainer: Color,
    val onWarningContainer: Color,
    val highlightBadge: Color,
    val onHighlightBadge: Color,
)

val LightExtendedColors = TradeFairExtendedColors(
    subtle = Color(0xFFF2F8F4),
    field = Color(0xFFFFFFFF),
    divider = Color(0xFFD5DDD6),
    success = Color(0xFF0F7A4A),
    onSuccess = Color(0xFFFFFFFF),
    warning = Color(0xFFB45309),
    onWarning = Color(0xFFFFFFFF),
    warningContainer = Color(0xFFFEF3C7),
    onWarningContainer = Color(0xFF78350F),
    highlightBadge = Color(0xFFFDE400),
    onHighlightBadge = Color(0xFF201C00),
)

val DarkExtendedColors = TradeFairExtendedColors(
    subtle = Color(0xFF181D19),
    field = Color(0xFF262B27),
    divider = Color(0xFF3F4941),
    success = Color(0xFF7CD9A0),
    onSuccess = Color(0xFF00391F),
    warning = Color(0xFFF5B544),
    onWarning = Color(0xFF3B2503),
    warningContainer = Color(0xFF3B2D08),
    onWarningContainer = Color(0xFFFEF3C7),
    highlightBadge = Color(0xFFFDE400),
    onHighlightBadge = Color(0xFF201C00),
)
