package com.aistudio.tradefair.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AccountBalance
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.CreditCard
import androidx.compose.material.icons.filled.Payments
import androidx.compose.material.icons.filled.ReceiptLong
import androidx.compose.material.icons.filled.Schedule
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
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
import com.aistudio.tradefair.data.BasketLine
import com.aistudio.tradefair.data.local.ProductEntity
import com.aistudio.tradefair.data.local.SaleEntity
import com.aistudio.tradefair.ui.components.TradeFairHeader
import com.aistudio.tradefair.ui.components.emeraldHeroBackground
import com.aistudio.tradefair.ui.theme.BrandCitrusGold
import com.aistudio.tradefair.ui.theme.BrandOnCitrusGold
import com.aistudio.tradefair.ui.theme.MonoMetricStyle
import com.aistudio.tradefair.ui.theme.MonoPriceStyle
import com.aistudio.tradefair.ui.theme.TradeFairTheme
import com.aistudio.tradefair.util.Format

@Composable
fun RecordSaleScreen(
    products: List<ProductEntity>,
    recentSales: List<SaleEntity>,
    onBack: () -> Unit,
    onQuickAddProduct: (name: String, saleMinor: Long, onCreated: (ProductEntity) -> Unit) -> Unit,
    onCompleteSale: (lines: List<BasketLine>, method: String, customerName: String?, onDone: () -> Unit) -> Unit,
) {
    val lines = remember { mutableStateListOf<BasketLine>() }
    var searchName by remember { mutableStateOf("") }
    var quantityText by remember { mutableStateOf("1") }
    var unitPriceText by remember { mutableStateOf("") }
    var selectedProduct by remember { mutableStateOf<ProductEntity?>(null) }
    var paymentMethod by remember { mutableStateOf("cash") }
    var customerName by remember { mutableStateOf("") }
    var cashReceivedText by remember { mutableStateOf("") }
    var errorMsg by remember { mutableStateOf<String?>(null) }

    val totalMinor = lines.sumOf { it.lineTotalMinor }
    val cashMinor = (cashReceivedText.toDoubleOrNull()?.times(100))?.toLong()
    val changeMinor = if (cashMinor != null) cashMinor - totalMinor else null

    val suggestions = remember(searchName, products) {
        val q = searchName.trim().lowercase()
        if (q.isEmpty()) products.take(4)
        else products.filter { it.name.lowercase().contains(q) }.take(5)
    }

    val methods = listOf(
        Triple("cash", "Cash", Icons.Filled.Payments),
        Triple("transfer", "Transfer", Icons.Filled.AccountBalance),
        Triple("card", "POS", Icons.Filled.CreditCard),
        Triple("credit", "Credit", Icons.Filled.Schedule),
    )

    Column(modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        TradeFairHeader(title = "Sales & Invoices", subtitle = "Point of sale ledger", onBack = onBack)

        Column(
            modifier = Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            // POS Hero
            Surface(
                shape = RoundedCornerShape(22.dp),
                shadowElevation = 4.dp,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .emeraldHeroBackground(showPavilionArt = true)
                        .padding(18.dp),
                ) {
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Surface(shape = RoundedCornerShape(999.dp), color = BrandCitrusGold) {
                                Text(
                                    "POINT OF SALE · NGN",
                                    style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Bold),
                                    color = BrandOnCitrusGold,
                                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 3.dp),
                                )
                            }
                            Surface(shape = RoundedCornerShape(999.dp), color = Color.White.copy(alpha = 0.16f)) {
                                Text(
                                    paymentMethod.uppercase(),
                                    style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.SemiBold),
                                    color = Color.White,
                                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 3.dp),
                                )
                            }
                        }
                        Text(
                            Format.nairaMinor(totalMinor),
                            style = MaterialTheme.typography.displayMedium.copy(fontWeight = FontWeight.Bold, fontFeatureSettings = "tnum"),
                            color = Color.White,
                        )
                        Text(
                            "${lines.size} line item(s) in basket",
                            style = MaterialTheme.typography.bodySmall,
                            color = Color.White.copy(alpha = 0.85f),
                        )
                    }
                }
            }

            // Payment methods
            Text("Payment method", style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold))
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                methods.forEach { (key, label, icon) ->
                    val active = paymentMethod == key
                    Surface(
                        onClick = { paymentMethod = key },
                        shape = RoundedCornerShape(14.dp),
                        color = if (active) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceContainerLowest,
                        border = BorderStroke(
                            if (active) 1.5.dp else 1.dp,
                            if (active) MaterialTheme.colorScheme.primary else TradeFairTheme.extended.divider,
                        ),
                        shadowElevation = if (active) 2.dp else 0.dp,
                        modifier = Modifier.weight(1f).testTag("pay_method_$key"),
                    ) {
                        Box(modifier = Modifier.fillMaxWidth()) {
                            if (active) {
                                Icon(
                                    Icons.Filled.CheckCircle,
                                    contentDescription = null,
                                    tint = BrandCitrusGold,
                                    modifier = Modifier
                                        .align(Alignment.TopEnd)
                                        .padding(6.dp)
                                        .size(14.dp),
                                )
                            }
                            Column(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(vertical = 12.dp, horizontal = 4.dp),
                                horizontalAlignment = Alignment.CenterHorizontally,
                                verticalArrangement = Arrangement.spacedBy(4.dp),
                            ) {
                                Icon(
                                    icon,
                                    contentDescription = label,
                                    tint = if (active) MaterialTheme.colorScheme.onPrimaryContainer else MaterialTheme.colorScheme.primary,
                                    modifier = Modifier.size(20.dp),
                                )
                                Text(
                                    label,
                                    style = MaterialTheme.typography.labelSmall.copy(
                                        fontWeight = if (active) FontWeight.Bold else FontWeight.Medium,
                                    ),
                                    color = if (active) MaterialTheme.colorScheme.onPrimaryContainer else MaterialTheme.colorScheme.onSurface,
                                )
                            }
                        }
                    }
                }
            }

            // Add item box
            Text("Add sale item", style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold))
            OutlinedTextField(
                value = searchName,
                onValueChange = {
                    searchName = it
                    selectedProduct = products.firstOrNull { p -> p.name.equals(it.trim(), ignoreCase = true) }
                },
                label = { Text("Search or enter product") },
                leadingIcon = {
                    Icon(Icons.Filled.Search, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
                },
                singleLine = true,
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier.fillMaxWidth().testTag("pos_product_input"),
            )

            // Quick suggestions
            if (suggestions.isNotEmpty() && selectedProduct == null) {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    suggestions.forEach { p ->
                        Surface(
                            onClick = {
                                selectedProduct = p
                                searchName = p.name
                                unitPriceText = (p.salePriceMinor / 100.0).let {
                                    if (it % 1.0 == 0.0) it.toLong().toString() else it.toString()
                                }
                            },
                            shape = RoundedCornerShape(14.dp),
                            color = MaterialTheme.colorScheme.surfaceContainerLowest,
                            border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Row(
                                modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                                    Text(p.name, style = MaterialTheme.typography.labelLarge.copy(fontWeight = FontWeight.SemiBold))
                                    Surface(
                                        shape = RoundedCornerShape(6.dp),
                                        color = MaterialTheme.colorScheme.secondaryContainer,
                                    ) {
                                        Text(
                                            "${p.onHand} ${p.unit} left",
                                            style = MaterialTheme.typography.labelSmall,
                                            color = MaterialTheme.colorScheme.onSecondaryContainer,
                                            modifier = Modifier.padding(horizontal = 7.dp, vertical = 2.dp),
                                        )
                                    }
                                }
                                Text(Format.nairaMinor(p.salePriceMinor), style = MonoPriceStyle.copy(fontWeight = FontWeight.Bold), color = MaterialTheme.colorScheme.primary)
                            }
                        }
                    }
                }
            }

            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(
                    value = quantityText,
                    onValueChange = { quantityText = it.filter { c -> c.isDigit() } },
                    label = { Text("Quantity") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    singleLine = true,
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier.weight(1f),
                )
                OutlinedTextField(
                    value = unitPriceText,
                    onValueChange = { unitPriceText = Format.sanitizeDecimal(it) },
                    label = { Text("Unit price (₦)") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                    singleLine = true,
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier.weight(1f),
                )
            }

            Button(
                onClick = {
                    val qty = quantityText.toIntOrNull() ?: 0
                    val priceMinor = ((unitPriceText.toDoubleOrNull() ?: 0.0) * 100).toLong()
                    if (searchName.isBlank() || qty <= 0 || priceMinor <= 0) {
                        errorMsg = "Enter a product name, quantity, and price above zero."
                        return@Button
                    }
                    errorMsg = null
                    val existing = selectedProduct ?: products.firstOrNull { it.name.equals(searchName.trim(), true) }
                    if (existing != null) {
                        lines.add(BasketLine(existing, qty, priceMinor))
                        searchName = ""; quantityText = "1"; unitPriceText = ""; selectedProduct = null
                    } else {
                        onQuickAddProduct(searchName.trim(), priceMinor) { created ->
                            lines.add(BasketLine(created, qty, priceMinor))
                            searchName = ""; quantityText = "1"; unitPriceText = ""; selectedProduct = null
                        }
                    }
                },
                shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = MaterialTheme.colorScheme.secondaryContainer,
                    contentColor = MaterialTheme.colorScheme.onSecondaryContainer,
                ),
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.primary.copy(alpha = 0.28f)),
                modifier = Modifier.fillMaxWidth().height(48.dp).testTag("pos_add_line_button"),
            ) {
                Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(6.dp))
                Text("Add item to basket", fontWeight = FontWeight.SemiBold)
            }

            errorMsg?.let {
                Surface(
                    shape = RoundedCornerShape(10.dp),
                    color = MaterialTheme.colorScheme.errorContainer,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(
                        it,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onErrorContainer,
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                    )
                }
            }

            // Basket Ledger
            Text("Sale ledger", style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold))
            if (lines.isEmpty()) {
                Surface(
                    shape = RoundedCornerShape(14.dp),
                    color = MaterialTheme.colorScheme.surfaceContainerLow,
                    border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Row(
                        modifier = Modifier.padding(14.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Icon(Icons.Filled.ReceiptLong, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
                        Text(
                            "Added items will appear here.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            } else {
                lines.forEachIndexed { idx, line ->
                    Surface(
                        shape = RoundedCornerShape(14.dp),
                        color = MaterialTheme.colorScheme.surfaceContainerLowest,
                        border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                        shadowElevation = 1.dp,
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Row(
                            modifier = Modifier.padding(start = 14.dp, top = 8.dp, bottom = 8.dp, end = 4.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(line.product.name, style = MaterialTheme.typography.labelLarge.copy(fontWeight = FontWeight.SemiBold))
                                Text("${line.quantity} × ${Format.nairaMinor(line.unitPriceMinor)}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                            Text(Format.nairaMinor(line.lineTotalMinor), style = MonoPriceStyle.copy(fontWeight = FontWeight.Bold), color = MaterialTheme.colorScheme.primary)
                            IconButton(onClick = { lines.removeAt(idx) }) {
                                Icon(Icons.Filled.Close, contentDescription = stringResource(R.string.cd_remove_item), tint = MaterialTheme.colorScheme.error)
                            }
                        }
                    }
                }
            }

            if (paymentMethod == "credit" || paymentMethod == "transfer") {
                OutlinedTextField(
                    value = customerName,
                    onValueChange = { customerName = it },
                    label = { Text(if (paymentMethod == "credit") "Customer name (for debt ledger)" else "Customer name (optional)") },
                    singleLine = true,
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier.fillMaxWidth(),
                )
            }

            if (paymentMethod == "cash" && totalMinor > 0) {
                OutlinedTextField(
                    value = cashReceivedText,
                    onValueChange = { cashReceivedText = Format.sanitizeDecimal(it) },
                    label = { Text("Cash received (₦)") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                    singleLine = true,
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier.fillMaxWidth(),
                )
                if (changeMinor != null) {
                    Surface(
                        shape = RoundedCornerShape(10.dp),
                        color = if (changeMinor >= 0) MaterialTheme.colorScheme.secondaryContainer else MaterialTheme.colorScheme.errorContainer,
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(
                            text = if (changeMinor >= 0) "Change due: ${Format.nairaMinor(changeMinor)}"
                            else "Cash short by ${Format.nairaMinor(-changeMinor)}",
                            style = MonoPriceStyle.copy(fontWeight = FontWeight.Bold),
                            color = if (changeMinor >= 0) MaterialTheme.colorScheme.onSecondaryContainer else MaterialTheme.colorScheme.onErrorContainer,
                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                        )
                    }
                }
            }

            if (recentSales.isNotEmpty()) {
                Spacer(Modifier.height(4.dp))
                Text("Recent sales", style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold))
                Surface(
                    shape = RoundedCornerShape(16.dp),
                    color = MaterialTheme.colorScheme.surfaceContainerLow,
                    border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column(modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp)) {
                        recentSales.take(5).forEachIndexed { index, sale ->
                            Row(
                                modifier = Modifier.fillMaxWidth().padding(vertical = 10.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Row(
                                    modifier = Modifier.weight(1f),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                                ) {
                                    Box(
                                        modifier = Modifier
                                            .size(34.dp)
                                            .clip(CircleShape)
                                            .background(MaterialTheme.colorScheme.primary.copy(alpha = 0.12f)),
                                        contentAlignment = Alignment.Center,
                                    ) {
                                        Icon(Icons.Filled.ReceiptLong, contentDescription = null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(17.dp))
                                    }
                                    Column {
                                        Text(sale.summary, style = MaterialTheme.typography.labelLarge)
                                        Text("${sale.paymentMethod.uppercase()} · ${Format.relativeTime(sale.createdAt)}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    }
                                }
                                Text(Format.nairaMinor(sale.totalMinor), style = MonoMetricStyle.copy(fontWeight = FontWeight.Bold), color = MaterialTheme.colorScheme.primary)
                            }
                            if (index < recentSales.take(5).lastIndex) {
                                HorizontalDivider(color = TradeFairTheme.extended.divider)
                            }
                        }
                    }
                }
            }
        }

        Surface(
            color = MaterialTheme.colorScheme.surface,
            tonalElevation = 2.dp,
            shadowElevation = 6.dp,
            modifier = Modifier.fillMaxWidth(),
        ) {
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .windowInsetsPadding(WindowInsets.navigationBars)
                    .padding(16.dp),
            ) {
                Button(
                    onClick = {
                        if (lines.isEmpty()) {
                            errorMsg = "Add at least one item before recording the sale."
                            return@Button
                        }
                        if (paymentMethod == "cash" && changeMinor != null && changeMinor < 0) {
                            errorMsg = "Cash received is less than the sale total."
                            return@Button
                        }
                        onCompleteSale(lines.toList(), paymentMethod, customerName.ifBlank { null }) {
                            lines.clear()
                            customerName = ""
                            cashReceivedText = ""
                            onBack()
                        }
                    },
                    shape = RoundedCornerShape(14.dp),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = BrandCitrusGold,
                        contentColor = BrandOnCitrusGold,
                    ),
                    modifier = Modifier.fillMaxWidth().height(52.dp).testTag("pos_complete_sale_button"),
                ) {
                    Text("Record sale · ${Format.nairaMinor(totalMinor)}", style = MaterialTheme.typography.labelLarge.copy(fontWeight = FontWeight.Bold))
                }
            }
        }
    }
}
