package com.aistudio.tradefair.data

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AcUnit
import androidx.compose.material.icons.outlined.AccountBalanceWallet
import androidx.compose.material.icons.outlined.Agriculture
import androidx.compose.material.icons.outlined.BakeryDining
import androidx.compose.material.icons.outlined.Build
import androidx.compose.material.icons.outlined.CameraAlt
import androidx.compose.material.icons.outlined.CarRepair
import androidx.compose.material.icons.outlined.Checkroom
import androidx.compose.material.icons.outlined.CleaningServices
import androidx.compose.material.icons.outlined.Computer
import androidx.compose.material.icons.outlined.Construction
import androidx.compose.material.icons.outlined.ContentCut
import androidx.compose.material.icons.outlined.Devices
import androidx.compose.material.icons.outlined.DirectionsCar
import androidx.compose.material.icons.outlined.ElectricalServices
import androidx.compose.material.icons.outlined.Event
import androidx.compose.material.icons.outlined.FitnessCenter
import androidx.compose.material.icons.outlined.HomeWork
import androidx.compose.material.icons.outlined.Kitchen
import androidx.compose.material.icons.outlined.LocalGasStation
import androidx.compose.material.icons.outlined.LocalLaundryService
import androidx.compose.material.icons.outlined.LocalPharmacy
import androidx.compose.material.icons.outlined.LocalShipping
import androidx.compose.material.icons.outlined.Pets
import androidx.compose.material.icons.outlined.PhoneAndroid
import androidx.compose.material.icons.outlined.Plumbing
import androidx.compose.material.icons.outlined.Print
import androidx.compose.material.icons.outlined.Restaurant
import androidx.compose.material.icons.outlined.School
import androidx.compose.material.icons.outlined.ShoppingBasket
import androidx.compose.material.icons.outlined.SolarPower
import androidx.compose.material.icons.outlined.Spa
import androidx.compose.material.icons.outlined.Storefront
import androidx.compose.material.icons.outlined.WaterDrop
import androidx.compose.material.icons.outlined.Weekend
import androidx.compose.ui.graphics.vector.ImageVector

data class MarketHubInfo(
    val id: String,
    val name: String,
    val city: String,
    val state: String,
    val specialty: String,
    val vendorCount: Int,
)

data class CategoryInfo(
    val name: String,
    val icon: ImageVector,
    val group: String = "Products & Trade",
)

object TradeFairConstants {
    const val GROUP_PRODUCTS = "Products & Trade"
    const val GROUP_SERVICES = "Services"
    const val GROUP_CUSTOM = "Custom"

    val marketplaceCategories = listOf(
        "All",
        "Food & Groceries",
        "Electronics",
        "Home",
        "Fashion",
        "Phones & Accessories",
        "Solar & Electricals",
        "Services",
    )

    val businessCategories = listOf(
        // Products & Trade (includes all 19 original TradeFair categories + expanded list)
        CategoryInfo("Provisions/Grocery", Icons.Outlined.ShoppingBasket, GROUP_PRODUCTS),
        CategoryInfo("Food & Drinks / Restaurant / Bukka", Icons.Outlined.Restaurant, GROUP_PRODUCTS),
        CategoryInfo("Bakery & Confectionery", Icons.Outlined.BakeryDining, GROUP_PRODUCTS),
        CategoryInfo("Frozen Food & Cold Room", Icons.Outlined.AcUnit, GROUP_PRODUCTS),
        CategoryInfo("Pharmacy / Chemist / Patent Medicine", Icons.Outlined.LocalPharmacy, GROUP_PRODUCTS),
        CategoryInfo("Cosmetics, Skincare & Perfumes", Icons.Outlined.Spa, GROUP_PRODUCTS),
        CategoryInfo("Fashion, Clothing & Fabrics", Icons.Outlined.Checkroom, GROUP_PRODUCTS),
        CategoryInfo("Phones & Accessories", Icons.Outlined.PhoneAndroid, GROUP_PRODUCTS),
        CategoryInfo("Electronics & Appliances", Icons.Outlined.Devices, GROUP_PRODUCTS),
        CategoryInfo("Solar & Inverter / Electricals", Icons.Outlined.SolarPower, GROUP_PRODUCTS),
        CategoryInfo("Gas & Fuel / Cooking Gas (LPG) Refill", Icons.Outlined.LocalGasStation, GROUP_PRODUCTS),
        CategoryInfo("Auto Spare Parts & Accessories", Icons.Outlined.CarRepair, GROUP_PRODUCTS),
        CategoryInfo("Car Dealership / Vehicles", Icons.Outlined.DirectionsCar, GROUP_PRODUCTS),
        CategoryInfo("Building Materials & Hardware", Icons.Outlined.Construction, GROUP_PRODUCTS),
        CategoryInfo("Furniture & Home Decor", Icons.Outlined.Weekend, GROUP_PRODUCTS),
        CategoryInfo("Household & Plastics", Icons.Outlined.Kitchen, GROUP_PRODUCTS),
        CategoryInfo("Agro-Allied / Farm Produce", Icons.Outlined.Agriculture, GROUP_PRODUCTS),
        CategoryInfo("Stationery, Books & Office Supplies", Icons.Outlined.Print, GROUP_PRODUCTS),
        CategoryInfo("Water Supply / Pure Water / Ice", Icons.Outlined.WaterDrop, GROUP_PRODUCTS),
        CategoryInfo("General Merchandise / Other", Icons.Outlined.Storefront, GROUP_PRODUCTS),

        // Services
        CategoryInfo("Salon, Barbering & Beauty Services", Icons.Outlined.ContentCut, GROUP_SERVICES),
        CategoryInfo("Tailoring & Fashion Design", Icons.Outlined.Checkroom, GROUP_SERVICES),
        CategoryInfo("Phone, Laptop & Gadget Repair", Icons.Outlined.Build, GROUP_SERVICES),
        CategoryInfo("Auto Mechanic & Diagnostics", Icons.Outlined.CarRepair, GROUP_SERVICES),
        CategoryInfo("Logistics, Dispatch & Delivery", Icons.Outlined.LocalShipping, GROUP_SERVICES),
        CategoryInfo("POS & Agency Banking", Icons.Outlined.AccountBalanceWallet, GROUP_SERVICES),
        CategoryInfo("Laundry & Dry Cleaning", Icons.Outlined.LocalLaundryService, GROUP_SERVICES),
        CategoryInfo("Cleaning & Fumigation Services", Icons.Outlined.CleaningServices, GROUP_SERVICES),
        CategoryInfo("Catering & Event Planning", Icons.Outlined.Event, GROUP_SERVICES),
        CategoryInfo("Printing, Branding & Cybercafe", Icons.Outlined.Print, GROUP_SERVICES),
        CategoryInfo("Electrical & Wiring Services", Icons.Outlined.ElectricalServices, GROUP_SERVICES),
        CategoryInfo("Plumbing & Borehole Services", Icons.Outlined.Plumbing, GROUP_SERVICES),
        CategoryInfo("IT, Software & Digital Services", Icons.Outlined.Computer, GROUP_SERVICES),
        CategoryInfo("Photography & Videography", Icons.Outlined.CameraAlt, GROUP_SERVICES),
        CategoryInfo("Real Estate & Property Management", Icons.Outlined.HomeWork, GROUP_SERVICES),
        CategoryInfo("Tutoring, Training & Education", Icons.Outlined.School, GROUP_SERVICES),
        CategoryInfo("Fitness, Gym & Wellness", Icons.Outlined.FitnessCenter, GROUP_SERVICES),
        CategoryInfo("Veterinary & Pet Care Services", Icons.Outlined.Pets, GROUP_SERVICES),
    )

    val businessTypes = listOf("Retailer", "Wholesaler / Supplier", "Both")

    val shopPositions = listOf(
        "Inside Market",
        "On a Street",
        "Along Road",
    )

    val cities = listOf("All Nigeria", "Lagos", "Abuja", "Kano", "Aba", "Port Harcourt")

    val nigerianStates = listOf(
        "Lagos", "Abuja", "Kano", "Rivers", "Oyo", "Kaduna", "Ogun", "Anambra", "Delta", "Edo", "Abia"
    )

    val lagosLgas = listOf(
        "Ikeja", "Eti-Osa", "Lagos Island", "Lagos Mainland", "Surulere",
        "Alimosho", "Kosofe", "Mushin", "Oshodi-Isolo", "Apapa", "Ikorodu", "Shomolu"
    )

    val marketHubs = listOf(
        MarketHubInfo("hub_cv", "Computer Village", "Ikeja", "Lagos", "Phones, laptops & electronics", 420),
        MarketHubInfo("hub_balogun", "Balogun Market", "Lagos Island", "Lagos", "Textiles, fashion & ceramics", 860),
        MarketHubInfo("hub_ariaria", "Ariaria Market", "Aba", "Abia", "Leather goods, shoes & wholesale apparel", 640),
        MarketHubInfo("hub_mile12", "Mile 12 Fresh", "Kosofe", "Lagos", "Fresh produce & bulk groceries", 510),
        MarketHubInfo("hub_wuse", "Wuse Market", "Abuja", "Abuja", "General trade & household goods", 390),
        MarketHubInfo("hub_onitsha", "Onitsha Main Market", "Onitsha", "Anambra", "Wholesale distribution & provisions", 930),
    )

    val quickChatReplies = listOf(
        "Is this still available?",
        "What is your best wholesale price?",
        "Can you deliver to Ikeja?",
        "Do you have more photos?",
    )

    val nigerianBanks = listOf(
        "Access Bank", "GTBank", "Zenith Bank", "First Bank", "UBA",
        "Moniepoint MFB", "OPay", "Kuda Bank", "Fidelity Bank", "Stanbic IBTC"
    )
}
