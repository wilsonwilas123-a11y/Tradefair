package com.aistudio.tradefair.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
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
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.aistudio.tradefair.data.local.CustomerDebtEntity
import com.aistudio.tradefair.data.local.ExpenseEntity
import com.aistudio.tradefair.data.local.SupplierEntity
import com.aistudio.tradefair.ui.components.TradeFairHeader
import com.aistudio.tradefair.ui.components.emeraldHeroBackground
import com.aistudio.tradefair.ui.theme.BrandCitrusGold
import com.aistudio.tradefair.ui.theme.BrandOnCitrusGold
import com.aistudio.tradefair.ui.theme.MonoMetricStyle
import com.aistudio.tradefair.ui.theme.MonoPriceStyle
import com.aistudio.tradefair.ui.theme.TradeFairTheme
import com.aistudio.tradefair.util.Format

@Composable
fun DebtLedgerScreen(
    debts: List<CustomerDebtEntity>,
    suppliers: List<SupplierEntity>,
    expenses: List<ExpenseEntity>,
    onBack: () -> Unit,
    onAddDebt: (name: String, phone: String, amountMinor: Long, note: String) -> Unit,
    onPayDebt: (id: String, amountMinor: Long) -> Unit,
    onAddSupplier: (name: String, hub: String, phone: String, category: String, balanceMinor: Long) -> Unit,
    onAddExpense: (title: String, category: String, amountMinor: Long, note: String) -> Unit,
) {
    var segment by remember { mutableStateOf("Receivables") }
    var showAddDialog by remember { mutableStateOf(false) }
    var payTarget by remember { mutableStateOf<CustomerDebtEntity?>(null) }

    val totalDue = remember(debts) { debts.sumOf { it.outstandingMinor } }
    val overdueTotal = remember(debts) { debts.filter { it.isOverdue }.sumOf { it.outstandingMinor } }
    val totalExpenses = remember(expenses) { expenses.sumOf { it.amountMinor } }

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
                    .testTag("ledger_add_fab"),
            ) {
                Icon(Icons.Filled.Add, contentDescription = "Add entry")
            }
        },
    ) { innerPadding ->
        Column(modifier = Modifier.fillMaxSize().padding(innerPadding)) {
            TradeFairHeader(title = "Customer & Debt Ledger", subtitle = "Receivables, suppliers & expenses", onBack = onBack)

            LazyColumn(
                modifier = Modifier.weight(1f),
                contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 96.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                item {
                    Surface(
                        shape = RoundedCornerShape(20.dp),
                        shadowElevation = 4.dp,
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Box(
                            modifier = Modifier
                                .fillMaxWidth()
                                .emeraldHeroBackground(showPavilionArt = true)
                                .padding(18.dp),
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                                    Text(
                                        when (segment) {
                                            "Expenses" -> "TOTAL EXPENSES LOGGED"
                                            "Suppliers" -> "SUPPLIER BALANCES"
                                            else -> "TOTAL RECEIVABLES DUE"
                                        },
                                        style = MaterialTheme.typography.labelSmall,
                                        color = Color.White.copy(alpha = 0.80f),
                                    )
                                    Text(
                                        when (segment) {
                                            "Expenses" -> Format.nairaMinor(totalExpenses)
                                            "Suppliers" -> Format.nairaMinor(suppliers.sumOf { it.balanceDueMinor })
                                            else -> Format.nairaMinor(totalDue)
                                        },
                                        style = MaterialTheme.typography.headlineMedium.copy(fontWeight = FontWeight.Bold, fontFeatureSettings = "tnum"),
                                        color = Color.White,
                                    )
                                }
                                if (segment == "Receivables" && overdueTotal > 0) {
                                    Surface(
                                        color = BrandCitrusGold,
                                        shape = RoundedCornerShape(10.dp),
                                    ) {
                                        Text(
                                            "Overdue\n${Format.nairaMinor(overdueTotal)}",
                                            style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Bold),
                                            color = BrandOnCitrusGold,
                                            modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                                        )
                                    }
                                }
                            }
                        }
                    }
                }

                item {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("Receivables", "Suppliers", "Expenses").forEach { tab ->
                            FilterChip(
                                selected = segment == tab,
                                onClick = { segment = tab },
                                label = { Text(tab) },
                                colors = FilterChipDefaults.filterChipColors(
                                    selectedContainerColor = MaterialTheme.colorScheme.primaryContainer,
                                    selectedLabelColor = MaterialTheme.colorScheme.onPrimaryContainer,
                                ),
                            )
                        }
                    }
                }

                when (segment) {
                    "Receivables" -> items(debts, key = { it.id }) { debt ->
                        Surface(
                            shape = RoundedCornerShape(16.dp),
                            color = MaterialTheme.colorScheme.surfaceContainerLowest,
                            shadowElevation = 1.dp,
                            border = BorderStroke(1.dp, if (debt.isOverdue) MaterialTheme.colorScheme.error.copy(alpha = 0.65f) else TradeFairTheme.extended.divider),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                                    Box(
                                        modifier = Modifier
                                            .size(40.dp)
                                            .clip(CircleShape)
                                            .background(
                                                if (debt.isOverdue) MaterialTheme.colorScheme.errorContainer
                                                else MaterialTheme.colorScheme.secondaryContainer,
                                            ),
                                        contentAlignment = Alignment.Center,
                                    ) {
                                        Text(
                                            debt.customerName.firstOrNull()?.uppercase() ?: "C",
                                            style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.Bold),
                                            color = if (debt.isOverdue) MaterialTheme.colorScheme.onErrorContainer else MaterialTheme.colorScheme.onSecondaryContainer,
                                        )
                                    }
                                    Column(modifier = Modifier.weight(1f)) {
                                        Text(debt.customerName, style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold))
                                        if (debt.note.isNotBlank()) Text(debt.note, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    }
                                    Text(
                                        Format.nairaMinor(debt.outstandingMinor),
                                        style = MonoMetricStyle.copy(fontWeight = FontWeight.Bold),
                                        color = if (debt.outstandingMinor == 0L) TradeFairTheme.extended.success else MaterialTheme.colorScheme.primary,
                                    )
                                }
                                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                                    Text(
                                        if (debt.outstandingMinor == 0L) "Paid in full"
                                        else if (debt.isOverdue) "Overdue · Paid ${Format.nairaMinor(debt.paidMinor)}"
                                        else "Paid ${Format.nairaMinor(debt.paidMinor)} of ${Format.nairaMinor(debt.totalMinor)}",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = if (debt.isOverdue) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                    if (debt.outstandingMinor > 0) {
                                        OutlinedButton(
                                            onClick = { payTarget = debt },
                                            shape = RoundedCornerShape(10.dp),
                                            border = BorderStroke(1.dp, MaterialTheme.colorScheme.primary.copy(alpha = 0.55f)),
                                        ) {
                                            Text("Record payment", style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.SemiBold))
                                        }
                                    }
                                }
                            }
                        }
                    }

                    "Suppliers" -> items(suppliers, key = { it.id }) { sup ->
                        Surface(
                            shape = RoundedCornerShape(16.dp),
                            color = MaterialTheme.colorScheme.surfaceContainerLowest,
                            shadowElevation = 1.dp,
                            border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Row(
                                modifier = Modifier.padding(14.dp),
                                horizontalArrangement = Arrangement.spacedBy(12.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Box(
                                    modifier = Modifier
                                        .size(40.dp)
                                        .clip(CircleShape)
                                        .background(MaterialTheme.colorScheme.secondaryContainer),
                                    contentAlignment = Alignment.Center,
                                ) {
                                    Text(
                                        sup.name.firstOrNull()?.uppercase() ?: "S",
                                        style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.Bold),
                                        color = MaterialTheme.colorScheme.onSecondaryContainer,
                                    )
                                }
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(sup.name, style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold))
                                    Text("${sup.marketHub} · ${sup.category}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    if (sup.phone.isNotBlank()) Text(sup.phone, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.primary)
                                }
                                Text(Format.nairaMinor(sup.balanceDueMinor), style = MonoPriceStyle.copy(fontWeight = FontWeight.Bold))
                            }
                        }
                    }

                    else -> items(expenses, key = { it.id }) { exp ->
                        Surface(
                            shape = RoundedCornerShape(16.dp),
                            color = MaterialTheme.colorScheme.surfaceContainerLowest,
                            shadowElevation = 1.dp,
                            border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Row(
                                modifier = Modifier.padding(14.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(exp.title, style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold))
                                    Text("${exp.category} · ${Format.relativeTime(exp.createdAt)}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                }
                                Text("-${Format.nairaMinor(exp.amountMinor)}", style = MonoPriceStyle.copy(fontWeight = FontWeight.Bold), color = MaterialTheme.colorScheme.error)
                            }
                        }
                    }
                }
            }
        }
    }

    payTarget?.let { target ->
        var amt by remember { mutableStateOf((target.outstandingMinor / 100).toString()) }
        AlertDialog(
            onDismissRequest = { payTarget = null },
            title = { Text("Payment from ${target.customerName}") },
            text = {
                OutlinedTextField(
                    value = amt,
                    onValueChange = { amt = Format.sanitizeDecimal(it) },
                    label = { Text("Amount paid (₦)") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                    singleLine = true,
                )
            },
            confirmButton = {
                Button(onClick = {
                    val minor = ((amt.toDoubleOrNull() ?: 0.0) * 100).toLong()
                    if (minor > 0) {
                        onPayDebt(target.id, minor)
                        payTarget = null
                    }
                }) { Text("Save payment") }
            },
            dismissButton = { TextButton(onClick = { payTarget = null }) { Text("Cancel") } },
        )
    }

    if (showAddDialog) {
        var f1 by remember { mutableStateOf("") }
        var f2 by remember { mutableStateOf("") }
        var f3 by remember { mutableStateOf("") }
        var f4 by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { showAddDialog = false },
            title = { Text("Add ${segment.lowercase().trimEnd('s')}") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = f1,
                        onValueChange = { f1 = it },
                        label = { Text(if (segment == "Expenses") "Expense title" else "Name") },
                        singleLine = true,
                    )
                    OutlinedTextField(
                        value = f2,
                        onValueChange = { f2 = it },
                        label = {
                            Text(
                                when (segment) {
                                    "Suppliers" -> "Market hub / city"
                                    "Expenses" -> "Category (e.g. Logistics)"
                                    else -> "Phone number"
                                }
                            )
                        },
                        singleLine = true,
                    )
                    OutlinedTextField(
                        value = f3,
                        onValueChange = { f3 = Format.sanitizeDecimal(it) },
                        label = { Text(if (segment == "Suppliers") "Balance due (₦)" else "Amount (₦)") },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                        singleLine = true,
                    )
                    OutlinedTextField(
                        value = f4,
                        onValueChange = { f4 = it },
                        label = { Text(if (segment == "Suppliers") "Phone" else "Note") },
                        singleLine = true,
                    )
                }
            },
            confirmButton = {
                Button(onClick = {
                    val minor = ((f3.toDoubleOrNull() ?: 0.0) * 100).toLong()
                    if (f1.isNotBlank()) {
                        when (segment) {
                            "Receivables" -> if (minor > 0) onAddDebt(f1, f2, minor, f4)
                            "Suppliers" -> onAddSupplier(f1, f2, f4, "Wholesale", minor)
                            "Expenses" -> if (minor > 0) onAddExpense(f1, f2, minor, f4)
                        }
                        showAddDialog = false
                    }
                }) { Text("Save") }
            },
            dismissButton = { TextButton(onClick = { showAddDialog = false }) { Text("Cancel") } },
        )
    }
}
