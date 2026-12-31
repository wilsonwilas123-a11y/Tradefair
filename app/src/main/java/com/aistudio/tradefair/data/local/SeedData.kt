package com.aistudio.tradefair.data.local

import com.aistudio.tradefair.R

object DrawableMapper {
    fun resolve(key: String): Int = when (key) {
        "grinder" -> R.drawable.img_product_grinder
        "ceramics" -> R.drawable.img_product_ceramics
        "tote" -> R.drawable.img_product_tote
        "pantry" -> R.drawable.img_product_pantry
        else -> R.drawable.img_market_hero
    }
}

object SeedData {
    suspend fun populateIfEmpty(dao: TradeFairDao) {
        if (dao.countListings() > 0) return

        val now = System.currentTimeMillis()
        val hour = 3_600_000L
        val day = 86_400_000L

        val sellers = listOf(
            SellerEntity(
                sellerCode = "TF-LEKKI01",
                name = "Lekki Roasters",
                category = "Electronics",
                marketHub = "Computer Village",
                city = "Lagos",
                state = "Lagos",
                tagline = "Commercial coffee equipment & kitchen gear — same-day Ikeja dispatch.",
                phone = "+234 803 412 8890",
                verified = true,
                rating = 4.9f,
                followersCount = 1240,
            ),
            SellerEntity(
                sellerCode = "TF-YABA02",
                name = "Yaba Home Craft",
                category = "Home",
                marketHub = "Balogun Market",
                city = "Lagos",
                state = "Lagos",
                tagline = "Artisan ceramic tableware sets and hospitality essentials in bulk.",
                phone = "+234 802 558 1920",
                verified = true,
                rating = 4.8f,
                followersCount = 890,
            ),
            SellerEntity(
                sellerCode = "TF-ABA03",
                name = "Aba Leather Guild",
                category = "Fashion",
                marketHub = "Ariaria Market",
                city = "Aba",
                state = "Abia",
                tagline = "Full-grain Nigerian leather bags, totes, and belts direct from workshop.",
                phone = "+234 806 334 7711",
                verified = true,
                rating = 4.9f,
                followersCount = 2150,
            ),
            SellerEntity(
                sellerCode = "TF-EKO04",
                name = "Eko Fresh Mart",
                category = "Food & Groceries",
                marketHub = "Mile 12 Fresh",
                city = "Lagos",
                state = "Lagos",
                tagline = "Pantry packs, cooking oils, grains and wholesale restaurant provisions.",
                phone = "+234 809 711 4520",
                verified = true,
                rating = 4.7f,
                followersCount = 1680,
            ),
            SellerEntity(
                sellerCode = "TF-WUSE05",
                name = "Wuse Solar Hub",
                category = "Solar & Electricals",
                marketHub = "Wuse Market",
                city = "Abuja",
                state = "Abuja",
                tagline = "Inverters, lithium batteries, and commercial solar floodlights.",
                phone = "+234 805 901 3342",
                verified = false,
                rating = 4.6f,
                followersCount = 540,
            ),
        )
        dao.upsertSellers(sellers)

        val listings = listOf(
            ListingEntity(
                id = "lst_grinder",
                sellerCode = "TF-LEKKI01",
                sellerName = "Lekki Roasters",
                sellerCity = "Lagos",
                sellerVerified = true,
                name = "Commercial Burr Grinder",
                category = "Electronics",
                description = "Heavy-duty stainless steel conical burr grinder built for busy cafes, hotels, and office pantries. 18 precision grind settings with low-heat motor and 1.2kg hopper.",
                unit = "unit",
                retailPriceMinor = 48_500_000L, // ₦485,000
                minOrderQuantity = 1,
                inStock = true,
                imageResKey = "grinder",
                badgeTag = "Wholesale",
                tiersSerialized = "3:45500000|6:43000000|10:40500000",
                createdAt = now - 2 * hour,
            ),
            ListingEntity(
                id = "lst_ceramics",
                sellerCode = "TF-YABA02",
                sellerName = "Yaba Home Craft",
                sellerCity = "Lagos",
                sellerVerified = true,
                name = "6-Piece Ceramic Table Set",
                category = "Home",
                description = "Glazed stoneware bowls, dinner plates, and mugs kiln-fired for durability. Ideal for boutique restaurants, gifting, and retail home stores.",
                unit = "set",
                retailPriceMinor = 4_250_000L, // ₦42,500
                minOrderQuantity = 2,
                inStock = true,
                imageResKey = "ceramics",
                badgeTag = "In Stock",
                tiersSerialized = "6:3900000|12:3550000|24:3200000",
                createdAt = now - 5 * hour,
            ),
            ListingEntity(
                id = "lst_tote",
                sellerCode = "TF-ABA03",
                sellerName = "Aba Leather Guild",
                sellerCity = "Aba",
                sellerVerified = true,
                name = "Full-Grain Leather Tote",
                category = "Fashion",
                description = "Hand-stitched full-grain leather work tote with reinforced handles, brass hardware, and padded 15-inch laptop sleeve. Made in Ariaria, ships nationwide.",
                unit = "piece",
                retailPriceMinor = 6_800_000L, // ₦68,000
                minOrderQuantity = 3,
                inStock = true,
                imageResKey = "tote",
                badgeTag = "MOQ 3",
                tiersSerialized = "5:6200000|10:5750000|25:5200000",
                createdAt = now - 9 * hour,
            ),
            ListingEntity(
                id = "lst_pantry",
                sellerCode = "TF-EKO04",
                sellerName = "Eko Fresh Mart",
                sellerCity = "Lagos",
                sellerVerified = true,
                name = "Extra Virgin Pantry Pack",
                category = "Food & Groceries",
                description = "Curated household & hospitality bundle featuring cold-pressed olive oil, honey, spices, and organic teas sealed for long shelf life.",
                unit = "pack",
                retailPriceMinor = 1_980_000L, // ₦19,800
                minOrderQuantity = 5,
                inStock = true,
                imageResKey = "pantry",
                badgeTag = "Bulk Deal",
                tiersSerialized = "10:1820000|25:1690000|50:1550000",
                createdAt = now - day,
            ),
            ListingEntity(
                id = "lst_espresso_mini",
                sellerCode = "TF-LEKKI01",
                sellerName = "Lekki Roasters",
                sellerCity = "Lagos",
                sellerVerified = true,
                name = "Precision Pour-Over Kettle & Grinder Kit",
                category = "Electronics",
                description = "Compact electric kettle and burr mill combo suited for modern cafes, Airbnb hosts, and specialty tea bars.",
                unit = "kit",
                retailPriceMinor = 18_500_000L, // ₦185,000
                minOrderQuantity = 1,
                inStock = true,
                imageResKey = "grinder",
                badgeTag = "Top Pick",
                tiersSerialized = "4:16900000|8:15800000",
                createdAt = now - 2 * day,
            ),
            ListingEntity(
                id = "lst_tea_set",
                sellerCode = "TF-YABA02",
                sellerName = "Yaba Home Craft",
                sellerCity = "Lagos",
                sellerVerified = true,
                name = "Nordic Stoneware Tea Bundle",
                category = "Home",
                description = "Minimalist speckled teapot with four handleless cups packaged in gift-ready kraft boxes.",
                unit = "bundle",
                retailPriceMinor = 3_400_000L, // ₦34,000
                minOrderQuantity = 2,
                inStock = true,
                imageResKey = "ceramics",
                badgeTag = "Verified",
                tiersSerialized = "10:3050000|20:2800000",
                createdAt = now - 3 * day,
            ),
        )
        dao.upsertListings(listings)

        val products = listOf(
            ProductEntity(
                id = "prd_grinder",
                name = "Commercial Burr Grinder",
                sku = "TF-GRD-01",
                category = "Electronics",
                unit = "unit",
                costPriceMinor = 37_500_000L,
                salePriceMinor = 48_500_000L,
                onHand = 6,
                reorderLevel = 3,
                updatedAt = now - hour,
            ),
            ProductEntity(
                id = "prd_ceramics",
                name = "6-Piece Ceramic Table Set",
                sku = "TF-CER-06",
                category = "Home",
                unit = "set",
                costPriceMinor = 2_900_000L,
                salePriceMinor = 4_250_000L,
                onHand = 18,
                reorderLevel = 8,
                updatedAt = now - 2 * hour,
            ),
            ProductEntity(
                id = "prd_tote",
                name = "Full-Grain Leather Tote",
                sku = "TF-LTH-03",
                category = "Fashion",
                unit = "piece",
                costPriceMinor = 4_600_000L,
                salePriceMinor = 6_800_000L,
                onHand = 4,
                reorderLevel = 6,
                updatedAt = now - 4 * hour,
            ),
            ProductEntity(
                id = "prd_pantry",
                name = "Extra Virgin Pantry Pack",
                sku = "TF-PNT-12",
                category = "Food & Groceries",
                unit = "pack",
                costPriceMinor = 1_350_000L,
                salePriceMinor = 1_980_000L,
                onHand = 3,
                reorderLevel = 10,
                updatedAt = now - 6 * hour,
            ),
            ProductEntity(
                id = "prd_kettle",
                name = "Pour-Over Kettle Kit",
                sku = "TF-KTL-04",
                category = "Electronics",
                unit = "kit",
                costPriceMinor = 13_200_000L,
                salePriceMinor = 18_500_000L,
                onHand = 9,
                reorderLevel = 4,
                updatedAt = now - day,
            ),
        )
        dao.upsertProducts(products)

        dao.insertStockMovement(
            StockMovementEntity("mov_1", "prd_pantry", "Extra Virgin Pantry Pack", "purchase_in", 20, "Opening restock from Mile 12", now - 4 * day)
        )
        dao.insertStockMovement(
            StockMovementEntity("mov_2", "prd_tote", "Full-Grain Leather Tote", "sale_out", -4, "Wholesale boutique order", now - 2 * day)
        )

        val sales = listOf(
            SaleEntity("sal_1", 19_800_000L, 5_600_000L, "transfer", "Chinedu Eze", 4, "Ceramic Table Set ×4 + Pantry", now - 2 * hour),
            SaleEntity("sal_2", 48_500_000L, 11_000_000L, "card", "Cafe Verde Lekki", 1, "Commercial Burr Grinder ×1", now - 5 * hour),
            SaleEntity("sal_3", 13_600_000L, 4_400_000L, "cash", "Walk-in buyer", 2, "Full-Grain Leather Tote ×2", now - day),
            SaleEntity("sal_4", 27_200_000L, 8_800_000L, "transfer", "Ikeja Concept Store", 4, "Full-Grain Leather Tote ×4", now - 2 * day),
            SaleEntity("sal_5", 37_000_000L, 10_600_000L, "card", "Victoria Island Lounge", 2, "Pour-Over Kettle Kit ×2", now - 3 * day),
            SaleEntity("sal_6", 17_000_000L, 5_400_000L, "cash", "Walk-in buyer", 4, "6-Piece Ceramic Table Set ×4", now - 5 * day),
        )
        sales.forEach { dao.insertSale(it) }

        dao.insertSaleLines(
            listOf(
                SaleLineEntity("sl_1", "sal_1", "prd_ceramics", "6-Piece Ceramic Table Set", 4, 4_250_000L, 17_000_000L),
                SaleLineEntity("sl_2", "sal_2", "prd_grinder", "Commercial Burr Grinder", 1, 48_500_000L, 48_500_000L),
                SaleLineEntity("sl_3", "sal_3", "prd_tote", "Full-Grain Leather Tote", 2, 6_800_000L, 13_600_000L),
                SaleLineEntity("sl_4", "sal_4", "prd_tote", "Full-Grain Leather Tote", 4, 6_800_000L, 27_200_000L),
            )
        )

        dao.upsertDebts(
            listOf(
                CustomerDebtEntity(
                    id = "dbt_1",
                    customerName = "Mama Titi Stores",
                    phone = "+234 803 889 1022",
                    totalMinor = 14_500_000L,
                    paidMinor = 5_000_000L,
                    note = "Balogun wholesale invoice #TF-204",
                    dueDateMs = now - 5 * day,
                    createdAt = now - 35 * day,
                ),
                CustomerDebtEntity(
                    id = "dbt_2",
                    customerName = "Kazeem Bistro Ikeja",
                    phone = "+234 809 341 2201",
                    totalMinor = 8_500_000L,
                    paidMinor = 0L,
                    note = "2 ceramic sets on 14-day credit",
                    dueDateMs = now + 7 * day,
                    createdAt = now - 7 * day,
                ),
            )
        )

        dao.upsertSuppliers(
            listOf(
                SupplierEntity("sup_1", "Aba Leather Guild", "Ariaria Market, Aba", "+234 806 334 7711", "Fashion", 12_000_000L, now - 10 * day),
                SupplierEntity("sup_2", "Mile 12 Distributors", "Mile 12 Fresh, Lagos", "+234 802 910 3308", "Food & Groceries", 0L, now - 14 * day),
            )
        )

        dao.upsertExpenses(
            listOf(
                ExpenseEntity("exp_1", "Dispatch rider delivery", "Logistics", 1_200_000L, "Ikeja to Lekki Phase 1", now - hour),
                ExpenseEntity("exp_2", "Generator fuel", "Utilities", 2_500_000L, "Shop backup power", now - day),
                ExpenseEntity("exp_3", "Packaging kraft cartons", "Supplies", 1_850_000L, "50 wholesale boxes", now - 3 * day),
            )
        )

        dao.upsertOrders(
            listOf(
                OrderEntity(
                    id = "ord_1",
                    orderNumber = "TF-2026-041",
                    listingId = "lst_tote",
                    listingName = "Full-Grain Leather Tote",
                    sellerCode = "TF-ABA03",
                    sellerName = "Aba Leather Guild",
                    buyerName = "Adebayo Okafor",
                    quantity = 5,
                    unitPriceMinor = 6_200_000L,
                    totalMinor = 31_000_000L,
                    status = "Dispatched",
                    note = "Please wrap individually for retail display",
                    side = "buyer",
                    imageResKey = "tote",
                    createdAt = now - 2 * day,
                    updatedAt = now - 6 * hour,
                ),
                OrderEntity(
                    id = "ord_2",
                    orderNumber = "TF-2026-042",
                    listingId = "lst_ceramics",
                    listingName = "6-Piece Ceramic Table Set",
                    sellerCode = "TF-LEKKI01",
                    sellerName = "Lekki Roasters",
                    buyerName = "Bode & Sons Lounge",
                    quantity = 6,
                    unitPriceMinor = 3_900_000L,
                    totalMinor = 23_400_000L,
                    status = "Pending",
                    note = "Pickup at Ikeja stall tomorrow afternoon",
                    side = "seller",
                    imageResKey = "ceramics",
                    createdAt = now - 3 * hour,
                    updatedAt = now - 3 * hour,
                ),
            )
        )

        dao.upsertConversations(
            listOf(
                ConversationEntity(
                    id = "conv_1",
                    sellerCode = "TF-ABA03",
                    counterpartName = "Aba Leather Guild",
                    counterpartSubtitle = "Ariaria Market · Verified",
                    lastMessage = "Dispatch waybill sent — arrives Lagos tomorrow morning.",
                    unreadCount = 1,
                    orderRef = "TF-2026-041",
                    updatedAt = now - 40 * 60_000L,
                ),
                ConversationEntity(
                    id = "conv_2",
                    sellerCode = "TF-YABA02",
                    counterpartName = "Yaba Home Craft",
                    counterpartSubtitle = "Balogun Market · Verified",
                    lastMessage = "Yes, we can do ₦35,500 per set for 12 sets.",
                    unreadCount = 0,
                    orderRef = null,
                    updatedAt = now - 5 * hour,
                ),
            )
        )

        dao.insertMessages(
            listOf(
                ChatMessageEntity("msg_1", "conv_1", true, "Good morning! Can you confirm my order for 5 leather totes?", now - day),
                ChatMessageEntity("msg_2", "conv_1", false, "Confirmed! We applied your 5+ wholesale tier at ₦62,000 each.", now - 20 * hour),
                ChatMessageEntity("msg_3", "conv_1", false, "Dispatch waybill sent — arrives Lagos tomorrow morning.", now - 40 * 60_000L),
                ChatMessageEntity("msg_4", "conv_2", true, "Hi, what is your best wholesale price for 12 ceramic sets?", now - 6 * hour),
                ChatMessageEntity("msg_5", "conv_2", false, "Yes, we can do ₦35,500 per set for 12 sets.", now - 5 * hour),
            )
        )

        dao.upsertNotifications(
            listOf(
                NotificationEntity("ntf_1", "New wholesale order", "Bode & Sons Lounge ordered 6 × 6-Piece Ceramic Table Set (₦234,000).", "order", false, now - 3 * hour),
                NotificationEntity("ntf_2", "Low stock alert", "Extra Virgin Pantry Pack is down to 3 packs (reorder at 10).", "stock", false, now - 4 * hour),
                NotificationEntity("ntf_3", "Order dispatched", "Aba Leather Guild dispatched order #TF-2026-041.", "order", true, now - 6 * hour),
                NotificationEntity("ntf_4", "Watchlist tip", "Full-Grain Leather Tote has a 5+ unit tier saving ₦6,000 per piece.", "price", true, now - day),
            )
        )

        dao.upsertTeamMembers(
            listOf(
                TeamMemberEntity("tm_1", "Adebayo Okafor", "Owner", "+234 803 412 8890", "Active", "OWNER-001", now - 30 * day),
                TeamMemberEntity("tm_2", "Seyi Balogun", "Sales Cashier", "+234 812 440 9912", "Active", "TF-JOIN-8841", now - 12 * day),
            )
        )
    }
}
