package com.aistudio.tradefair.ui.screens

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.animation.fadeIn
import androidx.compose.animation.slideInVertically
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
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
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.automirrored.filled.ReceiptLong
import androidx.compose.material.icons.filled.AccountBalance
import androidx.compose.material.icons.filled.AccountBalanceWallet
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Calculate
import androidx.compose.material.icons.filled.ChevronRight
import androidx.compose.material.icons.filled.Explore
import androidx.compose.material.icons.filled.Group
import androidx.compose.material.icons.filled.Insights
import androidx.compose.material.icons.filled.Inventory2
import androidx.compose.material.icons.filled.Language
import androidx.compose.material.icons.filled.Lightbulb
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Sell
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.ShoppingBag
import androidx.compose.material.icons.filled.SupportAgent
import androidx.compose.material.icons.filled.SwapHoriz
import androidx.compose.material.icons.filled.TrendingUp
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.minimumInteractiveComponentSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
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
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.aistudio.tradefair.data.local.CustomerDebtEntity
import com.aistudio.tradefair.data.local.NotificationEntity
import com.aistudio.tradefair.data.local.ProductEntity
import com.aistudio.tradefair.data.local.SaleEntity
import com.aistudio.tradefair.ui.components.emeraldHeroBackground
import com.aistudio.tradefair.ui.theme.BrandCitrusGold
import com.aistudio.tradefair.ui.theme.BrandEmeraldDeep
import com.aistudio.tradefair.ui.theme.BrandEmeraldInk
import com.aistudio.tradefair.ui.theme.BrandHeroSparkStart
import com.aistudio.tradefair.ui.theme.BrandOnCitrusGold
import com.aistudio.tradefair.ui.theme.BrandPulseGreen
import com.aistudio.tradefair.ui.theme.MonoMetricStyle
import com.aistudio.tradefair.ui.theme.TradeFairTheme
import com.aistudio.tradefair.util.Format
import com.aistudio.tradefair.util.appStrings

private data class DashboardShortcut(
    val label: String,
    val icon: ImageVector,
    val tag: String,
    val badge: String? = null,
    val badgeIsWarning: Boolean = false,
    val onClick: () -> Unit,
)

private data class ToolEntry(
    val title: String,
    val subtitle: String,
    val icon: ImageVector,
    val tag: String,
    val onClick: () -> Unit,
)

@Composable
fun BusinessDashboardScreen(
    businessName: String,
    displayName: String = "Trader",
    sales: List<SaleEntity>,
    products: List<ProductEntity>,
    debts: List<CustomerDebtEntity>,
    notifications: List<NotificationEntity>,
    onRecordSale: () -> Unit,
    onInventory: () -> Unit,
    onOrders: () -> Unit,
    onMarketplace: () -> Unit,
    onDebtLedger: () -> Unit,
    onInsights: () -> Unit,
    onCalculator: () -> Unit,
    onMyListings: () -> Unit,
    onPayoutAccount: () -> Unit,
    onTeamAccess: () -> Unit,
    onAssistant: () -> Unit,
    onLanguage: () -> Unit,
    onSettings: () -> Unit,
    onNotifications: () -> Unit,
    onOpenProfile: () -> Unit,
    onSwitchToBuyer: () -> Unit,
) {
    val s = appStrings()
    val todayKey = remember { Format.dayKey(System.currentTimeMillis()) }
    val todaySales = remember(sales, todayKey) { sales.filter { Format.dayKey(it.createdAt) == todayKey } }
    val todayRevenue = remember(todaySales) { todaySales.sumOf { it.totalMinor } }
    val lowStockCount = remember(products) { products.count { it.isLowStock } }
    val debtsTotal = remember(debts) { debts.sumOf { it.outstandingMinor } }
    val openDebtsCount = remember(debts) { debts.count { it.outstandingMinor > 0L } }
    val unreadCount = remember(notifications) { notifications.count { !it.isRead } }

    // 7-day trend series for the hero sparkline
    val sparklineValues = remember(sales) {
        val now = System.currentTimeMillis()
        val dayMs = 86_400_000L
        (6 downTo 0).map { daysAgo ->
            val key = Format.dayKey(now - daysAgo * dayMs)
            sales.filter { Format.dayKey(it.createdAt) == key }.sumOf { it.totalMinor }.toFloat()
        }
    }

    var entered by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { entered = true }

    val shortcuts = listOf(
        DashboardShortcut(s.recordSale, Icons.AutoMirrored.Filled.ReceiptLong, "shortcut_sale", onClick = onRecordSale),
        DashboardShortcut(
            label = s.inventory,
            icon = Icons.Filled.Inventory2,
            tag = "shortcut_inventory",
            badge = if (lowStockCount > 0) "$lowStockCount" else null,
            badgeIsWarning = true,
            onClick = onInventory,
        ),
        DashboardShortcut(s.orders, Icons.Filled.ShoppingBag, "shortcut_orders", onClick = onOrders),
        DashboardShortcut(
            label = s.debtLedger,
            icon = Icons.Filled.AccountBalanceWallet,
            tag = "shortcut_debts",
            badge = if (openDebtsCount > 0) "$openDebtsCount" else null,
            onClick = onDebtLedger,
        ),
        DashboardShortcut(s.insights, Icons.Filled.Insights, "shortcut_insights", onClick = onInsights),
        DashboardShortcut(s.calculator, Icons.Filled.Calculate, "shortcut_calculator", onClick = onCalculator),
    )

    val growTools = listOf(
        ToolEntry("Sell on marketplace", "Publish wholesale listings & tiers", Icons.Filled.Sell, "tool_listings", onMyListings),
        ToolEntry("Browse marketplace", "Source stock from verified hubs", Icons.Filled.Explore, "tool_market", onMarketplace),
        ToolEntry("Get paid online", "Manage payout bank & transfers", Icons.Filled.AccountBalance, "tool_payout", onPayoutAccount),
        ToolEntry("Team access & codes", "Invite cashiers & staff roles", Icons.Filled.Group, "tool_team", onTeamAccess),
    )

    val workspaceTools = listOf(
        ToolEntry(s.assistantTitle, "Ask questions about your live ledger", Icons.Filled.SupportAgent, "tool_ai", onAssistant),
        ToolEntry(s.languageSettings, "Switch app display language", Icons.Filled.Language, "tool_language", onLanguage),
        ToolEntry("Business settings", "Theme, voice & shop details", Icons.Filled.Settings, "tool_settings", onSettings),
    )

    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.background),
        contentPadding = PaddingValues(bottom = 28.dp),
    ) {
        // Atmospheric Emerald Hero Stage + Overlapping Bento KPI Strip
        item {
            Box(modifier = Modifier.fillMaxWidth()) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 44.dp)
                        .clip(RoundedCornerShape(bottomStart = 28.dp, bottomEnd = 28.dp))
                        .emeraldHeroBackground(showPavilionArt = true, showDiagonalAccent = true),
                ) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .windowInsetsPadding(WindowInsets.statusBars)
                            .padding(start = 16.dp, end = 12.dp, top = 12.dp, bottom = 60.dp),
                        verticalArrangement = Arrangement.spacedBy(18.dp),
                    ) {
                        // Top Header Bar with Instant Notifications & Profile Avatar Shortcut
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            // Shop monogram badge
                            Box(
                                modifier = Modifier
                                    .size(40.dp)
                                    .clip(RoundedCornerShape(12.dp))
                                    .background(Color.White.copy(alpha = 0.14f))
                                    .border(1.dp, Color.White.copy(alpha = 0.24f), RoundedCornerShape(12.dp)),
                                contentAlignment = Alignment.Center,
                            ) {
                                Text(
                                    text = businessName.firstOrNull()?.uppercase() ?: "T",
                                    style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                                    color = BrandCitrusGold,
                                )
                            }
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    text = businessName,
                                    style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                                    color = Color.White,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                                ) {
                                    Box(
                                        modifier = Modifier
                                            .size(6.dp)
                                            .clip(CircleShape)
                                            .background(BrandPulseGreen),
                                    )
                                    Text(
                                        text = "Business · NGN · Offline-ready",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = Color.White.copy(alpha = 0.80f),
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                }
                            }

                            // Notifications icon button (48dp touch target)
                            IconButton(
                                onClick = onNotifications,
                                modifier = Modifier.testTag("header_notifications_button"),
                            ) {
                                Box(contentAlignment = Alignment.Center) {
                                    Box(
                                        modifier = Modifier
                                            .size(38.dp)
                                            .clip(CircleShape)
                                            .background(Color.White.copy(alpha = 0.14f)),
                                        contentAlignment = Alignment.Center,
                                    ) {
                                        Icon(
                                            imageVector = Icons.Filled.Notifications,
                                            contentDescription = "Notifications",
                                            tint = Color.White,
                                            modifier = Modifier.size(20.dp),
                                        )
                                    }
                                    if (unreadCount > 0) {
                                        Box(
                                            modifier = Modifier
                                                .align(Alignment.TopEnd)
                                                .size(10.dp)
                                                .clip(CircleShape)
                                                .background(BrandCitrusGold)
                                                .border(1.5.dp, BrandEmeraldDeep, CircleShape),
                                        )
                                    }
                                }
                            }

                            // Instant Profile Avatar Shortcut (no scrolling required!)
                            Box(
                                modifier = Modifier
                                    .minimumInteractiveComponentSize()
                                    .clip(CircleShape)
                                    .clickable(
                                        role = Role.Button,
                                        onClickLabel = "Open profile",
                                        onClick = onOpenProfile,
                                    )
                                    .padding(4.dp)
                                    .testTag("header_profile_button"),
                                contentAlignment = Alignment.Center,
                            ) {
                                Box(
                                    modifier = Modifier
                                        .size(38.dp)
                                        .clip(CircleShape)
                                        .background(Color.White)
                                        .border(2.dp, BrandCitrusGold, CircleShape),
                                    contentAlignment = Alignment.Center,
                                ) {
                                    val initial = displayName.firstOrNull()?.uppercase()
                                    if (initial != null) {
                                        Text(
                                            text = initial,
                                            style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.ExtraBold),
                                            color = BrandEmeraldInk,
                                        )
                                    } else {
                                        Icon(
                                            imageVector = Icons.Filled.Person,
                                            contentDescription = "Profile",
                                            tint = BrandEmeraldInk,
                                            modifier = Modifier.size(20.dp),
                                        )
                                    }
                                }
                            }
                        }

                        // Revenue Spotlight Row with Sparkline + Citrus Gold Primary CTA
                        AnimatedVisibility(
                            visible = entered,
                            enter = fadeIn(spring(stiffness = Spring.StiffnessMediumLow)) +
                                slideInVertically(spring(dampingRatio = 0.78f, stiffness = Spring.StiffnessMediumLow)) { 18 },
                        ) {
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(end = 4.dp),
                                verticalAlignment = Alignment.Bottom,
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Column(
                                    modifier = Modifier
                                        .weight(1f)
                                        .clickable(onClick = onInsights),
                                    verticalArrangement = Arrangement.spacedBy(4.dp),
                                ) {
                                    Row(
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                                    ) {
                                        Text(
                                            text = "REVENUE TODAY",
                                            style = MaterialTheme.typography.labelSmall.copy(letterSpacing = 1.sp),
                                            color = Color.White.copy(alpha = 0.76f),
                                        )
                                        Surface(
                                            shape = RoundedCornerShape(6.dp),
                                            color = Color.White.copy(alpha = 0.16f),
                                        ) {
                                            Row(
                                                modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp),
                                                verticalAlignment = Alignment.CenterVertically,
                                                horizontalArrangement = Arrangement.spacedBy(2.dp),
                                            ) {
                                                Icon(
                                                    imageVector = Icons.Filled.TrendingUp,
                                                    contentDescription = null,
                                                    tint = BrandCitrusGold,
                                                    modifier = Modifier.size(12.dp),
                                                )
                                                Text(
                                                    text = "7d",
                                                    style = MaterialTheme.typography.labelSmall.copy(fontSize = 10.sp),
                                                    color = BrandCitrusGold,
                                                )
                                            }
                                        }
                                    }
                                    Text(
                                        text = Format.nairaMinor(todayRevenue),
                                        style = MaterialTheme.typography.displaySmall.copy(
                                            fontWeight = FontWeight.Bold,
                                            fontFeatureSettings = "tnum",
                                        ),
                                        color = Color.White,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                    // Crisp 7-day sparkline
                                    HeroSparkline(
                                        values = sparklineValues,
                                        modifier = Modifier
                                            .fillMaxWidth(0.72f)
                                            .height(26.dp)
                                            .padding(top = 4.dp),
                                    )
                                }

                                Surface(
                                    onClick = onRecordSale,
                                    shape = RoundedCornerShape(14.dp),
                                    color = BrandCitrusGold,
                                    shadowElevation = 6.dp,
                                    modifier = Modifier.testTag("hero_record_sale"),
                                ) {
                                    Row(
                                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 13.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(5.dp),
                                    ) {
                                        Icon(
                                            imageVector = Icons.Filled.Add,
                                            contentDescription = null,
                                            tint = BrandOnCitrusGold,
                                            modifier = Modifier.size(18.dp),
                                        )
                                        Text(
                                            text = s.recordSale,
                                            style = MaterialTheme.typography.labelLarge.copy(fontWeight = FontWeight.Bold),
                                            color = BrandOnCitrusGold,
                                        )
                                    }
                                }
                            }
                        }
                    }
                }

                // Overlapping Floating 3-Tile Bento KPI Strip
                Row(
                    modifier = Modifier
                        .align(Alignment.BottomCenter)
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    FloatingKpiTile(
                        label = "Sales",
                        value = todaySales.size.toString(),
                        accent = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.weight(1f),
                        onClick = onRecordSale,
                    )
                    FloatingKpiTile(
                        label = "Low stock",
                        value = lowStockCount.toString(),
                        accent = if (lowStockCount > 0) TradeFairTheme.extended.warning else MaterialTheme.colorScheme.primary,
                        isWarning = lowStockCount > 0,
                        modifier = Modifier.weight(1f),
                        onClick = onInventory,
                    )
                    FloatingKpiTile(
                        label = "Debts due",
                        value = Format.nairaMinor(debtsTotal),
                        accent = MaterialTheme.colorScheme.tertiary,
                        modifier = Modifier.weight(1.25f),
                        onClick = onDebtLedger,
                    )
                }
            }
        }

        // Low stock warning ribbon
        if (lowStockCount > 0) {
            item {
                Surface(
                    onClick = onInventory,
                    shape = RoundedCornerShape(14.dp),
                    color = TradeFairTheme.extended.warningContainer,
                    border = BorderStroke(1.dp, TradeFairTheme.extended.warning.copy(alpha = 0.25f)),
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(start = 16.dp, end = 16.dp, top = 16.dp)
                        .testTag("low_stock_banner"),
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Box(
                            modifier = Modifier
                                .size(34.dp)
                                .clip(RoundedCornerShape(10.dp))
                                .background(TradeFairTheme.extended.warning.copy(alpha = 0.16f)),
                            contentAlignment = Alignment.Center,
                        ) {
                            Icon(
                                Icons.Filled.Warning,
                                contentDescription = null,
                                tint = TradeFairTheme.extended.warning,
                                modifier = Modifier.size(18.dp),
                            )
                        }
                        Text(
                            text = "$lowStockCount ${s.lowStockAlert}",
                            style = MaterialTheme.typography.labelLarge,
                            color = TradeFairTheme.extended.onWarningContainer,
                            modifier = Modifier.weight(1f),
                        )
                        Icon(
                            Icons.AutoMirrored.Filled.ArrowForward,
                            contentDescription = "View stock",
                            tint = TradeFairTheme.extended.onWarningContainer,
                            modifier = Modifier.size(18.dp),
                        )
                    }
                }
            }
        }

        // Core Shortcuts 3×2 Command Grid
        item {
            Column(
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 18.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = s.shortcuts,
                        style = MaterialTheme.typography.titleLarge.copy(fontWeight = FontWeight.Bold),
                        color = MaterialTheme.colorScheme.onBackground,
                    )
                    Text(
                        text = "Quick actions",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                shortcuts.chunked(3).forEach { row ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        row.forEach { sc ->
                            Surface(
                                onClick = sc.onClick,
                                shape = RoundedCornerShape(16.dp),
                                color = MaterialTheme.colorScheme.surfaceContainerLow,
                                border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                                modifier = Modifier
                                    .weight(1f)
                                    .height(92.dp)
                                    .testTag(sc.tag),
                            ) {
                                Box(modifier = Modifier.fillMaxSize()) {
                                    if (sc.badge != null) {
                                        Surface(
                                            shape = CircleShape,
                                            color = if (sc.badgeIsWarning) TradeFairTheme.extended.warning
                                            else MaterialTheme.colorScheme.primary,
                                            modifier = Modifier
                                                .align(Alignment.TopEnd)
                                                .padding(7.dp),
                                        ) {
                                            Text(
                                                text = sc.badge,
                                                style = MaterialTheme.typography.labelSmall.copy(fontSize = 10.sp, fontWeight = FontWeight.Bold),
                                                color = if (sc.badgeIsWarning) TradeFairTheme.extended.onWarning
                                                else MaterialTheme.colorScheme.onPrimary,
                                                modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp),
                                            )
                                        }
                                    }
                                    Column(
                                        modifier = Modifier
                                            .fillMaxSize()
                                            .padding(horizontal = 8.dp, vertical = 10.dp),
                                        horizontalAlignment = Alignment.CenterHorizontally,
                                        verticalArrangement = Arrangement.Center,
                                    ) {
                                        Box(
                                            modifier = Modifier
                                                .size(38.dp)
                                                .clip(RoundedCornerShape(12.dp))
                                                .background(MaterialTheme.colorScheme.primary.copy(alpha = 0.12f)),
                                            contentAlignment = Alignment.Center,
                                        ) {
                                            Icon(
                                                sc.icon,
                                                contentDescription = sc.label,
                                                tint = MaterialTheme.colorScheme.primary,
                                                modifier = Modifier.size(20.dp),
                                            )
                                        }
                                        Spacer(Modifier.height(7.dp))
                                        Text(
                                            text = sc.label,
                                            style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.SemiBold),
                                            color = MaterialTheme.colorScheme.onSurface,
                                            textAlign = TextAlign.Center,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis,
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        // Smart Shop Insight Card with Asymmetric Accent Rail
        item {
            val (suggestionTitle, suggestion, ctaLabel, ctaAction) = when {
                lowStockCount > 0 -> {
                    val first = products.firstOrNull { it.isLowStock }
                    InsightPayload(
                        "Smart Restock Alert",
                        "Restock ${first?.name ?: "low items"} soon — only ${first?.onHand ?: 0} left before you miss sales.",
                        "View stock",
                        onInventory,
                    )
                }
                debtsTotal > 0 -> InsightPayload(
                    "Collect Open Balances",
                    "You have ${Format.nairaMinor(debtsTotal)} in open receivables across $openDebtsCount customer accounts.",
                    "Open ledger",
                    onDebtLedger,
                )
                else -> InsightPayload(
                    "Books Looking Strong",
                    "Inventory and receivables look healthy. Publish your bestsellers to reach more wholesale buyers.",
                    "Sell online",
                    onMyListings,
                )
            }
            Surface(
                onClick = ctaAction,
                shape = RoundedCornerShape(16.dp),
                color = MaterialTheme.colorScheme.secondaryContainer,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Box(
                        modifier = Modifier
                            .width(5.dp)
                            .height(92.dp)
                            .background(MaterialTheme.colorScheme.primary),
                    )
                    Row(
                        modifier = Modifier
                            .weight(1f)
                            .padding(horizontal = 14.dp, vertical = 14.dp),
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Box(
                            modifier = Modifier
                                .size(38.dp)
                                .clip(CircleShape)
                                .background(MaterialTheme.colorScheme.primary.copy(alpha = 0.14f)),
                            contentAlignment = Alignment.Center,
                        ) {
                            Icon(
                                Icons.Filled.Lightbulb,
                                contentDescription = null,
                                tint = MaterialTheme.colorScheme.primary,
                                modifier = Modifier.size(20.dp),
                            )
                        }
                        Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            Text(
                                suggestionTitle,
                                style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.Bold),
                                color = MaterialTheme.colorScheme.onSecondaryContainer,
                            )
                            Text(
                                suggestion,
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.88f),
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Text(
                                "$ctaLabel →",
                                style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Bold),
                                color = MaterialTheme.colorScheme.primary,
                            )
                        }
                    }
                }
            }
        }

        // Latest Updates Timeline
        item {
            Column(
                modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 22.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        "Latest updates",
                        style = MaterialTheme.typography.titleLarge.copy(fontWeight = FontWeight.Bold),
                        color = MaterialTheme.colorScheme.onBackground,
                    )
                    Text(
                        "See all →",
                        style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.SemiBold),
                        color = MaterialTheme.colorScheme.primary,
                        modifier = Modifier
                            .clip(RoundedCornerShape(8.dp))
                            .clickable(onClick = onNotifications)
                            .padding(horizontal = 8.dp, vertical = 6.dp),
                    )
                }
                Surface(
                    shape = RoundedCornerShape(16.dp),
                    color = MaterialTheme.colorScheme.surfaceContainerLow,
                    border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column {
                        notifications.take(3).forEachIndexed { idx, n ->
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clickable(onClick = onNotifications)
                                    .padding(horizontal = 14.dp, vertical = 12.dp),
                                verticalAlignment = Alignment.Top,
                                horizontalArrangement = Arrangement.spacedBy(12.dp),
                            ) {
                                Box(
                                    modifier = Modifier
                                        .padding(top = 5.dp)
                                        .size(9.dp)
                                        .clip(CircleShape)
                                        .background(
                                            if (!n.isRead) MaterialTheme.colorScheme.primary
                                            else MaterialTheme.colorScheme.outlineVariant,
                                        ),
                                )
                                Column(
                                    modifier = Modifier.weight(1f),
                                    verticalArrangement = Arrangement.spacedBy(2.dp),
                                ) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Text(
                                            text = n.title,
                                            style = MaterialTheme.typography.titleSmall.copy(
                                                fontWeight = if (!n.isRead) FontWeight.Bold else FontWeight.Medium,
                                            ),
                                            color = MaterialTheme.colorScheme.onSurface,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis,
                                            modifier = Modifier.weight(1f),
                                        )
                                        Spacer(Modifier.width(8.dp))
                                        Text(
                                            text = Format.relativeTime(n.createdAt),
                                            style = MaterialTheme.typography.labelSmall,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        )
                                    }
                                    Text(
                                        text = n.body,
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        maxLines = 2,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                }
                            }
                            if (idx < notifications.take(3).lastIndex) {
                                HorizontalDivider(
                                    color = TradeFairTheme.extended.divider,
                                    modifier = Modifier.padding(start = 35.dp),
                                )
                            }
                        }
                    }
                }
            }
        }

        // Grouped Business Tools — Grow & Sell
        item {
            ToolGroupSection(
                title = "Grow & sell",
                entries = growTools,
                modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 22.dp),
            )
        }

        // Grouped Business Tools — Workspace & Preferences
        item {
            ToolGroupSection(
                title = "Workspace & preferences",
                entries = workspaceTools,
                modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 18.dp),
            )
        }

        // Sleek Profile & Buyer Mode Switch Card
        item {
            Surface(
                onClick = onSwitchToBuyer,
                shape = RoundedCornerShape(16.dp),
                color = MaterialTheme.colorScheme.surfaceContainerLowest,
                border = BorderStroke(1.25.dp, MaterialTheme.colorScheme.primary.copy(alpha = 0.55f)),
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(start = 16.dp, end = 16.dp, top = 20.dp)
                    .testTag("switch_to_buyer_mode"),
            ) {
                Row(
                    modifier = Modifier.padding(14.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Box(
                        modifier = Modifier
                            .size(40.dp)
                            .clip(CircleShape)
                            .background(MaterialTheme.colorScheme.primary.copy(alpha = 0.12f)),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(
                            Icons.Filled.SwapHoriz,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.primary,
                            modifier = Modifier.size(22.dp),
                        )
                    }
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            "Switch to Buyer Profile Mode",
                            style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.Bold),
                            color = MaterialTheme.colorScheme.primary,
                        )
                        Text(
                            "Or tap your avatar top-right anytime to view Profile",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    Icon(
                        Icons.Filled.ChevronRight,
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.primary,
                    )
                }
            }
        }
    }
}

private data class InsightPayload(
    val title: String,
    val body: String,
    val cta: String,
    val action: () -> Unit,
)

@Composable
private fun HeroSparkline(
    values: List<Float>,
    modifier: Modifier = Modifier,
) {
    Canvas(modifier = modifier) {
        val data = if (values.size >= 2) values else listOf(0f, 1f, 0.6f, 1.2f)
        val minVal = data.minOrNull() ?: 0f
        val maxVal = data.maxOrNull() ?: 1f
        val span = (maxVal - minVal).takeIf { it > 0.01f } ?: 1f
        val stepX = size.width / (data.size - 1).coerceAtLeast(1)

        val linePath = Path()
        val fillPath = Path()
        data.forEachIndexed { idx, value ->
            val x = idx * stepX
            val normalized = (value - minVal) / span
            val y = size.height - (normalized * (size.height - 6.dp.toPx())) - 3.dp.toPx()
            if (idx == 0) {
                linePath.moveTo(x, y)
                fillPath.moveTo(x, size.height)
                fillPath.lineTo(x, y)
            } else {
                val prevX = (idx - 1) * stepX
                val ctrlX = (prevX + x) / 2f
                val prevNorm = (data[idx - 1] - minVal) / span
                val prevY = size.height - (prevNorm * (size.height - 6.dp.toPx())) - 3.dp.toPx()
                linePath.cubicTo(ctrlX, prevY, ctrlX, y, x, y)
                fillPath.cubicTo(ctrlX, prevY, ctrlX, y, x, y)
            }
        }
        fillPath.lineTo(size.width, size.height)
        fillPath.close()

        drawPath(
            path = fillPath,
            brush = Brush.verticalGradient(
                colors = listOf(
                    BrandCitrusGold.copy(alpha = 0.28f),
                    Color.Transparent,
                ),
            ),
        )
        drawPath(
            path = linePath,
            brush = Brush.horizontalGradient(
                colors = listOf(
                    BrandHeroSparkStart,
                    BrandCitrusGold,
                ),
            ),
            style = Stroke(width = 2.2.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round),
        )
    }
}

@Composable
private fun FloatingKpiTile(
    label: String,
    value: String,
    accent: Color,
    isWarning: Boolean = false,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    Surface(
        onClick = onClick,
        shape = RoundedCornerShape(16.dp),
        color = MaterialTheme.colorScheme.surfaceContainerLowest,
        shadowElevation = 5.dp,
        border = BorderStroke(
            width = 1.dp,
            color = if (isWarning) TradeFairTheme.extended.warning.copy(alpha = 0.45f)
            else TradeFairTheme.extended.divider,
        ),
        modifier = modifier,
    ) {
        Column(
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(3.dp),
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(5.dp),
            ) {
                Box(
                    modifier = Modifier
                        .size(6.dp)
                        .clip(CircleShape)
                        .background(accent),
                )
                Text(
                    text = label,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Text(
                text = value,
                style = MonoMetricStyle.copy(fontSize = 16.sp, fontWeight = FontWeight.Bold),
                color = if (isWarning) TradeFairTheme.extended.warning else MaterialTheme.colorScheme.onSurface,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

@Composable
private fun ToolGroupSection(
    title: String,
    entries: List<ToolEntry>,
    modifier: Modifier = Modifier,
) {
    Column(modifier = modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(
            text = title,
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
                entries.forEachIndexed { idx, entry ->
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable(onClick = entry.onClick)
                            .padding(horizontal = 14.dp, vertical = 13.dp)
                            .testTag(entry.tag),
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
                            Icon(
                                imageVector = entry.icon,
                                contentDescription = null,
                                tint = MaterialTheme.colorScheme.primary,
                                modifier = Modifier.size(20.dp),
                            )
                        }
                        Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(1.dp)) {
                            Text(
                                text = entry.title,
                                style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.SemiBold),
                                color = MaterialTheme.colorScheme.onSurface,
                            )
                            Text(
                                text = entry.subtitle,
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                        Icon(
                            Icons.Filled.ChevronRight,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.size(20.dp),
                        )
                    }
                    if (idx < entries.lastIndex) {
                        HorizontalDivider(
                            color = TradeFairTheme.extended.divider,
                            modifier = Modifier.padding(start = 64.dp),
                        )
                    }
                }
            }
        }
    }
}
