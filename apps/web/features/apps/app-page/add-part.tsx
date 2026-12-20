"use client"

import { useMemo, useState } from "react"
import { useQueryClient } from "@tanstack/react-query"
import { Plug, Plus, Search, Sparkles, Wrench, X } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { addSection, type SectionDraft } from "@/lib/api/apps"
import { useCapabilities } from "@/features/capabilities/use-capabilities"
import { useTemplates, useWorkflows } from "@/lib/hooks/queries"
import { cn } from "@/lib/utils"

export type Source = "template" | "yours" | "capability"

/** Add a part to an app that already exists.
 *
 *  Every route in used to be the same one: open the chat and describe it. That
 *  is the right answer when you want something new, and the wrong one when the
 *  thing already exists — picking a ready-made or a part you already built
 *  should not cost a conversation. Connectors had no route in at all, despite
 *  the server having always accepted them.
 *
 *  The picker is small and appears where you clicked; the list only opens once
 *  a source is chosen, so the cheap decision stays cheap.
 */
export function AddPart({
  appId,
  onBuildWithAI,
  disabled,
}: {
  appId: string
  onBuildWithAI: () => void
  disabled?: boolean
}) {
  const [source, setSource] = useState<Source | null>(null)

  return (
    <div className="flex flex-col gap-3 rounded-xl border border-dashed border-outline-variant px-4 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm text-on-surface-variant">Add another part —</span>

        <Button
          variant={source === "template" ? "default" : "outline"}
          size="sm"
          disabled={disabled}
          onClick={() => setSource(source === "template" ? null : "template")}
        >
          <Wrench />
          From a ready-made
        </Button>
        <Button
          variant={source === "yours" ? "default" : "outline"}
          size="sm"
          disabled={disabled}
          onClick={() => setSource(source === "yours" ? null : "yours")}
        >
          <Plus />
          One you already built
        </Button>
        <Button
          variant={source === "capability" ? "default" : "outline"}
          size="sm"
          disabled={disabled}
          onClick={() => setSource(source === "capability" ? null : "capability")}
        >
          <Plug />
          A single action
        </Button>
        <Button variant="outline" size="sm" disabled={disabled} onClick={onBuildWithAI}>
          <Sparkles />
          Describe it
        </Button>

        {source ? (
          <Button variant="ghost" size="sm" className="ml-auto" onClick={() => setSource(null)}>
            <X />
            Close
          </Button>
        ) : (
          <span className="ui-label ml-auto">
            A step-by-step part runs a fixed list. An assistant decides each time.
          </span>
        )}
      </div>

      {source ? <SourceList appId={appId} source={source} onDone={() => setSource(null)} /> : null}
    </div>
  )
}

export function SourceList({
  appId,
  source,
  onDone,
}: {
  appId: string
  source: Source
  onDone: () => void
}) {
  const queryClient = useQueryClient()
  const [query, setQuery] = useState("")
  const [adding, setAdding] = useState<string | null>(null)

  const templates = useTemplates()
  const workflows = useWorkflows()
  const capabilities = useCapabilities()

  const rows = useMemo<{ key: string; title: string; note: string; draft: SectionDraft }[]>(() => {
    const needle = query.trim().toLowerCase()
    const match = (text: string) => !needle || text.toLowerCase().includes(needle)

    if (source === "template") {
      return (templates.data?.items ?? [])
        .filter((t) => match(`${t.name} ${t.description ?? ""}`))
        .map((t) => ({
          key: t.id,
          title: t.name,
          note: t.kind === "agent_workflow" ? "assistant · ready-made" : "ready-made",
          draft: { name: t.name, template_id: t.id },
        }))
    }
    if (source === "yours") {
      return (workflows.data?.items ?? [])
        .filter((w) => match(w.name))
        .map((w) => ({
          key: w.id,
          title: w.name,
          note: w.kind === "agent_workflow" ? "assistant · yours" : "yours",
          draft: { name: w.name, workflow_id: w.id },
        }))
    }
    // Only ACTIONS can back a part. Providers and groups are branches of the
    // catalogue tree with nothing to run, and the server rejects their tree ref
    // as an unknown capability — which is exactly what it did here first.
    return (capabilities.data ?? [])
      .filter((c) => c.kind === "action" && c.capabilityRef)
      .filter((c) => match(`${c.label} ${c.capabilityRef} ${c.group}`))
      .map((c) => ({
        key: c.capabilityRef,
        title: c.label,
        note: c.capabilityRef.startsWith("agent.")
          ? `assistant · ${c.group}`
          : `single action · ${c.group}`,
        draft: { name: c.label, capability_ref: c.capabilityRef },
      }))
  }, [source, query, templates.data, workflows.data, capabilities.data])

  const loading =
    (source === "template" && templates.isLoading) ||
    (source === "yours" && workflows.isLoading) ||
    (source === "capability" && capabilities.isLoading)

  async function add(row: { key: string; title: string; draft: SectionDraft }) {
    setAdding(row.key)
    try {
      await addSection(appId, row.draft)
      // The app view, its parts and its version count all move together.
      await queryClient.invalidateQueries({ queryKey: ["apps"] })
      toast.success(`${row.title} was added`)
      onDone()
    } catch {
      toast.error("Couldn't add that part. Try again.")
    } finally {
      setAdding(null)
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <label className="flex items-center gap-2 rounded-lg border border-outline-variant bg-surface-container/40 px-2.5 py-1.5">
        <Search className="size-3.5 shrink-0 text-on-surface-variant" />
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder={
            source === "capability" ? "Search actions…" : "Search…"
          }
          className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-on-surface-variant"
        />
      </label>

      {loading ? (
        <p className="px-1 py-4 text-center text-sm text-on-surface-variant">Loading…</p>
      ) : rows.length === 0 ? (
        <p className="px-1 py-4 text-center text-sm text-on-surface-variant">
          Nothing matches. Describe it instead and Lavanya will build it.
        </p>
      ) : (
        <ul className="flex max-h-64 flex-col gap-1 overflow-y-auto">
          {rows.map((row) => (
            <li key={row.key}>
              <button
                type="button"
                disabled={adding !== null}
                onClick={() => add(row)}
                className={cn(
                  "flex w-full items-center gap-2 rounded-lg border border-transparent px-2.5 py-2 text-left transition-colors",
                  "hover:border-outline-variant hover:bg-surface-container/60",
                  adding !== null && "opacity-60",
                )}
              >
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm text-on-surface">{row.title}</span>
                  <span className="block truncate text-xs text-on-surface-variant">{row.note}</span>
                </span>
                {adding === row.key ? <Spinner /> : <Plus className="size-3.5 shrink-0" />}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
