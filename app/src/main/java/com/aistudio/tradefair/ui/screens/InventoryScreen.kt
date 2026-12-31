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
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Inventory2
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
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
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.aistudio.tradefair.R
import com.aistudio.tradefair.data.local.ProductEntity
import com.aistudio.tradefair.ui.components.EmptyStateView
import com.aistudio.tradefair.ui.components.TradeFairHeader
import com.aistudio.tradefair.ui.components.emeraldHeroBackground
import com.aistudio.tradefair.ui.theme.BrandCitrusGold
import com.aistudio.tradefair.ui.theme.BrandOnCitrusGold
import com.aistudio.tradefair.ui.theme.MonoMetricStyle
import com.aistudio.tradefair.ui.theme.MonoPriceStyle
import com.aistudio.tradefair.ui.theme.TradeFairTheme
import com.aistudio.tradefair.util.Format

@Composable
fun InventoryScreen(
    products: List<ProductEntity>,
    onBack: () -> Unit,
    onAddProduct: (name: String, sku: String, category: String, unit: String, costMinor: Long, saleMinor: Long, onHand: Int, reorder: Int, track: Boolean) -> Unit,
    onReceiveStock: (product: ProductEntity, qty: Int, costMinor: Long?, note: String) -> Unit,
    onAdjustStock: (product: ProductEntity, counted: Int, reason: String) -> Unit,
) {
    var filter by remember { mutableStateOf("All") }
    var query by remember { mutableStateOf("") }
    var showAddDialog by remember { mutableStateOf(false) }
    var receiveTarget by remember { mutableStateOf<ProductEntity?>(null) }
    var adjustTarget by remember { mutableStateOf<ProductEntity?>(null) }

    val filtered = remember(products, filter, query) {
        val q = query.trim().lowercase()
        products.filter { p ->
            val fOk = when (filter) {
                "Low Stock" -> p.isLowStock
                "In Stock" -> p.onHand > 0
                else -> true
            }
            val qOk = q.isEmpty() || p.name.lowercase().contains(q) || p.sku.lowercase().contains(q)
            fOk && qOk
        }
    }

    val totalValueMinor = remember(products) { products.sumOf { it.costPriceMinor * it.onHand } }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        contentWindowInsets = WindowInsets(0, 0, 0, 0),
        floatingActionButton = {
            FloatingActionButton(
                onClick = { showAddDialog = true },
                containerColor = BrandCitrusGold,
                contentColor = BrandOnCitrusGold,
                modifier = Modifier
                    .windowInsetsPadding(WindowInsets.navigationBars)
                    .testTag("inventory_add_fab"),
            ) {
                Icon(Icons.Filled.Add, contentDescription = stringResource(R.string.cd_add_product))
            }
        },
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding),
        ) {
            TradeFairHeader(
                title = "Inventory & Stock",
                subtitle = "${products.size} SKUs tracked offline",
                onBack = onBack,
            )

            Column(
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                val lowCount = remember(products) { products.count { it.isLowStock } }
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(18.dp))
                        .emeraldHeroBackground(showPavilionArt = true)
                        .padding(16.dp),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            Text("STOCK COST VALUE", style = MaterialTheme.typography.labelSmall, color = Color.White.copy(alpha = 0.78f))
                            Text(
                                Format.nairaMinor(totalValueMinor),
                                style = MonoMetricStyle.copy(fontWeight = FontWeight.Bold),
                                color = Color.White,
                            )
                        }
                        Surface(
                            shape = RoundedCornerShape(10.dp),
                            color = if (lowCount > 0) BrandCitrusGold else Color.White.copy(alpha = 0.16f),
                        ) {
                            Text(
                                if (lowCount > 0) "$lowCount low stock" else "All healthy",
                                style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Bold),
                                color = if (lowCount > 0) BrandOnCitrusGold else Color.White,
                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                            )
                        }
                    }
                }
                OutlinedTextField(
                    value = query,
                    onValueChange = { query = it },
                    placeholder = { Text("Search product name or SKU...") },
                    leadingIcon = { Icon(Icons.Filled.Search, contentDescription = null, tint = MaterialTheme.colorScheme.primary) },
                    singleLine = true,
                    shape = RoundedCornerShape(14.dp),
                    colors = OutlinedTextFieldDefaults.colors(
                        unfocusedContainerColor = MaterialTheme.colorScheme.surfaceContainerLow,
                        focusedContainerColor = MaterialTheme.colorScheme.surfaceContainerLowest,
                    ),
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("All", "Low Stock", "In Stock").forEach { tab ->
                        FilterChip(
                            selected = filter == tab,
                            onClick = { filter = tab },
                            label = { Text(tab) },
                            colors = FilterChipDefaults.filterChipColors(
                                selectedContainerColor = MaterialTheme.colorScheme.primaryContainer,
                                selectedLabelColor = MaterialTheme.colorScheme.onPrimaryContainer,
                            ),
                        )
                    }
                }
            }

            if (filtered.isEmpty()) {
                EmptyStateView(
                    icon = Icons.Filled.Inventory2,
                    title = "No products match",
                    subtitle = "Add your first product or clear the search filter.",
                )
            } else {
                LazyColumn(
                    modifier = Modifier.weight(1f),
                    contentPadding = PaddingValues(start = 16.dp, end = 16.dp, bottom = 96.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    items(filtered, key = { it.id }) { p ->
                        Surface(
                            shape = RoundedCornerShape(16.dp),
                            color = MaterialTheme.colorScheme.surfaceContainerLowest,
                            shadowElevation = 2.dp,
                            border = BorderStroke(1.dp, if (p.isLowStock) TradeFairTheme.extended.warning else TradeFairTheme.extended.divider),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.Top,
                                ) {
                                    Column(modifier = Modifier.weight(1f)) {
                                        Text(p.name, style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold))
                                        Text("${p.sku} · ${p.category}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    }
                                    Text(
                                        Format.nairaMinor(p.salePriceMinor),
                                        style = MonoPriceStyle.copy(fontWeight = FontWeight.Bold),
                                        color = MaterialTheme.colorScheme.primary,
                                    )
                                }
                                Surface(
                                    shape = RoundedCornerShape(8.dp),
                                    color = if (p.isLowStock) TradeFairTheme.extended.warningContainer else MaterialTheme.colorScheme.secondaryContainer,
                                ) {
                                    Row(
                                        modifier = Modifier.padding(horizontal = 9.dp, vertical = 5.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(5.dp),
                                    ) {
                                        if (p.isLowStock) {
                                            Icon(Icons.Filled.Warning, contentDescription = "Low stock", tint = TradeFairTheme.extended.warning, modifier = Modifier.size(15.dp))
                                        }
                                        Text(
                                            text = "${p.onHand} ${p.unit}(s) on hand · reorder at ${p.reorderLevel}",
                                            style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.SemiBold),
                                            color = if (p.isLowStock) TradeFairTheme.extended.onWarningContainer else MaterialTheme.colorScheme.onSecondaryContainer,
                                        )
                                    }
                                }
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    Button(
                                        onClick = { receiveTarget = p },
                                        shape = RoundedCornerShape(10.dp),
                                        colors = ButtonDefaults.buttonColors(
                                            containerColor = MaterialTheme.colorScheme.secondaryContainer,
                                            contentColor = MaterialTheme.colorScheme.onSecondaryContainer,
                                        ),
                                        elevation = ButtonDefaults.buttonElevation(0.dp, 0.dp),
                                        modifier = Modifier.weight(1f).height(44.dp),
                                    ) { Text("Receive stock", fontWeight = FontWeight.SemiBold) }
                                    OutlinedButton(
                                        onClick = { adjustTarget = p },
                                        shape = RoundedCornerShape(10.dp),
                                        modifier = Modifier.weight(1f).height(44.dp),
                                    ) { Text("Adjust count") }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    if (showAddDialog) {
        var name by remember { mutableStateOf("") }
        var sku by remember { mutableStateOf("") }
        var category by remember { mutableStateOf("General Merchandise") }
        var unit by remember { mutableStateOf("unit") }
        var cost by remember { mutableStateOf("") }
        var sale by remember { mutableStateOf("") }
        var onHand by remember { mutableStateOf("10") }
        var reorder by remember { mutableStateOf("5") }
        AlertDialog(
            onDismissRequest = { showAddDialog = false },
            title = { Text("Add product") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("Product name") }, singleLine = true)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(value = sku, onValueChange = { sku = it }, label = { Text("SKU") }, singleLine = true, modifier = Modifier.weight(1f))
                        OutlinedTextField(value = unit, onValueChange = { unit = it }, label = { Text("Unit") }, singleLine = true, modifier = Modifier.weight(1f))
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(value = cost, onValueChange = { cost = Format.sanitizeDecimal(it) }, label = { Text("Cost (₦)") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal), singleLine = true, modifier = Modifier.weight(1f))
                        OutlinedTextField(value = sale, onValueChange = { sale = Format.sanitizeDecimal(it) }, label = { Text("Price (₦)") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal), singleLine = true, modifier = Modifier.weight(1f))
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(value = onHand, onValueChange = { onHand = it.filter(Char::isDigit) }, label = { Text("Qty on hand") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), singleLine = true, modifier = Modifier.weight(1f))
                        OutlinedTextField(value = reorder, onValueChange = { reorder = it.filter(Char::isDigit) }, label = { Text("Reorder at") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), singleLine = true, modifier = Modifier.weight(1f))
                    }
                }
            },
            confirmButton = {
                Button(
                    onClick = {
                        val saleMinor = ((sale.toDoubleOrNull() ?: 0.0) * 100).toLong()
                        if (name.isNotBlank() && saleMinor > 0) {
                            onAddProduct(
                                name, sku, category, unit,
                                ((cost.toDoubleOrNull() ?: 0.0) * 100).toLong(),
                                saleMinor,
                                onHand.toIntOrNull() ?: 0,
                                reorder.toIntOrNull() ?: 3,
                                true,
                            )
                            showAddDialog = false
                        }
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.primaryContainer, contentColor = MaterialTheme.colorScheme.onPrimaryContainer),
                ) { Text("Save") }
            },
            dismissButton = { TextButton(onClick = { showAddDialog = false }) { Text("Cancel") } },
        )
    }

    receiveTarget?.let { target ->
        var qty by remember { mutableStateOf("") }
        var note by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { receiveTarget = null },
            title = { Text("Receive: ${target.name}") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(value = qty, onValueChange = { qty = it.filter(Char::isDigit) }, label = { Text("Quantity received") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), singleLine = true)
                    OutlinedTextField(value = note, onValueChange = { note = it }, label = { Text("Supplier / note (optional)") }, singleLine = true)
                }
            },
            confirmButton = {
                Button(onClick = {
                    val q = qty.toIntOrNull() ?: 0
                    if (q > 0) {
                        onReceiveStock(target, q, null, note)
                        receiveTarget = null
                    }
                }) { Text("Add to stock") }
            },
            dismissButton = { TextButton(onClick = { receiveTarget = null }) { Text("Cancel") } },
        )
    }

    adjustTarget?.let { target ->
        var counted by remember { mutableStateOf(target.onHand.toString()) }
        var reason by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { adjustTarget = null },
            title = { Text("Adjust count: ${target.name}") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(value = counted, onValueChange = { counted = it.filter(Char::isDigit) }, label = { Text("Physical count") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), singleLine = true)
                    OutlinedTextField(value = reason, onValueChange = { reason = it }, label = { Text("Reason (e.g. audit, damaged)") }, singleLine = true)
                }
            },
            confirmButton = {
                Button(onClick = {
                    val c = counted.toIntOrNull()
                    if (c != null) {
                        onAdjustStock(target, c, reason)
                        adjustTarget = null
                    }
                }) { Text("Update") }
            },
            dismissButton = { TextButton(onClick = { adjustTarget = null }) { Text("Cancel") } },
        )
    }
}
