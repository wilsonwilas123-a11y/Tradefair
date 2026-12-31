package com.aistudio.tradefair.util

import java.text.NumberFormat
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import kotlin.math.abs

object Format {
    private val lagosTz: TimeZone = TimeZone.getTimeZone("Africa/Lagos")

    fun nairaMinor(minor: Long, includeDecimals: Boolean = false): String =
        naira(minor / 100.0, includeDecimals)

    fun naira(amount: Double, includeDecimals: Boolean = false): String {
        val nf = NumberFormat.getNumberInstance(Locale.forLanguageTag("en-NG"))
        nf.minimumFractionDigits = if (includeDecimals) 2 else 0
        nf.maximumFractionDigits = if (includeDecimals) 2 else 0
        return "₦${nf.format(amount)}"
    }

    fun compactNaira(minor: Long): String {
        val value = minor / 100.0
        return when {
            abs(value) >= 1_000_000 -> String.format(Locale.US, "₦%.1fM", value / 1_000_000)
            abs(value) >= 1_000 -> String.format(Locale.US, "₦%.1fk", value / 1_000)
            else -> naira(value)
        }
    }

    fun number(value: Double, maxDecimals: Int = 2): String {
        val nf = NumberFormat.getNumberInstance(Locale.forLanguageTag("en-NG"))
        nf.maximumFractionDigits = maxDecimals
        return nf.format(value)
    }

    fun relativeTime(epochMs: Long): String {
        val diffSec = (System.currentTimeMillis() - epochMs) / 1000L
        return when {
            diffSec < 60 -> "just now"
            diffSec < 3600 -> "${diffSec / 60}m ago"
            diffSec < 86400 -> "${diffSec / 3600}h ago"
            diffSec < 604800 -> "${diffSec / 86400}d ago"
            else -> dateShort(epochMs)
        }
    }

    fun dateShort(epochMs: Long): String {
        val sdf = SimpleDateFormat("d MMM", Locale.getDefault())
        sdf.timeZone = lagosTz
        return sdf.format(Date(epochMs))
    }

    fun dateTime(epochMs: Long): String {
        val sdf = SimpleDateFormat("d MMM, h:mm a", Locale.getDefault())
        sdf.timeZone = lagosTz
        return sdf.format(Date(epochMs))
    }

    fun timeOnly(epochMs: Long): String {
        val sdf = SimpleDateFormat("h:mm a", Locale.getDefault())
        sdf.timeZone = lagosTz
        return sdf.format(Date(epochMs))
    }

    fun dayKey(epochMs: Long): String {
        val sdf = SimpleDateFormat("yyyy-MM-dd", Locale.US)
        sdf.timeZone = lagosTz
        return sdf.format(Date(epochMs))
    }

    fun weekdayShort(epochMs: Long): String {
        val sdf = SimpleDateFormat("EEE", Locale.getDefault())
        sdf.timeZone = lagosTz
        return sdf.format(Date(epochMs))
    }

    fun sanitizeDecimal(input: String): String {
        val cleaned = input.replace(Regex("[^0-9.]"), "")
        val dotIndex = cleaned.indexOf('.')
        return if (dotIndex == -1) cleaned
        else cleaned.substring(0, dotIndex + 1) + cleaned.substring(dotIndex + 1).replace(".", "")
    }
}

data class WholesaleTier(
    val minQuantity: Int,
    val unitPriceMinor: Long,
)

object Pricing {
    fun unitPriceFor(
        retailPriceMinor: Long,
        tiers: List<WholesaleTier>,
        quantity: Int,
    ): Long {
        val matching = tiers
            .filter { quantity >= it.minQuantity }
            .maxByOrNull { it.minQuantity }
        return matching?.unitPriceMinor ?: retailPriceMinor
    }

    fun nextTier(tiers: List<WholesaleTier>, quantity: Int): WholesaleTier? =
        tiers
            .filter { it.minQuantity > quantity }
            .minByOrNull { it.minQuantity }
}
