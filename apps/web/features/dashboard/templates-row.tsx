"use client"

import { TemplateShelf } from "@/features/library/template-shelf"

/**
 * "Start from Library" — the last band on the dashboard, and the only one that
 * is about starting something rather than watching something. It sits at the
 * bottom because a returning user's first question is "does anything need me",
 * not "what could I build".
 *
 * The cards are the Library's own. This band used to draw its own smaller tile,
 * which meant a template looked like one thing here and another on the shelf it
 * came from.
 */
export function TemplatesRow() {
  return <TemplateShelf count={3} />
}
