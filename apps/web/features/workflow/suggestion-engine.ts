"use client"

import { filterCapabilities, type CapabilityRef } from "@/features/capabilities/api/capabilities"

/** One suggestion shown in the composer typeahead. */
export type SuggestionItem = {
  id: string
  label: string
  ref?: string
  /** Connector slug for brand icon rendering (e.g. "gmail", "slack"). */
  icon?: string
  group?: string
  kind: string
}

export type SuggestionContext = {
  /** The word the user is currently typing. */
  query: string
}

/** A pluggable source of suggestions. Add more (templates, history, slash-commands…). */
export type SuggestionProvider = {
  id: string
  suggest: (ctx: SuggestionContext) => SuggestionItem[]
}

/**
 * Frontend suggestion engine. Composes providers and returns ranked suggestions for
 * the current query. Today it has a single capabilities provider; later we register
 * more providers here (templates, recent prompts, slash-commands) without touching
 * the editor — the editor just calls `engine.query(...)`.
 */
export class SuggestionEngine {
  private providers: SuggestionProvider[] = []

  register(provider: SuggestionProvider): this {
    this.providers.push(provider)
    return this
  }

  query(ctx: SuggestionContext, limit = 8): SuggestionItem[] {
    const query = ctx.query.trim()
    if (query.length < 3) return []
    const results: SuggestionItem[] = []
    for (const provider of this.providers) {
      for (const item of provider.suggest({ query })) {
        results.push(item)
        if (results.length >= limit) return results
      }
    }
    return results
  }
}

/** Suggests invokable capabilities by name/group (e.g. "whatsapp" → Send Message). */
export function capabilityProvider(
  getCapabilities: () => CapabilityRef[],
): SuggestionProvider {
  return {
    id: "capabilities",
    suggest: ({ query }) =>
      filterCapabilities(getCapabilities(), query).map((c) => ({
        id: c.id,
        label: c.label || c.ref || c.id,
        ref: c.ref,
        icon: c.ref.split(".")[0] ?? undefined,
        group: c.group || "Capabilities",
        kind: "capability",
      })),
  }
}
