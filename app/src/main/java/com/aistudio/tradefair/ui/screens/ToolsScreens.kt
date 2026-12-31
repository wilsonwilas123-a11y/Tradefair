package com.aistudio.tradefair.ui.screens

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.speech.RecognizerIntent
import android.speech.tts.TextToSpeech
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material.icons.filled.ChevronRight
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import com.aistudio.tradefair.data.local.ExpenseEntity
import com.aistudio.tradefair.data.local.SaleEntity
import com.aistudio.tradefair.ui.components.TradeFairHeader
import com.aistudio.tradefair.ui.components.emeraldHeroBackground
import com.aistudio.tradefair.ui.theme.BrandCitrusGold
import com.aistudio.tradefair.ui.theme.BrandEmeraldBright
import com.aistudio.tradefair.ui.theme.BrandEmeraldMid
import com.aistudio.tradefair.ui.theme.BrandOnCitrusGold
import com.aistudio.tradefair.ui.theme.MonoMetricStyle
import com.aistudio.tradefair.ui.theme.MonoPriceStyle
import com.aistudio.tradefair.ui.theme.TradeFairTheme
import com.aistudio.tradefair.util.CalculatorEngine
import com.aistudio.tradefair.util.CalculatorState
import com.aistudio.tradefair.util.Format
import kotlinx.coroutines.launch
import java.util.Locale

@Composable
fun InsightsScreen(
    sales: List<SaleEntity>,
    expenses: List<ExpenseEntity>,
    onBack: () -> Unit,
) {
    val totalRevenue = remember(sales) { sales.sumOf { it.totalMinor } }
    val grossProfit = remember(sales) { sales.sumOf { it.profitEstimateMinor } }
    val totalExpenses = remember(expenses) { expenses.sumOf { it.amountMinor } }
    val netProfit = grossProfit - totalExpenses
    val avgSale = if (sales.isNotEmpty()) totalRevenue / sales.size else 0L
    val marginPct = if (totalRevenue > 0L) ((netProfit.toDouble() / totalRevenue.toDouble()) * 100).toInt() else 0

    // Build 7-day sales bar data
    val chartData = remember(sales) {
        val now = System.currentTimeMillis()
        val dayMs = 86_400_000L
        (6 downTo 0).map { daysAgo ->
            val ts = now - daysAgo * dayMs
            val key = Format.dayKey(ts)
            val label = Format.weekdayShort(ts)
            val sum = sales.filter { Format.dayKey(it.createdAt) == key }.sumOf { it.totalMinor }
            label to sum
        }
    }
    val rawMaxVal = chartData.maxOfOrNull { it.second } ?: 0L
    val maxVal = rawMaxVal.coerceAtLeast(1L)
    val barBgColor = MaterialTheme.colorScheme.surfaceContainerHigh

    val methodBreakdown = remember(sales) {
        sales.groupBy { it.paymentMethod }.mapValues { entry -> entry.value.sumOf { it.totalMinor } }
    }

    Column(modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        TradeFairHeader(title = "Insights & Analytics", subtitle = "Store performance snapshot", onBack = onBack)
        Column(
            modifier = Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            // Emerald Profit Spotlight Card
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
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                "EST. NET PROFIT",
                                style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Bold),
                                color = Color.White.copy(alpha = 0.82f),
                            )
                            Surface(shape = RoundedCornerShape(999.dp), color = BrandCitrusGold) {
                                Text(
                                    "$marginPct% net margin",
                                    style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Bold),
                                    color = BrandOnCitrusGold,
                                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 3.dp),
                                )
                            }
                        }
                        Text(
                            Format.nairaMinor(netProfit),
                            style = MaterialTheme.typography.displayMedium.copy(fontWeight = FontWeight.Bold, fontFeatureSettings = "tnum"),
                            color = Color.White,
                        )
                        Text(
                            "From ${Format.nairaMinor(totalRevenue)} revenue · ${Format.nairaMinor(totalExpenses)} expenses",
                            style = MaterialTheme.typography.bodySmall,
                            color = Color.White.copy(alpha = 0.86f),
                        )
                    }
                }
            }

            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                AnalyticsMetricCard("Total Revenue", Format.nairaMinor(totalRevenue), Modifier.weight(1f))
                AnalyticsMetricCard("Gross Margin", Format.nairaMinor(grossProfit), Modifier.weight(1f))
            }
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                AnalyticsMetricCard("Total Sales", "${sales.size}", Modifier.weight(1f))
                AnalyticsMetricCard("Avg. Sale", Format.nairaMinor(avgSale), Modifier.weight(1f))
            }

            // 7-Day Revenue Chart (Canvas)
            Surface(
                shape = RoundedCornerShape(18.dp),
                color = MaterialTheme.colorScheme.surfaceContainerLowest,
                border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                shadowElevation = 1.dp,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("Last 7 days revenue", style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold))
                        if (rawMaxVal > 0L) {
                            Surface(shape = RoundedCornerShape(8.dp), color = MaterialTheme.colorScheme.secondaryContainer) {
                                Text(
                                    "Peak ${Format.nairaMinor(rawMaxVal)}",
                                    style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.SemiBold),
                                    color = MaterialTheme.colorScheme.onSecondaryContainer,
                                    modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
                                )
                            }
                        }
                    }
                    Canvas(modifier = Modifier.fillMaxWidth().height(160.dp)) {
                        val barCount = chartData.size
                        val slotWidth = size.width / barCount
                        val barWidth = slotWidth * 0.54f
                        chartData.forEachIndexed { i, (_, value) ->
                            val x = i * slotWidth + (slotWidth - barWidth) / 2f
                            drawRoundRect(
                                color = barBgColor,
                                topLeft = Offset(x, 0f),
                                size = Size(barWidth, size.height),
                                cornerRadius = CornerRadius(14f, 14f),
                            )
                            val frac = (value.toFloat() / maxVal.toFloat()).coerceIn(0f, 1f)
                            val h = (size.height * frac).coerceAtLeast(if (value > 0) 16f else 0f)
                            if (h > 0f) {
                                val isPeak = value == rawMaxVal && rawMaxVal > 0L
                                val barBrush = if (isPeak) {
                                    Brush.verticalGradient(listOf(BrandCitrusGold, BrandEmeraldBright))
                                } else {
                                    Brush.verticalGradient(listOf(BrandEmeraldBright, BrandEmeraldMid))
                                }
                                drawRoundRect(
                                    brush = barBrush,
                                    topLeft = Offset(x, size.height - h),
                                    size = Size(barWidth, h),
                                    cornerRadius = CornerRadius(14f, 14f),
                                )
                            }
                        }
                    }
                    Row(modifier = Modifier.fillMaxWidth()) {
                        chartData.forEach { (label, value) ->
                            val isPeak = value == rawMaxVal && rawMaxVal > 0L
                            Text(
                                text = label,
                                style = MaterialTheme.typography.labelSmall.copy(
                                    fontWeight = if (isPeak) FontWeight.Bold else FontWeight.Medium,
                                ),
                                color = if (isPeak) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                                textAlign = TextAlign.Center,
                                modifier = Modifier.weight(1f),
                            )
                        }
                    }
                }
            }

            // Payment method breakdown
            Surface(
                shape = RoundedCornerShape(18.dp),
                color = MaterialTheme.colorScheme.surfaceContainerLowest,
                border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                shadowElevation = 1.dp,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text("Revenue by payment method", style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold))
                    if (methodBreakdown.isEmpty()) {
                        Text(
                            "Record a sale to see payment channel distribution.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    } else {
                        val methodMax = methodBreakdown.values.maxOrNull()?.coerceAtLeast(1L) ?: 1L
                        methodBreakdown.forEach { (method, total) ->
                            val ratio = (total.toFloat() / methodMax.toFloat()).coerceIn(0.06f, 1f)
                            Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
                                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                    Text(method.replaceFirstChar { it.uppercase() }, style = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.Medium))
                                    Text(Format.nairaMinor(total), style = MonoPriceStyle.copy(fontWeight = FontWeight.Bold), color = MaterialTheme.colorScheme.primary)
                                }
                                Box(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .height(6.dp)
                                        .clip(CircleShape)
                                        .background(MaterialTheme.colorScheme.surfaceContainerHigh),
                                ) {
                                    Box(
                                        modifier = Modifier
                                            .fillMaxWidth(ratio)
                                            .height(6.dp)
                                            .clip(CircleShape)
                                            .background(MaterialTheme.colorScheme.primary),
                                    )
                                }
                            }
                        }
                    }
                    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        Text("Logged expenses", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error)
                        Text("-${Format.nairaMinor(totalExpenses)}", style = MonoPriceStyle.copy(fontWeight = FontWeight.Bold), color = MaterialTheme.colorScheme.error)
                    }
                }
            }

            Spacer(Modifier.windowInsetsPadding(WindowInsets.navigationBars))
        }
    }
}

@Composable
private fun AnalyticsMetricCard(label: String, value: String, modifier: Modifier = Modifier) {
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = MaterialTheme.colorScheme.surfaceContainerLowest,
        border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
        shadowElevation = 1.dp,
        modifier = modifier,
    ) {
        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(label, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(value, style = MonoMetricStyle.copy(fontWeight = FontWeight.Bold), color = MaterialTheme.colorScheme.primary)
        }
    }
}

@Composable
fun CalculatorScreen(onBack: () -> Unit) {
    var state by remember { mutableStateOf(CalculatorState()) }
    val presets = listOf(
        "+10%" to 1.10,
        "+20%" to 1.20,
        "+25%" to 1.25,
        "-10%" to 0.90,
        "VAT 7.5%" to 1.075,
    )

    Column(modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        TradeFairHeader(title = "Business Calculator", subtitle = "Margins, VAT & quick pricing (₦)", onBack = onBack)

        Column(
            modifier = Modifier
                .weight(1f)
                .windowInsetsPadding(WindowInsets.navigationBars)
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            // Emerald Display
            Surface(
                shape = RoundedCornerShape(22.dp),
                shadowElevation = 4.dp,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .emeraldHeroBackground(showPavilionArt = true)
                        .padding(20.dp),
                ) {
                    Column(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalAlignment = Alignment.End,
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        Text(
                            text = state.history.ifEmpty { "Ready for margin or VAT" },
                            style = MonoPriceStyle,
                            color = BrandCitrusGold,
                        )
                        Text(
                            text = "₦${CalculatorEngine.formattedEntry(state.entry)}",
                            style = MaterialTheme.typography.displayMedium.copy(fontWeight = FontWeight.Bold),
                            color = Color.White,
                            maxLines = 1,
                        )
                    }
                }
            }

            // Quick Margin Presets
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                presets.forEach { (label, factor) ->
                    Surface(
                        onClick = { state = CalculatorEngine.quickCalculation(state, label, factor) },
                        shape = RoundedCornerShape(10.dp),
                        color = MaterialTheme.colorScheme.secondaryContainer,
                        border = BorderStroke(1.dp, MaterialTheme.colorScheme.primary.copy(alpha = 0.22f)),
                        modifier = Modifier.weight(1f),
                    ) {
                        Text(
                            label,
                            style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.SemiBold),
                            color = MaterialTheme.colorScheme.onSecondaryContainer,
                            textAlign = TextAlign.Center,
                            modifier = Modifier.padding(vertical = 10.dp),
                        )
                    }
                }
            }

            // Keypad
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                CalculatorEngine.keypad.forEach { row ->
                    Row(modifier = Modifier.weight(1f).fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        row.forEach { key ->
                            val isEquals = key == "="
                            val isOp = key in listOf("+", "−", "×", "÷", "%")
                            val isClear = key == "AC"
                            Surface(
                                onClick = { state = CalculatorEngine.pressKey(state, key) },
                                shape = RoundedCornerShape(16.dp),
                                color = when {
                                    isEquals -> BrandCitrusGold
                                    isClear -> MaterialTheme.colorScheme.tertiaryContainer
                                    isOp -> MaterialTheme.colorScheme.primaryContainer
                                    else -> MaterialTheme.colorScheme.surfaceContainerLowest
                                },
                                border = BorderStroke(
                                    1.dp,
                                    if (isEquals) BrandCitrusGold else TradeFairTheme.extended.divider,
                                ),
                                shadowElevation = if (isEquals) 3.dp else 1.dp,
                                modifier = Modifier.weight(1f).fillMaxSize().testTag("calc_key_$key"),
                            ) {
                                Box(contentAlignment = Alignment.Center) {
                                    Text(
                                        text = key,
                                        style = MaterialTheme.typography.headlineSmall,
                                        fontWeight = FontWeight.Bold,
                                        color = when {
                                            isEquals -> BrandOnCitrusGold
                                            isClear -> MaterialTheme.colorScheme.onTertiaryContainer
                                            isOp -> MaterialTheme.colorScheme.onPrimaryContainer
                                            else -> MaterialTheme.colorScheme.onSurface
                                        },
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun AssistantScreen(
    voiceReadAloud: Boolean,
    onBack: () -> Unit,
    onAskQuestion: suspend (String) -> String,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var questionText by remember { mutableStateOf("") }
    var lastQuestion by remember { mutableStateOf<String?>(null) }
    var lastAnswer by remember { mutableStateOf("Tap the orb, speak, or try a question below. I read directly from your live shop ledger.") }
    var isSpeaking by remember { mutableStateOf(false) }

    val tts = remember(context) {
        var instance: TextToSpeech? = null
        instance = TextToSpeech(context) { status ->
            if (status == TextToSpeech.SUCCESS) {
                instance?.language = Locale.forLanguageTag("en-NG")
            }
        }
        instance
    }
    DisposableEffect(tts) {
        onDispose {
            tts.stop()
            tts.shutdown()
        }
    }

    fun submitQuestion(q: String) {
        val trimmed = q.trim()
        if (trimmed.isEmpty()) return
        lastQuestion = trimmed
        questionText = ""
        scope.launch {
            val answer = onAskQuestion(trimmed)
            lastAnswer = answer
            if (voiceReadAloud) {
                isSpeaking = true
                tts.speak(answer, TextToSpeech.QUEUE_FLUSH, null, "tradefair_ans")
            }
        }
    }

    val speechLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.StartActivityForResult(),
    ) { result ->
        val matches = result.data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)
        val spoken = matches?.firstOrNull()
        if (!spoken.isNullOrBlank()) submitQuestion(spoken)
    }

    val permissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission(),
    ) { granted ->
        if (granted) {
            val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                putExtra(RecognizerIntent.EXTRA_PROMPT, "Ask TradeFair about your sales, stock, or debts")
            }
            runCatching { speechLauncher.launch(intent) }
        }
    }

    val infiniteTransition = rememberInfiniteTransition(label = "orb_pulse")
    val pulse by infiniteTransition.animateFloat(
        initialValue = 0.94f,
        targetValue = 1.07f,
        animationSpec = infiniteRepeatable(tween(1400, easing = LinearEasing), RepeatMode.Reverse),
        label = "pulse",
    )

    val suggestions = listOf(
        "What is today's revenue?",
        "Which items are low on stock?",
        "How much do customers owe me?",
        "What is my profit after expenses?",
    )

    Column(modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        TradeFairHeader(
            title = "TradeFair Assistant",
            subtitle = "On-device shop query engine + TTS",
            onBack = onBack,
        )

        Column(
            modifier = Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .windowInsetsPadding(WindowInsets.navigationBars)
                .padding(20.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Spacer(Modifier.height(2.dp))

            // Flagship Emerald Voice Stage
            Surface(
                shape = RoundedCornerShape(24.dp),
                shadowElevation = 5.dp,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .emeraldHeroBackground(showPavilionArt = true)
                        .padding(vertical = 26.dp, horizontal = 18.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    Column(
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        Box(
                            modifier = Modifier
                                .size(152.dp)
                                .scale(if (isSpeaking) pulse else 1f),
                            contentAlignment = Alignment.Center,
                        ) {
                            Box(
                                modifier = Modifier
                                    .size(148.dp)
                                    .background(
                                        Brush.radialGradient(
                                            listOf(
                                                BrandCitrusGold.copy(alpha = 0.28f),
                                                Color.Transparent,
                                            ),
                                        ),
                                        shape = CircleShape,
                                    ),
                            )
                            Surface(
                                onClick = {
                                    val hasPerm = ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                                    if (hasPerm) {
                                        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                                            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                                            putExtra(RecognizerIntent.EXTRA_PROMPT, "Ask about your shop")
                                        }
                                        runCatching { speechLauncher.launch(intent) }
                                    } else {
                                        permissionLauncher.launch(Manifest.permission.RECORD_AUDIO)
                                    }
                                },
                                shape = CircleShape,
                                color = BrandCitrusGold,
                                shadowElevation = 8.dp,
                                modifier = Modifier.size(102.dp).testTag("assistant_orb_button"),
                            ) {
                                Box(contentAlignment = Alignment.Center) {
                                    Icon(
                                        imageVector = Icons.Filled.AutoAwesome,
                                        contentDescription = "Ask with voice",
                                        tint = BrandOnCitrusGold,
                                        modifier = Modifier.size(40.dp),
                                    )
                                }
                            }
                        }
                        Text(
                            text = if (isSpeaking) "Reading answer aloud..." else "Tap the orb to ask by voice",
                            style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.SemiBold),
                            color = Color.White.copy(alpha = 0.90f),
                        )
                    }
                }
            }

            if (isSpeaking) {
                OutlinedButton(
                    onClick = { tts.stop(); isSpeaking = false },
                    shape = CircleShape,
                ) {
                    Icon(Icons.Filled.Stop, contentDescription = "Stop speaking", modifier = Modifier.size(16.dp))
                    Text(" Stop audio")
                }
            }

            // Answer Card with emerald accent rail
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = MaterialTheme.colorScheme.surfaceContainerLowest,
                border = BorderStroke(1.dp, TradeFairTheme.extended.divider),
                shadowElevation = 1.dp,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(modifier = Modifier.fillMaxWidth()) {
                    Box(
                        modifier = Modifier
                            .width(4.dp)
                            .height(84.dp)
                            .background(MaterialTheme.colorScheme.primary),
                    )
                    Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        if (lastQuestion != null) {
                            Text("You asked: \"$lastQuestion\"", style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.SemiBold), color = MaterialTheme.colorScheme.primary)
                        }
                        Text(lastAnswer, style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurface)
                    }
                }
            }

            // Suggestion Chips
            Column(modifier = Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Try asking", style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.Bold), color = MaterialTheme.colorScheme.onSurfaceVariant)
                suggestions.forEach { s ->
                    Surface(
                        onClick = { submitQuestion(s) },
                        shape = RoundedCornerShape(14.dp),
                        color = MaterialTheme.colorScheme.surfaceContainerLowest,
                        border = BorderStroke(1.dp, MaterialTheme.colorScheme.primary.copy(alpha = 0.20f)),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Row(
                            modifier = Modifier.padding(horizontal = 14.dp, vertical = 14.dp),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(s, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                            Icon(Icons.Filled.ChevronRight, contentDescription = null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(18.dp))
                        }
                    }
                }
            }

            // Manual text question input
            Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    value = questionText,
                    onValueChange = { questionText = it },
                    placeholder = { Text("Type a business question...") },
                    singleLine = true,
                    shape = RoundedCornerShape(24.dp),
                    modifier = Modifier.weight(1f).testTag("assistant_text_input"),
                )
                Button(
                    onClick = { submitQuestion(questionText) },
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(containerColor = BrandCitrusGold, contentColor = BrandOnCitrusGold),
                    modifier = Modifier.size(48.dp),
                    contentPadding = PaddingValues(0.dp),
                ) {
                    Icon(Icons.AutoMirrored.Filled.Send, contentDescription = "Send question", modifier = Modifier.size(20.dp))
                }
            }

            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Icon(Icons.Filled.Lock, contentDescription = null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(14.dp))
                Text(
                    "Runs privately on your device using your live shop ledger & Voice TTS.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}
