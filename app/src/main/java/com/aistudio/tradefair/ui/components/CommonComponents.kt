package com.aistudio.tradefair.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Bookmark
import androidx.compose.material.icons.filled.ChatBubble
import androidx.compose.material.icons.filled.Explore
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Storefront
import androidx.compose.material.icons.filled.Verified
import androidx.compose.material.icons.outlined.BookmarkBorder
import androidx.compose.material.icons.outlined.ChatBubbleOutline
import androidx.compose.material.icons.outlined.Explore
import androidx.compose.material.icons.outlined.Home
import androidx.compose.material.icons.outlined.Person
import androidx.compose.material.icons.outlined.Storefront
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationRail
import androidx.compose.material3.NavigationRailItem
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalInspectionMode
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import coil3.compose.AsyncImage
import com.aistudio.tradefair.R
import com.aistudio.tradefair.data.local.DrawableMapper
import com.aistudio.tradefair.data.local.ListingEntity
import com.aistudio.tradefair.ui.theme.BrandCitrusGold
import com.aistudio.tradefair.ui.theme.BrandEmeraldBright
import com.aistudio.tradefair.ui.theme.BrandEmeraldDeep
import com.aistudio.tradefair.ui.theme.BrandEmeraldMid
import com.aistudio.tradefair.ui.theme.BrandOnCitrusGold
import com.aistudio.tradefair.ui.theme.MonoPriceStyle
import com.aistudio.tradefair.ui.theme.TradeFairTheme
import com.aistudio.tradefair.util.Format
import com.aistudio.tradefair.util.appStrings

/**
 * Signature TradeFair atmospheric emerald gradient surface with radial citrus warmth
 * and subtle architectural pavilion line art. Shared across Business, Profile, POS, and Ledger heroes.
 */
fun Modifier.emeraldHeroBackground(
    showPavilionArt: Boolean = true,
    showDiagonalAccent: Boolean = false,
): Modifier = this
    .background(
        Brush.linearGradient(
            colors = listOf(BrandEmeraldDeep, BrandEmeraldMid, BrandEmeraldBright),
            start = Offset(0f, 0f),
            end = Offset(1100f, 900f),
        ),
    )
    .drawBehind {
        drawCircle(
            brush = Brush.radialGradient(
                colors = listOf(BrandCitrusGold.copy(alpha = 0.22f), Color.Transparent),
                center = Offset(size.width * 0.92f, size.height * 0.14f),
                radius = size.width * 0.55f,
            ),
            radius = size.width * 0.55f,
            center = Offset(size.width * 0.92f, size.height * 0.14f),
        )
        if (showPavilionArt) {
            val stroke = Stroke(width = 1.5.dp.toPx(), cap = StrokeCap.Round)
            val lineColor = Color.White.copy(alpha = 0.06f)
            val roofPeakX = size.width * 0.80f
            drawPath(
                path = Path().apply {
                    moveTo(roofPeakX - 110.dp.toPx(), size.height * 0.72f)
                    lineTo(roofPeakX, size.height * 0.28f)
                    lineTo(roofPeakX + 110.dp.toPx(), size.height * 0.72f)
                },
                color = lineColor,
                style = stroke,
            )
            drawPath(
                path = Path().apply {
                    moveTo(roofPeakX - 80.dp.toPx(), size.height * 0.72f)
                    lineTo(roofPeakX, size.height * 0.40f)
                    lineTo(roofPeakX + 80.dp.toPx(), size.height * 0.72f)
                },
                color = lineColor,
                style = stroke,
            )
        }
        if (showDiagonalAccent) {
            drawLine(
                color = Color.White.copy(alpha = 0.05f),
                start = Offset(-20.dp.toPx(), size.height * 0.92f),
                end = Offset(size.width * 0.45f, size.height * 0.52f),
                strokeWidth = 1.dp.toPx(),
            )
        }
    }

@Composable
fun TradeFairMark(
    modifier: Modifier = Modifier,
    size: Dp = 36.dp,
    containerColor: Color = MaterialTheme.colorScheme.primaryContainer,
    symbolColor: Color = MaterialTheme.colorScheme.onPrimaryContainer,
    sunColor: Color = BrandCitrusGold,
) {
    Box(
        modifier = modifier
            .size(size)
            .clip(RoundedCornerShape(size * 0.25f))
            .background(containerColor),
        contentAlignment = Alignment.Center,
    ) {
        Canvas(modifier = Modifier.size(size * 0.72f)) {
            val w = this.size.width
            val h = this.size.height
            drawCircle(
                color = sunColor,
                radius = w * 0.085f,
                center = Offset(w * 0.5f, h * 0.20f),
            )
            val roof = Path().apply {
                moveTo(w * 0.5f, h * 0.30f)
                lineTo(w * 0.14f, h * 0.52f)
                lineTo(w * 0.86f, h * 0.52f)
                close()
            }
            drawPath(roof, color = symbolColor)
            drawRoundRect(
                color = symbolColor,
                topLeft = Offset(w * 0.16f, h * 0.57f),
                size = Size(w * 0.68f, h * 0.085f),
                cornerRadius = CornerRadius(w * 0.03f, w * 0.03f),
            )
            drawRoundRect(
                color = symbolColor,
                topLeft = Offset(w * 0.25f, h * 0.69f),
                size = Size(w * 0.11f, h * 0.22f),
                cornerRadius = CornerRadius(w * 0.025f, w * 0.025f),
            )
            drawRoundRect(
                color = symbolColor,
                topLeft = Offset(w * 0.64f, h * 0.69f),
                size = Size(w * 0.11f, h * 0.22f),
                cornerRadius = CornerRadius(w * 0.025f, w * 0.025f),
            )
        }
    }
}

enum class MainTab { FEED, DISCOVER, CHAT, PROFILE, BUSINESS }

@Composable
fun TradeFairBottomBar(
    selectedTab: MainTab,
    isBuyerMode: Boolean,
    unreadChatCount: Int,
    onSelectTab: (MainTab) -> Unit,
    onAssistantClick: () -> Unit,
) {
    val s = appStrings()
    val rightTab = if (isBuyerMode) MainTab.PROFILE else MainTab.BUSINESS
    val rightLabel = if (isBuyerMode) s.profile else s.business
    val rightIcon = if (selectedTab == rightTab) {
        if (isBuyerMode) Icons.Filled.Person else Icons.Filled.Storefront
    } else {
        if (isBuyerMode) Icons.Outlined.Person else Icons.Outlined.Storefront
    }

    Surface(
        color = MaterialTheme.colorScheme.surfaceContainerLowest,
        tonalElevation = 2.dp,
    ) {
        Column(modifier = Modifier.windowInsetsPadding(WindowInsets.navigationBars)) {
            HorizontalDivider(color = TradeFairTheme.extended.divider, thickness = 0.75.dp)
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 6.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                BottomTabItem(
                    label = s.feed,
                    selected = selectedTab == MainTab.FEED,
                    icon = if (selectedTab == MainTab.FEED) Icons.Filled.Home else Icons.Outlined.Home,
                    tag = "tab_feed",
                    onClick = { onSelectTab(MainTab.FEED) },
                )
                BottomTabItem(
                    label = s.discover,
                    selected = selectedTab == MainTab.DISCOVER,
                    icon = if (selectedTab == MainTab.DISCOVER) Icons.Filled.Explore else Icons.Outlined.Explore,
                    tag = "tab_discover",
                    onClick = { onSelectTab(MainTab.DISCOVER) },
                )
                // Docked center TradeFair AI voice mic button
                Box(
                    modifier = Modifier.padding(horizontal = 6.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    Surface(
                        onClick = onAssistantClick,
                        shape = CircleShape,
                        color = BrandEmeraldMid,
                        border = BorderStroke(2.dp, BrandCitrusGold),
                        shadowElevation = 4.dp,
                        modifier = Modifier
                            .size(52.dp)
                            .testTag("nav_voice_assistant"),
                    ) {
                        Box(contentAlignment = Alignment.Center) {
                            Icon(
                                imageVector = Icons.Filled.Mic,
                                contentDescription = stringResource(R.string.cd_voice_assistant),
                                tint = Color.White,
                                modifier = Modifier.size(25.dp),
                            )
                        }
                    }
                }
                BottomTabItem(
                    label = s.chat,
                    selected = selectedTab == MainTab.CHAT,
                    icon = if (selectedTab == MainTab.CHAT) Icons.Filled.ChatBubble else Icons.Outlined.ChatBubbleOutline,
                    badgeCount = unreadChatCount,
                    tag = "tab_chat",
                    onClick = { onSelectTab(MainTab.CHAT) },
                )
                BottomTabItem(
                    label = rightLabel,
                    selected = selectedTab == rightTab,
                    icon = rightIcon,
                    tag = "tab_profile_or_business",
                    onClick = { onSelectTab(rightTab) },
                )
            }
        }
    }
}

@Composable
private fun RowScope.BottomTabItem(
    label: String,
    selected: Boolean,
    icon: ImageVector,
    tag: String,
    badgeCount: Int = 0,
    onClick: () -> Unit,
) {
    val tint = if (selected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant
    Column(
        modifier = Modifier
            .weight(1f)
            .clip(RoundedCornerShape(12.dp))
            .clickable(onClick = onClick)
            .padding(vertical = 4.dp)
            .testTag(tag),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Box(
            modifier = Modifier
                .clip(RoundedCornerShape(999.dp))
                .background(
                    if (selected) MaterialTheme.colorScheme.primary.copy(alpha = 0.13f)
                    else Color.Transparent,
                )
                .padding(horizontal = 12.dp, vertical = 3.dp),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                imageVector = icon,
                contentDescription = label,
                tint = tint,
                modifier = Modifier.size(22.dp),
            )
            if (badgeCount > 0) {
                Box(
                    modifier = Modifier
                        .align(Alignment.TopEnd)
                        .size(9.dp)
                        .clip(CircleShape)
                        .background(BrandCitrusGold)
                        .border(1.5.dp, MaterialTheme.colorScheme.surface, CircleShape),
                )
            }
        }
        Spacer(Modifier.height(2.dp))
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall.copy(
                fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
            ),
            color = tint,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

@Composable
fun TradeFairNavigationRail(
    selectedTab: MainTab,
    isBuyerMode: Boolean,
    onSelectTab: (MainTab) -> Unit,
    onAssistantClick: () -> Unit,
) {
    val s = appStrings()
    val rightTab = if (isBuyerMode) MainTab.PROFILE else MainTab.BUSINESS
    NavigationRail(
        containerColor = MaterialTheme.colorScheme.surfaceContainerLowest,
        header = {
            Column(
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(12.dp),
                modifier = Modifier.padding(top = 12.dp),
            ) {
                TradeFairMark(size = 38.dp)
                Surface(
                    onClick = onAssistantClick,
                    shape = CircleShape,
                    color = BrandEmeraldMid,
                    border = BorderStroke(2.dp, BrandCitrusGold),
                    modifier = Modifier.size(48.dp),
                ) {
                    Box(contentAlignment = Alignment.Center) {
                        Icon(
                            Icons.Filled.Mic,
                            contentDescription = stringResource(R.string.cd_voice_assistant),
                            tint = Color.White,
                        )
                    }
                }
            }
        },
    ) {
        NavigationRailItem(
            selected = selectedTab == MainTab.FEED,
            onClick = { onSelectTab(MainTab.FEED) },
            icon = { Icon(if (selectedTab == MainTab.FEED) Icons.Filled.Home else Icons.Outlined.Home, contentDescription = s.feed) },
            label = { Text(s.feed) },
        )
        NavigationRailItem(
            selected = selectedTab == MainTab.DISCOVER,
            onClick = { onSelectTab(MainTab.DISCOVER) },
            icon = { Icon(if (selectedTab == MainTab.DISCOVER) Icons.Filled.Explore else Icons.Outlined.Explore, contentDescription = s.discover) },
            label = { Text(s.discover) },
        )
        NavigationRailItem(
            selected = selectedTab == MainTab.CHAT,
            onClick = { onSelectTab(MainTab.CHAT) },
            icon = { Icon(if (selectedTab == MainTab.CHAT) Icons.Filled.ChatBubble else Icons.Outlined.ChatBubbleOutline, contentDescription = s.chat) },
            label = { Text(s.chat) },
        )
        NavigationRailItem(
            selected = selectedTab == rightTab,
            onClick = { onSelectTab(rightTab) },
            icon = {
                Icon(
                    if (isBuyerMode) Icons.Filled.Person else Icons.Filled.Storefront,
                    contentDescription = if (isBuyerMode) s.profile else s.business,
                )
            },
            label = { Text(if (isBuyerMode) s.profile else s.business) },
        )
    }
}

/**
 * Signature TradeFair Emerald Hero Header used across sub-screens and inbox views.
 * Extends cleanly behind the system status bar and applies statusBars insets internally.
 */
@Composable
fun TradeFairHeader(
    title: String,
    subtitle: String? = null,
    onBack: (() -> Unit)? = null,
    actions: @Composable RowScope.() -> Unit = {},
) {
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(bottomStart = 24.dp, bottomEnd = 24.dp))
            .emeraldHeroBackground(showPavilionArt = true),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .windowInsetsPadding(WindowInsets.statusBars)
                .padding(start = 8.dp, end = 12.dp, top = 8.dp, bottom = 14.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (onBack != null) {
                IconButton(
                    onClick = onBack,
                    modifier = Modifier.testTag("header_back_button"),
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
                            contentDescription = stringResource(R.string.cd_go_back),
                            tint = Color.White,
                            modifier = Modifier.size(18.dp),
                        )
                    }
                }
            } else {
                Spacer(Modifier.width(10.dp))
            }
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = title,
                    style = MaterialTheme.typography.titleLarge.copy(fontWeight = FontWeight.Bold),
                    color = Color.White,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                if (!subtitle.isNullOrBlank()) {
                    Text(
                        text = subtitle,
                        style = MaterialTheme.typography.bodySmall,
                        color = Color.White.copy(alpha = 0.80f),
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
            CompositionLocalProvider(LocalContentColor provides Color.White) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(2.dp),
                    content = actions,
                )
            }
        }
    }
}

@Composable
fun MarketplaceProductCard(
    listing: ListingEntity,
    isSaved: Boolean,
    onClick: () -> Unit,
    onToggleSave: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val imageRes = DrawableMapper.resolve(listing.imageResKey)
    val previewPainter = if (LocalInspectionMode.current) painterResource(imageRes) else null

    Surface(
        onClick = onClick,
        shape = RoundedCornerShape(16.dp),
        color = MaterialTheme.colorScheme.surfaceContainerLowest,
        shadowElevation = 2.dp,
        border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
        modifier = modifier.testTag("listing_card_${listing.id}"),
    ) {
        Column {
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .aspectRatio(1.18f)
                    .background(MaterialTheme.colorScheme.surfaceContainer),
            ) {
                AsyncImage(
                    model = imageRes,
                    contentDescription = listing.name,
                    placeholder = previewPainter,
                    error = previewPainter,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.fillMaxWidth().aspectRatio(1.18f),
                )
                if (listing.badgeTag.isNotBlank()) {
                    Surface(
                        color = BrandCitrusGold,
                        shape = RoundedCornerShape(8.dp),
                        modifier = Modifier
                            .align(Alignment.TopStart)
                            .padding(8.dp),
                    ) {
                        Text(
                            text = listing.badgeTag,
                            style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Bold),
                            color = BrandOnCitrusGold,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
                        )
                    }
                }
                IconButton(
                    onClick = onToggleSave,
                    modifier = Modifier
                        .align(Alignment.TopEnd)
                        .testTag("save_listing_${listing.id}"),
                ) {
                    Box(
                        modifier = Modifier
                            .size(32.dp)
                            .clip(CircleShape)
                            .background(MaterialTheme.colorScheme.surface.copy(alpha = 0.92f))
                            .border(1.dp, MaterialTheme.colorScheme.primary.copy(alpha = 0.18f), CircleShape),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(
                            imageVector = if (isSaved) Icons.Filled.Bookmark else Icons.Outlined.BookmarkBorder,
                            contentDescription = stringResource(R.string.cd_save_item),
                            tint = MaterialTheme.colorScheme.primary,
                            modifier = Modifier.size(18.dp),
                        )
                    }
                }
            }
            Column(
                modifier = Modifier.padding(10.dp),
                verticalArrangement = Arrangement.spacedBy(3.dp),
            ) {
                Text(
                    text = listing.name,
                    style = MaterialTheme.typography.labelLarge.copy(fontWeight = FontWeight.SemiBold),
                    color = MaterialTheme.colorScheme.onSurface,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(3.dp),
                ) {
                    Text(
                        text = "${listing.sellerName} · ${listing.sellerCity}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f, fill = false),
                    )
                    if (listing.sellerVerified) {
                        Icon(
                            imageVector = Icons.Filled.Verified,
                            contentDescription = "Verified seller",
                            tint = MaterialTheme.colorScheme.primary,
                            modifier = Modifier.size(13.dp),
                        )
                    }
                }
                HorizontalDivider(
                    color = TradeFairTheme.extended.divider,
                    thickness = 0.5.dp,
                    modifier = Modifier.padding(vertical = 4.dp),
                )
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text(
                        text = Format.nairaMinor(listing.retailPriceMinor),
                        style = MonoPriceStyle.copy(fontWeight = FontWeight.Bold),
                        color = MaterialTheme.colorScheme.primary,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Surface(
                        shape = RoundedCornerShape(6.dp),
                        color = MaterialTheme.colorScheme.secondaryContainer,
                    ) {
                        Text(
                            text = "MOQ ${listing.minOrderQuantity}",
                            style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.SemiBold),
                            color = MaterialTheme.colorScheme.onSecondaryContainer,
                            modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp),
                        )
                    }
                }
            }
        }
    }
}

@Composable
fun EmptyStateView(
    icon: ImageVector,
    title: String,
    subtitle: String,
    modifier: Modifier = Modifier,
    action: (@Composable () -> Unit)? = null,
) {
    Column(
        modifier = modifier
            .fillMaxWidth()
            .padding(28.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Box(
            modifier = Modifier
                .size(62.dp)
                .clip(CircleShape)
                .background(MaterialTheme.colorScheme.primary.copy(alpha = 0.11f))
                .border(1.dp, MaterialTheme.colorScheme.primary.copy(alpha = 0.22f), CircleShape),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                imageVector = icon,
                contentDescription = null,
                tint = MaterialTheme.colorScheme.primary,
                modifier = Modifier.size(30.dp),
            )
        }
        Text(
            text = title,
            style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
            color = MaterialTheme.colorScheme.onSurface,
            textAlign = TextAlign.Center,
        )
        Text(
            text = subtitle,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center,
        )
        if (action != null) {
            Spacer(Modifier.height(4.dp))
            action()
        }
    }
}
