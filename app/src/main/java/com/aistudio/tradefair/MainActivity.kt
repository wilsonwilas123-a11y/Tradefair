package com.aistudio.tradefair

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBars
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.ui.Alignment
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.windowsizeclass.ExperimentalMaterial3WindowSizeClassApi
import androidx.compose.material3.windowsizeclass.WindowWidthSizeClass
import androidx.compose.material3.windowsizeclass.calculateWindowSizeClass
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.NavDestination.Companion.hasRoute
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.toRoute
import com.aistudio.tradefair.data.local.SessionLockManager
import com.aistudio.tradefair.ui.TradeFairViewModel
import com.aistudio.tradefair.ui.components.MainTab
import com.aistudio.tradefair.ui.components.TradeFairBottomBar
import com.aistudio.tradefair.ui.components.TradeFairMark
import com.aistudio.tradefair.ui.components.TradeFairNavigationRail
import com.aistudio.tradefair.ui.components.emeraldHeroBackground
import com.aistudio.tradefair.ui.navigation.Route
import com.aistudio.tradefair.ui.screens.AssistantScreen
import com.aistudio.tradefair.ui.screens.AuthScreen
import com.aistudio.tradefair.ui.screens.BusinessDashboardScreen
import com.aistudio.tradefair.ui.screens.BusinessSetupScreen
import com.aistudio.tradefair.ui.screens.CalculatorScreen
import com.aistudio.tradefair.ui.screens.ChatInboxScreen
import com.aistudio.tradefair.ui.screens.ChatThreadScreen
import com.aistudio.tradefair.ui.screens.DebtLedgerScreen
import com.aistudio.tradefair.ui.screens.DiscoverScreen
import com.aistudio.tradefair.ui.screens.InsightsScreen
import com.aistudio.tradefair.ui.screens.InventoryScreen
import com.aistudio.tradefair.ui.screens.LanguageSettingsScreen
import com.aistudio.tradefair.ui.screens.LaunchIntroScreen
import com.aistudio.tradefair.ui.screens.ListingDetailScreen
import com.aistudio.tradefair.ui.screens.MarketplaceFeedScreen
import com.aistudio.tradefair.ui.screens.MyListingsScreen
import com.aistudio.tradefair.ui.screens.NotificationsScreen
import com.aistudio.tradefair.ui.screens.OrdersScreen
import com.aistudio.tradefair.ui.screens.PayoutAccountScreen
import com.aistudio.tradefair.ui.screens.ProfileHubScreen
import com.aistudio.tradefair.ui.screens.QuickUnlockScreen
import com.aistudio.tradefair.ui.screens.RecordSaleScreen
import com.aistudio.tradefair.ui.screens.RoleSelectionScreen
import com.aistudio.tradefair.ui.screens.SecurityCenterScreen
import com.aistudio.tradefair.ui.screens.SellerStorefrontScreen
import com.aistudio.tradefair.ui.screens.SettingsScreen
import com.aistudio.tradefair.ui.screens.TeamAccessScreen
import com.aistudio.tradefair.ui.screens.WatchlistScreen
import com.aistudio.tradefair.ui.theme.TradeFairAppTheme
import com.aistudio.tradefair.util.LocalAppStrings
import com.aistudio.tradefair.util.stringsForLocale

class MainActivity : ComponentActivity() {
    @OptIn(ExperimentalMaterial3WindowSizeClassApi::class)
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()

        val appContainer = (application as TradeFairApplication).container

        setContent {
            val windowSizeClass = calculateWindowSizeClass(this)
            val isExpanded = windowSizeClass.widthSizeClass == WindowWidthSizeClass.Expanded

            val viewModel: TradeFairViewModel = viewModel(
                factory = TradeFairViewModel.factory(
                    repository = appContainer.repository,
                    preferences = appContainer.preferences,
                    tokenVault = appContainer.tokenVault,
                    apiClient = appContainer.apiClient,
                ),
            )
            val prefs by viewModel.prefs.collectAsStateWithLifecycle()
            var hasHeroHeader by remember { mutableStateOf(false) }

            TradeFairAppTheme(
                preference = prefs.themePreference,
                forceDarkStatusBarHeader = hasHeroHeader,
            ) {
                CompositionLocalProvider(LocalAppStrings provides stringsForLocale(prefs.localeCode)) {
                    TradeFairRootApp(
                        viewModel = viewModel,
                        isExpanded = isExpanded,
                        onHeroHeaderChanged = { hasHeroHeader = it },
                    )
                }
            }
        }
    }

    override fun onStart() {
        super.onStart()
        (application as? TradeFairApplication)?.container?.motionCollector?.start()
    }

    override fun onStop() {
        (application as? TradeFairApplication)?.container?.motionCollector?.stop()
        super.onStop()
    }
}

@Composable
private fun TradeFairRootApp(
    viewModel: TradeFairViewModel,
    isExpanded: Boolean,
    onHeroHeaderChanged: (Boolean) -> Unit,
) {
    val navController = rememberNavController()
    val snackbarHostState = remember { SnackbarHostState() }

    val initialPrefs by viewModel.initialPrefs.collectAsStateWithLifecycle()
    val loadedPrefs = initialPrefs
    if (loadedPrefs == null) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .emeraldHeroBackground(showPavilionArt = true),
            contentAlignment = Alignment.Center,
        ) {
            TradeFairMark(size = androidx.compose.ui.unit.Dp(82f))
        }
        return
    }

    val prefs by viewModel.prefs.collectAsStateWithLifecycle()
    val sellers by viewModel.sellers.collectAsStateWithLifecycle()
    val listings by viewModel.listings.collectAsStateWithLifecycle()
    val products by viewModel.products.collectAsStateWithLifecycle()
    val sales by viewModel.sales.collectAsStateWithLifecycle()
    val debts by viewModel.debts.collectAsStateWithLifecycle()
    val suppliers by viewModel.suppliers.collectAsStateWithLifecycle()
    val expenses by viewModel.expenses.collectAsStateWithLifecycle()
    val orders by viewModel.orders.collectAsStateWithLifecycle()
    val conversations by viewModel.conversations.collectAsStateWithLifecycle()
    val watchlist by viewModel.watchlist.collectAsStateWithLifecycle()
    val notifications by viewModel.notifications.collectAsStateWithLifecycle()
    val teamMembers by viewModel.teamMembers.collectAsStateWithLifecycle()
    val customCategories by viewModel.customCategories.collectAsStateWithLifecycle()
    val backendBaseUrl by viewModel.backendBaseUrl.collectAsStateWithLifecycle()
    val backendConnected by viewModel.backendConnected.collectAsStateWithLifecycle()
    val backendStatusText by viewModel.backendStatusText.collectAsStateWithLifecycle()
    val clockOffsetSeconds by viewModel.clockOffsetSeconds.collectAsStateWithLifecycle()
    val remoteSessions by viewModel.remoteSessions.collectAsStateWithLifecycle()
    val toastMessage by viewModel.toastMessage.collectAsStateWithLifecycle()

    LaunchedEffect(toastMessage) {
        val message = toastMessage
        if (message != null) {
            snackbarHostState.showSnackbar(message)
            viewModel.clearToast()
        }
    }

    val savedIds = remember(watchlist) { watchlist.map { it.listingId }.toSet() }
    val unreadChatCount = remember(conversations) { conversations.sumOf { it.unreadCount } }
    val unreadNotifications = remember(notifications) { notifications.count { !it.isRead } }
    val followingCount = remember(sellers) { sellers.count { it.isFollowed } }

    var selectedAuthRole by rememberSaveable { mutableStateOf("business") }

    val backStackEntry by navController.currentBackStackEntryAsState()
    val currentDest = backStackEntry?.destination

    val currentTab: MainTab? = when {
        currentDest?.hasRoute<Route.Feed>() == true -> MainTab.FEED
        currentDest?.hasRoute<Route.Discover>() == true -> MainTab.DISCOVER
        currentDest?.hasRoute<Route.ChatInbox>() == true -> MainTab.CHAT
        currentDest?.hasRoute<Route.Profile>() == true -> MainTab.PROFILE
        currentDest?.hasRoute<Route.BusinessHome>() == true -> MainTab.BUSINESS
        else -> null
    }

    val showChrome = currentTab != null

    val onSelectTab: (MainTab) -> Unit = { tab ->
        val route: Route = when (tab) {
            MainTab.FEED -> Route.Feed
            MainTab.DISCOVER -> Route.Discover
            MainTab.CHAT -> Route.ChatInbox
            MainTab.PROFILE -> Route.Profile
            MainTab.BUSINESS -> Route.BusinessHome
        }
        navController.navigate(route) {
            popUpTo(navController.graph.findStartDestination().id) {
                saveState = true
            }
            launchSingleTop = true
            restoreState = true
        }
    }

    val initialEntryDecision = remember {
        when {
            !loadedPrefs.hasCompletedIntro -> Route.LaunchIntro to false
            loadedPrefs.isSignedIn -> {
                val path = SessionLockManager.entryPath(
                    hasName = loadedPrefs.displayName.isNotBlank(),
                    hasVerifier = loadedPrefs.hasQuickUnlock,
                    lastOpenedAtMs = loadedPrefs.lockLastOpenedAtMs,
                )
                when (path) {
                    SessionLockManager.EntryPath.QUICK_UNLOCK -> Route.QuickUnlock to false
                    SessionLockManager.EntryPath.EXPIRED -> Route.Auth to true
                    SessionLockManager.EntryPath.FIRST_RUN -> {
                        val dest = if (loadedPrefs.buyerMode) Route.Feed else Route.BusinessHome
                        dest to false
                    }
                }
            }
            loadedPrefs.guestMode -> Route.Feed to false
            else -> Route.Auth to false
        }
    }
    val startDestination: Route = initialEntryDecision.first

    LaunchedEffect(Unit) {
        if (initialEntryDecision.second) {
            viewModel.signOut("Session expired after ${SessionLockManager.RETURN_WINDOW_DAYS} days. Please sign in again.")
        }
    }

    val openWorkspace = {
        viewModel.setBuyerMode(false)
        navController.navigate(Route.BusinessHome) {
            popUpTo(navController.graph.findStartDestination().id) {
                saveState = true
            }
            launchSingleTop = true
        }
    }

    val openBuyerProfile = {
        viewModel.setBuyerMode(true)
        navController.navigate(Route.Profile) {
            popUpTo(navController.graph.findStartDestination().id) {
                saveState = true
            }
            launchSingleTop = true
        }
    }

    val lockAppNow = {
        navController.navigate(Route.QuickUnlock) {
            popUpTo(0) { inclusive = true }
            launchSingleTop = true
        }
    }

    val performSignOut: (String) -> Unit = { msg ->
        viewModel.signOut(msg)
        navController.navigate(Route.Auth) {
            popUpTo(0) { inclusive = true }
            launchSingleTop = true
        }
    }

    Row(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.background),
    ) {
        if (isExpanded && showChrome && currentTab != null) {
            TradeFairNavigationRail(
                selectedTab = currentTab,
                isBuyerMode = prefs.buyerMode,
                onSelectTab = onSelectTab,
                onAssistantClick = { navController.navigate(Route.Assistant) },
            )
        }

        Scaffold(
            modifier = Modifier.weight(1f),
            contentWindowInsets = WindowInsets(0, 0, 0, 0),
            snackbarHost = { SnackbarHost(hostState = snackbarHostState) },
            bottomBar = {
                if (!isExpanded && showChrome && currentTab != null) {
                    TradeFairBottomBar(
                        selectedTab = currentTab,
                        isBuyerMode = prefs.buyerMode,
                        unreadChatCount = unreadChatCount,
                        onSelectTab = onSelectTab,
                        onAssistantClick = { navController.navigate(Route.Assistant) },
                    )
                }
            },
        ) { innerPadding ->
            val fullBleedHeroTab = currentDest?.hasRoute<Route.RoleSelection>() != true &&
                currentDest?.hasRoute<Route.Auth>() != true &&
                currentDest?.hasRoute<Route.QuickUnlock>() != true
            LaunchedEffect(fullBleedHeroTab) {
                onHeroHeaderChanged(fullBleedHeroTab)
            }
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(innerPadding),
            ) {
                NavHost(
                    navController = navController,
                    startDestination = startDestination,
                    enterTransition = {
                        fadeIn(tween(220, easing = FastOutSlowInEasing)) +
                            slideInHorizontally(tween(240, easing = FastOutSlowInEasing)) { it / 18 }
                    },
                    exitTransition = {
                        fadeOut(tween(180, easing = FastOutSlowInEasing))
                    },
                    popEnterTransition = {
                        fadeIn(tween(200, easing = FastOutSlowInEasing))
                    },
                    popExitTransition = {
                        fadeOut(tween(200, easing = FastOutSlowInEasing)) +
                            slideOutHorizontally(tween(220, easing = FastOutSlowInEasing)) { it / 16 }
                    },
                ) {
                    composable<Route.LaunchIntro> {
                        LaunchIntroScreen(
                            onEnterMarketplace = {
                                viewModel.completeIntro(asGuest = true)
                                navController.navigate(Route.Feed) {
                                    popUpTo(Route.LaunchIntro) { inclusive = true }
                                }
                            },
                            onGetStarted = {
                                navController.navigate(Route.RoleSelection)
                            },
                        )
                    }

                    composable<Route.RoleSelection> {
                        RoleSelectionScreen(
                            onBack = {
                                if (!navController.popBackStack()) {
                                    navController.navigate(Route.LaunchIntro) {
                                        popUpTo(0) { inclusive = true }
                                    }
                                }
                            },
                            onContinue = { role ->
                                selectedAuthRole = role
                                navController.navigate(Route.Auth)
                            },
                            onSignInClick = {
                                selectedAuthRole = "business"
                                navController.navigate(Route.Auth)
                            },
                        )
                    }

                    composable<Route.Auth> {
                        AuthScreen(
                            role = selectedAuthRole,
                            initialName = if (prefs.isSignedIn) prefs.displayName else "",
                            initialEmail = if (prefs.isSignedIn) prefs.email else "",
                            initialPhone = if (prefs.isSignedIn) prefs.phone else "",
                            backendBaseUrl = backendBaseUrl,
                            onRequestPasswordReset = viewModel::requestPasswordReset,
                            onConfirmPasswordReset = viewModel::confirmPasswordReset,
                            onOAuthToken = { provider, idToken, fullName, email, avatarUrl ->
                                viewModel.signInWithOAuth(
                                    provider = provider,
                                    idToken = idToken,
                                    fullName = fullName,
                                    email = email,
                                    avatarUrl = avatarUrl,
                                    role = selectedAuthRole,
                                )
                            },
                            onOAuthCompleted = {
                                viewModel.completeIntro(asGuest = false)
                                if (selectedAuthRole == "business") {
                                    viewModel.setBuyerMode(false)
                                    navController.navigate(Route.BusinessSetup) {
                                        popUpTo(0) { inclusive = true }
                                    }
                                } else {
                                    viewModel.setBuyerMode(true)
                                    navController.navigate(Route.Feed) {
                                        popUpTo(0) { inclusive = true }
                                    }
                                }
                            },
                            onBack = {
                                if (!navController.popBackStack()) {
                                    navController.navigate(Route.LaunchIntro) {
                                        popUpTo(0) { inclusive = true }
                                    }
                                }
                            },
                            onAuthenticated = { name, email, phone, role, password ->
                                viewModel.completeIntro(asGuest = false)
                                viewModel.signIn(name, email, phone, role, password)
                                if (role == "business") {
                                    viewModel.setBuyerMode(false)
                                    navController.navigate(Route.BusinessSetup) {
                                        popUpTo(0) { inclusive = true }
                                    }
                                } else {
                                    viewModel.setBuyerMode(true)
                                    navController.navigate(Route.Feed) {
                                        popUpTo(0) { inclusive = true }
                                    }
                                }
                            },
                        )
                    }

                    composable<Route.QuickUnlock> {
                        QuickUnlockScreen(
                            prefs = prefs,
                            backendBaseUrl = backendBaseUrl,
                            onOAuthToken = { provider, idToken, fullName, email, avatarUrl ->
                                viewModel.signInWithOAuth(
                                    provider = provider,
                                    idToken = idToken,
                                    fullName = fullName,
                                    email = email,
                                    avatarUrl = avatarUrl,
                                    role = prefs.accountRole,
                                )
                            },
                            onVerifyPassword = viewModel::unlockWithPassword,
                            onUnlocked = {
                                val target = if (prefs.buyerMode) Route.Feed else Route.BusinessHome
                                navController.navigate(target) {
                                    popUpTo(0) { inclusive = true }
                                    launchSingleTop = true
                                }
                            },
                            onUseAnotherAccount = {
                                performSignOut("Signed out · use another account")
                            },
                        )
                    }

                    composable<Route.BusinessSetup> {
                        BusinessSetupScreen(
                            initialName = prefs.businessName,
                            initialType = prefs.businessType,
                            initialCategory = prefs.businessCategory,
                            initialState = prefs.businessState,
                            initialLga = prefs.businessLga,
                            initialPosition = prefs.shopPosition,
                            initialMarket = prefs.marketOrStreet,
                            initialHasEmployees = prefs.hasEmployees,
                            initialEmployeeCount = prefs.employeeCount,
                            customCategories = customCategories,
                            onAddCustomCategory = viewModel::addCustomCategory,
                            onBack = {
                                if (!navController.popBackStack()) {
                                    navController.navigate(Route.BusinessHome) {
                                        popUpTo(0) { inclusive = true }
                                    }
                                }
                            },
                            onSave = { name, type, category, state, lga, pos, market, hasEmp, empCount ->
                                viewModel.saveBusinessSetup(name, type, category, state, lga, pos, market, hasEmp, empCount)
                                viewModel.setBuyerMode(false)
                                navController.navigate(Route.BusinessHome) {
                                    popUpTo(Route.BusinessSetup) { inclusive = true }
                                }
                            },
                        )
                    }

                    composable<Route.Feed> {
                        MarketplaceFeedScreen(
                            listings = listings,
                            savedIds = savedIds,
                            location = prefs.location,
                            unreadNotifications = unreadNotifications,
                            onUpdateLocation = viewModel::setLocation,
                            onListingClick = { id -> navController.navigate(Route.ListingDetail(id)) },
                            onToggleSave = viewModel::toggleWatchlist,
                            onOpenNotifications = { navController.navigate(Route.Notifications) },
                            onOpenDiscover = { onSelectTab(MainTab.DISCOVER) },
                            onOpenBusinessWorkspace = openWorkspace,
                        )
                    }

                    composable<Route.Discover> {
                        DiscoverScreen(
                            sellers = sellers,
                            listings = listings,
                            savedIds = savedIds,
                            onSellerClick = { code -> navController.navigate(Route.SellerStorefront(code)) },
                            onChatSeller = { seller ->
                                viewModel.startChatWithSeller(
                                    sellerCode = seller.sellerCode,
                                    sellerName = seller.name,
                                    subtitle = "${seller.marketHub}, ${seller.city}",
                                ) { convId ->
                                    navController.navigate(
                                        Route.ChatThread(
                                            conversationId = convId,
                                            title = seller.name,
                                            subtitle = "${seller.marketHub}, ${seller.city}",
                                        ),
                                    )
                                }
                            },
                            onListingClick = { id -> navController.navigate(Route.ListingDetail(id)) },
                            onToggleSave = viewModel::toggleWatchlist,
                        )
                    }

                    composable<Route.ListingDetail> { entry ->
                        val args = entry.toRoute<Route.ListingDetail>()
                        val listing by remember(args.listingId) {
                            viewModel.observeListing(args.listingId)
                        }.collectAsStateWithLifecycle(initialValue = null)

                        ListingDetailScreen(
                            listing = listing,
                            isSaved = savedIds.contains(args.listingId),
                            onBack = { navController.popBackStack() },
                            onToggleSave = viewModel::toggleWatchlist,
                            onOpenSeller = { code -> navController.navigate(Route.SellerStorefront(code)) },
                            onChatSeller = { item ->
                                viewModel.startChatWithSeller(
                                    sellerCode = item.sellerCode,
                                    sellerName = item.sellerName,
                                    subtitle = item.sellerCity,
                                ) { convId ->
                                    navController.navigate(
                                        Route.ChatThread(
                                            conversationId = convId,
                                            title = item.sellerName,
                                            subtitle = item.sellerCity,
                                        ),
                                    )
                                }
                            },
                            onPlaceOrder = { item, qty, unitPrice, note ->
                                viewModel.placeOrder(item, qty, unitPrice, note) {
                                    navController.navigate(Route.Orders)
                                }
                            },
                        )
                    }

                    composable<Route.SellerStorefront> { entry ->
                        val args = entry.toRoute<Route.SellerStorefront>()
                        val seller by remember(args.sellerCode) {
                            viewModel.observeSeller(args.sellerCode)
                        }.collectAsStateWithLifecycle(initialValue = null)
                        val sellerListings by remember(args.sellerCode) {
                            viewModel.observeListingsBySeller(args.sellerCode)
                        }.collectAsStateWithLifecycle(initialValue = emptyList())

                        SellerStorefrontScreen(
                            seller = seller,
                            sellerListings = sellerListings,
                            savedIds = savedIds,
                            onBack = { navController.popBackStack() },
                            onToggleFollow = viewModel::toggleFollow,
                            onChatSeller = { s ->
                                viewModel.startChatWithSeller(
                                    sellerCode = s.sellerCode,
                                    sellerName = s.name,
                                    subtitle = "${s.marketHub}, ${s.city}",
                                ) { convId ->
                                    navController.navigate(
                                        Route.ChatThread(
                                            conversationId = convId,
                                            title = s.name,
                                            subtitle = "${s.marketHub}, ${s.city}",
                                        ),
                                    )
                                }
                            },
                            onListingClick = { id -> navController.navigate(Route.ListingDetail(id)) },
                            onToggleSave = viewModel::toggleWatchlist,
                        )
                    }

                    composable<Route.BusinessHome> {
                        BusinessDashboardScreen(
                            businessName = prefs.businessName,
                            displayName = prefs.displayName,
                            sales = sales,
                            products = products,
                            debts = debts,
                            notifications = notifications,
                            onRecordSale = { navController.navigate(Route.RecordSale) },
                            onInventory = { navController.navigate(Route.Inventory) },
                            onOrders = { navController.navigate(Route.Orders) },
                            onMarketplace = { onSelectTab(MainTab.FEED) },
                            onDebtLedger = { navController.navigate(Route.DebtLedger) },
                            onInsights = { navController.navigate(Route.Insights) },
                            onCalculator = { navController.navigate(Route.Calculator) },
                            onMyListings = { navController.navigate(Route.MyListings) },
                            onPayoutAccount = { navController.navigate(Route.PayoutAccount) },
                            onTeamAccess = { navController.navigate(Route.TeamAccess) },
                            onAssistant = { navController.navigate(Route.Assistant) },
                            onLanguage = { navController.navigate(Route.LanguageSettings) },
                            onSettings = { navController.navigate(Route.Settings) },
                            onNotifications = { navController.navigate(Route.Notifications) },
                            onOpenProfile = {
                                navController.navigate(Route.Profile) {
                                    launchSingleTop = true
                                }
                            },
                            onSwitchToBuyer = openBuyerProfile,
                        )
                    }

                    composable<Route.ChatInbox> {
                        ChatInboxScreen(
                            conversations = conversations,
                            onConversationClick = { conv ->
                                viewModel.markConversationRead(conv.id)
                                navController.navigate(
                                    Route.ChatThread(
                                        conversationId = conv.id,
                                        title = conv.counterpartName,
                                        subtitle = conv.counterpartSubtitle,
                                    ),
                                )
                            },
                        )
                    }

                    composable<Route.ChatThread> { entry ->
                        val args = entry.toRoute<Route.ChatThread>()
                        val messages by remember(args.conversationId) {
                            viewModel.observeMessages(args.conversationId)
                        }.collectAsStateWithLifecycle(initialValue = emptyList())

                        LaunchedEffect(args.conversationId) {
                            viewModel.markConversationRead(args.conversationId)
                        }

                        ChatThreadScreen(
                            title = args.title,
                            subtitle = args.subtitle,
                            messages = messages,
                            onBack = { navController.popBackStack() },
                            onSendMessage = { body -> viewModel.sendMessage(args.conversationId, body) },
                        )
                    }

                    composable<Route.Profile> {
                        ProfileHubScreen(
                            prefs = prefs,
                            savedCount = watchlist.size,
                            ordersCount = orders.size,
                            followingCount = followingCount,
                            onBack = if (!prefs.buyerMode) {
                                { navController.popBackStack() }
                            } else null,
                            onWatchlist = { navController.navigate(Route.Watchlist) },
                            onOrders = { navController.navigate(Route.Orders) },
                            onDiscover = { onSelectTab(MainTab.DISCOVER) },
                            onSettings = { navController.navigate(Route.Settings) },
                            onLanguage = { navController.navigate(Route.LanguageSettings) },
                            onAssistant = { navController.navigate(Route.Assistant) },
                            onBusinessSetup = { navController.navigate(Route.BusinessSetup) },
                            onSwitchToBusiness = openWorkspace,
                            onSetQuickUnlockPassword = { pw -> viewModel.enableQuickUnlock(pw) },
                            onLockAppNow = lockAppNow,
                            onSignOut = { performSignOut("Signed out safely") },
                            onOpenSecurityCenter = { navController.navigate(Route.SecurityCenter) },
                        )
                    }

                    composable<Route.RecordSale> {
                        RecordSaleScreen(
                            products = products,
                            recentSales = sales,
                            onBack = { navController.popBackStack() },
                            onQuickAddProduct = { name, saleMinor, onCreated ->
                                viewModel.quickAddProduct(name, saleMinor, onCreated)
                            },
                            onCompleteSale = { lines, method, customerName, onDone ->
                                viewModel.recordSale(lines, method, customerName, onDone)
                            },
                        )
                    }

                    composable<Route.Inventory> {
                        InventoryScreen(
                            products = products,
                            onBack = { navController.popBackStack() },
                            onAddProduct = viewModel::addProduct,
                            onReceiveStock = viewModel::receiveStock,
                            onAdjustStock = viewModel::adjustStock,
                        )
                    }

                    composable<Route.DebtLedger> {
                        DebtLedgerScreen(
                            debts = debts,
                            suppliers = suppliers,
                            expenses = expenses,
                            onBack = { navController.popBackStack() },
                            onAddDebt = viewModel::addDebt,
                            onPayDebt = viewModel::payDebt,
                            onAddSupplier = viewModel::addSupplier,
                            onAddExpense = viewModel::addExpense,
                        )
                    }

                    composable<Route.Orders> {
                        OrdersScreen(
                            orders = orders,
                            onBack = { navController.popBackStack() },
                            onUpdateStatus = viewModel::updateOrderStatus,
                        )
                    }

                    composable<Route.MyListings> {
                        MyListingsScreen(
                            listings = listings,
                            onBack = { navController.popBackStack() },
                            onPublish = viewModel::publishListing,
                            onDelete = viewModel::deleteListing,
                        )
                    }

                    composable<Route.Watchlist> {
                        WatchlistScreen(
                            items = watchlist,
                            onBack = { navController.popBackStack() },
                            onOpenListing = { id -> navController.navigate(Route.ListingDetail(id)) },
                            onRemove = viewModel::removeWatchlist,
                        )
                    }

                    composable<Route.Notifications> {
                        NotificationsScreen(
                            items = notifications,
                            onBack = { navController.popBackStack() },
                            onMarkAllRead = viewModel::markAllRead,
                        )
                    }

                    composable<Route.Insights> {
                        InsightsScreen(
                            sales = sales,
                            expenses = expenses,
                            onBack = { navController.popBackStack() },
                        )
                    }

                    composable<Route.Calculator> {
                        CalculatorScreen(onBack = { navController.popBackStack() })
                    }

                    composable<Route.Assistant> {
                        AssistantScreen(
                            voiceReadAloud = prefs.voiceReadAloud,
                            onBack = { navController.popBackStack() },
                            onAskQuestion = viewModel::askAssistant,
                        )
                    }

                    composable<Route.Settings> {
                        SettingsScreen(
                            prefs = prefs,
                            onBack = { navController.popBackStack() },
                            onSelectTheme = viewModel::setTheme,
                            onToggleVoiceTts = viewModel::setVoiceReadAloud,
                            onOpenLanguage = { navController.navigate(Route.LanguageSettings) },
                            onOpenPayout = { navController.navigate(Route.PayoutAccount) },
                            onOpenTeam = { navController.navigate(Route.TeamAccess) },
                            onOpenBusinessSetup = { navController.navigate(Route.BusinessSetup) },
                            onSetQuickUnlockPassword = { pw -> viewModel.enableQuickUnlock(pw) },
                            onLockAppNow = lockAppNow,
                            onSignOut = { performSignOut("Signed out safely") },
                            onOpenSecurityCenter = { navController.navigate(Route.SecurityCenter) },
                        )
                    }

                    composable<Route.SecurityCenter> {
                        SecurityCenterScreen(
                            backendBaseUrl = backendBaseUrl,
                            backendConnected = backendConnected,
                            backendStatusText = backendStatusText,
                            hasActiveRemoteSession = viewModel.hasActiveRemoteSession(),
                            hasSecurityPin = prefs.hasSecurityPin,
                            clockOffsetSeconds = clockOffsetSeconds,
                            sessions = remoteSessions,
                            onBack = { navController.popBackStack() },
                            onSaveBackendUrl = viewModel::updateBackendUrl,
                            onTestConnection = { viewModel.probeBackend(silent = false) },
                            onRefreshSessions = viewModel::refreshSessions,
                            onRevokeSession = viewModel::revokeSession,
                            onLogoutAllDevices = {
                                viewModel.logoutAllDevices {
                                    navController.navigate(Route.Auth) {
                                        popUpTo(0) { inclusive = true }
                                        launchSingleTop = true
                                    }
                                }
                            },
                            onSetPin = viewModel::saveSecurityPin,
                            onVerifyPin = viewModel::verifySecurityPin,
                        )
                    }

                    composable<Route.LanguageSettings> {
                        LanguageSettingsScreen(
                            currentLocale = prefs.localeCode,
                            onBack = { navController.popBackStack() },
                            onSelectLocale = viewModel::setLocale,
                        )
                    }

                    composable<Route.PayoutAccount> {
                        PayoutAccountScreen(
                            prefs = prefs,
                            onBack = { navController.popBackStack() },
                            onSave = viewModel::savePayoutAccount,
                        )
                    }

                    composable<Route.TeamAccess> {
                        TeamAccessScreen(
                            members = teamMembers,
                            onBack = { navController.popBackStack() },
                            onInvite = viewModel::inviteTeamMember,
                        )
                    }
                }
            }
        }
    }
}
