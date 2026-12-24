/**
 * TradeFair Formatting Utilities
 *
 * Currency, number, and date formatting for Nigerian locale
 */

import { toIntlLocale, type AppLocale } from '../i18n/types';

/**
 * Format a number as Nigerian Naira currency
 * @example formatNaira(148500) // "₦148,500"
 * @example formatNaira(148500.50, true) // "₦148,500.50"
 */
export function formatNaira(amount: number, includeDecimals: boolean = false): string {
  const formatted = amount.toLocaleString('en-NG', {
    minimumFractionDigits: includeDecimals ? 2 : 0,
    maximumFractionDigits: includeDecimals ? 2 : 0,
  });

  return `₦${formatted}`;
}

/**
 * Format a number with comma separators (no currency symbol)
 * @example formatNumber(148500) // "148,500"
 */
export function formatNumber(value: number, locale: AppLocale = 'en'): string {
  try {
    return value.toLocaleString(toIntlLocale(locale));
  } catch {
    return value.toLocaleString('en-NG');
  }
}

/**
 * Parse a formatted Naira string back to a number
 * @example parseNaira("₦148,500") // 148500
 */
export function parseNaira(value: string): number {
  const cleaned = value.replace(/[₦,\s]/g, '');
  return parseFloat(cleaned) || 0;
}

/**
 * Format a date for Lagos timezone
 * @example formatDate(new Date(), 'short') // "09/12/2026"
 * @example formatDate(new Date(), 'long') // "9 December 2026"
 */
export function formatDate(
  date: Date | string,
  style: 'short' | 'medium' | 'long' = 'medium',
  locale: AppLocale = 'en'
): string {
  const dateObj = typeof date === 'string' ? new Date(date) : date;
  const intlLocale = toIntlLocale(locale);

  if (style === 'short') {
    const day = dateObj.getDate().toString().padStart(2, '0');
    const month = (dateObj.getMonth() + 1).toString().padStart(2, '0');
    const year = dateObj.getFullYear();
    return `${day}/${month}/${year}`;
  }

  if (style === 'long') {
    try {
      return dateObj.toLocaleDateString(intlLocale, {
        day: 'numeric',
        month: 'long',
        year: 'numeric',
      });
    } catch {
      return dateObj.toLocaleDateString('en-NG', {
        day: 'numeric',
        month: 'long',
        year: 'numeric',
      });
    }
  }

  // medium
  try {
    return dateObj.toLocaleDateString(intlLocale, {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    });
  } catch {
    return dateObj.toLocaleDateString('en-NG', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    });
  }
}

/**
 * Format a datetime for Lagos timezone
 * @example formatDateTime(new Date()) // "9 Dec 2026, 10:40 PM"
 */
export function formatDateTime(date: Date | string, locale: AppLocale = 'en'): string {
  const dateObj = typeof date === 'string' ? new Date(date) : date;
  const intlLocale = toIntlLocale(locale);

  const datePart = formatDate(dateObj, 'medium', locale);

  let timePart: string;
  try {
    timePart = dateObj.toLocaleTimeString(intlLocale, {
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
    });
  } catch {
    timePart = dateObj.toLocaleTimeString('en-NG', {
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
    });
  }

  return `${datePart}, ${timePart}`;
}

/**
 * Format a time for Lagos timezone
 * @example formatTime(new Date()) // "10:40 PM"
 */
export function formatTime(date: Date | string, locale: AppLocale = 'en'): string {
  const dateObj = typeof date === 'string' ? new Date(date) : date;
  const intlLocale = toIntlLocale(locale);

  try {
    return dateObj.toLocaleTimeString(intlLocale, {
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
    });
  } catch {
    return dateObj.toLocaleTimeString('en-NG', {
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
    });
  }
}

/**
 * Calculate relative time (e.g., "2 days ago", "in 3 hours")
 */
export function formatRelativeTime(date: Date | string): string {
  const dateObj = typeof date === 'string' ? new Date(date) : date;
  const now = new Date();
  const diffMs = dateObj.getTime() - now.getTime();
  const diffSec = Math.round(diffMs / 1000);
  const diffMin = Math.round(diffSec / 60);
  const diffHour = Math.round(diffMin / 60);
  const diffDay = Math.round(diffHour / 24);

  if (Math.abs(diffSec) < 60) return 'just now';
  if (Math.abs(diffMin) < 60) {
    return `${Math.abs(diffMin)} min${Math.abs(diffMin) !== 1 ? 's' : ''} ${
      diffMin < 0 ? 'ago' : 'from now'
    }`;
  }
  if (Math.abs(diffHour) < 24) {
    return `${Math.abs(diffHour)} hour${Math.abs(diffHour) !== 1 ? 's' : ''} ${
      diffHour < 0 ? 'ago' : 'from now'
    }`;
  }
  if (Math.abs(diffDay) < 7) {
    return `${Math.abs(diffDay)} day${Math.abs(diffDay) !== 1 ? 's' : ''} ${
      diffDay < 0 ? 'ago' : 'from now'
    }`;
  }

  return formatDate(dateObj, 'medium');
}

/**
 * Truncate text with ellipsis
 * @example truncate("Long business name here", 20) // "Long business name..."
 */
export function truncate(text: string, maxLength: number): string {
  if (text.length <= maxLength) return text;
  return text.slice(0, maxLength).trim() + '...';
}

/**
 * Format phone number for Nigerian format
 * @example formatPhoneNumber("08012345678") // "+234 801 234 5678"
 */
export function formatPhoneNumber(phone: string): string {
  const cleaned = phone.replace(/\D/g, '');

  // If starts with 0, replace with +234
  if (cleaned.startsWith('0')) {
    const withoutZero = cleaned.slice(1);
    return `+234 ${withoutZero.slice(0, 3)} ${withoutZero.slice(3, 6)} ${withoutZero.slice(6)}`;
  }

  // If starts with 234, add +
  if (cleaned.startsWith('234')) {
    const digits = cleaned.slice(3);
    return `+234 ${digits.slice(0, 3)} ${digits.slice(3, 6)} ${digits.slice(6)}`;
  }

  return phone;
}
