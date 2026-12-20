/**
 * A stable colour per row, hashed from its id.
 *
 * Identity, not status: it tells rows apart at a glance in a long list, which
 * is why the reference designs give every row a tinted icon tile. Hashed off
 * the ID rather than the array index so a row keeps its colour when the list is
 * filtered, sorted or paged — an index-based colour reshuffles on every filter
 * and stops being an identity at all.
 *
 * Extracted from the dashboard's automations table so the workflows list uses
 * the same palette instead of forking it.
 */
const ROW_TONES = [
  "bg-violet-500/12 text-violet-600 dark:text-violet-400",
  "bg-blue-500/12 text-blue-600 dark:text-blue-400",
  "bg-emerald-500/12 text-emerald-600 dark:text-emerald-400",
  "bg-amber-500/12 text-amber-600 dark:text-amber-400",
  "bg-rose-500/12 text-rose-600 dark:text-rose-400",
  "bg-teal-500/12 text-teal-600 dark:text-teal-400",
]

export function rowTone(id: string): string {
  let hash = 0
  for (let i = 0; i < id.length; i += 1) hash = (hash * 31 + id.charCodeAt(i)) >>> 0
  return ROW_TONES[hash % ROW_TONES.length]
}
