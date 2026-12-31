package com.aistudio.tradefair.ui.navigation

import kotlinx.serialization.Serializable

sealed interface Route {
    @Serializable data object LaunchIntro : Route
    @Serializable data object RoleSelection : Route
    @Serializable data object Auth : Route
    @Serializable data object QuickUnlock : Route
    @Serializable data object BusinessSetup : Route

    @Serializable data object Feed : Route
    @Serializable data object Discover : Route
    @Serializable data object BusinessHome : Route
    @Serializable data object ChatInbox : Route
    @Serializable data object Profile : Route

    @Serializable data class ListingDetail(val listingId: String) : Route
    @Serializable data class SellerStorefront(val sellerCode: String) : Route
    @Serializable data class ChatThread(val conversationId: String, val title: String, val subtitle: String) : Route

    @Serializable data object RecordSale : Route
    @Serializable data object Inventory : Route
    @Serializable data object DebtLedger : Route
    @Serializable data object Orders : Route
    @Serializable data object Insights : Route
    @Serializable data object Calculator : Route
    @Serializable data object Assistant : Route
    @Serializable data object MyListings : Route
    @Serializable data object Watchlist : Route
    @Serializable data object Notifications : Route
    @Serializable data object Settings : Route
    @Serializable data object LanguageSettings : Route
    @Serializable data object PayoutAccount : Route
    @Serializable data object TeamAccess : Route
    @Serializable data object SecurityCenter : Route
}
