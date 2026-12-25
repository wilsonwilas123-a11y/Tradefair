/**
 * Text sanitizers/parsers for form inputs.
 *
 * The recurring bug class these exist to kill: decimal-pad keyboards still
 * admit an unlimited stream ("1.2.3", pasted "₦1,500"), and `Number()` on
 * that text is NaN (or, with parseNaira stripping commas, 100× wrong).
 * Sanitizing at the onChange boundary keeps the field state always
 * parseable, and parseDecimalText handles the pasted/programmatic cases.
 */

/**
 * Keep digits and a single decimal separator. Commas become dots (the
 * decimal-comma locales Nigerian phones often use), everything else —
 * currency signs, spaces, letters — is dropped. "1.2.3" -> "1.23",
 * "1,5" -> "1.5", "₦2 500" -> "2500".
 */
export function sanitizeDecimalText(text: string): string {
  const cleaned = text.replace(/[^0-9.,]/g, '').replace(/,/g, '.');
  const firstDot = cleaned.indexOf('.');
  if (firstDot === -1) return cleaned;
  return cleaned.slice(0, firstDot + 1) + cleaned.slice(firstDot + 1).replace(/\./g, '');
}

/** Decimal text with an optional leading minus (coordinates). */
export function sanitizeSignedDecimalText(text: string): string {
  const negative = text.trim().startsWith('-');
  return (negative ? '-' : '') + sanitizeDecimalText(text);
}

/** Digits only ("08a3" -> "083"). */
export function sanitizeIntegerText(text: string): string {
  return text.replace(/\D/g, '');
}

/**
 * Phone-number text: one optional leading "+" (international form) plus at
 * most 15 digits (the E.164 cap). Letters, spaces and dashes from a paste
 * are dropped so the stored value is always dialable as-is:
 * "+234 803-412" -> "+234803412", "0803abc" -> "0803".
 */
export function sanitizePhoneText(text: string): string {
  const trimmed = text.trim();
  const digits = trimmed.replace(/\D/g, '').slice(0, 15);
  return (trimmed.startsWith('+') ? '+' : '') + digits;
}

/**
 * Tolerant decimal parse for display/pasted strings: strips ₦ and spaces,
 * treats commas as thousands separators when a dot is also present
 * ("1,500.50" -> 1500.5) and as the decimal separator otherwise
 * ("1,5" -> 1.5, matching the decimal-comma convention). Null when the
 * text carries no number at all — callers decide what empty means.
 */
export function parseDecimalText(text: string): number | null {
  const raw = text.trim().replace(/[₦\s]/g, '');
  if (!raw) return null;
  const normalized = raw.includes('.') && raw.includes(',')
    ? raw.replace(/,/g, '')
    : raw.replace(',', '.');
  const value = parseFloat(normalized);
  return Number.isFinite(value) ? value : null;
}

/**
 * Shape a YYYY-MM-DD field as the user types: digits only, dashes inserted
 * after the year and month. "06121990" -> "0612-19-90"; backspacing over a
 * dash re-formats cleanly instead of fighting the raw text.
 */
export function formatIsoDateInput(text: string): string {
  const digits = text.replace(/\D/g, '').slice(0, 8);
  if (digits.length <= 4) return digits;
  if (digits.length <= 6) return `${digits.slice(0, 4)}-${digits.slice(4)}`;
  return `${digits.slice(0, 4)}-${digits.slice(4, 6)}-${digits.slice(6)}`;
}
