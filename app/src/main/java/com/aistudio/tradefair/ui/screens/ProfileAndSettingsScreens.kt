package com.aistudio.tradefair.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.width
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
import androidx.compose.material.icons.automirrored.filled.Logout
import androidx.compose.material.icons.filled.AccountBalance
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.BookmarkBorder
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.ChevronRight
import androidx.compose.material.icons.filled.Group
import androidx.compose.material.icons.filled.Language
import androidx.compose.material.icons.filled.LocationOn
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Shield
import androidx.compose.material.icons.filled.ShoppingBag
import androidx.compose.material.icons.filled.Storefront
import androidx.compose.material.icons.filled.SupportAgent
import androidx.compose.material.icons.filled.Verified
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.aistudio.tradefair.data.TradeFairConstants
import com.aistudio.tradefair.data.local.TeamMemberEntity
import com.aistudio.tradefair.data.local.UserPrefs
import com.aistudio.tradefair.ui.components.TradeFairHeader
import com.aistudio.tradefair.ui.components.emeraldHeroBackground
import com.aistudio.tradefair.ui.theme.BrandCitrusGold
import com.aistudio.tradefair.ui.theme.BrandEmeraldInk
import com.aistudio.tradefair.ui.theme.BrandOnCitrusGold
import com.aistudio.tradefair.ui.theme.MonoMetricStyle
import com.aistudio.tradefair.ui.theme.MonoPriceStyle
import com.aistudio.tradefair.ui.theme.ThemePreference
import com.aistudio.tradefair.ui.theme.TradeFairTheme
import com.aistudio.tradefair.util.SupportedLocales
import com.aistudio.tradefair.util.appStrings

@Composable
fun ProfileHubScreen(
    prefs: UserPrefs,
    savedCount: Int,
    ordersCount: Int,
    followingCount: Int,
    onBack: (() -> Unit)? = null,
    onWatchlist: () -> Unit,
    onOrders: () -> Unit,
    onDiscover: () -> Unit,
    onSettings: () -> Unit,
    onLanguage: () -> Unit,
    onAssistant: () -> Unit,
    onBusinessSetup: () -> Unit,
    onSwitchToBusiness: () -> Unit,
    onSetQuickUnlockPassword: (String) -> Unit,
    onLockAppNow: () -> Unit,
    onSignOut: () -> Unit,
    onOpenSecurityCenter: () -> Unit,
) {
    val languageName = SupportedLocales.firstOrNull { it.code == prefs.localeCode }?.name ?: "English"
    var showSignOutDialog by remember { mutableStateOf(false) }
    var showSetPasswordDialog by remember { mutableStateOf(false) }

    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.background),
        contentPadding = PaddingValues(bottom = 28.dp),
    ) {
        // Atmospheric Emerald Gradient Identity Stage + Overlapping Stat Strip
        item {
            Box(modifier = Modifier.fillMaxWidth()) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 42.dp)
                        .clip(RoundedCornerShape(bottomStart = 28.dp, bottomEnd = 28.dp))
                        .emeraldHeroBackground(showPavilionArt = true),
                ) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .windowInsetsPadding(WindowInsets.statusBars)
                            .padding(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 58.dp),
                        verticalArrangement = Arrangement.spacedBy(14.dp),
                    ) {
                        // Top bar inside hero
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(6.dp),
                            ) {
                                if (onBack != null) {
                                    IconButton(
                                        onClick = onBack,
                                        modifier = Modifier.testTag("profile_back_button"),
                                    ) {
                                        Box(
                                            modifier = Modifier
                                                .size(36.dp)
                                                .clip(CircleShape)
                                                .background(Color.White.copy(alpha = 0.16f)),
                                            contentAlignment = Alignment.Center,
                                        ) {
                                            Icon(
                                                imageVector = Icons.AutoMirrored.Filled.ArrowBack,
                                                contentDescription = "Back",
                                                tint = Color.White,
                                                modifier = Modifier.size(18.dp),
                                            )
                                        }
                                    }
                                }
                                Text(
                                    text = "My Profile",
                                    style = MaterialTheme.typography.titleLarge.copy(fontWeight = FontWeight.Bold),
                                    color = Color.White,
                                )
                            }
                            Surface(
                                shape = RoundedCornerShape(999.dp),
                                color = Color.White.copy(alpha = 0.16f),
                                onClick = onSettings,
                                modifier = Modifier.testTag("profile_top_settings"),
                            ) {
                                Row(
                                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 7.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                                ) {
                                    Icon(Icons.Filled.Settings, contentDescription = null, tint = Color.White, modifier = Modifier.size(16.dp))
                                    Text("Settings", style = MaterialTheme.typography.labelSmall, color = Color.White)
                                }
                            }
                        }

                        // Identity row
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(14.dp),
                        ) {
                            Box(
                                modifier = Modifier
                                    .size(66.dp)
                                    .clip(CircleShape)
                                    .background(Color.White)
                                    .border(2.5.dp, BrandCitrusGold, CircleShape),
                                contentAlignment = Alignment.Center,
                            ) {
                                Text(
                                    prefs.displayName.firstOrNull()?.uppercase() ?: "T",
                                    style = MaterialTheme.typography.headlineMedium.copy(fontWeight = FontWeight.ExtraBold),
                                    color = BrandEmeraldInk,
                                )
                            }
                            Column(
                                modifier = Modifier.weight(1f),
                                verticalArrangement = Arrangement.spacedBy(3.dp),
                            ) {
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                                ) {
                                    Text(
                                        prefs.displayName,
                                        style = MaterialTheme.typography.headlineSmall.copy(fontWeight = FontWeight.Bold),
                                        color = Color.White,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                    Icon(
                                        Icons.Filled.Verified,
                                        contentDescription = "Verified trader",
                                        tint = BrandCitrusGold,
                                        modifier = Modifier.size(18.dp),
                                    )
                                }
                                Text(
                                    prefs.email,
                                    style = MaterialTheme.typography.bodySmall,
                                    color = Color.White.copy(alpha = 0.84f),
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                                Surface(
                                    color = Color.White.copy(alpha = 0.16f),
                                    shape = RoundedCornerShape(999.dp),
                                ) {
                                    Row(
                                        modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(4.dp),
                                    ) {
                                        Icon(Icons.Filled.LocationOn, contentDescription = null, tint = BrandCitrusGold, modifier = Modifier.size(13.dp))
                                        Text(
                                            prefs.location,
                                            style = MaterialTheme.typography.labelSmall,
                                            color = Color.White,
                                        )
                                    }
                                }
                            }
                        }
                    }
                }

                // Overlapping 3-Stat Bento Strip (dark-mode safe)
                Row(
                    modifier = Modifier
                        .align(Alignment.BottomCenter)
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    ProfileStatCard("Saved", savedCount.toString(), Icons.Filled.BookmarkBorder, Modifier.weight(1f), onWatchlist)
                    ProfileStatCard("Following", followingCount.toString(), Icons.Filled.Group, Modifier.weight(1f), onDiscover)
                    ProfileStatCard("Orders", ordersCount.toString(), Icons.Filled.ShoppingBag, Modifier.weight(1f), onOrders)
                }
            }
        }

        // Featured Business Workspace Switcher Card
        item {
            Surface(
                shape = RoundedCornerShape(20.dp),
                color = MaterialTheme.colorScheme.surfaceContainerLow,
                border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(start = 16.dp, end = 16.dp, top = 20.dp),
            ) {
                Column {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .background(
                                Brush.horizontalGradient(
                                    listOf(
                                        MaterialTheme.colorScheme.primary.copy(alpha = 0.12f),
                                        BrandCitrusGold.copy(alpha = 0.10f),
                                    ),
                                ),
                            )
                            .padding(16.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        Box(
                            modifier = Modifier
                                .size(44.dp)
                                .clip(RoundedCornerShape(13.dp))
                                .background(MaterialTheme.colorScheme.primaryContainer),
                            contentAlignment = Alignment.Center,
                        ) {
                            Icon(
                                Icons.Filled.Storefront,
                                contentDescription = null,
                                tint = MaterialTheme.colorScheme.onPrimaryContainer,
                            )
                        }
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                "BUSINESS WORKSPACE",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.primary,
                            )
                            Text(
                                prefs.businessName,
                                style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                                color = MaterialTheme.colorScheme.onSurface,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                    }
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(14.dp),
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Button(
                            onClick = onSwitchToBusiness,
                            shape = RoundedCornerShape(12.dp),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = BrandCitrusGold,
                                contentColor = BrandOnCitrusGold,
                            ),
                            modifier = Modifier
                                .weight(1.15f)
                                .height(48.dp)
                                .testTag("profile_open_workspace"),
                        ) {
                            Text("Open workspace", fontWeight = FontWeight.Bold)
                        }
                        OutlinedButton(
                            onClick = onBusinessSetup,
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier
                                .weight(0.85f)
                                .height(48.dp),
                        ) {
                            Text("Edit shop")
                        }
                    }
                }
            }
        }

        // Grouped Account & Preferences
        item {
            Column(
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 20.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Text(
                    "Account & preferences",
                    style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                    color = MaterialTheme.colorScheme.onBackground,
                )
                Surface(
                    shape = RoundedCornerShape(16.dp),
                    color = MaterialTheme.colorScheme.surfaceContainerLow,
                    border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column {
                        ProfileGroupedRow(
                            title = "Account & Appearance",
                            subtitle = "Theme (${prefs.themePreference.label}) & voice",
                            icon = Icons.Filled.Settings,
                            onClick = onSettings,
                        )
                        HorizontalDivider(color = TradeFairTheme.extended.divider, modifier = Modifier.padding(start = 64.dp))
                        ProfileGroupedRow(
                            title = "App language",
                            subtitle = languageName,
                            icon = Icons.Filled.Language,
                            onClick = onLanguage,
                        )
                        HorizontalDivider(color = TradeFairTheme.extended.divider, modifier = Modifier.padding(start = 64.dp))
                        ProfileGroupedRow(
                            title = "TradeFair Assistant",
                            subtitle = "Voice queries & TTS playback",
                            icon = Icons.Filled.SupportAgent,
                            onClick = onAssistant,
                        )
                        HorizontalDivider(color = TradeFairTheme.extended.divider, modifier = Modifier.padding(start = 64.dp))
                        ProfileGroupedRow(
                            title = "Saved watchlist",
                            subtitle = "$savedCount tracked listings",
                            icon = Icons.Filled.BookmarkBorder,
                            onClick = onWatchlist,
                        )
                    }
                }
            }
        }

        // Security & Session (Quick Unlock + Sign Out)
        item {
            Column(
                modifier = Modifier.padding(horizontal = 16.dp).padding(bottom = 16.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Text(
                    "Security & session",
                    style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                    color = MaterialTheme.colorScheme.onBackground,
                )
                Surface(
                    shape = RoundedCornerShape(16.dp),
                    color = MaterialTheme.colorScheme.surfaceContainerLow,
                    border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column {
                        ProfileGroupedRow(
                            title = "Security & backend sync",
                            subtitle = "HMAC v2, PoW, PIN & active sessions",
                            icon = Icons.Filled.Shield,
                            onClick = onOpenSecurityCenter,
                            testTag = "profile_security_center_row",
                        )
                        HorizontalDivider(color = TradeFairTheme.extended.divider, modifier = Modifier.padding(start = 64.dp))
                        if (prefs.hasQuickUnlock) {
                            ProfileGroupedRow(
                                title = "Lock app now",
                                subtitle = "Show Quick Unlock password screen",
                                icon = Icons.Filled.Lock,
                                onClick = onLockAppNow,
                                testTag = "profile_lock_now_row",
                            )
                        } else {
                            ProfileGroupedRow(
                                title = "Set up Quick Unlock",
                                subtitle = "Protect your shop with an offline password",
                                icon = Icons.Filled.Shield,
                                onClick = { showSetPasswordDialog = true },
                                testTag = "profile_setup_unlock_row",
                            )
                        }
                        HorizontalDivider(color = TradeFairTheme.extended.divider, modifier = Modifier.padding(start = 64.dp))
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { showSignOutDialog = true }
                                .padding(horizontal = 14.dp, vertical = 13.dp)
                                .testTag("profile_sign_out_row"),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            Box(
                                modifier = Modifier
                                    .size(38.dp)
                                    .clip(RoundedCornerShape(11.dp))
                                    .background(MaterialTheme.colorScheme.errorContainer.copy(alpha = 0.7f)),
                                contentAlignment = Alignment.Center,
                            ) {
                                Icon(
                                    imageVector = Icons.AutoMirrored.Filled.Logout,
                                    contentDescription = null,
                                    tint = MaterialTheme.colorScheme.error,
                                    modifier = Modifier.size(20.dp),
                                )
                            }
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    "Sign out",
                                    style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.SemiBold),
                                    color = MaterialTheme.colorScheme.error,
                                )
                                Text(
                                    if (prefs.isSignedIn) "Clears Quick Unlock · keeps shop records"
                                    else "Return to sign-in screen",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                        }
                    }
                }
            }
        }
    }

    if (showSetPasswordDialog) {
        SetQuickUnlockPasswordDialog(
            isUpdate = prefs.hasQuickUnlock,
            onDismiss = { showSetPasswordDialog = false },
            onSave = { pw ->
                showSetPasswordDialog = false
                onSetQuickUnlockPassword(pw)
            },
        )
    }

    if (showSignOutDialog) {
        SignOutConfirmDialog(
            onDismiss = { showSignOutDialog = false },
            onConfirm = {
                showSignOutDialog = false
                onSignOut()
            },
        )
    }
}

@Composable
private fun ProfileStatCard(
    label: String,
    value: String,
    icon: ImageVector,
    modifier: Modifier,
    onClick: () -> Unit,
) {
    Surface(
        onClick = onClick,
        shape = RoundedCornerShape(16.dp),
        color = MaterialTheme.colorScheme.surfaceContainerLowest,
        shadowElevation = 5.dp,
        border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
        modifier = modifier,
    ) {
        Column(
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(3.dp),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    value,
                    style = MonoMetricStyle.copy(fontWeight = FontWeight.Bold),
                    color = MaterialTheme.colorScheme.primary,
                )
                Icon(
                    icon,
                    contentDescription = label,
                    tint = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.size(18.dp),
                )
            }
            Text(
                label,
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
private fun ProfileGroupedRow(
    title: String,
    subtitle: String,
    icon: ImageVector,
    onClick: () -> Unit,
    testTag: String? = null,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .then(if (testTag != null) Modifier.testTag(testTag) else Modifier)
            .clickable(onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 13.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Box(
            modifier = Modifier
                .size(38.dp)
                .clip(RoundedCornerShape(11.dp))
                .background(MaterialTheme.colorScheme.primary.copy(alpha = 0.11f)),
            contentAlignment = Alignment.Center,
        ) {
            Icon(icon, contentDescription = null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(20.dp))
        }
        Column(modifier = Modifier.weight(1f)) {
            Text(
                title,
                style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.SemiBold),
                color = MaterialTheme.colorScheme.onSurface,
            )
            Text(
                subtitle,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Icon(Icons.Filled.ChevronRight, contentDescription = null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun ProfileRow(title: String, subtitle: String, icon: ImageVector, onClick: () -> Unit) {
    Surface(
        onClick = onClick,
        shape = RoundedCornerShape(12.dp),
        color = TradeFairTheme.extended.subtle,
        border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 14.dp, vertical = 14.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Icon(icon, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
            Column(modifier = Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.titleSmall)
                Text(subtitle, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Icon(Icons.Filled.ChevronRight, contentDescription = null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
fun SettingsScreen(
    prefs: UserPrefs,
    onBack: () -> Unit,
    onSelectTheme: (ThemePreference) -> Unit,
    onToggleVoiceTts: (Boolean) -> Unit,
    onOpenLanguage: () -> Unit,
    onOpenPayout: () -> Unit,
    onOpenTeam: () -> Unit,
    onOpenBusinessSetup: () -> Unit,
    onSetQuickUnlockPassword: (String) -> Unit,
    onLockAppNow: () -> Unit,
    onSignOut: () -> Unit,
    onOpenSecurityCenter: () -> Unit,
) {
    var showSetPasswordDialog by remember { mutableStateOf(false) }
    var showSignOutDialog by remember { mutableStateOf(false) }

    Column(modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        TradeFairHeader(title = "Settings", subtitle = "Appearance, security & account", onBack = onBack)
        Column(
            modifier = Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Text("Appearance", style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold))
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                ThemePreference.entries.forEach { option ->
                    val selected = prefs.themePreference == option
                    FilterChip(
                        selected = selected,
                        onClick = { onSelectTheme(option) },
                        label = { Text(option.label) },
                        colors = FilterChipDefaults.filterChipColors(
                            selectedContainerColor = MaterialTheme.colorScheme.primary,
                            selectedLabelColor = MaterialTheme.colorScheme.onPrimary,
                        ),
                        modifier = Modifier.weight(1f).testTag("theme_chip_${option.storageKey}"),
                    )
                }
            }

            Surface(
                shape = RoundedCornerShape(16.dp),
                color = MaterialTheme.colorScheme.surfaceContainerLow,
                border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column {
                    Row(
                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text("Assistant voice read-aloud", style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.SemiBold))
                            Text("Speak answers with device Text-to-Speech", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        Switch(checked = prefs.voiceReadAloud, onCheckedChange = onToggleVoiceTts)
                    }
                    HorizontalDivider(color = TradeFairTheme.extended.divider)
                    ProfileGroupedRow("App language", SupportedLocales.firstOrNull { it.code == prefs.localeCode }?.name ?: "English", Icons.Filled.Language, onOpenLanguage)
                    HorizontalDivider(color = TradeFairTheme.extended.divider)
                    ProfileGroupedRow("Shop profile & location", prefs.businessName, Icons.Filled.Storefront, onOpenBusinessSetup)
                    HorizontalDivider(color = TradeFairTheme.extended.divider)
                    ProfileGroupedRow("Payout bank account", "${prefs.payoutBankName} · ${prefs.payoutAccountNumber}", Icons.Filled.AccountBalance, onOpenPayout)
                    HorizontalDivider(color = TradeFairTheme.extended.divider)
                    ProfileGroupedRow("Team access & invite codes", "Manage shop staff", Icons.Filled.Group, onOpenTeam)
                }
            }

            Text("Security & session", style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold))
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = MaterialTheme.colorScheme.surfaceContainerLow,
                border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column {
                    ProfileGroupedRow(
                        title = "Backend & Security Center",
                        subtitle = "Server URL, HMAC v2, PoW, PIN & sessions",
                        icon = Icons.Filled.Shield,
                        onClick = onOpenSecurityCenter,
                    )
                    HorizontalDivider(color = TradeFairTheme.extended.divider)
                    ProfileGroupedRow(
                        title = if (prefs.hasQuickUnlock) "Change Quick Unlock password" else "Set up Quick Unlock password",
                        subtitle = if (prefs.hasQuickUnlock) "Enabled · 20-day return window" else "Offline password lock for this device",
                        icon = Icons.Filled.Shield,
                        onClick = { showSetPasswordDialog = true },
                    )
                    if (prefs.hasQuickUnlock) {
                        HorizontalDivider(color = TradeFairTheme.extended.divider)
                        ProfileGroupedRow(
                            title = "Lock app now",
                            subtitle = "Open Quick Unlock password screen immediately",
                            icon = Icons.Filled.Lock,
                            onClick = onLockAppNow,
                        )
                    }
                }
            }

            OutlinedButton(
                onClick = { showSignOutDialog = true },
                shape = RoundedCornerShape(14.dp),
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.error.copy(alpha = 0.55f)),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(50.dp)
                    .testTag("settings_sign_out_button"),
            ) {
                Icon(Icons.AutoMirrored.Filled.Logout, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(Modifier.size(8.dp))
                Text("Sign out", fontWeight = FontWeight.SemiBold)
            }
            Spacer(Modifier.windowInsetsPadding(WindowInsets.navigationBars))
        }
    }

    if (showSetPasswordDialog) {
        SetQuickUnlockPasswordDialog(
            isUpdate = prefs.hasQuickUnlock,
            onDismiss = { showSetPasswordDialog = false },
            onSave = { pw ->
                showSetPasswordDialog = false
                onSetQuickUnlockPassword(pw)
            },
        )
    }

    if (showSignOutDialog) {
        SignOutConfirmDialog(
            onDismiss = { showSignOutDialog = false },
            onConfirm = {
                showSignOutDialog = false
                onSignOut()
            },
        )
    }
}

@Composable
private fun SetQuickUnlockPasswordDialog(
    isUpdate: Boolean,
    onDismiss: () -> Unit,
    onSave: (String) -> Unit,
) {
    var password by remember { mutableStateOf("") }
    var confirm by remember { mutableStateOf("") }
    var revealed by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (isUpdate) "Change Quick Unlock password" else "Set Quick Unlock password") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(
                    "Stored only as a salted PBKDF2-SHA256 hash on this device. Works offline with 5-try lockout protection.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                OutlinedTextField(
                    value = password,
                    onValueChange = {
                        password = it
                        error = null
                    },
                    label = { Text("New password") },
                    singleLine = true,
                    visualTransformation = if (revealed) VisualTransformation.None else PasswordVisualTransformation(),
                    trailingIcon = {
                        IconButton(onClick = { revealed = !revealed }) {
                            Icon(
                                if (revealed) Icons.Filled.VisibilityOff else Icons.Filled.Visibility,
                                contentDescription = if (revealed) "Hide password" else "Show password",
                            )
                        }
                    },
                    modifier = Modifier.fillMaxWidth().testTag("quick_unlock_new_password"),
                )
                OutlinedTextField(
                    value = confirm,
                    onValueChange = {
                        confirm = it
                        error = null
                    },
                    label = { Text("Confirm password") },
                    singleLine = true,
                    isError = error != null,
                    supportingText = if (error != null) {
                        { Text(error ?: "") }
                    } else null,
                    visualTransformation = if (revealed) VisualTransformation.None else PasswordVisualTransformation(),
                    modifier = Modifier.fillMaxWidth().testTag("quick_unlock_confirm_password"),
                )
            }
        },
        confirmButton = {
            Button(
                onClick = {
                    when {
                        password.length < 4 -> error = "Use at least 4 characters."
                        password != confirm -> error = "Passwords do not match."
                        else -> onSave(password)
                    }
                },
                colors = ButtonDefaults.buttonColors(
                    containerColor = BrandCitrusGold,
                    contentColor = BrandOnCitrusGold,
                ),
                modifier = Modifier.testTag("quick_unlock_save_button"),
            ) {
                Text("Save password", fontWeight = FontWeight.Bold)
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Cancel") }
        },
    )
}

@Composable
private fun SignOutConfirmDialog(
    onDismiss: () -> Unit,
    onConfirm: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Sign out of TradeFair?") },
        text = {
            Text(
                "This clears your Quick Unlock password from this device and returns you to the sign-in screen. " +
                    "Your local sales, stock, and customer debt records remain safely saved.",
            )
        },
        confirmButton = {
            Button(
                onClick = onConfirm,
                colors = ButtonDefaults.buttonColors(
                    containerColor = MaterialTheme.colorScheme.error,
                    contentColor = MaterialTheme.colorScheme.onError,
                ),
                modifier = Modifier.testTag("confirm_sign_out_button"),
            ) {
                Text("Sign out")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("Cancel") }
        },
    )
}

@Composable
fun LanguageSettingsScreen(
    currentLocale: String,
    onBack: () -> Unit,
    onSelectLocale: (String) -> Unit,
) {
    val s = appStrings()
    Column(modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        TradeFairHeader(title = s.languageSettings, onBack = onBack)
        LazyColumn(
            modifier = Modifier.weight(1f),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            item {
                Text(s.chooseLanguage, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.height(4.dp))
            }
            items(SupportedLocales, key = { it.code }) { item ->
                val selected = currentLocale == item.code
                Surface(
                    onClick = { onSelectLocale(item.code) },
                    shape = RoundedCornerShape(14.dp),
                    color = if (selected) MaterialTheme.colorScheme.secondaryContainer else MaterialTheme.colorScheme.surfaceContainerLowest,
                    border = BorderStroke(
                        if (selected) 1.5.dp else 1.dp,
                        if (selected) MaterialTheme.colorScheme.primary else TradeFairTheme.extended.divider,
                    ),
                    shadowElevation = if (selected) 2.dp else 0.dp,
                    modifier = Modifier.fillMaxWidth().testTag("locale_${item.code}"),
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 14.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            item.name,
                            style = MaterialTheme.typography.titleSmall.copy(
                                fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
                            ),
                            color = if (selected) MaterialTheme.colorScheme.onSecondaryContainer else MaterialTheme.colorScheme.onSurface,
                            modifier = Modifier.weight(1f),
                        )
                        if (selected) {
                            Icon(Icons.Filled.CheckCircle, contentDescription = "Selected", tint = MaterialTheme.colorScheme.primary)
                        }
                    }
                }
            }
            item {
                Spacer(Modifier.height(4.dp))
                Text(s.languageSaved, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.windowInsetsPadding(WindowInsets.navigationBars))
            }
        }
    }
}

@Composable
fun PayoutAccountScreen(
    prefs: UserPrefs,
    onBack: () -> Unit,
    onSave: (bank: String, accountNumber: String, accountName: String) -> Unit,
) {
    var bank by remember { mutableStateOf(prefs.payoutBankName) }
    var accountNumber by remember { mutableStateOf(prefs.payoutAccountNumber) }
    var accountName by remember { mutableStateOf(prefs.payoutAccountName) }

    Column(modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        TradeFairHeader(title = "Payout Account", subtitle = "Settlement preferences (local)", onBack = onBack)
        Column(
            modifier = Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Surface(
                shape = RoundedCornerShape(14.dp),
                color = TradeFairTheme.extended.warningContainer,
                border = BorderStroke(1.dp, TradeFairTheme.extended.warning.copy(alpha = 0.25f)),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(
                    "Note: Payment gateway verification (Paystack / OPay) is stubbed locally for safety. Account details are stored only on this device.",
                    style = MaterialTheme.typography.bodySmall,
                    color = TradeFairTheme.extended.onWarningContainer,
                    modifier = Modifier.padding(14.dp),
                )
            }
            Surface(
                shape = RoundedCornerShape(18.dp),
                color = MaterialTheme.colorScheme.surfaceContainerLowest,
                border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                shadowElevation = 1.dp,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    OutlinedTextField(
                        value = bank,
                        onValueChange = { bank = it },
                        label = { Text("Bank name") },
                        singleLine = true,
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        TradeFairConstants.nigerianBanks.take(4).forEach { b ->
                            FilterChip(
                                selected = bank == b,
                                onClick = { bank = b },
                                label = { Text(b.substringBefore(" ")) },
                                colors = FilterChipDefaults.filterChipColors(
                                    selectedContainerColor = MaterialTheme.colorScheme.primary,
                                    selectedLabelColor = MaterialTheme.colorScheme.onPrimary,
                                ),
                            )
                        }
                    }
                    OutlinedTextField(
                        value = accountNumber,
                        onValueChange = { accountNumber = it.filter(Char::isDigit).take(10) },
                        label = { Text("10-digit NUBAN account number") },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        singleLine = true,
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = accountName,
                        onValueChange = { accountName = it },
                        label = { Text("Account holder name") },
                        singleLine = true,
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
            Button(
                onClick = { onSave(bank.trim(), accountNumber.trim(), accountName.trim()) },
                shape = RoundedCornerShape(14.dp),
                colors = ButtonDefaults.buttonColors(containerColor = BrandCitrusGold, contentColor = BrandOnCitrusGold),
                modifier = Modifier.fillMaxWidth().height(52.dp),
            ) { Text("Save payout details", fontWeight = FontWeight.Bold) }
            Spacer(Modifier.windowInsetsPadding(WindowInsets.navigationBars))
        }
    }
}

@Composable
fun TeamAccessScreen(
    members: List<TeamMemberEntity>,
    onBack: () -> Unit,
    onInvite: (name: String, role: String, phone: String) -> Unit,
) {
    var showInvite by remember { mutableStateOf(false) }

    Column(modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        TradeFairHeader(title = "Team Access & Staff", subtitle = "${members.size} members", onBack = onBack)
        LazyColumn(
            modifier = Modifier.weight(1f),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            item {
                Button(
                    onClick = { showInvite = true },
                    shape = RoundedCornerShape(14.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = BrandCitrusGold, contentColor = BrandOnCitrusGold),
                    modifier = Modifier.fillMaxWidth().height(50.dp),
                ) {
                    Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Generate staff invite code", fontWeight = FontWeight.Bold)
                }
            }
            items(members, key = { it.id }) { m ->
                Surface(
                    shape = RoundedCornerShape(16.dp),
                    color = MaterialTheme.colorScheme.surfaceContainerLowest,
                    border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                    shadowElevation = 1.dp,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Row(
                        modifier = Modifier.padding(14.dp),
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Box(
                            modifier = Modifier
                                .size(42.dp)
                                .clip(CircleShape)
                                .background(MaterialTheme.colorScheme.primaryContainer),
                            contentAlignment = Alignment.Center,
                        ) {
                            Text(
                                m.name.firstOrNull()?.uppercase() ?: "S",
                                style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                                color = MaterialTheme.colorScheme.onPrimaryContainer,
                            )
                        }
                        Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            Text(m.name, style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.Bold))
                            Text("${m.role} · ${m.phone}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            Surface(
                                shape = RoundedCornerShape(6.dp),
                                color = MaterialTheme.colorScheme.secondaryContainer,
                            ) {
                                Text(
                                    "Code: ${m.inviteCode}",
                                    style = MonoPriceStyle.copy(fontWeight = FontWeight.SemiBold),
                                    color = MaterialTheme.colorScheme.onSecondaryContainer,
                                    modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp),
                                )
                            }
                        }
                        Surface(
                            shape = RoundedCornerShape(8.dp),
                            color = if (m.status == "Active") MaterialTheme.colorScheme.secondaryContainer else TradeFairTheme.extended.warningContainer,
                        ) {
                            Text(
                                m.status,
                                style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.SemiBold),
                                color = if (m.status == "Active") MaterialTheme.colorScheme.onSecondaryContainer else TradeFairTheme.extended.onWarningContainer,
                                modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp),
                            )
                        }
                    }
                }
            }
            item {
                Spacer(Modifier.windowInsetsPadding(WindowInsets.navigationBars))
            }
        }
    }

    if (showInvite) {
        var name by remember { mutableStateOf("") }
        var role by remember { mutableStateOf("Sales Cashier") }
        var phone by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { showInvite = false },
            title = { Text("Invite staff member") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("Staff name") }, singleLine = true)
                    OutlinedTextField(value = role, onValueChange = { role = it }, label = { Text("Role (e.g. Sales Cashier)") }, singleLine = true)
                    OutlinedTextField(value = phone, onValueChange = { phone = it }, label = { Text("Phone number") }, singleLine = true)
                }
            },
            confirmButton = {
                Button(onClick = {
                    if (name.isNotBlank()) {
                        onInvite(name, role, phone)
                        showInvite = false
                    }
                }) { Text("Create code") }
            },
            dismissButton = { TextButton(onClick = { showInvite = false }) { Text("Cancel") } },
        )
    }
}
