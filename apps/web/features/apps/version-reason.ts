/**
 * What a version's `reason` says, in words.
 *
 * ONE map, because there are two places that show version history — the panel
 * beside an app and the full page behind "All N versions" — and each had its
 * own copy. They had already drifted: `section_redesigned` read "A part was
 * redesigned after its workflow was published" in one and "A part was
 * redesigned" in the other, so the same event described itself differently
 * depending on which screen you were looking at.
 *
 * `workflow_promoted` is listed for completeness; nothing writes it today —
 * publishing a part's changes records `section_redesigned` when the design
 * worker follows.
 */
const REASONS: Record<string, string> = {
  sections_changed: "What's in it changed",
  section_redesigned: "A part was redesigned",
  workflow_promoted: "A part's workflow went live",
  activated: "Switched on",
  restored: "Restored from an earlier version",
}

/** A stored reason as a sentence. An unknown one is de-underscored rather than
 *  hidden: a new reason on the server should read badly, never invisibly. */
export function versionReason(reason: string): string {
  return REASONS[reason] ?? reason.replace(/_/g, " ")
}
