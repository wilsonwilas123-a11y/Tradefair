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
import androidx.compose.foundation.layout.aspectRatio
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Bookmark
import androidx.compose.material.icons.filled.ChatBubbleOutline
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.LocationOn
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material.icons.filled.Star
import androidx.compose.material.icons.filled.Verified
import androidx.compose.material.icons.outlined.BookmarkBorder
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalInspectionMode
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import coil3.compose.AsyncImage
import com.aistudio.tradefair.data.local.DrawableMapper
import com.aistudio.tradefair.data.local.ListingEntity
import com.aistudio.tradefair.data.local.SellerEntity
import com.aistudio.tradefair.ui.components.MarketplaceProductCard
import com.aistudio.tradefair.ui.components.TradeFairHeader
import com.aistudio.tradefair.ui.components.emeraldHeroBackground
import com.aistudio.tradefair.ui.theme.BrandCitrusGold
import com.aistudio.tradefair.ui.theme.BrandEmeraldInk
import com.aistudio.tradefair.ui.theme.BrandOnCitrusGold
import com.aistudio.tradefair.ui.theme.MonoMetricStyle
import com.aistudio.tradefair.ui.theme.MonoPriceStyle
import com.aistudio.tradefair.ui.theme.TradeFairTheme
import com.aistudio.tradefair.util.Format
import com.aistudio.tradefair.util.Pricing

@Composable
fun ListingDetailScreen(
    listing: ListingEntity?,
    isSaved: Boolean,
    onBack: () -> Unit,
    onToggleSave: (ListingEntity) -> Unit,
    onOpenSeller: (String) -> Unit,
    onChatSeller: (ListingEntity) -> Unit,
    onPlaceOrder: (ListingEntity, Int, Long, String) -> Unit,
) {
    if (listing == null) {
        Column(modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
            TradeFairHeader(title = "Product", onBack = onBack)
            Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                Text("Loading product…", style = MaterialTheme.typography.bodyMedium)
            }
        }
        return
    }

    val tiers = remember(listing.tiersSerialized) { listing.wholesaleTiers() }
    var quantity by remember(listing.id) { mutableIntStateOf(listing.minOrderQuantity) }
    var note by remember(listing.id) { mutableStateOf("") }

    val unitPrice = Pricing.unitPriceFor(listing.retailPriceMinor, tiers, quantity)
    val nextTier = Pricing.nextTier(tiers, quantity)
    val totalMinor = unitPrice * quantity
    val imageRes = DrawableMapper.resolve(listing.imageResKey)
    val previewPainter = if (LocalInspectionMode.current) painterResource(imageRes) else null

    Column(modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        TradeFairHeader(
            title = listing.name,
            subtitle = listing.category,
            onBack = onBack,
            actions = {
                IconButton(onClick = { onToggleSave(listing) }) {
                    Box(
                        modifier = Modifier
                            .size(36.dp)
                            .clip(CircleShape)
                            .background(Color.White.copy(alpha = 0.16f)),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(
                            imageVector = if (isSaved) Icons.Filled.Bookmark else Icons.Outlined.BookmarkBorder,
                            contentDescription = if (isSaved) "Remove from saved" else "Save for later",
                            tint = if (isSaved) BrandCitrusGold else Color.White,
                            modifier = Modifier.size(19.dp),
                        )
                    }
                }
            },
        )

        Column(
            modifier = Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Box(
                modifier = Modifier
                    .padding(horizontal = 16.dp, vertical = 10.dp)
                    .clip(RoundedCornerShape(20.dp))
                    .border(1.dp, TradeFairTheme.extended.divider, RoundedCornerShape(20.dp)),
            ) {
                AsyncImage(
                    model = imageRes,
                    contentDescription = listing.name,
                    placeholder = previewPainter,
                    error = previewPainter,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.fillMaxWidth().aspectRatio(4f / 3f),
                )
                if (listing.badgeTag.isNotBlank()) {
                    Surface(
                        color = BrandCitrusGold,
                        shape = RoundedCornerShape(8.dp),
                        modifier = Modifier.align(Alignment.TopStart).padding(12.dp),
                    ) {
                        Text(
                            listing.badgeTag,
                            style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Bold),
                            color = BrandOnCitrusGold,
                            modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
                        )
                    }
                }
            }

            Column(
                modifier = Modifier.padding(horizontal = 16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text(
                    listing.name,
                    style = MaterialTheme.typography.headlineMedium.copy(fontWeight = FontWeight.Bold),
                    color = MaterialTheme.colorScheme.onBackground,
                )

                // Emerald-accented Seller link pill card
                Surface(
                    onClick = { onOpenSeller(listing.sellerCode) },
                    shape = RoundedCornerShape(14.dp),
                    color = MaterialTheme.colorScheme.secondaryContainer,
                    border = BorderStroke(1.dp, MaterialTheme.colorScheme.primary.copy(alpha = 0.22f)),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Text(
                            "${listing.sellerName} · ${listing.sellerCity}",
                            style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.SemiBold),
                            color = MaterialTheme.colorScheme.onSecondaryContainer,
                            modifier = Modifier.weight(1f),
                        )
                        if (listing.sellerVerified) {
                            Icon(
                                Icons.Filled.Verified,
                                contentDescription = "Verified",
                                tint = MaterialTheme.colorScheme.primary,
                                modifier = Modifier.size(16.dp),
                            )
                        }
                        Surface(
                            shape = RoundedCornerShape(999.dp),
                            color = MaterialTheme.colorScheme.primary.copy(alpha = 0.14f),
                        ) {
                            Text(
                                "View shop →",
                                style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Bold),
                                color = MaterialTheme.colorScheme.primary,
                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
                            )
                        }
                    }
                }

                Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(
                        text = Format.nairaMinor(unitPrice),
                        style = MonoMetricStyle.copy(fontWeight = FontWeight.Bold),
                        color = MaterialTheme.colorScheme.primary,
                    )
                    Text(
                        text = "per ${listing.unit}",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    if (unitPrice < listing.retailPriceMinor) {
                        Surface(color = BrandCitrusGold, shape = RoundedCornerShape(6.dp)) {
                            Text(
                                "Wholesale applied",
                                style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Bold),
                                color = BrandOnCitrusGold,
                                modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
                            )
                        }
                    }
                }

                Text(
                    listing.description,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )

                // Wholesale tiers table
                if (tiers.isNotEmpty()) {
                    Surface(
                        shape = RoundedCornerShape(16.dp),
                        color = MaterialTheme.colorScheme.surfaceContainerLow,
                        border = BorderStroke(1.dp, MaterialTheme.colorScheme.primary.copy(alpha = 0.25f)),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text(
                                    "Wholesale volume pricing",
                                    style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.Bold),
                                    color = MaterialTheme.colorScheme.primary,
                                )
                                Text(
                                    "BULK TIERS",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                Text("1–${tiers.first().minQuantity - 1} ${listing.unit}s", style = MaterialTheme.typography.bodySmall)
                                Text(Format.nairaMinor(listing.retailPriceMinor), style = MonoPriceStyle)
                            }
                            tiers.forEach { tier ->
                                val active = quantity >= tier.minQuantity
                                HorizontalDivider(color = TradeFairTheme.extended.divider, thickness = 0.5.dp)
                                Row(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .clip(RoundedCornerShape(8.dp))
                                        .background(if (active) MaterialTheme.colorScheme.secondaryContainer else Color.Transparent)
                                        .padding(horizontal = if (active) 8.dp else 0.dp, vertical = if (active) 6.dp else 2.dp),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                        if (active) {
                                            Icon(
                                                Icons.Filled.CheckCircle,
                                                contentDescription = null,
                                                tint = MaterialTheme.colorScheme.primary,
                                                modifier = Modifier.size(15.dp),
                                            )
                                        }
                                        Text(
                                            "${tier.minQuantity}+ ${listing.unit}s",
                                            style = MaterialTheme.typography.bodySmall,
                                            fontWeight = if (active) FontWeight.Bold else FontWeight.Normal,
                                            color = if (active) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface,
                                        )
                                    }
                                    Text(
                                        "${Format.nairaMinor(tier.unitPriceMinor)} each",
                                        style = MonoPriceStyle.copy(fontWeight = if (active) FontWeight.Bold else FontWeight.Normal),
                                        color = if (active) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface,
                                    )
                                }
                            }
                        }
                    }
                }

                if (nextTier != null) {
                    val needed = nextTier.minQuantity - quantity
                    Surface(
                        shape = RoundedCornerShape(12.dp),
                        color = TradeFairTheme.extended.warningContainer,
                        border = BorderStroke(1.dp, TradeFairTheme.extended.warning.copy(alpha = 0.30f)),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(
                            text = "Add $needed more to unlock ${Format.nairaMinor(nextTier.unitPriceMinor)} per ${listing.unit}.",
                            style = MaterialTheme.typography.labelMedium,
                            color = TradeFairTheme.extended.onWarningContainer,
                            modifier = Modifier.padding(12.dp),
                        )
                    }
                }

                // Quantity stepper
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Column {
                        Text("Quantity", style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.Bold))
                        Text(
                            "Minimum order: ${listing.minOrderQuantity} ${listing.unit}(s)",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Surface(
                            onClick = { if (quantity > listing.minOrderQuantity) quantity -= 1 },
                            shape = RoundedCornerShape(12.dp),
                            color = MaterialTheme.colorScheme.surfaceContainerLow,
                            border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                            modifier = Modifier.size(48.dp),
                        ) {
                            Box(contentAlignment = Alignment.Center) {
                                Icon(Icons.Filled.Remove, contentDescription = "Decrease quantity")
                            }
                        }
                        Text(
                            text = quantity.toString(),
                            style = MonoMetricStyle.copy(fontWeight = FontWeight.Bold),
                            modifier = Modifier.padding(horizontal = 10.dp),
                        )
                        Surface(
                            onClick = { quantity += 1 },
                            shape = RoundedCornerShape(12.dp),
                            color = MaterialTheme.colorScheme.primaryContainer,
                            modifier = Modifier.size(48.dp),
                        ) {
                            Box(contentAlignment = Alignment.Center) {
                                Icon(
                                    Icons.Filled.Add,
                                    contentDescription = "Increase quantity",
                                    tint = MaterialTheme.colorScheme.onPrimaryContainer,
                                )
                            }
                        }
                    }
                }

                OutlinedTextField(
                    value = note,
                    onValueChange = { note = it },
                    label = { Text("Note for seller (optional)") },
                    placeholder = { Text("Delivery window, packaging preference…") },
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(Modifier.height(12.dp))
            }
        }

        // Sticky Order Action Footer
        Surface(
            color = MaterialTheme.colorScheme.surfaceContainerLowest,
            tonalElevation = 3.dp,
            modifier = Modifier
                .fillMaxWidth()
                .windowInsetsPadding(WindowInsets.navigationBars),
        ) {
            Column {
                HorizontalDivider(color = TradeFairTheme.extended.divider)
                Row(
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    OutlinedButton(
                        onClick = { onChatSeller(listing) },
                        shape = RoundedCornerShape(14.dp),
                        border = BorderStroke(1.25.dp, MaterialTheme.colorScheme.primary),
                        modifier = Modifier.height(50.dp).testTag("listing_chat_button"),
                    ) {
                        Icon(Icons.Filled.ChatBubbleOutline, contentDescription = "Chat Seller", modifier = Modifier.size(18.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("Chat", fontWeight = FontWeight.SemiBold)
                    }
                    Button(
                        onClick = { onPlaceOrder(listing, quantity, unitPrice, note) },
                        shape = RoundedCornerShape(14.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = BrandCitrusGold,
                            contentColor = BrandOnCitrusGold,
                        ),
                        modifier = Modifier.weight(1f).height(50.dp).testTag("listing_order_button"),
                    ) {
                        Text(
                            text = "Order · ${Format.nairaMinor(totalMinor)}",
                            style = MaterialTheme.typography.labelLarge.copy(fontWeight = FontWeight.Bold),
                        )
                    }
                }
            }
        }
    }
}

@Composable
fun SellerStorefrontScreen(
    seller: SellerEntity?,
    sellerListings: List<ListingEntity>,
    savedIds: Set<String>,
    onBack: () -> Unit,
    onToggleFollow: (SellerEntity) -> Unit,
    onChatSeller: (SellerEntity) -> Unit,
    onListingClick: (String) -> Unit,
    onToggleSave: (ListingEntity) -> Unit,
) {
    if (seller == null) {
        Column(modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
            TradeFairHeader(title = "Storefront", onBack = onBack)
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                Text("Loading shop…")
            }
        }
        return
    }

    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.background),
        contentPadding = PaddingValues(bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        // Unified Full-Bleed Emerald Storefront Hero
        item {
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(bottomStart = 28.dp, bottomEnd = 28.dp))
                    .emeraldHeroBackground(showPavilionArt = true),
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .windowInsetsPadding(WindowInsets.statusBars)
                        .padding(start = 16.dp, end = 16.dp, top = 8.dp, bottom = 20.dp),
                    verticalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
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
                                    Icons.AutoMirrored.Filled.ArrowBack,
                                    contentDescription = "Back",
                                    tint = Color.White,
                                    modifier = Modifier.size(18.dp),
                                )
                            }
                        }
                        Text(
                            text = "Verified Storefront",
                            style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                            color = Color.White,
                        )
                    }

                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(14.dp),
                    ) {
                        Box(
                            modifier = Modifier
                                .size(62.dp)
                                .clip(CircleShape)
                                .background(Color.White)
                                .border(2.5.dp, BrandCitrusGold, CircleShape),
                            contentAlignment = Alignment.Center,
                        ) {
                            Text(
                                seller.name.first().toString(),
                                style = MaterialTheme.typography.headlineMedium.copy(fontWeight = FontWeight.ExtraBold),
                                color = BrandEmeraldInk,
                            )
                        }
                        Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                                Text(
                                    seller.name,
                                    style = MaterialTheme.typography.headlineSmall.copy(fontWeight = FontWeight.Bold),
                                    color = Color.White,
                                )
                                if (seller.verified) {
                                    Icon(
                                        Icons.Filled.Verified,
                                        contentDescription = "Verified",
                                        tint = BrandCitrusGold,
                                        modifier = Modifier.size(18.dp),
                                    )
                                }
                            }
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                Icon(Icons.Filled.LocationOn, contentDescription = null, tint = BrandCitrusGold, modifier = Modifier.size(14.dp))
                                Text(
                                    "${seller.marketHub}, ${seller.city}",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = Color.White.copy(alpha = 0.88f),
                                )
                            }
                        }
                    }

                    Text(
                        seller.tagline,
                        style = MaterialTheme.typography.bodyMedium,
                        color = Color.White.copy(alpha = 0.90f),
                    )

                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Surface(shape = RoundedCornerShape(999.dp), color = Color.White.copy(alpha = 0.16f)) {
                            Row(
                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(4.dp),
                            ) {
                                Icon(Icons.Filled.Star, contentDescription = null, tint = BrandCitrusGold, modifier = Modifier.size(14.dp))
                                Text("${seller.rating}", style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Bold), color = Color.White)
                            }
                        }
                        Surface(shape = RoundedCornerShape(999.dp), color = Color.White.copy(alpha = 0.16f)) {
                            Text(
                                "${seller.followersCount} followers",
                                style = MaterialTheme.typography.labelSmall,
                                color = Color.White,
                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp),
                            )
                        }
                        Surface(shape = RoundedCornerShape(999.dp), color = Color.White.copy(alpha = 0.16f)) {
                            Text(
                                "${sellerListings.size} listings",
                                style = MaterialTheme.typography.labelSmall,
                                color = Color.White,
                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp),
                            )
                        }
                    }

                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        Button(
                            onClick = { onToggleFollow(seller) },
                            colors = ButtonDefaults.buttonColors(
                                containerColor = if (seller.isFollowed) Color.White.copy(alpha = 0.18f) else BrandCitrusGold,
                                contentColor = if (seller.isFollowed) Color.White else BrandOnCitrusGold,
                            ),
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.weight(1f).height(48.dp),
                        ) {
                            Text(
                                if (seller.isFollowed) "Following" else "Follow shop",
                                fontWeight = FontWeight.Bold,
                            )
                        }
                        OutlinedButton(
                            onClick = { onChatSeller(seller) },
                            border = BorderStroke(1.dp, Color.White.copy(alpha = 0.55f)),
                            colors = ButtonDefaults.outlinedButtonColors(contentColor = Color.White),
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.weight(1f).height(48.dp),
                        ) {
                            Text("Chat seller", fontWeight = FontWeight.SemiBold)
                        }
                    }
                }
            }
        }
        item {
            Text(
                "Catalogue (${sellerListings.size})",
                style = MaterialTheme.typography.titleLarge.copy(fontWeight = FontWeight.Bold),
                modifier = Modifier.padding(horizontal = 16.dp),
            )
        }
        val rows = sellerListings.chunked(2)
        items(rows.size) { i ->
            val pair = rows[i]
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                pair.forEach { item ->
                    MarketplaceProductCard(
                        listing = item,
                        isSaved = savedIds.contains(item.id),
                        onClick = { onListingClick(item.id) },
                        onToggleSave = { onToggleSave(item) },
                        modifier = Modifier.weight(1f),
                    )
                }
                if (pair.size == 1) Spacer(Modifier.weight(1f))
            }
        }
        item {
            Spacer(Modifier.windowInsetsPadding(WindowInsets.navigationBars))
        }
    }
}
