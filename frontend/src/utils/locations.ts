/**
 * The logic behind the location autocomplete, separated from the component so it can be tested.
 *
 * The one rule that matters: a completion list offers what the trader has *started typing*, not
 * everything that contains those letters. The backend already prefix-matches, but the list is filtered
 * locally as well — the field must not show a suggestion the user did not type the start of while the
 * network is still in flight, and it must keep working with no network at all, where the typed value is
 * the only thing available and still perfectly valid.
 */

export interface Locatable {
  label: string;
  kind: string;
  uses: number;
}

/** Case- and whitespace-insensitive prefix test. Empty text matches nothing rather than everything. */
export function startsWithTerm(label: string, term: string): boolean {
  const needle = term.trim().toLowerCase();
  if (!needle) return false;
  return label.trim().toLowerCase().startsWith(needle);
}

/**
 * The rows to show: prefix matches, deduplicated on kind + name, most-used first.
 *
 * Deduplication is necessary because a name can arrive from two sources at once — "Ikeja Goat Shop"
 * exists both in the curated markets table and in what traders typed — and showing it twice in a
 * five-item dropdown wastes the list.
 */
export function filterSuggestions<T extends Locatable>(rows: T[], term: string, limit = 6): T[] {
  const seen = new Set<string>();
  const out: T[] = [];
  for (const row of rows) {
    if (!startsWithTerm(row.label, term)) continue;
    const key = `${row.kind}:${row.label.trim().toLowerCase()}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(row);
  }
  out.sort((a, b) => b.uses - a.uses || a.label.localeCompare(b.label, 'en'));
  return out.slice(0, limit);
}

/** Is it worth asking the server? One character is enough, but a bare space is not. */
export function shouldQuery(term: string): boolean {
  return term.trim().length >= 1;
}

/** A short, stable description of a suggestion for screen readers and the list key. */
export function suggestionKey(row: Locatable): string {
  return `${row.kind}:${row.label.trim().toLowerCase()}`;
}
