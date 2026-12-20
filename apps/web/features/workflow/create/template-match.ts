import type { TemplateListItemOut } from "@/lib/api/templates"

/**
 * Does a ready-made workflow already do what you just described?
 *
 * Scored HERE rather than server-side because the catalog is a few dozen rows
 * the page already holds — a search endpoint would be a round trip per keystroke
 * to rank a list that is already in memory. If the shelf ever grows past a few
 * hundred, this moves behind `GET /templates?search=`.
 *
 * The scoring is deliberately dumb and explainable: overlap of meaningful words
 * against the template's name, description, tags, category and the connectors it
 * needs. A person who types "chase unpaid invoices" should see the invoice
 * template; nobody should have to guess our vocabulary.
 */

/** Words that carry no intent — every automation sentence has them, so counting
 *  them would score every template against every sentence. */
const STOP = new Set([
  "a", "an", "the", "and", "or", "but", "if", "then", "to", "of", "in", "on",
  "at", "for", "with", "from", "by", "as", "is", "are", "was", "be", "been",
  "it", "its", "this", "that", "these", "those", "my", "our", "me", "we", "i",
  "you", "your", "when", "every", "each", "all", "any", "some", "into", "out",
  "up", "down", "do", "does", "did", "should", "would", "can", "will", "want",
  "need", "make", "get", "got", "new", "one", "so", "just", "also", "please",
])

/** Light stemming — plural and common verb endings only. "invoices" and
 *  "invoice" are the same intent, and a real stemmer is a dependency we do not
 *  need to make that true. */
function stem(word: string): string {
  if (word.length > 4 && word.endsWith("ies")) return `${word.slice(0, -3)}y`
  if (word.length > 4 && word.endsWith("es")) return word.slice(0, -2)
  if (word.length > 3 && word.endsWith("s") && !word.endsWith("ss")) return word.slice(0, -1)
  if (word.length > 5 && word.endsWith("ing")) return word.slice(0, -3)
  if (word.length > 4 && word.endsWith("ed")) return word.slice(0, -2)
  return word
}

export function words(text: string): string[] {
  return text
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter((w) => w.length > 1 && !STOP.has(w))
    .map(stem)
}

export type TemplateMatch = {
  template: TemplateListItemOut
  /** 0–100, for the reader: how much of what they said this template covers. */
  score: number
}

/** The haystack for one template — everything about it a person might name. */
function haystack(template: TemplateListItemOut): Set<string> {
  return new Set(
    words(
      [
        template.name,
        template.description ?? "",
        template.category,
        template.tags.join(" "),
        template.required_connectors.join(" "),
      ].join(" "),
    ),
  )
}

/**
 * Rank templates against what the user described.
 *
 * Returns only matches worth interrupting for: a person mid-sentence should not
 * be shown a 20% guess, and one weak overlap ("every") must never surface a
 * template — hence both a floor on the score and a minimum of two hit words for
 * anything but a very short description.
 */
export function matchTemplates(
  intent: string,
  templates: TemplateListItemOut[],
  { limit = 2, floor = 34 }: { limit?: number; floor?: number } = {},
): TemplateMatch[] {
  const asked = words(intent)
  if (asked.length === 0) return []
  const unique = Array.from(new Set(asked))

  return templates
    .map((template) => {
      const has = haystack(template)
      const hits = unique.filter((word) => has.has(word))
      // Share of what they SAID that this template covers — not share of the
      // template, or a big template would match everything.
      const score = Math.round((hits.length / unique.length) * 100)
      return { template, score, hitCount: hits.length }
    })
    .filter((m) => m.score >= floor && (m.hitCount >= 2 || unique.length === 1))
    .sort((a, b) => b.score - a.score)
    .slice(0, limit)
    .map(({ template, score }) => ({ template, score }))
}

/** Assert-based self-check. Run with `npx tsx` — see pending-edits for the
 *  same pattern. Fails loudly if the ranking stops behaving. */
export function runTemplateMatchSelfCheck(): void {
  const assert = (cond: boolean, msg: string) => {
    if (!cond) throw new Error(`template-match self-check failed: ${msg}`)
  }
  const t = (
    id: string,
    name: string,
    description: string,
    tags: string[] = [],
    connectors: string[] = [],
  ): TemplateListItemOut =>
    ({
      id,
      name,
      slug: id,
      description,
      category: "finance",
      status: "published",
      is_featured: false,
      tags,
      estimated_time: null,
      step_count: 3,
      required_connectors: connectors,
    }) as TemplateListItemOut

  const shelf = [
    t("inv", "Invoice chaser", "Chases unpaid invoices every Monday", ["invoice", "payment"], ["gmail"]),
    t("stock", "Stock reconciler", "Compares Tally stock against Flipkart", ["stock"], ["tally"]),
    t("lead", "Lead router", "Sends new leads to the right salesperson", ["crm"], ["slack"]),
  ]

  // Plain intent finds the right one.
  const m = matchTemplates("chase unpaid invoices", shelf)
  assert(m.length > 0 && m[0].template.id === "inv", `invoice intent → invoice template, got ${m[0]?.template.id}`)

  // Plural/singular are the same intent.
  assert(
    matchTemplates("invoice chasing", shelf)[0]?.template.id === "inv",
    "stemming: 'invoice chasing' still matches",
  )

  // A different subject finds a different template.
  assert(
    matchTemplates("compare tally stock with flipkart", shelf)[0]?.template.id === "stock",
    "stock intent → stock template",
  )

  // Stop words alone match NOTHING — the panel must stay quiet mid-sentence.
  assert(matchTemplates("every", shelf).length === 0, "stopword-only → no match")
  assert(matchTemplates("when a new one is", shelf).length === 0, "all-stopwords → no match")

  // Unrelated intent stays quiet rather than guessing.
  assert(matchTemplates("book a flight to Berlin", shelf).length === 0, "unrelated → no match")

  // Empty is safe.
  assert(matchTemplates("", shelf).length === 0, "empty intent → no match")

  // Never more than the limit.
  assert(matchTemplates("invoice payment stock tally", shelf, { limit: 2 }).length <= 2, "respects limit")

  console.log("template-match self-check passed")
}
