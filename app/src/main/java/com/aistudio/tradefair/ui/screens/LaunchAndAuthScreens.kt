package com.aistudio.tradefair.ui.screens

import androidx.annotation.DrawableRes
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material.icons.filled.Badge
import androidx.compose.material.icons.filled.Category
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.DirectionsCar
import androidx.compose.material.icons.filled.Inventory2
import androidx.compose.material.icons.filled.LocationCity
import androidx.compose.material.icons.filled.LocationOn
import androidx.compose.material.icons.filled.RocketLaunch
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.ShoppingBag
import androidx.compose.material.icons.filled.Store
import androidx.compose.material.icons.filled.Storefront
import androidx.compose.material.icons.filled.SyncAlt
import androidx.compose.material.icons.filled.Verified
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalInspectionMode
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import coil3.compose.AsyncImage
import com.aistudio.tradefair.R
import com.aistudio.tradefair.data.CategoryInfo
import com.aistudio.tradefair.data.TradeFairConstants
import com.aistudio.tradefair.data.local.CustomCategoryEntity
import com.aistudio.tradefair.ui.components.TradeFairMark
import com.aistudio.tradefair.ui.components.emeraldHeroBackground
import com.aistudio.tradefair.ui.theme.BrandCitrusGold
import com.aistudio.tradefair.ui.theme.BrandEmerald
import com.aistudio.tradefair.ui.theme.BrandEmeraldDeep
import com.aistudio.tradefair.ui.theme.BrandEmeraldMid
import com.aistudio.tradefair.ui.theme.BrandOnCitrusGold
import com.aistudio.tradefair.ui.theme.MonoPriceStyle
import com.aistudio.tradefair.ui.theme.TradeFairTheme
import kotlinx.coroutines.launch

private data class OnboardingSlide(
    @DrawableRes val imageRes: Int,
    val tag: String,
    val title: String,
    val body: String,
)

@Composable
fun LaunchIntroScreen(
    onEnterMarketplace: () -> Unit,
    onGetStarted: () -> Unit,
) {
    val slides = remember {
        listOf(
            OnboardingSlide(
                imageRes = R.drawable.img_market_hero,
                tag = "COUNTER POS & RECEIPTS",
                title = "Sell in seconds.\nEvery kobo accounted.",
                body = "Record cash or bank transfer sales, issue instant receipts, and run your shop counter without paper books.",
            ),
            OnboardingSlide(
                imageRes = R.drawable.img_product_pantry,
                tag = "INVENTORY & DEBT BOOK",
                title = "Know your stock\nbefore it runs dry.",
                body = "Catch low stock early, track customer credit with due dates, and see today's real profit at closing.",
            ),
            OnboardingSlide(
                imageRes = R.drawable.img_product_tote,
                tag = "VERIFIED MARKETPLACE",
                title = "Reach wholesale\nbuyers nationwide.",
                body = "Open your digital TradeFair storefront with bulk price tiers and direct buyer chat across Nigeria.",
            ),
        )
    }
    val pagerState = rememberPagerState(pageCount = { slides.size })
    val scope = rememberCoroutineScope()
    val isLastPage = pagerState.currentPage == slides.lastIndex
    val isPreview = LocalInspectionMode.current

    Surface(
        modifier = Modifier.fillMaxSize(),
        color = BrandEmeraldDeep,
    ) {
        Box(modifier = Modifier.fillMaxSize()) {
            // Full-bleed upper photographic hero stage
            HorizontalPager(
                state = pagerState,
                modifier = Modifier.fillMaxSize(),
            ) { page ->
                val slide = slides[page]
                Box(modifier = Modifier.fillMaxSize()) {
                    AsyncImage(
                        model = slide.imageRes,
                        contentDescription = slide.title,
                        placeholder = if (isPreview) painterResource(slide.imageRes) else null,
                        error = if (isPreview) painterResource(slide.imageRes) else null,
                        contentScale = ContentScale.Crop,
                        modifier = Modifier
                            .fillMaxWidth()
                            .fillMaxSize(0.64f)
                            .align(Alignment.TopCenter),
                    )

                    // Rich editorial scrim blending photo smoothly into deep emerald canvas
                    Box(
                        modifier = Modifier
                            .fillMaxSize()
                            .background(
                                Brush.verticalGradient(
                                    0.0f to BrandEmeraldDeep.copy(alpha = 0.56f),
                                    0.28f to Color.Transparent,
                                    0.46f to BrandEmeraldDeep.copy(alpha = 0.72f),
                                    0.60f to BrandEmeraldDeep,
                                    1.0f to BrandEmeraldDeep,
                                ),
                            ),
                    )
                }
            }

            // Foreground editorial chrome + lower action dock
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .windowInsetsPadding(WindowInsets.statusBars)
                    .windowInsetsPadding(WindowInsets.navigationBars)
                    .padding(horizontal = 24.dp, vertical = 14.dp)
                    .widthIn(max = 520.dp)
                    .align(Alignment.Center),
                verticalArrangement = Arrangement.SpaceBetween,
            ) {
                // Clean top header bar
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        TradeFairMark(
                            size = 38.dp,
                            containerColor = Color.White.copy(alpha = 0.16f),
                            symbolColor = Color.White,
                            sunColor = BrandCitrusGold,
                        )
                        Column {
                            Text(
                                text = "TradeFair",
                                style = MaterialTheme.typography.titleMedium.copy(
                                    fontWeight = FontWeight.Bold,
                                    letterSpacing = (-0.2).sp,
                                ),
                                color = Color.White,
                            )
                            Text(
                                text = "Business made simple",
                                style = MaterialTheme.typography.labelSmall,
                                color = Color.White.copy(alpha = 0.80f),
                            )
                        }
                    }

                    Surface(
                        onClick = onEnterMarketplace,
                        shape = CircleShape,
                        color = Color.Black.copy(alpha = 0.30f),
                        border = BorderStroke(1.dp, Color.White.copy(alpha = 0.22f)),
                        modifier = Modifier.heightIn(min = 48.dp),
                    ) {
                        Box(
                            contentAlignment = Alignment.Center,
                            modifier = Modifier.padding(horizontal = 16.dp),
                        ) {
                            Text(
                                text = "Skip",
                                style = MaterialTheme.typography.labelLarge.copy(fontWeight = FontWeight.SemiBold),
                                color = Color.White,
                            )
                        }
                    }
                }

                // Bottom editorial copy + indicator + primary CTA
                val currentSlide = slides[pagerState.currentPage]
                Column(
                    modifier = Modifier.fillMaxWidth(),
                    verticalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    Surface(
                        shape = CircleShape,
                        color = BrandCitrusGold.copy(alpha = 0.16f),
                        border = BorderStroke(1.dp, BrandCitrusGold.copy(alpha = 0.45f)),
                    ) {
                        Text(
                            text = currentSlide.tag,
                            style = MaterialTheme.typography.labelSmall.copy(
                                fontWeight = FontWeight.Bold,
                                letterSpacing = 0.9.sp,
                            ),
                            color = BrandCitrusGold,
                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 5.dp),
                        )
                    }

                    Text(
                        text = currentSlide.title,
                        style = MaterialTheme.typography.displaySmall.copy(
                            fontSize = 31.sp,
                            lineHeight = 36.sp,
                            fontWeight = FontWeight.ExtraBold,
                            letterSpacing = (-0.6).sp,
                        ),
                        color = Color.White,
                    )

                    Text(
                        text = currentSlide.body,
                        style = MaterialTheme.typography.bodyLarge.copy(
                            fontSize = 15.sp,
                            lineHeight = 22.sp,
                        ),
                        color = Color.White.copy(alpha = 0.80f),
                    )

                    // Indicator dots + quick swipe control
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(top = 2.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Row(
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            repeat(slides.size) { index ->
                                val active = pagerState.currentPage == index
                                val width by animateDpAsState(
                                    targetValue = if (active) 28.dp else 8.dp,
                                    animationSpec = tween(220),
                                    label = "intro_dot_width",
                                )
                                val color by animateColorAsState(
                                    targetValue = if (active) BrandCitrusGold else Color.White.copy(alpha = 0.30f),
                                    animationSpec = tween(220),
                                    label = "intro_dot_color",
                                )
                                Box(
                                    modifier = Modifier
                                        .height(8.dp)
                                        .width(width)
                                        .clip(CircleShape)
                                        .background(color),
                                )
                            }
                        }

                        if (pagerState.currentPage > 0) {
                            TextButton(
                                onClick = {
                                    scope.launch { pagerState.animateScrollToPage(pagerState.currentPage - 1) }
                                },
                                modifier = Modifier.heightIn(min = 48.dp),
                            ) {
                                Text(
                                    "Previous",
                                    style = MaterialTheme.typography.labelLarge,
                                    color = Color.White.copy(alpha = 0.78f),
                                )
                            }
                        } else {
                            Text(
                                text = "Swipe to explore →",
                                style = MaterialTheme.typography.labelSmall,
                                color = Color.White.copy(alpha = 0.62f),
                            )
                        }
                    }

                    // Primary decisive CTA + subtle secondary marketplace link
                    Button(
                        onClick = {
                            if (isLastPage) {
                                onGetStarted()
                            } else {
                                scope.launch { pagerState.animateScrollToPage(pagerState.currentPage + 1) }
                            }
                        },
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(54.dp)
                            .testTag("launch_setup_button"),
                        shape = RoundedCornerShape(14.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = BrandCitrusGold,
                            contentColor = BrandOnCitrusGold,
                        ),
                    ) {
                        Text(
                            text = if (isLastPage) "Get started free" else "Next",
                            style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                        )
                        Spacer(Modifier.width(8.dp))
                        Icon(
                            imageVector = Icons.AutoMirrored.Filled.ArrowForward,
                            contentDescription = null,
                            modifier = Modifier.size(18.dp),
                        )
                    }

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.Center,
                    ) {
                        TextButton(
                            onClick = onEnterMarketplace,
                            modifier = Modifier
                                .heightIn(min = 48.dp)
                                .testTag("launch_enter_button"),
                        ) {
                            Text(
                                text = "Browse marketplace without an account",
                                style = MaterialTheme.typography.labelLarge.copy(fontWeight = FontWeight.SemiBold),
                                color = Color.White.copy(alpha = 0.88f),
                            )
                        }
                    }
                }
            }
        }
    }
}

private data class RoleOption(
    val id: String,
    val badge: String,
    val title: String,
    val desc: String,
    val ctaLabel: String,
    val icon: ImageVector,
)

@Composable
fun RoleSelectionScreen(
    onBack: () -> Unit,
    onContinue: (String) -> Unit,
    onSignInClick: () -> Unit,
) {
    var selected by remember { mutableStateOf("business") }
    val options = remember {
        listOf(
            RoleOption(
                id = "business",
                badge = "Merchant",
                title = "Business Owner / Merchant",
                desc = "Run counter POS sales, track inventory, customer debt book, and wholesale storefront.",
                ctaLabel = "Continue as Business",
                icon = Icons.Filled.Storefront,
            ),
            RoleOption(
                id = "buyer",
                badge = "Customer",
                title = "Buyer / Retail Customer",
                desc = "Browse verified suppliers, compare bulk price tiers, and message shops.",
                ctaLabel = "Continue as Buyer",
                icon = Icons.Filled.ShoppingBag,
            ),
            RoleOption(
                id = "employee",
                badge = "Staff",
                title = "Employee / Cashier",
                desc = "Connect your device to an existing shop workspace using an owner invite code.",
                ctaLabel = "Continue as Employee",
                icon = Icons.Filled.Badge,
            ),
        )
    }
    val activeOption = options.first { it.id == selected }

    AuthLayoutScaffold(
        showBack = true,
        onBack = onBack,
        signupSteps = false,
        headerActionLabel = "Sign in",
        onHeaderAction = onSignInClick,
        title = "Choose your role",
        subtitle = "Select how you plan to use TradeFair.",
        footer = {
            Button(
                onClick = { onContinue(selected) },
                modifier = Modifier
                    .fillMaxWidth()
                    .height(52.dp)
                    .testTag("role_continue_button"),
                shape = RoundedCornerShape(12.dp),
            ) {
                Text(
                    activeOption.ctaLabel,
                    style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                )
                Spacer(Modifier.width(8.dp))
                Icon(Icons.AutoMirrored.Filled.ArrowForward, contentDescription = null, modifier = Modifier.size(18.dp))
            }
        },
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            options.forEach { option ->
                val active = selected == option.id
                Surface(
                    onClick = { selected = option.id },
                    shape = RoundedCornerShape(12.dp),
                    color = MaterialTheme.colorScheme.surface,
                    border = BorderStroke(
                        width = if (active) 2.dp else 1.dp,
                        color = if (active) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant,
                    ),
                    modifier = Modifier
                        .fillMaxWidth()
                        .testTag("role_card_${option.id}"),
                ) {
                    Row(
                        modifier = Modifier.padding(16.dp),
                        horizontalArrangement = Arrangement.spacedBy(16.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Surface(
                            shape = RoundedCornerShape(10.dp),
                            color = if (active) MaterialTheme.colorScheme.primaryContainer
                            else MaterialTheme.colorScheme.surfaceContainerHigh,
                            modifier = Modifier.size(44.dp),
                        ) {
                            Box(contentAlignment = Alignment.Center) {
                                Icon(
                                    imageVector = option.icon,
                                    contentDescription = null,
                                    tint = if (active) MaterialTheme.colorScheme.onPrimaryContainer
                                    else MaterialTheme.colorScheme.onSurfaceVariant,
                                    modifier = Modifier.size(22.dp),
                                )
                            }
                        }

                        Column(
                            modifier = Modifier.weight(1f),
                            verticalArrangement = Arrangement.spacedBy(2.dp),
                        ) {
                            Text(
                                text = option.title,
                                style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                                color = MaterialTheme.colorScheme.onSurface,
                            )
                            Text(
                                text = option.desc,
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }

                        Surface(
                            shape = CircleShape,
                            color = if (active) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surface,
                            border = BorderStroke(
                                width = 1.dp,
                                color = if (active) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant,
                            ),
                            modifier = Modifier.size(22.dp),
                        ) {
                            if (active) {
                                Box(contentAlignment = Alignment.Center) {
                                    Icon(
                                        Icons.Filled.Check,
                                        contentDescription = "Selected",
                                        tint = MaterialTheme.colorScheme.onPrimary,
                                        modifier = Modifier.size(14.dp),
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
fun BusinessSetupScreen(
    initialName: String,
    initialType: String,
    initialCategory: String,
    initialState: String,
    initialLga: String,
    initialPosition: String,
    initialMarket: String,
    initialHasEmployees: Boolean,
    initialEmployeeCount: Int,
    customCategories: List<CustomCategoryEntity> = emptyList(),
    onAddCustomCategory: (name: String, group: String) -> Unit = { _, _ -> },
    onBack: () -> Unit,
    onSave: (name: String, type: String, category: String, state: String, lga: String, pos: String, market: String, hasEmployees: Boolean, employeeCount: Int) -> Unit,
) {
    var name by remember { mutableStateOf(initialName) }
    var type by remember { mutableStateOf(initialType) }
    var category by remember { mutableStateOf(initialCategory) }
    var state by remember { mutableStateOf(initialState) }
    var lga by remember { mutableStateOf(initialLga) }
    var position by remember { mutableStateOf(initialPosition) }
    var market by remember { mutableStateOf(initialMarket) }
    var hasEmployees by remember { mutableStateOf(initialHasEmployees) }
    var employeeCount by remember { mutableStateOf(initialEmployeeCount) }
    var showCategoryDropdown by remember { mutableStateOf(false) }
    var nameError by remember { mutableStateOf<String?>(null) }

    val allCategories = remember(customCategories) {
        val builtInNames = TradeFairConstants.businessCategories.map { it.name.lowercase() }.toSet()
        val customs = customCategories
            .filter { it.name.lowercase() !in builtInNames }
            .map { CategoryInfo(it.name, Icons.Filled.Category, it.categoryGroup) }
        TradeFairConstants.businessCategories + customs
    }

    val selectedCatInfo = remember(category, allCategories) {
        allCategories.firstOrNull { it.name.equals(category, ignoreCase = true) }
    }

    AuthLayoutScaffold(
        showBack = true,
        onBack = onBack,
        title = "Storefront details",
        subtitle = "Set up your business name, trade category, location, and staffing.",
        footer = {
            Button(
                onClick = {
                    if (name.isBlank()) {
                        nameError = "Enter your business or storefront name."
                    } else {
                        onSave(
                            name.trim(),
                            type,
                            category.ifBlank { "General Merchandise / Other" },
                            state.trim(),
                            lga.trim(),
                            position,
                            market.trim(),
                            hasEmployees,
                            employeeCount,
                        )
                    }
                },
                modifier = Modifier
                    .fillMaxWidth()
                    .height(52.dp)
                    .testTag("biz_setup_save_button"),
                shape = RoundedCornerShape(12.dp),
            ) {
                Text(
                    "Save & Continue",
                    style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.Bold),
                )
                Spacer(Modifier.width(8.dp))
                Icon(Icons.AutoMirrored.Filled.ArrowForward, contentDescription = null, modifier = Modifier.size(18.dp))
            }
        },
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(16.dp)) {
            // Business Name
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(
                    "Business Name",
                    style = MaterialTheme.typography.labelLarge.copy(fontSize = 13.sp, fontWeight = FontWeight.SemiBold),
                    color = MaterialTheme.colorScheme.onSurface,
                )
                OutlinedTextField(
                    value = name,
                    onValueChange = {
                        name = it
                        nameError = null
                    },
                    placeholder = { Text("e.g. Adaeze Cold Room") },
                    leadingIcon = { Icon(Icons.Filled.Storefront, contentDescription = null) },
                    isError = nameError != null,
                    supportingText = nameError?.let { { Text(it) } },
                    singleLine = true,
                    shape = RoundedCornerShape(12.dp),
                    colors = tradeFairAuthFieldColors(),
                    modifier = Modifier
                        .fillMaxWidth()
                        .testTag("biz_name_input"),
                )
            }

            // How do you sell?
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    "How do you sell?",
                    style = MaterialTheme.typography.labelLarge.copy(fontSize = 13.sp, fontWeight = FontWeight.SemiBold),
                    color = MaterialTheme.colorScheme.onSurface,
                )
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    TradeFairConstants.businessTypes.forEach { option ->
                        val isSelected = type == option
                        val shortLabel = when {
                            option.contains("Retail", ignoreCase = true) && !option.contains("Both", ignoreCase = true) -> "Retailer"
                            option.contains("Wholesale", ignoreCase = true) && !option.contains("Both", ignoreCase = true) -> "Wholesaler"
                            else -> "Both"
                        }
                        Surface(
                            onClick = { type = option },
                            shape = RoundedCornerShape(12.dp),
                            color = if (isSelected) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surface,
                            border = BorderStroke(
                                width = if (isSelected) 1.5.dp else 1.dp,
                                color = if (isSelected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant,
                            ),
                            modifier = Modifier
                                .weight(1f)
                                .heightIn(min = 48.dp),
                        ) {
                            Box(contentAlignment = Alignment.Center, modifier = Modifier.padding(vertical = 12.dp)) {
                                Text(
                                    text = shortLabel,
                                    style = MaterialTheme.typography.labelMedium.copy(
                                        fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Medium,
                                    ),
                                    color = if (isSelected) MaterialTheme.colorScheme.onPrimaryContainer
                                    else MaterialTheme.colorScheme.onSurface,
                                )
                            }
                        }
                    }
                }
            }

            // Category
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(
                    "Trade Category",
                    style = MaterialTheme.typography.labelLarge.copy(fontSize = 13.sp, fontWeight = FontWeight.SemiBold),
                    color = MaterialTheme.colorScheme.onSurface,
                )
                Surface(
                    onClick = { showCategoryDropdown = true },
                    shape = RoundedCornerShape(12.dp),
                    color = MaterialTheme.colorScheme.surface,
                    border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                    modifier = Modifier
                        .fillMaxWidth()
                        .testTag("biz_category_dropdown"),
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 14.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        Icon(
                            imageVector = selectedCatInfo?.icon ?: Icons.Filled.Category,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.primary,
                            modifier = Modifier.size(20.dp),
                        )
                        Text(
                            text = category.ifBlank { "Select business category" },
                            style = MaterialTheme.typography.bodyMedium,
                            color = if (category.isNotBlank()) MaterialTheme.colorScheme.onSurface
                            else MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.weight(1f),
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                        Icon(
                            imageVector = Icons.Filled.ArrowDropDown,
                            contentDescription = "Open category dropdown",
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }

            // Shop Operating Location
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    "Shop Operating Location",
                    style = MaterialTheme.typography.labelLarge.copy(fontSize = 13.sp, fontWeight = FontWeight.SemiBold),
                    color = MaterialTheme.colorScheme.onSurface,
                )
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    TradeFairConstants.shopPositions.forEach { pos ->
                        val isSelected = position == pos
                        Surface(
                            onClick = { position = pos },
                            shape = RoundedCornerShape(12.dp),
                            color = if (isSelected) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surface,
                            border = BorderStroke(
                                width = if (isSelected) 1.5.dp else 1.dp,
                                color = if (isSelected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant,
                            ),
                            modifier = Modifier
                                .weight(1f)
                                .heightIn(min = 48.dp),
                        ) {
                            Box(contentAlignment = Alignment.Center, modifier = Modifier.padding(vertical = 12.dp, horizontal = 4.dp)) {
                                Text(
                                    text = pos,
                                    style = MaterialTheme.typography.labelSmall.copy(
                                        fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Medium,
                                    ),
                                    color = if (isSelected) MaterialTheme.colorScheme.onPrimaryContainer
                                    else MaterialTheme.colorScheme.onSurface,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                        }
                    }
                }
            }

            // State & LGA
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(
                        "State",
                        style = MaterialTheme.typography.labelLarge.copy(fontSize = 13.sp, fontWeight = FontWeight.SemiBold),
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    OutlinedTextField(
                        value = state,
                        onValueChange = { state = it },
                        placeholder = { Text("e.g. Lagos") },
                        singleLine = true,
                        shape = RoundedCornerShape(12.dp),
                        colors = tradeFairAuthFieldColors(),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(
                        "LGA / District",
                        style = MaterialTheme.typography.labelLarge.copy(fontSize = 13.sp, fontWeight = FontWeight.SemiBold),
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    OutlinedTextField(
                        value = lga,
                        onValueChange = { lga = it },
                        placeholder = { Text("e.g. Ikeja") },
                        singleLine = true,
                        shape = RoundedCornerShape(12.dp),
                        colors = tradeFairAuthFieldColors(),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }

            // Street or Market name
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(
                    when (position) {
                        "Inside Market" -> "Market Name"
                        "On a Street" -> "Street Name & Address"
                        else -> "Road / Plaza Name"
                    },
                    style = MaterialTheme.typography.labelLarge.copy(fontSize = 13.sp, fontWeight = FontWeight.SemiBold),
                    color = MaterialTheme.colorScheme.onSurface,
                )
                OutlinedTextField(
                    value = market,
                    onValueChange = { market = it },
                    placeholder = {
                        Text(
                            when (position) {
                                "Inside Market" -> "e.g. Computer Village"
                                "On a Street" -> "e.g. 14 Awolowo Way"
                                else -> "e.g. Oshodi Express"
                            },
                        )
                    },
                    leadingIcon = { Icon(Icons.Filled.LocationOn, contentDescription = null) },
                    singleLine = true,
                    shape = RoundedCornerShape(12.dp),
                    colors = tradeFairAuthFieldColors(),
                    modifier = Modifier.fillMaxWidth(),
                )
            }

            // Map preview box
            Surface(
                shape = RoundedCornerShape(12.dp),
                color = MaterialTheme.colorScheme.surfaceContainerLow,
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(110.dp),
            ) {
                Box(
                    modifier = Modifier.fillMaxSize(),
                    contentAlignment = Alignment.Center,
                ) {
                    Column(
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                        modifier = Modifier.padding(12.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Filled.LocationOn,
                            contentDescription = "Map location",
                            tint = MaterialTheme.colorScheme.primary,
                            modifier = Modifier.size(24.dp),
                        )
                        Text(
                            text = if (market.isNotBlank()) "$market, $state" else "Google Maps · Pin your shop location",
                            style = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.Medium),
                            color = MaterialTheme.colorScheme.onSurface,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                }
            }

            // Employees
            Surface(
                shape = RoundedCornerShape(12.dp),
                color = MaterialTheme.colorScheme.surface,
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(
                    modifier = Modifier.padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                "Add employees or staff",
                                style = MaterialTheme.typography.bodyMedium.copy(fontWeight = FontWeight.SemiBold),
                                color = MaterialTheme.colorScheme.onSurface,
                            )
                            Text(
                                "Allow staff members to log sales under your storefront.",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        Switch(
                            checked = hasEmployees,
                            onCheckedChange = { hasEmployees = it },
                        )
                    }

                    if (hasEmployees) {
                        HorizontalDivider(color = TradeFairTheme.extended.divider)
                        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            Text(
                                "Staff count",
                                style = MaterialTheme.typography.labelMedium.copy(fontWeight = FontWeight.SemiBold),
                                color = MaterialTheme.colorScheme.onSurface,
                            )
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                listOf(1, 2, 5, 10, 20).forEach { count ->
                                    val isSelected = employeeCount == count
                                    Surface(
                                        onClick = { employeeCount = count },
                                        shape = RoundedCornerShape(10.dp),
                                        color = if (isSelected) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surface,
                                        border = BorderStroke(
                                            width = if (isSelected) 1.5.dp else 1.dp,
                                            color = if (isSelected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant,
                                        ),
                                        modifier = Modifier
                                            .weight(1f)
                                            .height(40.dp),
                                    ) {
                                        Box(contentAlignment = Alignment.Center) {
                                            Text(
                                                text = if (count >= 20) "20+" else "$count",
                                                style = MaterialTheme.typography.labelMedium.copy(
                                                    fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Medium,
                                                ),
                                                color = if (isSelected) MaterialTheme.colorScheme.onPrimaryContainer
                                                else MaterialTheme.colorScheme.onSurface,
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
    }

    if (showCategoryDropdown) {
        CategoryPickerDialog(
            categories = allCategories,
            selectedCategory = category,
            onDismiss = { showCategoryDropdown = false },
            onSelect = { chosen ->
                category = chosen
                showCategoryDropdown = false
            },
            onAddCustom = { newName, group ->
                onAddCustomCategory(newName, group)
                category = newName
                showCategoryDropdown = false
            },
        )
    }
}

@Composable
private fun CategoryPickerDialog(
    categories: List<CategoryInfo>,
    selectedCategory: String,
    onDismiss: () -> Unit,
    onSelect: (String) -> Unit,
    onAddCustom: (name: String, group: String) -> Unit,
) {
    var query by remember { mutableStateOf("") }
    var groupFilter by remember { mutableStateOf("All") }
    var newCategoryGroup by remember { mutableStateOf(TradeFairConstants.GROUP_PRODUCTS) }

    val trimmedQuery = query.trim()
    val filtered = remember(categories, trimmedQuery, groupFilter) {
        categories.filter { cat ->
            val matchesGroup = groupFilter == "All" || cat.group == groupFilter
            val matchesQuery = trimmedQuery.isEmpty() ||
                cat.name.contains(trimmedQuery, ignoreCase = true) ||
                cat.group.contains(trimmedQuery, ignoreCase = true)
            matchesGroup && matchesQuery
        }
    }
    val exactMatchExists = remember(categories, trimmedQuery) {
        trimmedQuery.isNotEmpty() && categories.any { it.name.equals(trimmedQuery, ignoreCase = true) }
    }

    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Surface(
            shape = RoundedCornerShape(24.dp),
            color = MaterialTheme.colorScheme.surface,
            tonalElevation = 6.dp,
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 28.dp)
                .widthIn(max = 520.dp)
                .heightIn(max = 640.dp),
        ) {
            Column(modifier = Modifier.fillMaxWidth()) {
                // Header
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .emeraldHeroBackground(showPavilionArt = false)
                        .padding(start = 18.dp, end = 8.dp, top = 14.dp, bottom = 14.dp),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = "Select business category",
                                style = MaterialTheme.typography.titleLarge.copy(fontWeight = FontWeight.Bold),
                                color = Color.White,
                            )
                            Text(
                                text = "Search products, services, or add your own",
                                style = MaterialTheme.typography.bodySmall,
                                color = Color.White.copy(alpha = 0.84f),
                            )
                        }
                        IconButton(onClick = onDismiss) {
                            Icon(Icons.Filled.Close, contentDescription = "Close", tint = Color.White)
                        }
                    }
                }

                // Search bar
                OutlinedTextField(
                    value = query,
                    onValueChange = { query = it },
                    placeholder = { Text("Search e.g. Logistics, Bakery, Salon…") },
                    leadingIcon = { Icon(Icons.Filled.Search, contentDescription = null) },
                    trailingIcon = {
                        if (query.isNotEmpty()) {
                            IconButton(onClick = { query = "" }) {
                                Icon(Icons.Filled.Close, contentDescription = "Clear search")
                            }
                        }
                    },
                    singleLine = true,
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 10.dp)
                        .testTag("category_search_input"),
                )

                // Group filter chips
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 4.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    listOf("All", TradeFairConstants.GROUP_PRODUCTS, TradeFairConstants.GROUP_SERVICES).forEach { tab ->
                        FilterChip(
                            selected = groupFilter == tab,
                            onClick = { groupFilter = tab },
                            colors = FilterChipDefaults.filterChipColors(
                                selectedContainerColor = MaterialTheme.colorScheme.primary,
                                selectedLabelColor = MaterialTheme.colorScheme.onPrimary,
                            ),
                            label = {
                                Text(
                                    when (tab) {
                                        TradeFairConstants.GROUP_PRODUCTS -> "Products"
                                        else -> tab
                                    },
                                )
                            },
                        )
                    }
                }

                HorizontalDivider(color = TradeFairTheme.extended.divider, modifier = Modifier.padding(top = 4.dp))

                LazyColumn(
                    modifier = Modifier
                        .fillMaxWidth()
                        .weight(1f),
                ) {
                    // Offer "Add custom category" immediately if typed query isn't already in list
                    if (trimmedQuery.length >= 2 && !exactMatchExists) {
                        item(key = "add_custom_banner") {
                            Surface(
                                shape = RoundedCornerShape(14.dp),
                                color = MaterialTheme.colorScheme.secondaryContainer,
                                border = BorderStroke(1.dp, MaterialTheme.colorScheme.primary.copy(alpha = 0.4f)),
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 14.dp, vertical = 10.dp),
                            ) {
                                Column(
                                    modifier = Modifier.padding(12.dp),
                                    verticalArrangement = Arrangement.spacedBy(8.dp),
                                ) {
                                    Text(
                                        text = "Category not found — add \"$trimmedQuery\"?",
                                        style = MaterialTheme.typography.titleSmall.copy(fontWeight = FontWeight.Bold),
                                        color = MaterialTheme.colorScheme.onSecondaryContainer,
                                    )
                                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                        listOf(TradeFairConstants.GROUP_PRODUCTS, TradeFairConstants.GROUP_SERVICES).forEach { g ->
                                            FilterChip(
                                                selected = newCategoryGroup == g,
                                                onClick = { newCategoryGroup = g },
                                                label = { Text(if (g == TradeFairConstants.GROUP_PRODUCTS) "Product / Trade" else "Service") },
                                            )
                                        }
                                    }
                                    Button(
                                        onClick = { onAddCustom(trimmedQuery, newCategoryGroup) },
                                        shape = RoundedCornerShape(10.dp),
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .height(44.dp)
                                            .testTag("add_custom_category_button"),
                                    ) {
                                        Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.size(18.dp))
                                        Spacer(Modifier.width(6.dp))
                                        Text("Save & use \"$trimmedQuery\"")
                                    }
                                }
                            }
                        }
                    }

                    val grouped = filtered.groupBy { it.group }
                    grouped.forEach { (groupName, itemsInGroup) ->
                        item(key = "hdr_$groupName") {
                            Text(
                                text = groupName.uppercase(),
                                style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Bold),
                                color = MaterialTheme.colorScheme.primary,
                                modifier = Modifier.padding(start = 18.dp, end = 18.dp, top = 12.dp, bottom = 4.dp),
                            )
                        }
                        items(itemsInGroup, key = { "${it.group}_${it.name}" }) { cat ->
                            val isSelected = cat.name.equals(selectedCategory, ignoreCase = true)
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clickable { onSelect(cat.name) }
                                    .background(
                                        if (isSelected) MaterialTheme.colorScheme.primary.copy(alpha = 0.09f)
                                        else MaterialTheme.colorScheme.surface,
                                    )
                                    .padding(horizontal = 16.dp, vertical = 12.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(12.dp),
                            ) {
                                Icon(
                                    imageVector = cat.icon,
                                    contentDescription = null,
                                    tint = if (isSelected) MaterialTheme.colorScheme.primary
                                    else MaterialTheme.colorScheme.onSurfaceVariant,
                                    modifier = Modifier.size(20.dp),
                                )
                                Text(
                                    text = cat.name,
                                    style = MaterialTheme.typography.bodyMedium.copy(
                                        fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Normal,
                                    ),
                                    color = MaterialTheme.colorScheme.onSurface,
                                    modifier = Modifier.weight(1f),
                                )
                                if (isSelected) {
                                    Icon(
                                        imageVector = Icons.Filled.Check,
                                        contentDescription = "Selected",
                                        tint = MaterialTheme.colorScheme.primary,
                                        modifier = Modifier.size(18.dp),
                                    )
                                }
                            }
                            HorizontalDivider(
                                color = TradeFairTheme.extended.divider.copy(alpha = 0.6f),
                                modifier = Modifier.padding(start = 48.dp),
                            )
                        }
                    }

                    if (filtered.isEmpty() && trimmedQuery.length < 2) {
                        item {
                            Text(
                                text = "Type at least 2 characters to add a new custom category.",
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(24.dp),
                            )
                        }
                    }
                }
            }
        }
    }
}
