"use client"

/**
 * Moved to `lib/hooks/queries`, where every shared resource hook now lives.
 *
 * Kept as a re-export rather than a second definition: the same query with two
 * definitions is how `["templates","for-app"]` and `["templates",params]` came
 * to be separate caches for one endpoint.
 */

export { useTemplates } from "@/lib/hooks/queries"
