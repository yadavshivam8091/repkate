import type { AppView, InboxItem, SectionView } from "@/workflow-app/server/api"

/**
 * One computed health value, read by every place that shows it — the nav badge,
 * Home, and later the assistant. Three readers, one function, so the app can
 * never disagree with itself about whether something is wrong.
 *
 * Derived from what the page already fetched: no extra query, so showing health
 * costs nothing. The ceiling is that it only sees trouble that has SURFACED —
 * a connection that expired but has not blocked anything yet looks healthy.
 * ponytail: proactive readiness sweep when silent breakage starts to bite.
 */
export type Health = "ok" | "attention" | "dormant"

function sectionHealth(section: SectionView, inbox: InboxItem[]): Health {
  // Proposed, not built: nothing is wrong with it yet.
  if (section.design_status === "planned") return "ok"
  if (!section.is_live) return "dormant"
  if (section.design_status === "failed") return "attention"
  if (section.attention_rows > 0) return "attention"
  if (inbox.some((item) => item.section_id === section.id)) return "attention"
  return "ok"
}

/** The app is as healthy as its worst section — anything else lets a broken
 *  section hide behind three working ones. */
export function appHealth(view: AppView, inbox: InboxItem[]): Health {
  const all = view.sections.map((section) => sectionHealth(section, inbox))
  if (all.includes("dormant")) return "dormant"
  if (all.includes("attention")) return "attention"
  return "ok"
}
