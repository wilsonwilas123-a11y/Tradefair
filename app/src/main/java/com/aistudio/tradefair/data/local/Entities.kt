package com.aistudio.tradefair.data.local

import androidx.room.Entity
import androidx.room.PrimaryKey
import com.aistudio.tradefair.util.WholesaleTier

@Entity(tableName = "sellers")
data class SellerEntity(
    @PrimaryKey val sellerCode: String,
    val name: String,
    val category: String,
    val marketHub: String,
    val city: String,
    val state: String,
    val tagline: String,
    val phone: String,
    val verified: Boolean,
    val rating: Float,
    val followersCount: Int,
    val isFollowed: Boolean = false,
)

@Entity(tableName = "listings")
data class ListingEntity(
    @PrimaryKey val id: String,
    val sellerCode: String,
    val sellerName: String,
    val sellerCity: String,
    val sellerVerified: Boolean,
    val name: String,
    val category: String,
    val description: String,
    val unit: String,
    val retailPriceMinor: Long,
    val minOrderQuantity: Int,
    val inStock: Boolean,
    val imageResKey: String,
    val badgeTag: String,
    val tiersSerialized: String, // "qty:priceMinor|qty:priceMinor"
    val createdAt: Long,
) {
    fun wholesaleTiers(): List<WholesaleTier> {
        if (tiersSerialized.isBlank()) return emptyList()
        return tiersSerialized.split("|").mapNotNull { entry ->
            val parts = entry.split(":")
            if (parts.size == 2) {
                val qty = parts[0].toIntOrNull()
                val price = parts[1].toLongOrNull()
                if (qty != null && price != null) WholesaleTier(qty, price) else null
            } else null
        }.sortedBy { it.minQuantity }
    }
}

@Entity(tableName = "products")
data class ProductEntity(
    @PrimaryKey val id: String,
    val name: String,
    val sku: String,
    val category: String,
    val unit: String,
    val costPriceMinor: Long,
    val salePriceMinor: Long,
    val onHand: Int,
    val reorderLevel: Int,
    val trackStock: Boolean = true,
    val updatedAt: Long,
) {
    val isLowStock: Boolean get() = trackStock && onHand <= reorderLevel
}

@Entity(tableName = "stock_movements")
data class StockMovementEntity(
    @PrimaryKey val id: String,
    val productId: String,
    val productName: String,
    val kind: String, // purchase_in, sale_out, adjustment, return_in
    val quantityDelta: Int,
    val note: String,
    val createdAt: Long,
)

@Entity(tableName = "sales")
data class SaleEntity(
    @PrimaryKey val id: String,
    val totalMinor: Long,
    val profitEstimateMinor: Long,
    val paymentMethod: String, // cash, transfer, card, credit
    val customerName: String?,
    val itemCount: Int,
    val summary: String,
    val createdAt: Long,
)

@Entity(tableName = "sale_lines")
data class SaleLineEntity(
    @PrimaryKey val id: String,
    val saleId: String,
    val productId: String,
    val productName: String,
    val quantity: Int,
    val unitPriceMinor: Long,
    val lineTotalMinor: Long,
)

@Entity(tableName = "customer_debts")
data class CustomerDebtEntity(
    @PrimaryKey val id: String,
    val customerName: String,
    val phone: String,
    val totalMinor: Long,
    val paidMinor: Long,
    val note: String,
    val dueDateMs: Long,
    val createdAt: Long,
) {
    val outstandingMinor: Long get() = (totalMinor - paidMinor).coerceAtLeast(0L)
    val isOverdue: Boolean get() = outstandingMinor > 0 && System.currentTimeMillis() > dueDateMs
}

@Entity(tableName = "suppliers")
data class SupplierEntity(
    @PrimaryKey val id: String,
    val name: String,
    val marketHub: String,
    val phone: String,
    val category: String,
    val balanceDueMinor: Long,
    val createdAt: Long,
)

@Entity(tableName = "expenses")
data class ExpenseEntity(
    @PrimaryKey val id: String,
    val title: String,
    val category: String,
    val amountMinor: Long,
    val note: String,
    val createdAt: Long,
)

@Entity(tableName = "orders")
data class OrderEntity(
    @PrimaryKey val id: String,
    val orderNumber: String,
    val listingId: String,
    val listingName: String,
    val sellerCode: String,
    val sellerName: String,
    val buyerName: String,
    val quantity: Int,
    val unitPriceMinor: Long,
    val totalMinor: Long,
    val status: String, // Pending, Confirmed, Dispatched, Delivered, Cancelled
    val note: String,
    val side: String, // buyer or seller
    val imageResKey: String,
    val createdAt: Long,
    val updatedAt: Long,
)

@Entity(tableName = "conversations")
data class ConversationEntity(
    @PrimaryKey val id: String,
    val sellerCode: String,
    val counterpartName: String,
    val counterpartSubtitle: String,
    val lastMessage: String,
    val unreadCount: Int,
    val orderRef: String?,
    val updatedAt: Long,
)

@Entity(tableName = "chat_messages")
data class ChatMessageEntity(
    @PrimaryKey val id: String,
    val conversationId: String,
    val senderIsMe: Boolean,
    val body: String,
    val createdAt: Long,
)

@Entity(tableName = "watchlist")
data class WatchlistEntity(
    @PrimaryKey val listingId: String,
    val name: String,
    val sellerName: String,
    val savedPriceMinor: Long,
    val imageResKey: String,
    val savedAt: Long,
)

@Entity(tableName = "notifications")
data class NotificationEntity(
    @PrimaryKey val id: String,
    val title: String,
    val body: String,
    val kind: String, // order, stock, price, system
    val isRead: Boolean,
    val createdAt: Long,
)

@Entity(tableName = "team_members")
data class TeamMemberEntity(
    @PrimaryKey val id: String,
    val name: String,
    val role: String,
    val phone: String,
    val status: String, // Active, Invited
    val inviteCode: String,
    val createdAt: Long,
)

@Entity(tableName = "custom_categories")
data class CustomCategoryEntity(
    @PrimaryKey val id: String,
    val name: String,
    val categoryGroup: String, // "Products & Trade", "Services", or "Custom"
    val createdAt: Long,
)
