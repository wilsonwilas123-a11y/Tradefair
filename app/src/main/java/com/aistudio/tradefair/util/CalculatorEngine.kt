package com.aistudio.tradefair.util

import java.text.NumberFormat
import java.util.Locale
import kotlin.math.abs

// Faithful port of frontend/src/utils/calculator.ts
enum class CalcOperator(val symbol: String) {
    ADD("+"),
    SUB("−"),
    MUL("×"),
    DIV("÷"),
}

data class CalculatorState(
    val entry: String = "0",
    val left: Double? = null,
    val operator: CalcOperator? = null,
    val fresh: Boolean = true,
    val history: String = "",
    val error: Boolean = false,
)

object CalculatorEngine {
    val keypad: List<List<String>> = listOf(
        listOf("AC", "⌫", "%", "÷"),
        listOf("7", "8", "9", "×"),
        listOf("4", "5", "6", "−"),
        listOf("1", "2", "3", "+"),
        listOf("00", "0", ".", "="),
    )

    private fun compute(a: Double, b: Double, op: CalcOperator): Double = when (op) {
        CalcOperator.ADD -> a + b
        CalcOperator.SUB -> a - b
        CalcOperator.MUL -> a * b
        CalcOperator.DIV -> if (b == 0.0) Double.NaN else a / b
    }

    private fun resultText(value: Double): String? {
        if (!value.isFinite() || abs(value) >= 1e15) return null
        val rounded = String.format(Locale.US, "%.10f", value).trimEnd('0').trimEnd('.')
        return if (rounded == "-0" || rounded.isEmpty()) "0" else rounded
    }

    private fun operatorFor(key: String): CalcOperator? =
        CalcOperator.entries.firstOrNull { it.symbol == key }

    fun finish(state: CalculatorState): CalculatorState {
        if (state.left == null || state.operator == null || state.fresh) return state
        val right = state.entry.toDoubleOrNull() ?: return state
        val res = resultText(compute(state.left, right, state.operator))
            ?: return CalculatorState(entry = "Error", error = true)
        return CalculatorState(
            entry = res,
            left = null,
            operator = null,
            fresh = true,
            history = "${displayNumber(state.left)} ${state.operator.symbol} ${displayNumber(right)} =",
            error = false,
        )
    }

    fun pressKey(previous: CalculatorState, key: String): CalculatorState {
        if (key == "AC") return CalculatorState()
        val state = if (previous.error) CalculatorState() else previous
        if (key == "=") return finish(state)

        val op = operatorFor(key)
        if (op != null) {
            val resolved = if (state.operator != null && !state.fresh) finish(state) else state
            if (resolved.error) return resolved
            val left = if (state.operator != null && state.fresh) state.left else resolved.entry.toDoubleOrNull()
            return resolved.copy(
                left = left,
                operator = op,
                fresh = true,
                history = "${displayNumber(left ?: 0.0)} ${op.symbol}",
            )
        }

        if (key == "%") {
            if (state.operator != null && state.fresh) return state
            val value = state.entry.toDoubleOrNull() ?: return state
            val percent = if (state.left != null && (state.operator == CalcOperator.ADD || state.operator == CalcOperator.SUB)) {
                state.left * value / 100.0
            } else {
                value / 100.0
            }
            val entry = resultText(percent) ?: return CalculatorState(entry = "Error", error = true)
            return state.copy(
                entry = entry,
                fresh = state.operator == null,
                history = if (state.operator != null) state.history else "$value%",
            )
        }

        if (key == "⌫") {
            if (state.fresh) return state
            val shortened = state.entry.dropLast(1)
            return state.copy(entry = if (shortened.isEmpty() || shortened == "-") "0" else shortened)
        }

        val entry = if (state.fresh) "0" else state.entry
        if (key == ".") {
            return if (entry.contains('.')) state
            else state.copy(
                entry = "$entry.",
                fresh = false,
                history = if (state.operator != null) state.history else "",
            )
        }

        val next = if (entry == "0") {
            if (key == "00") "0" else key
        } else {
            entry + key
        }
        if (next.replace("-", "").replace(".", "").length > 14) return state
        return state.copy(
            entry = next,
            fresh = false,
            history = if (state.operator != null) state.history else "",
        )
    }

    fun quickCalculation(state: CalculatorState, label: String, factor: Double): CalculatorState {
        val resolved = finish(state)
        if (resolved.error) return resolved
        val base = if (resolved.operator != null && resolved.fresh) {
            resolved.left ?: 0.0
        } else {
            resolved.entry.toDoubleOrNull() ?: 0.0
        }
        val entry = resultText(base * factor) ?: return CalculatorState(entry = "Error", error = true)
        return CalculatorState(
            entry = entry,
            history = "${displayNumber(base)} $label =",
        )
    }

    fun displayNumber(value: Double): String {
        val nf = NumberFormat.getNumberInstance(Locale.forLanguageTag("en-NG"))
        nf.maximumFractionDigits = 6
        return nf.format(value)
    }

    fun formattedEntry(entry: String): String {
        if (entry == "Error") return entry
        val parts = entry.split('.')
        val intPart = parts[0].toLongOrNull()
        val nf = NumberFormat.getIntegerInstance(Locale.forLanguageTag("en-NG"))
        val formattedInt = if (intPart != null) nf.format(intPart) else parts[0]
        return if (parts.size > 1) "$formattedInt.${parts[1]}" else formattedInt
    }
}
