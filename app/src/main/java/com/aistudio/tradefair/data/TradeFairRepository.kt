package com.aistudio.tradefair.data

import com.aistudio.tradefair.data.local.ChatMessageEntity
import com.aistudio.tradefair.data.local.ConversationEntity
import com.aistudio.tradefair.data.local.CustomCategoryEntity
import com.aistudio.tradefair.data.local.CustomerDebtEntity
import com.aistudio.tradefair.data.local.ExpenseEntity
import com.aistudio.tradefair.data.local.ListingEntity
import com.aistudio.tradefair.data.local.NotificationEntity
import com.aistudio.tradefair.data.local.OrderEntity
import com.aistudio.tradefair.data.local.ProductEntity
import com.aistudio.tradefair.data.local.SaleEntity
import com.aistudio.tradefair.data.local.SaleLineEntity
import com.aistudio.tradefair.data.local.SeedData
import com.aistudio.tradefair.data.local.SellerEntity
import com.aistudio.tradefair.data.local.StockMovementEntity
import com.aistudio.tradefair.data.local.SupplierEntity
import com.aistudio.tradefair.data.local.TeamMemberEntity
import com.aistudio.tradefair.data.local.TradeFairDao
import com.aistudio.tradefair.data.local.WatchlistEntity
import com.aistudio.tradefair.util.Format
import kotlinx.coroutines.flow.Flow
import java.util.Locale
import java.util.UUID

data class BasketLine(
    val product: ProductEntity,
    val quantity: Int,
    val unitPriceMinor: Long,
) {
    val lineTotalMinor: Long get() = unitPriceMinor * quantity
}

class TradeFairRepository(private val dao: TradeFairDao) {
    suspend fun ensureSeeded() = SeedData.populateIfEmpty(dao)

    fun observeSellers(): Flow<List<SellerEntity>> = dao.observeSellers()
    fun observeSeller(code: String): Flow<SellerEntity?> = dao.observeSeller(code)
    fun observeListings(): Flow<List<ListingEntity>> = dao.observeListings()
    fun observeListing(id: String): Flow<ListingEntity?> = dao.observeListing(id)
    fun observeListingsBySeller(code: String): Flow<List<ListingEntity>> = dao.observeListingsBySeller(code)
    fun observeProducts(): Flow<List<ProductEntity>> = dao.observeProducts()
    fun observeMovementsForProduct(id: String): Flow<List<StockMovementEntity>> = dao.observeMovementsForProduct(id)
    fun observeSales(): Flow<List<SaleEntity>> = dao.observeSales()
    fun observeAllSaleLines(): Flow<List<SaleLineEntity>> = dao.observeAllSaleLines()
    fun observeDebts(): Flow<List<CustomerDebtEntity>> = dao.observeDebts()
    fun observeSuppliers(): Flow<List<SupplierEntity>> = dao.observeSuppliers()
    fun observeExpenses(): Flow<List<ExpenseEntity>> = dao.observeExpenses()
    fun observeOrders(): Flow<List<OrderEntity>> = dao.observeOrders()
    fun observeConversations(): Flow<List<ConversationEntity>> = dao.observeConversations()
    fun observeMessages(conversationId: String): Flow<List<ChatMessageEntity>> = dao.observeMessages(conversationId)
    fun observeWatchlist(): Flow<List<WatchlistEntity>> = dao.observeWatchlist()
    fun observeNotifications(): Flow<List<NotificationEntity>> = dao.observeNotifications()
    fun observeTeamMembers(): Flow<List<TeamMemberEntity>> = dao.observeTeamMembers()
    fun observeCustomCategories(): Flow<List<CustomCategoryEntity>> = dao.observeCustomCategories()

    suspend fun addCustomCategory(name: String, group: String = TradeFairConstants.GROUP_CUSTOM): CustomCategoryEntity {
        val cleaned = name.trim()
        val slug = cleaned.lowercase(Locale.US).replace(Regex("[^a-z0-9]+"), "_").trim('_')
        val entity = CustomCategoryEntity(
            id = "cat_${slug.ifBlank { UUID.randomUUID().toString().take(8) }}",
            name = cleaned,
            categoryGroup = group,
            createdAt = System.currentTimeMillis(),
        )
        dao.insertCustomCategory(entity)
        return entity
    }

    suspend fun deleteCustomCategory(id: String) = dao.deleteCustomCategory(id)

    suspend fun toggleFollow(seller: SellerEntity) {
        val next = !seller.isFollowed
        dao.updateFollow(seller.sellerCode, next, if (next) 1 else -1)
    }

    suspend fun toggleWatchlist(listing: ListingEntity): Boolean {
        val existing = dao.findWatchlistItem(listing.id)
        return if (existing != null) {
            dao.deleteWatchlist(listing.id)
            false
        } else {
            dao.insertWatchlist(
                WatchlistEntity(
                    listingId = listing.id,
                    name = listing.name,
                    sellerName = listing.sellerName,
                    savedPriceMinor = listing.retailPriceMinor,
                    imageResKey = listing.imageResKey,
                    savedAt = System.currentTimeMillis(),
                )
            )
            true
        }
    }

    suspend fun removeWatchlist(listingId: String) = dao.deleteWatchlist(listingId)

    suspend fun addProduct(
        name: String,
        sku: String,
        category: String,
        unit: String,
        costMinor: Long,
        saleMinor: Long,
        onHand: Int,
        reorderLevel: Int,
        trackStock: Boolean,
    ): ProductEntity {
        val now = System.currentTimeMillis()
        val product = ProductEntity(
            id = "prd_${UUID.randomUUID().toString().take(8)}",
            name = name.trim(),
            sku = sku.trim().ifBlank { "TF-${name.take(3).uppercase(Locale.US)}-${(10..99).random()}" },
            category = category.ifBlank { "General Merchandise" },
            unit = unit.ifBlank { "unit" },
            costPriceMinor = costMinor.coerceAtLeast(0L),
            salePriceMinor = saleMinor.coerceAtLeast(0L),
            onHand = onHand.coerceAtLeast(0),
            reorderLevel = reorderLevel.coerceAtLeast(0),
            trackStock = trackStock,
            updatedAt = now,
        )
        dao.upsertProduct(product)
        if (trackStock && onHand > 0) {
            dao.insertStockMovement(
                StockMovementEntity(
                    id = "mov_${UUID.randomUUID().toString().take(8)}",
                    productId = product.id,
                    productName = product.name,
                    kind = "purchase_in",
                    quantityDelta = onHand,
                    note = "Opening stock",
                    createdAt = now,
                )
            )
        }
        return product
    }

    suspend fun updateProduct(product: ProductEntity) {
        dao.updateProduct(product.copy(updatedAt = System.currentTimeMillis()))
    }

    suspend fun receiveStock(product: ProductEntity, qty: Int, newCostMinor: Long?, note: String) {
        val now = System.currentTimeMillis()
        val updated = product.copy(
            onHand = product.onHand + qty,
            costPriceMinor = newCostMinor ?: product.costPriceMinor,
            updatedAt = now,
        )
        dao.updateProduct(updated)
        dao.insertStockMovement(
            StockMovementEntity(
                id = "mov_${UUID.randomUUID().toString().take(8)}",
                productId = product.id,
                productName = product.name,
                kind = "purchase_in",
                quantityDelta = qty,
                note = note.ifBlank { "Stock received" },
                createdAt = now,
            )
        )
    }

    suspend fun adjustStock(product: ProductEntity, countedQty: Int, reason: String) {
        val now = System.currentTimeMillis()
        val delta = countedQty - product.onHand
        dao.updateProduct(product.copy(onHand = countedQty.coerceAtLeast(0), updatedAt = now))
        dao.insertStockMovement(
            StockMovementEntity(
                id = "mov_${UUID.randomUUID().toString().take(8)}",
                productId = product.id,
                productName = product.name,
                kind = "adjustment",
                quantityDelta = delta,
                note = reason.ifBlank { "Physical count adjustment" },
                createdAt = now,
            )
        )
    }

    suspend fun recordSale(
        lines: List<BasketLine>,
        paymentMethod: String,
        customerName: String?,
    ): SaleEntity {
        val now = System.currentTimeMillis()
        val saleId = "sal_${UUID.randomUUID().toString().take(8)}"
        val totalMinor = lines.sumOf { it.lineTotalMinor }
        val profitMinor = lines.sumOf { (it.unitPriceMinor - it.product.costPriceMinor) * it.quantity }
        val totalQty = lines.sumOf { it.quantity }
        val summary = if (lines.size == 1) {
            "${lines[0].product.name} ×${lines[0].quantity}"
        } else {
            "${lines[0].product.name} +${lines.size - 1} more"
        }

        val sale = SaleEntity(
            id = saleId,
            totalMinor = totalMinor,
            profitEstimateMinor = profitMinor,
            paymentMethod = paymentMethod,
            customerName = customerName?.trim()?.takeIf { it.isNotEmpty() },
            itemCount = totalQty,
            summary = summary,
            createdAt = now,
        )
        dao.insertSale(sale)
        dao.insertSaleLines(
            lines.map { line ->
                SaleLineEntity(
                    id = "sl_${UUID.randomUUID().toString().take(8)}",
                    saleId = saleId,
                    productId = line.product.id,
                    productName = line.product.name,
                    quantity = line.quantity,
                    unitPriceMinor = line.unitPriceMinor,
                    lineTotalMinor = line.lineTotalMinor,
                )
            }
        )

        lines.forEach { line ->
            val current = dao.getProductById(line.product.id) ?: line.product
            if (current.trackStock) {
                val nextStock = (current.onHand - line.quantity).coerceAtLeast(0)
                dao.updateProduct(current.copy(onHand = nextStock, updatedAt = now))
                dao.insertStockMovement(
                    StockMovementEntity(
                        id = "mov_${UUID.randomUUID().toString().take(8)}",
                        productId = current.id,
                        productName = current.name,
                        kind = "sale_out",
                        quantityDelta = -line.quantity,
                        note = "POS sale ($paymentMethod)",
                        createdAt = now,
                    )
                )
                if (nextStock <= current.reorderLevel) {
                    dao.insertNotification(
                        NotificationEntity(
                            id = "ntf_${UUID.randomUUID().toString().take(8)}",
                            title = "Low stock alert",
                            body = "${current.name} is down to $nextStock ${current.unit}(s).",
                            kind = "stock",
                            isRead = false,
                            createdAt = now,
                        )
                    )
                }
            }
        }

        if (paymentMethod == "credit") {
            dao.upsertDebt(
                CustomerDebtEntity(
                    id = "dbt_${UUID.randomUUID().toString().take(8)}",
                    customerName = customerName?.trim()?.ifBlank { "Walk-in Credit Buyer" } ?: "Walk-in Credit Buyer",
                    phone = "",
                    totalMinor = totalMinor,
                    paidMinor = 0L,
                    note = "Credit sale: $summary",
                    dueDateMs = now + 14 * 86_400_000L,
                    createdAt = now,
                )
            )
        }

        return sale
    }

    suspend fun addDebt(customerName: String, phone: String, amountMinor: Long, note: String) {
        val now = System.currentTimeMillis()
        dao.upsertDebt(
            CustomerDebtEntity(
                id = "dbt_${UUID.randomUUID().toString().take(8)}",
                customerName = customerName.trim(),
                phone = phone.trim(),
                totalMinor = amountMinor,
                paidMinor = 0L,
                note = note.trim(),
                dueDateMs = now + 14 * 86_400_000L,
                createdAt = now,
            )
        )
    }

    suspend fun payDebt(id: String, amountMinor: Long) {
        dao.recordDebtPayment(id, amountMinor.coerceAtLeast(0L))
    }

    suspend fun addSupplier(name: String, hub: String, phone: String, category: String, balanceMinor: Long) {
        dao.upsertSupplier(
            SupplierEntity(
                id = "sup_${UUID.randomUUID().toString().take(8)}",
                name = name.trim(),
                marketHub = hub.trim(),
                phone = phone.trim(),
                category = category.trim(),
                balanceDueMinor = balanceMinor.coerceAtLeast(0L),
                createdAt = System.currentTimeMillis(),
            )
        )
    }

    suspend fun addExpense(title: String, category: String, amountMinor: Long, note: String) {
        dao.insertExpense(
            ExpenseEntity(
                id = "exp_${UUID.randomUUID().toString().take(8)}",
                title = title.trim(),
                category = category.trim().ifBlank { "Operations" },
                amountMinor = amountMinor.coerceAtLeast(0L),
                note = note.trim(),
                createdAt = System.currentTimeMillis(),
            )
        )
    }

    suspend fun placeOrder(
        listing: ListingEntity,
        quantity: Int,
        unitPriceMinor: Long,
        buyerName: String,
        note: String,
    ): OrderEntity {
        val now = System.currentTimeMillis()
        val num = "TF-2026-${(100..999).random()}"
        val order = OrderEntity(
            id = "ord_${UUID.randomUUID().toString().take(8)}",
            orderNumber = num,
            listingId = listing.id,
            listingName = listing.name,
            sellerCode = listing.sellerCode,
            sellerName = listing.sellerName,
            buyerName = buyerName.ifBlank { "Buyer" },
            quantity = quantity,
            unitPriceMinor = unitPriceMinor,
            totalMinor = unitPriceMinor * quantity,
            status = "Pending",
            note = note.trim(),
            side = "buyer",
            imageResKey = listing.imageResKey,
            createdAt = now,
            updatedAt = now,
        )
        dao.upsertOrder(order)
        dao.insertNotification(
            NotificationEntity(
                id = "ntf_${UUID.randomUUID().toString().take(8)}",
                title = "Order request placed",
                body = "$num for $quantity × ${listing.name} (${Format.nairaMinor(order.totalMinor)}).",
                kind = "order",
                isRead = false,
                createdAt = now,
            )
        )
        return order
    }

    suspend fun updateOrderStatus(orderId: String, status: String) {
        dao.updateOrderStatus(orderId, status, System.currentTimeMillis())
    }

    suspend fun publishListing(
        name: String,
        category: String,
        description: String,
        unit: String,
        retailPriceMinor: Long,
        minOrderQuantity: Int,
        tierQty: Int?,
        tierPriceMinor: Long?,
        sellerName: String,
        sellerCity: String,
    ) {
        val tierStr = if (tierQty != null && tierPriceMinor != null && tierQty > 1 && tierPriceMinor > 0) {
            "$tierQty:$tierPriceMinor"
        } else ""
        dao.upsertListing(
            ListingEntity(
                id = "lst_${UUID.randomUUID().toString().take(8)}",
                sellerCode = "TF-LEKKI01",
                sellerName = sellerName,
                sellerCity = sellerCity,
                sellerVerified = true,
                name = name.trim(),
                category = category,
                description = description.trim(),
                unit = unit.ifBlank { "unit" },
                retailPriceMinor = retailPriceMinor,
                minOrderQuantity = minOrderQuantity.coerceAtLeast(1),
                inStock = true,
                imageResKey = when (category) {
                    "Fashion" -> "tote"
                    "Home" -> "ceramics"
                    "Food & Groceries" -> "pantry"
                    else -> "grinder"
                },
                badgeTag = if (tierStr.isNotEmpty()) "Wholesale" else "In Stock",
                tiersSerialized = tierStr,
                createdAt = System.currentTimeMillis(),
            )
        )
    }

    suspend fun deleteListing(id: String) = dao.deleteListing(id)

    suspend fun getOrStartConversation(sellerCode: String, sellerName: String, subtitle: String): ConversationEntity {
        val existing = dao.findConversationBySeller(sellerCode)
        if (existing != null) return existing
        val conv = ConversationEntity(
            id = "conv_${UUID.randomUUID().toString().take(8)}",
            sellerCode = sellerCode,
            counterpartName = sellerName,
            counterpartSubtitle = subtitle,
            lastMessage = "Say hello to start negotiating",
            unreadCount = 0,
            orderRef = null,
            updatedAt = System.currentTimeMillis(),
        )
        dao.upsertConversation(conv)
        return conv
    }

    suspend fun markConversationRead(conversationId: String) = dao.markConversationRead(conversationId)

    suspend fun sendMessage(conversationId: String, body: String) {
        val now = System.currentTimeMillis()
        dao.insertMessage(
            ChatMessageEntity(
                id = "msg_${UUID.randomUUID().toString().take(8)}",
                conversationId = conversationId,
                senderIsMe = true,
                body = body.trim(),
                createdAt = now,
            )
        )
        dao.updateConversationPreview(conversationId, body.trim(), now)
    }

    suspend fun markAllNotificationsRead() = dao.markAllNotificationsRead()

    suspend fun inviteTeamMember(name: String, role: String, phone: String): TeamMemberEntity {
        val code = "TF-${(1000..9999).random()}-${(1000..9999).random()}"
        val member = TeamMemberEntity(
            id = "tm_${UUID.randomUUID().toString().take(8)}",
            name = name.trim(),
            role = role.ifBlank { "Sales Staff" },
            phone = phone.trim(),
            status = "Invited",
            inviteCode = code,
            createdAt = System.currentTimeMillis(),
        )
        dao.upsertTeamMember(member)
        return member
    }

    /**
     * Local on-device business query engine backed by live Room records.
     * TODO: Connect to remote FastAPI `ai_service` / Firebase AI Logic for open-ended LLM answers.
     */
    suspend fun answerBusinessQuestion(question: String): String {
        val q = question.lowercase(Locale.getDefault())
        val todayKey = Format.dayKey(System.currentTimeMillis())
        val sales = dao.getSalesSnapshot()
        val products = dao.getProductsSnapshot()
        val debts = dao.getDebtsSnapshot()
        val expenses = dao.getExpensesSnapshot()

        val todaySales = sales.filter { Format.dayKey(it.createdAt) == todayKey }
        val todayRevenue = todaySales.sumOf { it.totalMinor }
        val todayProfit = todaySales.sumOf { it.profitEstimateMinor }
        val todayExpenses = expenses.filter { Format.dayKey(it.createdAt) == todayKey }.sumOf { it.amountMinor }
        val lowStock = products.filter { it.isLowStock }
        val totalReceivables = debts.sumOf { it.outstandingMinor }

        return when {
            q.contains("revenue") || q.contains("today") && q.contains("sale") || q.contains("make") -> {
                "Today you recorded ${todaySales.size} sale(s) totaling ${Format.nairaMinor(todayRevenue)}, with an estimated gross profit of ${Format.nairaMinor(todayProfit)}."
            }
            q.contains("profit") || q.contains("margin") || q.contains("expense") -> {
                val net = todayProfit - todayExpenses
                "Today's gross profit is ${Format.nairaMinor(todayProfit)} minus ${Format.nairaMinor(todayExpenses)} in expenses, leaving ${Format.nairaMinor(net)} net."
            }
            q.contains("stock") || q.contains("low") || q.contains("reorder") || q.contains("finish") -> {
                if (lowStock.isEmpty()) {
                    "All ${products.size} tracked products are currently above their reorder levels."
                } else {
                    val names = lowStock.joinToString(", ") { "${it.name} (${it.onHand} left)" }
                    "${lowStock.size} item(s) need restocking: $names."
                }
            }
            q.contains("debt") || q.contains("owe") || q.contains("credit") || q.contains("receiv") -> {
                val open = debts.filter { it.outstandingMinor > 0 }
                val overdue = open.count { it.isOverdue }
                if (open.isEmpty()) {
                    "You have zero outstanding customer debts right now."
                } else {
                    "Customers currently owe ${Format.nairaMinor(totalReceivables)} across ${open.size} open account(s)" +
                        if (overdue > 0) ", with $overdue overdue." else "."
                }
            }
            q.contains("top") || q.contains("best") || q.contains("inventory") -> {
                val stockVal = products.sumOf { it.costPriceMinor * it.onHand }
                val top = sales.maxByOrNull { it.totalMinor }
                val topText = top?.let { " Your largest recorded sale is ${it.summary} (${Format.nairaMinor(it.totalMinor)})." } ?: ""
                "You currently track ${products.size} SKU(s) worth ${Format.nairaMinor(stockVal)} at cost.$topText"
            }
            else -> {
                "Here is your live shop snapshot: Today's revenue is ${Format.nairaMinor(todayRevenue)} (${todaySales.size} sales), ${lowStock.size} item(s) are low on stock, and customer receivables total ${Format.nairaMinor(totalReceivables)}. Ask about revenue, profit, low stock, or debts."
            }
        }
    }
}
