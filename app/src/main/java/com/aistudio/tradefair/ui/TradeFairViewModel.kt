package com.aistudio.tradefair.ui

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.aistudio.tradefair.data.BasketLine
import com.aistudio.tradefair.data.TradeFairRepository
import com.aistudio.tradefair.data.local.ChatMessageEntity
import com.aistudio.tradefair.data.local.ConversationEntity
import com.aistudio.tradefair.data.local.CustomCategoryEntity
import com.aistudio.tradefair.data.local.CustomerDebtEntity
import com.aistudio.tradefair.data.local.ExpenseEntity
import com.aistudio.tradefair.data.local.ListingEntity
import com.aistudio.tradefair.data.local.NotificationEntity
import com.aistudio.tradefair.data.local.OrderEntity
import com.aistudio.tradefair.data.local.PreferencesRepository
import com.aistudio.tradefair.data.local.ProductEntity
import com.aistudio.tradefair.data.local.SaleEntity
import com.aistudio.tradefair.data.local.SellerEntity
import com.aistudio.tradefair.data.local.SessionLockManager
import com.aistudio.tradefair.data.local.StockMovementEntity
import com.aistudio.tradefair.data.local.SupplierEntity
import com.aistudio.tradefair.data.local.TeamMemberEntity
import com.aistudio.tradefair.data.local.UserPrefs
import com.aistudio.tradefair.data.local.WatchlistEntity
import com.aistudio.tradefair.data.remote.ApiResult
import com.aistudio.tradefair.data.remote.BusinessSetupRequestDto
import com.aistudio.tradefair.data.remote.RemoteSessionDto
import com.aistudio.tradefair.data.remote.SecureTokenVault
import com.aistudio.tradefair.data.remote.TradeFairApiClient
import com.aistudio.tradefair.ui.theme.ThemePreference
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class TradeFairViewModel(
    private val repository: TradeFairRepository,
    private val preferences: PreferencesRepository,
    private val tokenVault: SecureTokenVault,
    private val apiClient: TradeFairApiClient,
) : ViewModel() {

    val initialPrefs: StateFlow<UserPrefs?> = preferences.prefsFlow
        .stateIn(viewModelScope, SharingStarted.Eagerly, null)

    val prefs: StateFlow<UserPrefs> = preferences.prefsFlow
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), UserPrefs())

    val sellers: StateFlow<List<SellerEntity>> = repository.observeSellers()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val listings: StateFlow<List<ListingEntity>> = repository.observeListings()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val products: StateFlow<List<ProductEntity>> = repository.observeProducts()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val sales: StateFlow<List<SaleEntity>> = repository.observeSales()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val debts: StateFlow<List<CustomerDebtEntity>> = repository.observeDebts()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val suppliers: StateFlow<List<SupplierEntity>> = repository.observeSuppliers()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val expenses: StateFlow<List<ExpenseEntity>> = repository.observeExpenses()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val orders: StateFlow<List<OrderEntity>> = repository.observeOrders()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val conversations: StateFlow<List<ConversationEntity>> = repository.observeConversations()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val watchlist: StateFlow<List<WatchlistEntity>> = repository.observeWatchlist()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val notifications: StateFlow<List<NotificationEntity>> = repository.observeNotifications()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val teamMembers: StateFlow<List<TeamMemberEntity>> = repository.observeTeamMembers()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val customCategories: StateFlow<List<CustomCategoryEntity>> = repository.observeCustomCategories()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    private val _backendBaseUrl = MutableStateFlow(tokenVault.getBackendBaseUrl())
    val backendBaseUrl: StateFlow<String> = _backendBaseUrl.asStateFlow()

    private val _backendConnected = MutableStateFlow(false)
    val backendConnected: StateFlow<Boolean> = _backendConnected.asStateFlow()

    private val _backendStatusText = MutableStateFlow(
        if (tokenVault.getBackendBaseUrl().isBlank()) "Running offline-first · set a FastAPI server URL to sync"
        else "Ready to connect to ${tokenVault.getBackendBaseUrl()}",
    )
    val backendStatusText: StateFlow<String> = _backendStatusText.asStateFlow()

    private val _clockOffsetSeconds = MutableStateFlow(tokenVault.serverClockOffsetSeconds)
    val clockOffsetSeconds: StateFlow<Long> = _clockOffsetSeconds.asStateFlow()

    private val _remoteSessions = MutableStateFlow<List<RemoteSessionDto>>(emptyList())
    val remoteSessions: StateFlow<List<RemoteSessionDto>> = _remoteSessions.asStateFlow()

    private val _toastMessage = MutableStateFlow<String?>(null)
    val toastMessage: StateFlow<String?> = _toastMessage.asStateFlow()

    init {
        viewModelScope.launch {
            repository.ensureSeeded()
            if (tokenVault.getBackendBaseUrl().isNotBlank()) {
                probeBackend(silent = true)
            }
        }
    }

    fun clearToast() {
        _toastMessage.value = null
    }

    fun showMessage(msg: String) {
        _toastMessage.value = msg
    }

    fun observeListing(id: String): Flow<ListingEntity?> = repository.observeListing(id)
    fun observeSeller(code: String): Flow<SellerEntity?> = repository.observeSeller(code)
    fun observeListingsBySeller(code: String): Flow<List<ListingEntity>> = repository.observeListingsBySeller(code)
    fun observeMessages(conversationId: String): Flow<List<ChatMessageEntity>> = repository.observeMessages(conversationId)
    fun observeMovements(productId: String): Flow<List<StockMovementEntity>> = repository.observeMovementsForProduct(productId)

    // Preferences & Session Lock
    fun completeIntro(asGuest: Boolean = false) = viewModelScope.launch { preferences.completeIntro(asGuest) }

    fun signIn(name: String, email: String, phone: String, role: String, password: String = "", onDone: () -> Unit = {}) =
        viewModelScope.launch {
            val verifier = if (password.isNotEmpty()) {
                withContext(Dispatchers.Default) { SessionLockManager.deriveVerifier(password) }
            } else null
            preferences.signIn(name, email, phone, role, verifier)

            // Attempt live backend login with PoW when a backend URL is configured
            var remoteNote = ""
            if (tokenVault.getBackendBaseUrl().isNotBlank() && password.isNotEmpty()) {
                val id = email.ifBlank { phone }
                when (val res = apiClient.login(id, password)) {
                    is ApiResult.Success -> {
                        _backendConnected.value = true
                        _clockOffsetSeconds.value = tokenVault.serverClockOffsetSeconds
                        _backendStatusText.value = "Authenticated with live backend (HMAC v2 active)"
                        remoteNote = " · synced"
                    }
                    else -> {
                        _backendConnected.value = false
                    }
                }
            }

            _toastMessage.value = if (verifier != null) {
                "Signed in · Quick Unlock enabled$remoteNote"
            } else {
                "Welcome to TradeFair!"
            }
            onDone()
        }

    fun enableQuickUnlock(password: String, onDone: () -> Unit = {}) = viewModelScope.launch {
        val verifier = withContext(Dispatchers.Default) { SessionLockManager.deriveVerifier(password) }
        preferences.saveLockVerifier(verifier)
        _toastMessage.value = "Quick Unlock password saved"
        onDone()
    }

    fun requestPasswordReset(identifier: String, isPhone: Boolean, countryCode: String, onResult: (Boolean, String) -> Unit) = viewModelScope.launch {
        when (val res = apiClient.requestPasswordReset(identifier, isPhone, countryCode)) {
            is ApiResult.Success -> {
                _toastMessage.value = "Reset code sent successfully"
                onResult(true, "Reset instructions sent successfully.")
            }
            is ApiResult.Error -> {
                onResult(false, res.message)
            }
            is ApiResult.Offline -> {
                onResult(false, "Network offline. Check server connection.")
            }
            is ApiResult.NotConfigured -> {
                onResult(false, "Server URL not configured in Security Center.")
            }
        }
    }

    fun confirmPasswordReset(token: String, newPassword: String, onResult: (Boolean, String) -> Unit) = viewModelScope.launch {
        when (val res = apiClient.confirmPasswordReset(token, newPassword)) {
            is ApiResult.Success -> {
                _toastMessage.value = "Password updated successfully"
                onResult(true, "Password reset successfully. You can now sign in.")
            }
            is ApiResult.Error -> {
                onResult(false, res.message)
            }
            is ApiResult.Offline -> {
                onResult(false, "Network offline.")
            }
            is ApiResult.NotConfigured -> {
                onResult(false, "Server URL not configured.")
            }
        }
    }

    suspend fun signInWithOAuth(
        provider: String,
        idToken: String,
        fullName: String?,
        email: String?,
        avatarUrl: String?,
        role: String,
    ): ApiResult<Unit> {
        return when (val res = apiClient.oauthLogin(provider, idToken, fullName, email, avatarUrl)) {
            is ApiResult.Success -> {
                _backendConnected.value = true
                _clockOffsetSeconds.value = tokenVault.serverClockOffsetSeconds
                _backendStatusText.value = "Authenticated via ${provider.replaceFirstChar { it.uppercase() }} (HMAC v2 active)"
                val resolvedName = fullName?.takeIf { it.isNotBlank() } ?: prefs.value.displayName
                val resolvedEmail = email?.takeIf { it.isNotBlank() } ?: prefs.value.email
                preferences.signIn(
                    name = resolvedName,
                    email = resolvedEmail,
                    phone = prefs.value.phone,
                    role = role,
                    verifier = null,
                )
                preferences.resetUnlockAttempts(System.currentTimeMillis())
                _toastMessage.value = "Signed in with ${provider.replaceFirstChar { it.uppercase() }}"
                ApiResult.Success(Unit)
            }
            ApiResult.NotConfigured -> ApiResult.NotConfigured
            is ApiResult.Offline -> ApiResult.Offline(res.reason)
            is ApiResult.Error -> ApiResult.Error(res.code, res.message)
        }
    }

    fun hasActiveRemoteSession(): Boolean = tokenVault.hasActiveBackendSession()

    fun updateBackendUrl(url: String) {
        val cleaned = url.trim().trimEnd('/')
        tokenVault.setBackendBaseUrl(cleaned)
        _backendBaseUrl.value = cleaned
        if (cleaned.isBlank()) {
            _backendConnected.value = false
            _backendStatusText.value = "Running offline-first · set a FastAPI server URL to sync"
        }
    }

    fun probeBackend(silent: Boolean = false) = viewModelScope.launch {
        when (val res = apiClient.probeHealth()) {
            is ApiResult.Success -> {
                _backendConnected.value = true
                _clockOffsetSeconds.value = tokenVault.serverClockOffsetSeconds
                _backendStatusText.value = "Connected to backend · status: ${res.data.status}"
                if (!silent) _toastMessage.value = "Backend connected!"
            }
            ApiResult.NotConfigured -> {
                _backendConnected.value = false
                _backendStatusText.value = "Offline-first mode · no backend URL configured"
                if (!silent) _toastMessage.value = "Enter a backend URL first"
            }
            is ApiResult.Offline -> {
                _backendConnected.value = false
                _backendStatusText.value = "Offline · ${res.reason}"
                if (!silent) _toastMessage.value = "Backend unreachable (${res.reason})"
            }
            is ApiResult.Error -> {
                _backendConnected.value = false
                _backendStatusText.value = "Server responded ${res.code}"
                if (!silent) _toastMessage.value = "Server error ${res.code}"
            }
        }
    }

    fun refreshSessions() = viewModelScope.launch {
        when (val res = apiClient.fetchSessions()) {
            is ApiResult.Success -> {
                _remoteSessions.value = res.data
                _backendConnected.value = true
                _toastMessage.value = "Loaded ${res.data.size} session(s)"
            }
            ApiResult.NotConfigured -> _toastMessage.value = "Set a backend URL to view remote sessions"
            is ApiResult.Offline -> _toastMessage.value = "Offline — showing local session only"
            is ApiResult.Error -> _toastMessage.value = "Sign in to backend to manage remote sessions"
        }
    }

    fun revokeSession(sessionId: String) = viewModelScope.launch {
        when (apiClient.revokeSession(sessionId)) {
            is ApiResult.Success -> {
                _remoteSessions.value = _remoteSessions.value.filterNot { it.id == sessionId }
                _toastMessage.value = "Session revoked"
            }
            else -> _toastMessage.value = "Could not revoke session right now"
        }
    }

    fun logoutAllDevices(onDone: () -> Unit = {}) = viewModelScope.launch {
        if (tokenVault.hasActiveBackendSession()) {
            apiClient.logoutAll()
        }
        _remoteSessions.value = emptyList()
        tokenVault.clearSession()
        preferences.signOut()
        _toastMessage.value = "Signed out of all devices"
        onDone()
    }

    fun saveSecurityPin(pin: String, currentPassword: String) = viewModelScope.launch {
        val verifier = withContext(Dispatchers.Default) { SessionLockManager.deriveVerifier(pin) }
        preferences.saveSecurityPin(verifier)
        if (tokenVault.hasActiveBackendSession() && currentPassword.isNotBlank()) {
            when (apiClient.setSecurityPin(pin, currentPassword)) {
                is ApiResult.Success -> _toastMessage.value = "Security PIN saved & synced"
                else -> _toastMessage.value = "Security PIN saved locally"
            }
        } else {
            _toastMessage.value = "Security PIN saved locally"
        }
    }

    suspend fun verifySecurityPin(pin: String): Boolean {
        val p = prefs.value
        if (tokenVault.hasActiveBackendSession()) {
            val remote = apiClient.verifySecurityPin(pin)
            if (remote is ApiResult.Success) return remote.data.verified
        }
        if (!p.hasSecurityPin) return false
        return withContext(Dispatchers.Default) {
            SessionLockManager.matchesVerifier(
                password = pin,
                saltHex = p.securityPinSalt,
                hashHex = p.securityPinHash,
                iterations = p.securityPinIterations,
            )
        }
    }

    fun addCustomCategory(name: String, group: String) = viewModelScope.launch {
        if (name.isBlank()) return@launch
        repository.addCustomCategory(name, group)
        _toastMessage.value = "\"${name.trim()}\" saved to categories"
    }

    suspend fun unlockWithPassword(password: String): SessionLockManager.UnlockOutcome {
        val p = prefs.value
        val nowMs = System.currentTimeMillis()
        if (!p.hasQuickUnlock) {
            return SessionLockManager.UnlockOutcome.NeedsFullSignIn
        }
        val path = SessionLockManager.entryPath(
            hasName = p.displayName.isNotBlank(),
            hasVerifier = p.hasQuickUnlock,
            lastOpenedAtMs = p.lockLastOpenedAtMs,
            nowMs = nowMs,
        )
        if (path == SessionLockManager.EntryPath.EXPIRED) {
            tokenVault.clearSession()
            preferences.signOut()
            return SessionLockManager.UnlockOutcome.NeedsFullSignIn
        }
        val gate = SessionLockManager.attemptState(p.lockFailures, p.lockUntilMs, nowMs)
        if (gate.locked) {
            return SessionLockManager.UnlockOutcome.Locked(gate.waitMs)
        }
        val matches = withContext(Dispatchers.Default) {
            SessionLockManager.matchesVerifier(
                password = password,
                saltHex = p.lockVerifierSalt,
                hashHex = p.lockVerifierHash,
                iterations = p.lockVerifierIterations,
            )
        }
        if (matches) {
            preferences.resetUnlockAttempts(nowMs)
            return SessionLockManager.UnlockOutcome.Unlocked
        }
        val nextFailures = p.lockFailures + 1
        val wait = SessionLockManager.lockDurationMs(nextFailures)
        val lockedUntil = if (wait > 0L) nowMs + wait else 0L
        preferences.recordFailedUnlock(nextFailures, lockedUntil)
        val triesLeft = (SessionLockManager.MAX_ATTEMPTS_BEFORE_LOCK - nextFailures).coerceAtLeast(0)
        return SessionLockManager.UnlockOutcome.Wrong(triesLeft = triesLeft, lockedForMs = wait)
    }

    fun touchLastOpened() = viewModelScope.launch { preferences.touchLastOpened() }

    fun signOut(message: String = "Signed out safely") = viewModelScope.launch {
        tokenVault.clearSession()
        _remoteSessions.value = emptyList()
        preferences.signOut()
        if (message.isNotBlank()) _toastMessage.value = message
    }

    fun setBuyerMode(buyer: Boolean) = viewModelScope.launch { preferences.setBuyerMode(buyer) }
    fun setLocation(loc: String) = viewModelScope.launch { preferences.setLocation(loc) }
    fun setTheme(pref: ThemePreference) = viewModelScope.launch { preferences.setTheme(pref) }
    fun setLocale(code: String) = viewModelScope.launch { preferences.setLocale(code) }
    fun setVoiceReadAloud(enabled: Boolean) = viewModelScope.launch { preferences.setVoiceReadAloud(enabled) }

    fun saveBusinessSetup(
        name: String,
        type: String,
        category: String,
        state: String,
        lga: String,
        shopPosition: String,
        marketOrStreet: String,
        hasEmployees: Boolean,
        employeeCount: Int,
    ) = viewModelScope.launch {
        preferences.updateBusinessProfile(name, type, category, state, lga, shopPosition, marketOrStreet, hasEmployees, employeeCount)
        if (tokenVault.hasActiveBackendSession()) {
            val opType = when {
                type.contains("Both", ignoreCase = true) -> "both"
                type.contains("Wholesaler", ignoreCase = true) -> "wholesaler"
                else -> "retailer"
            }
            val posEnum = when (shopPosition) {
                "Inside Market" -> "inside_market"
                "On a Street" -> "on_street"
                else -> "along_road"
            }
            apiClient.syncBusinessSetup(
                BusinessSetupRequestDto(
                    name = name,
                    category = category,
                    operatingType = opType,
                    state = state,
                    city = marketOrStreet.ifBlank { lga.ifBlank { state } },
                    shopPosition = posEnum,
                    marketName = if (posEnum == "inside_market") marketOrStreet else null,
                    streetName = if (posEnum != "inside_market") marketOrStreet else null,
                ),
            )
        }
        _toastMessage.value = "$name is ready!"
    }

    fun savePayoutAccount(bank: String, acctNum: String, holder: String) = viewModelScope.launch {
        preferences.updatePayoutAccount(bank, acctNum, holder)
        _toastMessage.value = "Payout account saved locally"
    }

    // Marketplace
    fun toggleFollow(seller: SellerEntity) = viewModelScope.launch { repository.toggleFollow(seller) }

    fun toggleWatchlist(listing: ListingEntity) = viewModelScope.launch {
        val added = repository.toggleWatchlist(listing)
        _toastMessage.value = if (added) "Saved to watchlist" else "Removed from watchlist"
    }

    fun removeWatchlist(listingId: String) = viewModelScope.launch { repository.removeWatchlist(listingId) }

    fun placeOrder(listing: ListingEntity, quantity: Int, unitPriceMinor: Long, note: String, onDone: () -> Unit = {}) {
        viewModelScope.launch {
            val order = repository.placeOrder(listing, quantity, unitPriceMinor, prefs.value.displayName, note)
            _toastMessage.value = "Order ${order.orderNumber} sent"
            onDone()
        }
    }

    fun updateOrderStatus(orderId: String, status: String) = viewModelScope.launch {
        repository.updateOrderStatus(orderId, status)
        _toastMessage.value = "Order marked $status"
    }

    fun publishListing(
        name: String,
        category: String,
        description: String,
        unit: String,
        retailPriceMinor: Long,
        minOrderQuantity: Int,
        tierQty: Int?,
        tierPriceMinor: Long?,
    ) = viewModelScope.launch {
        val p = prefs.value
        repository.publishListing(
            name = name,
            category = category,
            description = description,
            unit = unit,
            retailPriceMinor = retailPriceMinor,
            minOrderQuantity = minOrderQuantity,
            tierQty = tierQty,
            tierPriceMinor = tierPriceMinor,
            sellerName = p.businessName,
            sellerCity = p.businessState,
        )
        _toastMessage.value = "Listing published to marketplace"
    }

    fun deleteListing(id: String) = viewModelScope.launch {
        repository.deleteListing(id)
        _toastMessage.value = "Listing removed"
    }

    // Inventory
    fun addProduct(
        name: String,
        sku: String,
        category: String,
        unit: String,
        costMinor: Long,
        saleMinor: Long,
        onHand: Int,
        reorderLevel: Int,
        trackStock: Boolean,
    ) = viewModelScope.launch {
        repository.addProduct(name, sku, category, unit, costMinor, saleMinor, onHand, reorderLevel, trackStock)
        _toastMessage.value = "$name added to stock"
    }

    fun quickAddProduct(
        name: String,
        saleMinor: Long,
        onCreated: (ProductEntity) -> Unit,
    ) = viewModelScope.launch {
        val created = repository.addProduct(
            name = name,
            sku = "",
            category = "General Merchandise",
            unit = "unit",
            costMinor = 0L,
            saleMinor = saleMinor,
            onHand = 0,
            reorderLevel = 0,
            trackStock = false,
        )
        _toastMessage.value = "${created.name} added to catalogue"
        onCreated(created)
    }

    fun updateProduct(product: ProductEntity) = viewModelScope.launch {
        repository.updateProduct(product)
        _toastMessage.value = "Product updated"
    }

    fun receiveStock(product: ProductEntity, qty: Int, newCostMinor: Long?, note: String) = viewModelScope.launch {
        repository.receiveStock(product, qty, newCostMinor, note)
        _toastMessage.value = "Received $qty × ${product.name}"
    }

    fun adjustStock(product: ProductEntity, counted: Int, reason: String) = viewModelScope.launch {
        repository.adjustStock(product, counted, reason)
        _toastMessage.value = "Stock adjusted to $counted"
    }

    // Sales
    fun recordSale(lines: List<BasketLine>, method: String, customerName: String?, onDone: () -> Unit) {
        viewModelScope.launch {
            repository.recordSale(lines, method, customerName)
            _toastMessage.value = "Sale recorded!"
            onDone()
        }
    }

    // Debts, Suppliers, Expenses
    fun addDebt(name: String, phone: String, amountMinor: Long, note: String) = viewModelScope.launch {
        repository.addDebt(name, phone, amountMinor, note)
        _toastMessage.value = "Debt entry saved"
    }

    fun payDebt(id: String, amountMinor: Long) = viewModelScope.launch {
        repository.payDebt(id, amountMinor)
        _toastMessage.value = "Payment recorded"
    }

    fun addSupplier(name: String, hub: String, phone: String, category: String, balanceMinor: Long) = viewModelScope.launch {
        repository.addSupplier(name, hub, phone, category, balanceMinor)
        _toastMessage.value = "Supplier added"
    }

    fun addExpense(title: String, category: String, amountMinor: Long, note: String) = viewModelScope.launch {
        repository.addExpense(title, category, amountMinor, note)
        _toastMessage.value = "Expense logged"
    }

    // Chat
    fun startChatWithSeller(sellerCode: String, sellerName: String, subtitle: String, onReady: (String) -> Unit) {
        viewModelScope.launch {
            val conv = repository.getOrStartConversation(sellerCode, sellerName, subtitle)
            onReady(conv.id)
        }
    }

    fun markConversationRead(id: String) = viewModelScope.launch { repository.markConversationRead(id) }
    fun sendMessage(conversationId: String, body: String) = viewModelScope.launch {
        if (body.isNotBlank()) repository.sendMessage(conversationId, body)
    }

    // Notifications & Team
    fun markAllRead() = viewModelScope.launch { repository.markAllNotificationsRead() }

    fun inviteTeamMember(name: String, role: String, phone: String) = viewModelScope.launch {
        val m = repository.inviteTeamMember(name, role, phone)
        _toastMessage.value = "Invite code ${m.inviteCode} created"
    }

    // Assistant
    suspend fun askAssistant(question: String): String = repository.answerBusinessQuestion(question)

    companion object {
        fun factory(
            repository: TradeFairRepository,
            preferences: PreferencesRepository,
            tokenVault: SecureTokenVault,
            apiClient: TradeFairApiClient,
        ): ViewModelProvider.Factory = object : ViewModelProvider.Factory {
            @Suppress("UNCHECKED_CAST")
            override fun <T : ViewModel> create(modelClass: Class<T>): T =
                TradeFairViewModel(repository, preferences, tokenVault, apiClient) as T
        }
    }
}
