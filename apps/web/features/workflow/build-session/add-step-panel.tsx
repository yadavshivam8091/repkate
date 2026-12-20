"use client"

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import {
  ArrowLeft,
  Braces,
  ChevronDown,
  ChevronRight,
  Globe,
  LayoutGrid,
  Search,
  Split,
  Sparkles,
  UserCheck,
  X,
} from "lucide-react"

import { ConnectorIcon } from "@/components/ui/connector-icon"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import {
  getConnectorCapabilities,
  getIntegrationsPage,
  searchCatalogActions,
  searchCatalogTriggers,
  type CatalogAction,
  type Integration,
} from "@/lib/api/integrations"
import { cn } from "@/lib/utils"

/**
 * Add a step: every kind of thing a workflow can do, in sections.
 *
 * The catalog is not one list — it is 7,200 connector actions and a few dozen
 * of everything else (agents, conditions, transforms, approvals, browser). A
 * flat list buries the 45 useful agents under an alphabet of apps, and a person
 * who does not already know the word "capability" cannot guess that an AI step
 * lives in the same place as Gmail. Sections say what exists.
 *
 * One section open at a time, and an open one SCROLLS — every section behaves
 * the same way, whether it holds two rows or forty-five. The one difference is
 * forced by size: Apps cannot be listed at all (7,200 rows), so it drills down
 * connector → action instead.
 *
 * Search cuts across all of it, because a person who knows what they want
 * should never have to guess which section we filed it under.
 */

export type SectionKey = "connector" | "agent" | "logic" | "transform" | "human" | "browser"

export const SECTIONS: Array<{
  key: SectionKey
  label: string
  blurb: string
  icon: typeof LayoutGrid
}> = [
  { key: "connector", label: "Apps", blurb: "Gmail, Sheets, Tally, WhatsApp…", icon: LayoutGrid },
  { key: "agent", label: "AI agents", blurb: "Read, judge, draft, summarise", icon: Sparkles },
  { key: "logic", label: "Conditions", blurb: "Only continue when…", icon: Split },
  { key: "transform", label: "Transform", blurb: "Reshape data between steps", icon: Braces },
  { key: "human", label: "Approvals", blurb: "Pause for a person", icon: UserCheck },
  { key: "browser", label: "Browser", blurb: "Portals with no API", icon: Globe },
]

export function AddStepPanel({
  kind,
  title,
  sections = SECTIONS,
  onPick,
  onCancel,
}: {
  kind: "action" | "trigger"
  title: string
  /** Which sections this picker offers. Everything, unless the caller is
   *  picking for something narrower — a helper is granted apps and other
   *  helpers, never a condition or a pause, because it has no flow to put one
   *  in. Filtering the ONE picker beats a second picker that drifts. */
  sections?: typeof SECTIONS
  /** A concrete, addable capability was chosen. */
  onPick: (choice: { capabilityRef: string; label: string }) => void
  onCancel: () => void
}) {
  const [search, setSearch] = useState("")
  /** The connector being drilled into, inside the Apps section. */
  const [connector, setConnector] = useState<Integration | null>(null)
  /** Apps leads: it is what most steps are. One open at a time. */
  const [open, setOpen] = useState<SectionKey | null>(sections[0]?.key ?? null)

  const term = search.trim()
  const searching = term.length > 1

  /** Search ignores sections entirely — it is the escape hatch from them. */
  const hits = useQuery({
    queryKey: ["add-panel-search", kind, term],
    queryFn: () =>
      kind === "trigger"
        ? searchCatalogTriggers(term, { limit: 24 })
        : searchCatalogActions(term, { limit: 24 }),
    enabled: searching,
    staleTime: 60_000,
  })

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 items-center gap-2 border-b border-outline-variant px-3 py-2.5">
        {connector ? (
          <button
            type="button"
            onClick={() => setConnector(null)}
            aria-label="Back to sections"
            className="flex size-6 items-center justify-center rounded-md text-on-surface-variant hover:bg-surface-container hover:text-on-surface"
          >
            <ArrowLeft className="size-3.5" />
          </button>
        ) : null}
        {connector ? (
          <span className="flex min-w-0 items-center gap-1.5 text-sm font-medium text-on-surface">
            <ConnectorIcon connector={connector.connector} size={16} />
            <span className="truncate">{connector.name}</span>
          </span>
        ) : (
          <span className="text-sm font-medium text-on-surface">{title}</span>
        )}
        <button
          type="button"
          onClick={onCancel}
          aria-label="Close"
          className="ml-auto flex size-6 items-center justify-center rounded-md text-on-surface-variant hover:bg-surface-container hover:text-on-surface"
        >
          <X className="size-3.5" />
        </button>
      </div>

      {connector ? (
        <ActionList kind={kind} connector={connector} onPick={onPick} />
      ) : (
        <>
          <div className="shrink-0 px-3 pt-2.5">
            <div className="relative">
              <Search className="absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-on-surface-variant" />
              <Input
                autoFocus
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder={
                  kind === "trigger" ? "Search apps and events…" : "Search everything…"
                }
                className="h-8 pl-8 text-xs"
              />
            </div>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto px-1.5 py-2">
            {searching ? (
              hits.isLoading ? (
                <Loading />
              ) : (hits.data?.length ?? 0) === 0 ? (
                <Empty>Nothing matches “{term}”.</Empty>
              ) : (
                hits.data!.map((action) => (
                  <ActionRow key={action.capabilityRef} action={action} onPick={onPick} />
                ))
              )
            ) : (
              sections.map((section) => (
                <Section
                  key={section.key}
                  section={section}
                  kind={kind}
                  open={open === section.key}
                  onToggle={() =>
                    setOpen((current) => (current === section.key ? null : section.key))
                  }
                  onPick={onPick}
                  onOpenConnector={setConnector}
                />
              ))
            )}
          </div>
        </>
      )}
    </div>
  )
}

function Section({
  section,
  kind,
  open,
  onToggle,
  onPick,
  onOpenConnector,
}: {
  section: (typeof SECTIONS)[number]
  kind: "action" | "trigger"
  open: boolean
  onToggle: () => void
  onPick: (choice: { capabilityRef: string; label: string }) => void
  onOpenConnector: (connector: Integration) => void
}) {
  const Icon = section.icon
  const isApps = section.key === "connector"

  /** Fetched only when the section is open — six sections eagerly loading their
   *  own page would be six requests to render one. */
  const rows = useQuery({
    queryKey: ["add-panel-section", section.key, kind],
    queryFn: () =>
      kind === "trigger"
        ? searchCatalogTriggers("", { limit: 100, category: section.key })
        : searchCatalogActions("", { limit: 100, category: section.key }),
    enabled: open && !isApps,
    staleTime: 5 * 60_000,
  })

  const all = rows.data ?? []

  return (
    // Sections are separated by real space, not a hairline: with six of them
    // stacked, gaps read as grouping faster than rules do.
    <div className={cn("mb-1", open && "mb-3")}>
      <button
        type="button"
        onClick={onToggle}
        className={cn(
          "flex w-full items-center gap-2.5 rounded-lg px-2 py-2 text-left transition-colors",
          // An OPEN section is a heading over its contents, so it takes a
          // filled ground and a stronger label. Closed, it is just a row in a
          // list of six — quiet, so the open one is obviously the subject.
          open
            ? "bg-surface-container-high"
            : "hover:bg-surface-container",
        )}
      >
        <span
          className={cn(
            "flex size-6 shrink-0 items-center justify-center rounded-md",
            open ? "bg-primary/12 text-primary" : "bg-surface-container text-on-surface-variant",
          )}
        >
          <Icon className="size-3.5" />
        </span>
        <span className="min-w-0 flex-1">
          <span
            className={cn(
              "block truncate text-on-surface",
              open ? "text-xs font-semibold" : "text-xs font-medium",
            )}
          >
            {section.label}
          </span>
          <span className="block truncate text-[10px] text-on-surface-variant">
            {section.blurb}
          </span>
        </span>
        {open ? (
          <ChevronDown className="size-3.5 shrink-0 text-on-surface-variant" />
        ) : (
          <ChevronRight className="size-3.5 shrink-0 text-on-surface-variant" />
        )}
      </button>

      {open ? (
        // A rule down the left, indented under the header: the contents are
        // visibly INSIDE the section rather than the next six rows of the list.
        <div className="ml-[1.4rem] mt-1 border-l border-outline-variant pl-2.5">
          {isApps ? (
            // Apps can never be listed in full — 7,200 rows — so it stays a
            // drill-down: pick the app you know, then what it should do.
            <ConnectorList onOpen={onOpenConnector} />
          ) : rows.isLoading ? (
            <Loading />
          ) : all.length === 0 ? (
            <Empty>
              {kind === "trigger"
                ? `Nothing here can start it yet.`
                : `Nothing here yet.`}
            </Empty>
          ) : (
            // Scrolls, exactly like Apps. A "Show all 17" was a click that
            // bought nothing: the list was already open, and the panel scrolls
            // anyway — so it added a step and made one section behave unlike
            // its neighbours. Every section is now the same: open it, scroll it.
            <div className="max-h-72 overflow-y-auto">
              {all.map((action) => (
                <ActionRow key={action.capabilityRef} action={action} onPick={onPick} />
              ))}
            </div>
          )}
        </div>
      ) : null}
    </div>
  )
}

/** Stage one of Apps: every connector, connected accounts first. */
function ConnectorList({ onOpen }: { onOpen: (connector: Integration) => void }) {
  const connectors = useQuery({
    queryKey: ["add-panel-connectors"],
    queryFn: () => getIntegrationsPage({ limit: 60 }),
    staleTime: 60_000,
  })

  const items = connectors.data?.items ?? []
  const connected = items.filter((item) => item.status === "connected")
  const rest = items.filter((item) => item.status !== "connected")

  if (connectors.isLoading) return <Loading />

  return (
    <div className="max-h-72 overflow-y-auto">
      {connected.length > 0 ? (
        <>
          <Label>Your apps</Label>
          {connected.map((item) => (
            <ConnectorRow key={item.ref} item={item} onOpen={onOpen} />
          ))}
          <Label>All apps</Label>
        </>
      ) : null}
      {rest.map((item) => (
        <ConnectorRow key={item.ref} item={item} onOpen={onOpen} />
      ))}
    </div>
  )
}

function ConnectorRow({
  item,
  onOpen,
}: {
  item: Integration
  onOpen: (connector: Integration) => void
}) {
  return (
    <button
      type="button"
      onClick={() => onOpen(item)}
      className="group flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left hover:bg-surface-container"
    >
      <ConnectorIcon connector={item.connector} size={14} className="shrink-0" />
      <span className="min-w-0 flex-1 truncate text-xs text-on-surface">{item.name}</span>
      {item.status === "connected" ? (
        <span className="size-1.5 shrink-0 rounded-full bg-primary" title="Connected" />
      ) : null}
      <ChevronRight className="size-3.5 shrink-0 text-on-surface-variant opacity-0 transition-opacity group-hover:opacity-100" />
    </button>
  )
}

function ActionRow({
  action,
  onPick,
}: {
  action: CatalogAction
  onPick: (choice: { capabilityRef: string; label: string }) => void
}) {
  return (
    // Deliberately lighter than a section header: normal weight, no icon tile,
    // one line of detail. When a row and its heading share a treatment you have
    // to read them to tell which is which.
    <button
      type="button"
      onClick={() => onPick({ capabilityRef: action.capabilityRef, label: action.label })}
      className="flex w-full items-start gap-2 rounded-md px-2 py-1.5 text-left hover:bg-surface-container"
    >
      <ConnectorIcon connector={action.provider} size={14} className="mt-0.5 shrink-0" />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-xs text-on-surface">{action.label}</span>
        {action.description ? (
          <span className="line-clamp-1 text-[10px] text-on-surface-variant">
            {action.description}
          </span>
        ) : null}
      </span>
    </button>
  )
}

/** Stage two of Apps: what the chosen connector can do. */
function ActionList({
  kind,
  connector,
  onPick,
}: {
  kind: "action" | "trigger"
  connector: Integration
  onPick: (choice: { capabilityRef: string; label: string }) => void
}) {
  const capabilities = useQuery({
    queryKey: ["add-panel-capabilities", kind, connector.ref],
    queryFn: () => getConnectorCapabilities(connector.ref, { kind }),
    staleTime: 5 * 60_000,
  })

  // Browsing rows without a capability_ref cannot be authored into a step, so
  // offering them would add something the validator rejects.
  const rows = (capabilities.data ?? []).filter(
    (cap): cap is typeof cap & { capabilityRef: string } => Boolean(cap.capabilityRef),
  )

  return (
    <div className="min-h-0 flex-1 overflow-y-auto px-1.5 py-2">
      <p className="px-2 pb-1.5 text-xs text-on-surface-variant">
        {kind === "trigger"
          ? `Runs each time this happens in ${connector.name}:`
          : `What should ${connector.name} do?`}
      </p>
      {capabilities.isLoading ? (
        <Loading />
      ) : rows.length === 0 ? (
        <Empty>
          {kind === "trigger"
            ? `${connector.name} has no events that can start it.`
            : `${connector.name} has no actions to add yet.`}
        </Empty>
      ) : (
        rows.map((cap) => (
          <button
            key={cap.id}
            type="button"
            onClick={() => onPick({ capabilityRef: cap.capabilityRef, label: cap.label })}
            className="flex w-full flex-col gap-0.5 rounded-lg px-2 py-2 text-left hover:bg-surface-container"
          >
            <span className="text-xs font-medium text-on-surface">{cap.label}</span>
            {cap.description ? (
              <span className="line-clamp-2 text-[10px] leading-relaxed text-on-surface-variant">
                {cap.description}
              </span>
            ) : null}
          </button>
        ))
      )}
    </div>
  )
}

function Label({ children }: { children: React.ReactNode }) {
  return (
    <p className="px-2 pb-1 pt-2 text-[10px] font-medium uppercase tracking-wide text-on-surface-variant">
      {children}
    </p>
  )
}

function Loading() {
  return (
    <div className="flex justify-center py-5">
      <Spinner />
    </div>
  )
}

function Empty({ children }: { children: React.ReactNode }) {
  return <p className={cn("px-2 py-3 text-xs text-on-surface-variant")}>{children}</p>
}
