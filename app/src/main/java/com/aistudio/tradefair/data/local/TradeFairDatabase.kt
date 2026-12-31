package com.aistudio.tradefair.data.local

import android.content.Context
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.migration.Migration
import androidx.sqlite.db.SupportSQLiteDatabase

@Database(
    entities = [
        SellerEntity::class,
        ListingEntity::class,
        ProductEntity::class,
        StockMovementEntity::class,
        SaleEntity::class,
        SaleLineEntity::class,
        CustomerDebtEntity::class,
        SupplierEntity::class,
        ExpenseEntity::class,
        OrderEntity::class,
        ConversationEntity::class,
        ChatMessageEntity::class,
        WatchlistEntity::class,
        NotificationEntity::class,
        TeamMemberEntity::class,
        CustomCategoryEntity::class,
    ],
    version = 2,
    exportSchema = false,
)
abstract class TradeFairDatabase : RoomDatabase() {
    abstract fun dao(): TradeFairDao

    companion object {
        private val MIGRATION_1_2 = object : Migration(1, 2) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL(
                    """
                    CREATE TABLE IF NOT EXISTS custom_categories (
                        id TEXT NOT NULL PRIMARY KEY,
                        name TEXT NOT NULL,
                        categoryGroup TEXT NOT NULL,
                        createdAt INTEGER NOT NULL
                    )
                    """.trimIndent(),
                )
            }
        }

        @Volatile
        private var INSTANCE: TradeFairDatabase? = null

        fun getInstance(context: Context): TradeFairDatabase =
            INSTANCE ?: synchronized(this) {
                INSTANCE ?: Room.databaseBuilder(
                    context.applicationContext,
                    TradeFairDatabase::class.java,
                    "tradefair_local.db",
                )
                    .addMigrations(MIGRATION_1_2)
                    .build().also { INSTANCE = it }
            }
    }
}
