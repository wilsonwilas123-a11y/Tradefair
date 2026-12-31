package com.aistudio.tradefair.data.local

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Update
import kotlinx.coroutines.flow.Flow

@Dao
interface TradeFairDao {
    // Sellers
    @Query("SELECT * FROM sellers ORDER BY verified DESC, name ASC")
    fun observeSellers(): Flow<List<SellerEntity>>

    @Query("SELECT * FROM sellers WHERE sellerCode = :code LIMIT 1")
    fun observeSeller(code: String): Flow<SellerEntity?>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertSellers(items: List<SellerEntity>)

    @Query("UPDATE sellers SET isFollowed = :followed, followersCount = followersCount + :delta WHERE sellerCode = :code")
    suspend fun updateFollow(code: String, followed: Boolean, delta: Int)

    // Listings
    @Query("SELECT * FROM listings ORDER BY createdAt DESC")
    fun observeListings(): Flow<List<ListingEntity>>

    @Query("SELECT * FROM listings WHERE id = :id LIMIT 1")
    fun observeListing(id: String): Flow<ListingEntity?>

    @Query("SELECT * FROM listings WHERE sellerCode = :sellerCode ORDER BY createdAt DESC")
    fun observeListingsBySeller(sellerCode: String): Flow<List<ListingEntity>>

    @Query("SELECT COUNT(*) FROM listings")
    suspend fun countListings(): Int

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertListings(items: List<ListingEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertListing(item: ListingEntity)

    @Query("DELETE FROM listings WHERE id = :id")
    suspend fun deleteListing(id: String)

    // Products & Inventory
    @Query("SELECT * FROM products ORDER BY name ASC")
    fun observeProducts(): Flow<List<ProductEntity>>

    @Query("SELECT * FROM products ORDER BY name ASC")
    suspend fun getProductsSnapshot(): List<ProductEntity>

    @Query("SELECT * FROM products WHERE id = :id LIMIT 1")
    suspend fun getProductById(id: String): ProductEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertProducts(items: List<ProductEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertProduct(item: ProductEntity)

    @Update
    suspend fun updateProduct(item: ProductEntity)

    // Stock Movements
    @Query("SELECT * FROM stock_movements WHERE productId = :productId ORDER BY createdAt DESC")
    fun observeMovementsForProduct(productId: String): Flow<List<StockMovementEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertStockMovement(movement: StockMovementEntity)

    // Sales
    @Query("SELECT * FROM sales ORDER BY createdAt DESC")
    fun observeSales(): Flow<List<SaleEntity>>

    @Query("SELECT * FROM sales ORDER BY createdAt DESC")
    suspend fun getSalesSnapshot(): List<SaleEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertSale(sale: SaleEntity)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertSaleLines(lines: List<SaleLineEntity>)

    @Query("SELECT * FROM sale_lines ORDER BY rowid DESC")
    fun observeAllSaleLines(): Flow<List<SaleLineEntity>>

    // Customer Debts
    @Query("SELECT * FROM customer_debts ORDER BY createdAt DESC")
    fun observeDebts(): Flow<List<CustomerDebtEntity>>

    @Query("SELECT * FROM customer_debts ORDER BY createdAt DESC")
    suspend fun getDebtsSnapshot(): List<CustomerDebtEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertDebts(items: List<CustomerDebtEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertDebt(item: CustomerDebtEntity)

    @Query("UPDATE customer_debts SET paidMinor = MIN(totalMinor, paidMinor + :amountMinor) WHERE id = :id")
    suspend fun recordDebtPayment(id: String, amountMinor: Long)

    // Suppliers
    @Query("SELECT * FROM suppliers ORDER BY name ASC")
    fun observeSuppliers(): Flow<List<SupplierEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertSuppliers(items: List<SupplierEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertSupplier(item: SupplierEntity)

    // Expenses
    @Query("SELECT * FROM expenses ORDER BY createdAt DESC")
    fun observeExpenses(): Flow<List<ExpenseEntity>>

    @Query("SELECT * FROM expenses ORDER BY createdAt DESC")
    suspend fun getExpensesSnapshot(): List<ExpenseEntity>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertExpenses(items: List<ExpenseEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertExpense(item: ExpenseEntity)

    // Orders
    @Query("SELECT * FROM orders ORDER BY updatedAt DESC")
    fun observeOrders(): Flow<List<OrderEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertOrders(items: List<OrderEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertOrder(item: OrderEntity)

    @Query("UPDATE orders SET status = :status, updatedAt = :updatedAt WHERE id = :id")
    suspend fun updateOrderStatus(id: String, status: String, updatedAt: Long)

    // Conversations & Messages
    @Query("SELECT * FROM conversations ORDER BY updatedAt DESC")
    fun observeConversations(): Flow<List<ConversationEntity>>

    @Query("SELECT * FROM conversations WHERE sellerCode = :sellerCode LIMIT 1")
    suspend fun findConversationBySeller(sellerCode: String): ConversationEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertConversations(items: List<ConversationEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertConversation(item: ConversationEntity)

    @Query("UPDATE conversations SET unreadCount = 0 WHERE id = :conversationId")
    suspend fun markConversationRead(conversationId: String)

    @Query("UPDATE conversations SET lastMessage = :lastMsg, updatedAt = :updatedAt WHERE id = :conversationId")
    suspend fun updateConversationPreview(conversationId: String, lastMsg: String, updatedAt: Long)

    @Query("SELECT * FROM chat_messages WHERE conversationId = :conversationId ORDER BY createdAt ASC")
    fun observeMessages(conversationId: String): Flow<List<ChatMessageEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertMessages(items: List<ChatMessageEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertMessage(item: ChatMessageEntity)

    // Watchlist
    @Query("SELECT * FROM watchlist ORDER BY savedAt DESC")
    fun observeWatchlist(): Flow<List<WatchlistEntity>>

    @Query("SELECT * FROM watchlist WHERE listingId = :id LIMIT 1")
    suspend fun findWatchlistItem(id: String): WatchlistEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertWatchlist(item: WatchlistEntity)

    @Query("DELETE FROM watchlist WHERE listingId = :id")
    suspend fun deleteWatchlist(id: String)

    // Notifications
    @Query("SELECT * FROM notifications ORDER BY createdAt DESC")
    fun observeNotifications(): Flow<List<NotificationEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertNotifications(items: List<NotificationEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertNotification(item: NotificationEntity)

    @Query("UPDATE notifications SET isRead = 1")
    suspend fun markAllNotificationsRead()

    // Team
    @Query("SELECT * FROM team_members ORDER BY createdAt DESC")
    fun observeTeamMembers(): Flow<List<TeamMemberEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertTeamMembers(items: List<TeamMemberEntity>)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertTeamMember(item: TeamMemberEntity)

    // Custom business categories
    @Query("SELECT * FROM custom_categories ORDER BY name COLLATE NOCASE ASC")
    fun observeCustomCategories(): Flow<List<CustomCategoryEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertCustomCategory(item: CustomCategoryEntity)

    @Query("DELETE FROM custom_categories WHERE id = :id")
    suspend fun deleteCustomCategory(id: String)
}
