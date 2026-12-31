package com.aistudio.tradefair.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.BookmarkRemove
import androidx.compose.material.icons.filled.DeleteOutline
import androidx.compose.material.icons.filled.DoneAll
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.ShoppingBag
import androidx.compose.material.icons.outlined.BookmarkBorder
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalInspectionMode
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import coil3.compose.AsyncImage
import com.aistudio.tradefair.data.local.DrawableMapper
import com.aistudio.tradefair.data.local.ListingEntity
import com.aistudio.tradefair.data.local.NotificationEntity
import com.aistudio.tradefair.data.local.OrderEntity
import com.aistudio.tradefair.data.local.WatchlistEntity
import com.aistudio.tradefair.ui.components.EmptyStateView
import com.aistudio.tradefair.ui.components.TradeFairHeader
import com.aistudio.tradefair.ui.theme.BrandCitrusGold
import com.aistudio.tradefair.ui.theme.BrandOnCitrusGold
import com.aistudio.tradefair.ui.theme.MonoPriceStyle
import com.aistudio.tradefair.ui.theme.TradeFairTheme
import com.aistudio.tradefair.util.Format

@Composable
fun OrdersScreen(
    orders: List<OrderEntity>,
    onBack: () -> Unit,
    onUpdateStatus: (orderId: String, status: String) -> Unit,
) {
    var sideFilter by remember { mutableStateOf("All") }
    val filtered = remember(orders, sideFilter) {
        when (sideFilter) {
            "Buying" -> orders.filter { it.side == "buyer" }
            "Selling" -> orders.filter { it.side == "seller" }
            else -> orders
        }
    }

    Column(modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        TradeFairHeader(title = "Orders & Dispatch", subtitle = "${orders.size} total orders", onBack = onBack)
        Row(
            modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            listOf("All", "Buying", "Selling").forEach { tab ->
                FilterChip(
                    selected = sideFilter == tab,
                    onClick = { sideFilter = tab },
                    label = { Text(tab) },
                    colors = FilterChipDefaults.filterChipColors(
                        selectedContainerColor = MaterialTheme.colorScheme.primaryContainer,
                        selectedLabelColor = MaterialTheme.colorScheme.onPrimaryContainer,
                    ),
                )
            }
        }
        if (filtered.isEmpty()) {
            EmptyStateView(
                icon = Icons.Filled.ShoppingBag,
                title = "No orders yet",
                subtitle = "Place a wholesale order request from any product listing to track it here.",
            )
        } else {
            LazyColumn(
                modifier = Modifier.weight(1f),
                contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 4.dp, bottom = 28.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                items(filtered, key = { it.id }) { order ->
                    val imgRes = DrawableMapper.resolve(order.imageResKey)
                    val previewPainter = if (LocalInspectionMode.current) painterResource(imgRes) else null
                    Surface(
                        shape = RoundedCornerShape(16.dp),
                        color = MaterialTheme.colorScheme.surfaceContainerLowest,
                        shadowElevation = 2.dp,
                        border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                                AsyncImage(
                                    model = imgRes,
                                    contentDescription = order.listingName,
                                    placeholder = previewPainter,
                                    error = previewPainter,
                                    contentScale = ContentScale.Crop,
                                    modifier = Modifier.size(58.dp).clip(RoundedCornerShape(12.dp)),
                                )
                                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                    Text(order.listingName, style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.Bold))
                                    Text(
                                        "${order.orderNumber} · ${if (order.side == "seller") "From ${order.buyerName}" else order.sellerName}",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                    Text(
                                        "${order.quantity} × ${Format.nairaMinor(order.unitPriceMinor)}",
                                        style = MonoPriceStyle,
                                        color = MaterialTheme.colorScheme.primary,
                                    )
                                }
                                Surface(
                                    shape = RoundedCornerShape(8.dp),
                                    color = when (order.status) {
                                        "Delivered" -> MaterialTheme.colorScheme.secondaryContainer
                                        "Dispatched", "Confirmed" -> TradeFairTheme.extended.warningContainer
                                        "Cancelled" -> MaterialTheme.colorScheme.errorContainer
                                        else -> MaterialTheme.colorScheme.surfaceContainerHigh
                                    },
                                ) {
                                    Text(
                                        order.status,
                                        style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Bold),
                                        color = when (order.status) {
                                            "Delivered" -> MaterialTheme.colorScheme.onSecondaryContainer
                                            "Dispatched", "Confirmed" -> TradeFairTheme.extended.onWarningContainer
                                            "Cancelled" -> MaterialTheme.colorScheme.onErrorContainer
                                            else -> MaterialTheme.colorScheme.onSurfaceVariant
                                        },
                                        modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp),
                                    )
                                }
                            }
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text("Total: ${Format.nairaMinor(order.totalMinor)}", style = MonoPriceStyle, fontWeight = FontWeight.Bold)
                                val nextAction = when (order.status) {
                                    "Pending" -> "Confirmed"
                                    "Confirmed" -> "Dispatched"
                                    "Dispatched" -> "Delivered"
                                    else -> null
                                }
                                if (nextAction != null) {
                                    OutlinedButton(
                                        onClick = { onUpdateStatus(order.id, nextAction) },
                                        shape = RoundedCornerShape(10.dp),
                                        border = BorderStroke(1.dp, MaterialTheme.colorScheme.primary.copy(alpha = 0.55f)),
                                    ) {
                                        Text("Mark $nextAction", style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.SemiBold))
                                    }
                                }
                            }
                        }
                    }
                }
                item { Spacer(Modifier.windowInsetsPadding(WindowInsets.navigationBars)) }
            }
        }
    }
}

@Composable
fun MyListingsScreen(
    listings: List<ListingEntity>,
    onBack: () -> Unit,
    onPublish: (name: String, category: String, desc: String, unit: String, priceMinor: Long, moq: Int, tierQty: Int?, tierPriceMinor: Long?) -> Unit,
    onDelete: (String) -> Unit,
) {
    val myListings = remember(listings) { listings.filter { it.sellerCode == "TF-LEKKI01" } }
    var showCreate by remember { mutableStateOf(false) }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        contentWindowInsets = WindowInsets(0, 0, 0, 0),
        floatingActionButton = {
            FloatingActionButton(
                onClick = { showCreate = true },
                containerColor = BrandCitrusGold,
                contentColor = BrandOnCitrusGold,
                modifier = Modifier.windowInsetsPadding(WindowInsets.navigationBars),
            ) {
                Icon(Icons.Filled.Add, contentDescription = "Publish listing")
            }
        },
    ) { innerPadding ->
        Column(modifier = Modifier.fillMaxSize().padding(innerPadding)) {
            TradeFairHeader(title = "My Marketplace Listings", subtitle = "${myListings.size} published", onBack = onBack)
            if (myListings.isEmpty()) {
                EmptyStateView(
                    icon = Icons.Filled.ShoppingBag,
                    title = "No wholesale listings yet",
                    subtitle = "Tap + to publish your products and reach wholesale buyers across Nigeria.",
                )
            } else {
                LazyColumn(
                    modifier = Modifier.weight(1f),
                    contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 96.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    items(myListings, key = { it.id }) { item ->
                        val imgRes = DrawableMapper.resolve(item.imageResKey)
                        val previewPainter = if (LocalInspectionMode.current) painterResource(imgRes) else null
                        Surface(
                            shape = RoundedCornerShape(16.dp),
                            color = MaterialTheme.colorScheme.surfaceContainerLowest,
                            shadowElevation = 2.dp,
                            border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Row(
                                modifier = Modifier.padding(12.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(12.dp),
                            ) {
                                AsyncImage(
                                    model = imgRes,
                                    contentDescription = item.name,
                                    placeholder = previewPainter,
                                    error = previewPainter,
                                    contentScale = ContentScale.Crop,
                                    modifier = Modifier.size(58.dp).clip(RoundedCornerShape(12.dp)),
                                )
                                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                                    Text(item.name, style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.Bold))
                                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                                        Surface(
                                            shape = RoundedCornerShape(6.dp),
                                            color = MaterialTheme.colorScheme.secondaryContainer,
                                        ) {
                                            Text(
                                                "${item.category} · MOQ ${item.minOrderQuantity}",
                                                style = MaterialTheme.typography.labelSmall,
                                                color = MaterialTheme.colorScheme.onSecondaryContainer,
                                                modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp),
                                            )
                                        }
                                    }
                                    Text(
                                        Format.nairaMinor(item.retailPriceMinor),
                                        style = MonoPriceStyle.copy(fontWeight = FontWeight.Bold),
                                        color = MaterialTheme.colorScheme.primary,
                                    )
                                }
                                IconButton(onClick = { onDelete(item.id) }) {
                                    Icon(Icons.Filled.DeleteOutline, contentDescription = "Delete listing", tint = MaterialTheme.colorScheme.error)
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    if (showCreate) {
        var name by remember { mutableStateOf("") }
        var category by remember { mutableStateOf("Electronics") }
        var desc by remember { mutableStateOf("") }
        var unit by remember { mutableStateOf("unit") }
        var price by remember { mutableStateOf("") }
        var moq by remember { mutableStateOf("1") }
        var tierQty by remember { mutableStateOf("") }
        var tierPrice by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { showCreate = false },
            title = { Text("Publish wholesale listing") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("Product name") }, singleLine = true)
                    OutlinedTextField(value = category, onValueChange = { category = it }, label = { Text("Category") }, singleLine = true)
                    OutlinedTextField(value = desc, onValueChange = { desc = it }, label = { Text("Short description") })
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(value = price, onValueChange = { price = Format.sanitizeDecimal(it) }, label = { Text("Price (₦)") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal), singleLine = true, modifier = Modifier.weight(1f))
                        OutlinedTextField(value = moq, onValueChange = { moq = it.filter(Char::isDigit) }, label = { Text("MOQ") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), singleLine = true, modifier = Modifier.weight(0.7f))
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(value = tierQty, onValueChange = { tierQty = it.filter(Char::isDigit) }, label = { Text("Bulk qty") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), singleLine = true, modifier = Modifier.weight(1f))
                        OutlinedTextField(value = tierPrice, onValueChange = { tierPrice = Format.sanitizeDecimal(it) }, label = { Text("Bulk price (₦)") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal), singleLine = true, modifier = Modifier.weight(1f))
                    }
                }
            },
            confirmButton = {
                Button(
                    onClick = {
                        val pMinor = ((price.toDoubleOrNull() ?: 0.0) * 100).toLong()
                        if (name.isNotBlank() && pMinor > 0) {
                            onPublish(
                                name, category, desc, unit, pMinor,
                                moq.toIntOrNull() ?: 1,
                                tierQty.toIntOrNull(),
                                tierPrice.toDoubleOrNull()?.times(100)?.toLong(),
                            )
                            showCreate = false
                        }
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = BrandCitrusGold, contentColor = BrandOnCitrusGold),
                ) { Text("Publish", fontWeight = FontWeight.Bold) }
            },
            dismissButton = { TextButton(onClick = { showCreate = false }) { Text("Cancel") } },
        )
    }
}

@Composable
fun WatchlistScreen(
    items: List<WatchlistEntity>,
    onBack: () -> Unit,
    onOpenListing: (String) -> Unit,
    onRemove: (String) -> Unit,
) {
    Column(modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        TradeFairHeader(title = "Saved Watchlist", subtitle = "${items.size} saved items", onBack = onBack)
        if (items.isEmpty()) {
            EmptyStateView(
                icon = Icons.Outlined.BookmarkBorder,
                title = "No saved items yet",
                subtitle = "Tap the bookmark icon on any listing to keep track of wholesale prices.",
            )
        } else {
            LazyColumn(
                modifier = Modifier.weight(1f),
                contentPadding = PaddingValues(16.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                items(items, key = { it.listingId }) { item ->
                    val imgRes = DrawableMapper.resolve(item.imageResKey)
                    val previewPainter = if (LocalInspectionMode.current) painterResource(imgRes) else null
                    Surface(
                        onClick = { onOpenListing(item.listingId) },
                        shape = RoundedCornerShape(16.dp),
                        color = MaterialTheme.colorScheme.surfaceContainerLowest,
                        shadowElevation = 2.dp,
                        border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Row(
                            modifier = Modifier.padding(12.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            AsyncImage(
                                model = imgRes,
                                contentDescription = item.name,
                                placeholder = previewPainter,
                                error = previewPainter,
                                contentScale = ContentScale.Crop,
                                modifier = Modifier.size(58.dp).clip(RoundedCornerShape(12.dp)),
                            )
                            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                Text(item.name, style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.Bold))
                                Text(item.sellerName, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                Surface(
                                    shape = RoundedCornerShape(6.dp),
                                    color = MaterialTheme.colorScheme.secondaryContainer,
                                ) {
                                    Text(
                                        "Saved at ${Format.nairaMinor(item.savedPriceMinor)}",
                                        style = MonoPriceStyle.copy(fontWeight = FontWeight.SemiBold),
                                        color = MaterialTheme.colorScheme.primary,
                                        modifier = Modifier.padding(horizontal = 7.dp, vertical = 2.dp),
                                    )
                                }
                            }
                            IconButton(onClick = { onRemove(item.listingId) }) {
                                Icon(Icons.Filled.BookmarkRemove, contentDescription = "Remove saved item", tint = MaterialTheme.colorScheme.error)
                            }
                        }
                    }
                }
                item { Spacer(Modifier.windowInsetsPadding(WindowInsets.navigationBars)) }
            }
        }
    }
}

@Composable
fun NotificationsScreen(
    items: List<NotificationEntity>,
    onBack: () -> Unit,
    onMarkAllRead: () -> Unit,
) {
    val unreadCount = remember(items) { items.count { !it.isRead } }
    Column(modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        TradeFairHeader(
            title = "Notifications & Alerts",
            subtitle = "$unreadCount unread",
            onBack = onBack,
            actions = {
                if (unreadCount > 0) {
                    Surface(
                        onClick = onMarkAllRead,
                        shape = RoundedCornerShape(999.dp),
                        color = Color.White.copy(alpha = 0.18f),
                    ) {
                        Row(
                            modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(4.dp),
                        ) {
                            Icon(Icons.Filled.DoneAll, contentDescription = null, tint = BrandCitrusGold, modifier = Modifier.size(15.dp))
                            Text("Mark read", style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Bold), color = Color.White)
                        }
                    }
                }
            },
        )
        if (items.isEmpty()) {
            EmptyStateView(icon = Icons.Filled.Notifications, title = "All caught up", subtitle = "Order updates and low-stock alerts appear here.")
        } else {
            LazyColumn(
                modifier = Modifier.weight(1f),
                contentPadding = PaddingValues(16.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                items(items, key = { it.id }) { n ->
                    Surface(
                        shape = RoundedCornerShape(16.dp),
                        color = if (!n.isRead) MaterialTheme.colorScheme.secondaryContainer.copy(alpha = 0.65f)
                        else MaterialTheme.colorScheme.surfaceContainerLowest,
                        border = BorderStroke(
                            1.dp,
                            if (!n.isRead) MaterialTheme.colorScheme.primary.copy(alpha = 0.35f)
                            else TradeFairTheme.extended.divider,
                        ),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Row(
                            modifier = Modifier.padding(14.dp),
                            verticalAlignment = Alignment.Top,
                            horizontalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            Box(
                                modifier = Modifier
                                    .size(36.dp)
                                    .clip(CircleShape)
                                    .background(
                                        if (!n.isRead) MaterialTheme.colorScheme.primaryContainer
                                        else MaterialTheme.colorScheme.surfaceContainer,
                                    ),
                                contentAlignment = Alignment.Center,
                            ) {
                                Icon(
                                    Icons.Filled.Notifications,
                                    contentDescription = null,
                                    tint = if (!n.isRead) Color.White else MaterialTheme.colorScheme.onSurfaceVariant,
                                    modifier = Modifier.size(18.dp),
                                )
                            }
                            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                    Text(
                                        n.title,
                                        style = MaterialTheme.typography.titleSmall,
                                        fontWeight = if (!n.isRead) FontWeight.Bold else FontWeight.Medium,
                                        modifier = Modifier.weight(1f),
                                    )
                                    Spacer(Modifier.width(6.dp))
                                    Text(
                                        Format.relativeTime(n.createdAt),
                                        style = MaterialTheme.typography.labelSmall,
                                        color = if (!n.isRead) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                                Text(n.body, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                        }
                    }
                }
                item { Spacer(Modifier.windowInsetsPadding(WindowInsets.navigationBars)) }
            }
        }
    }
}
