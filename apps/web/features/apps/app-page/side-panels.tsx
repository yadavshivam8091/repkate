"use client"

import { useState } from "react"
import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { ChevronDown, History, PanelRightClose, Radio, RotateCcw } from "lucide-react"

import { versionReason } from "@/features/apps/version-reason"
import { relativeTime } from "@/lib/format"
import { Button } from "@/components/ui/button"
import { listActivity } from "@/lib/api/activity"
import { cn } from "@/lib/utils"
import type { AppVersion } from "@/lib/api/apps"

/**
 * The app page's right rail: what it used to be, and what has happened to it.
 *
 * Both are ABOUT the app rather than part of it, which is why they sit beside
 * the description instead of inside it. An earlier version put versions in a
 * left rail and it read as a second navigation — as though the page were a
 * version browser that happened to contain an app, rather than an app that
 * happens to keep its history.
 *
 * Two panels, each folding independently: on a narrow screen you want the app,
 * not its provenance, and a rail you cannot put away is a rail that costs you
 * the width every time.
 */

export type Selection = { kind: "draft" } | { kind: "version"; version: number }

/**
 * History, as its own section of the page.
 *
 * It is not part of the app — it is the record of one — so it folds away
 * entirely and hands the width back rather than sitting in a column the app is
 * paying for. Collapsed it is a strip you can reopen; expanded it holds both
 * what the app used to be and what has happened to it.
 */
export function HistorySection({
  appId,
  versions,
  liveVersion,
  hasDraft,
  draftSummary,
  selected,
  onSelect,
  meId,
  open,
  onToggle,
}: {
  appId: string
  versions: AppVersion[]
  liveVersion: number | null
  hasDraft: boolean
  draftSummary: string
  selected: Selection
  onSelect: (next: Selection) => void
  meId?: string
  open: boolean
  onToggle: () => void
}) {
  if (!open) {
    return (
      <button
        type="button"
        onClick={onToggle}
        title="Show history"
        className="hidden h-fit flex-col items-center gap-2 rounded-xl border border-outline-variant bg-card px-2 py-3 text-on-surface-variant transition-colors hover:text-on-surface lg:sticky lg:top-20 lg:flex"
      >
        <History className="size-4" />
        <span className="text-[10px] [writing-mode:vertical-rl]">History</span>
      </button>
    )
  }

  return (
    <section className="flex h-fit flex-col gap-3 rounded-xl border border-outline-variant bg-card p-4 lg:sticky lg:top-20">
      <div className="flex items-center gap-2">
        <History className="size-4 text-on-surface-variant" />
        <span className="ui-label">History</span>
        {liveVersion ? (
          <span className="text-xs text-on-surface-variant">v{liveVersion} live</span>
        ) : null}
        <button
          type="button"
          onClick={onToggle}
          title="Minimise"
          className="ml-auto text-on-surface-variant transition-colors hover:text-on-surface"
        >
          <PanelRightClose className="size-4" />
          <span className="sr-only">Minimise history</span>
        </button>
      </div>

      <VersionsPanel
        appId={appId}
        versions={versions}
        liveVersion={liveVersion}
        hasDraft={hasDraft}
        draftSummary={draftSummary}
        selected={selected}
        onSelect={onSelect}
        meId={meId}
      />
      <ActivityPanel appId={appId} meId={meId} />
    </section>
  )
}

function VersionsPanel({
  versions,
  liveVersion,
  hasDraft,
  draftSummary,
  selected,
  onSelect,
  meId,
  appId,
}: {
  versions: AppVersion[]
  liveVersion: number | null
  hasDraft: boolean
  draftSummary: string
  selected: Selection
  onSelect: (next: Selection) => void
  meId?: string
  appId: string
}) {
  const [open, setOpen] = useState(true)

  return (
    <Panel
      icon={<RotateCcw className="size-3.5" />}
      title="Versions"
      open={open}
      onToggle={() => setOpen((value) => !value)}
    >
      <div className="flex flex-col gap-1">
        {hasDraft ? (
          <Entry
            active={selected.kind === "draft"}
            onClick={() => onSelect({ kind: "draft" })}
            title="Your changes"
            subtitle="not published"
            meta={draftSummary}
          />
        ) : null}

        {versions.slice(0, 5).map((version) => {
          const actor = version.created_by
            ? version.created_by === meId
              ? "you"
              : "a teammate"
            : "automatic"
          return (
            <Entry
              key={version.version}
              active={selected.kind === "version" && selected.version === version.version}
              onClick={() => onSelect({ kind: "version", version: version.version })}
              title={`v${version.version}`}
              tag={liveVersion === version.version ? "LIVE" : undefined}
              subtitle={versionReason(version.reason)}
              meta={`${actor} · ${relativeTime(version.created_at)}`}
            />
          )
        })}

        {versions.length === 0 && !hasDraft ? (
          <p className="px-1 py-2 text-xs text-on-surface-variant">
            Nothing recorded yet. A version is written when a part is added or removed, and
            when the app is switched on.
          </p>
        ) : null}

        {versions.length > 5 ? (
          <Button asChild variant="ghost" className="mt-1 justify-start">
            <Link href={`/apps/${appId}/versions`}>
              <RotateCcw />
              All {versions.length} versions
            </Link>
          </Button>
        ) : null}
      </div>
    </Panel>
  )
}

/**
 * What has happened to this app — the product-wide log, filtered to it.
 *
 * Only decisions people made: created, a part added or removed, switched on,
 * run by hand. Scheduled runs and automatic re-designs are deliberately absent,
 * or the feed would be a machine talking to itself.
 */
export function ActivityPanel({ appId, meId }: { appId: string; meId?: string }) {
  const [open, setOpen] = useState(true)
  const { data, isLoading } = useQuery({
    queryKey: ["activity", { appId }],
    queryFn: () => listActivity({ appId, limit: 12 }),
    staleTime: 15_000,
  })
  const rows = data ?? []

  return (
    <Panel
      icon={<Radio className="size-3.5" />}
      title="Activity"
      open={open}
      onToggle={() => setOpen((value) => !value)}
    >
      {isLoading ? (
        <p className="px-1 py-2 text-xs text-on-surface-variant">Loading…</p>
      ) : rows.length === 0 ? (
        <p className="px-1 py-2 text-xs text-on-surface-variant">
          Nothing yet. Adding a part, switching it on or running one by hand shows up here.
        </p>
      ) : (
        <ol className="flex flex-col gap-2.5">
          {rows.map((row) => (
            <li key={row.id} className="flex gap-2">
              <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-outline" />
              <span className="flex min-w-0 flex-col">
                <span className="text-xs leading-snug text-on-surface">{row.summary}</span>
                <span className="text-[11px] text-on-surface-variant">
                  {row.actor_user_id
                    ? row.actor_user_id === meId
                      ? "you"
                      : "a teammate"
                    : (row.actor_label ?? "automatic")}{" "}
                  · {relativeTime(row.created_at)}
                </span>
              </span>
            </li>
          ))}
        </ol>
      )}
    </Panel>
  )
}

function Panel({
  icon,
  title,
  hint,
  open,
  onToggle,
  children,
}: {
  icon: React.ReactNode
  title: string
  hint?: string
  open: boolean
  onToggle: () => void
  children: React.ReactNode
}) {
  return (
    <div className="flex flex-col border-t border-outline-variant/60 pt-3 first:border-t-0 first:pt-0">
      <button
        type="button"
        onClick={onToggle}
        className="flex w-full items-center gap-2 py-1 text-left"
        aria-expanded={open}
      >
        <span className="text-on-surface-variant">{icon}</span>
        <span className="ui-label">{title}</span>
        {hint ? <span className="text-xs text-on-surface-variant">{hint}</span> : null}
        <ChevronDown
          className={cn(
            "ml-auto size-4 text-on-surface-variant transition-transform duration-200",
            !open && "-rotate-90",
          )}
        />
      </button>
      {open ? <div className="pt-2">{children}</div> : null}
    </div>
  )
}

function Entry({
  active,
  onClick,
  title,
  tag,
  subtitle,
  meta,
}: {
  active: boolean
  onClick: () => void
  title: string
  tag?: string
  subtitle: string
  meta: string
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "flex flex-col gap-0.5 rounded-lg border px-2.5 py-2 text-left transition-colors",
        active
          ? "border-outline bg-surface-container/60"
          : "border-transparent hover:bg-surface-container/40",
      )}
    >
      <span className="flex items-center gap-1.5">
        <span className="text-xs font-medium text-on-surface">{title}</span>
        {tag ? (
          <span className="rounded bg-emerald-500/12 px-1.5 text-[10px] font-semibold text-emerald-600 dark:text-emerald-400">
            {tag}
          </span>
        ) : null}
      </span>
      <span className="text-[11px] leading-snug text-on-surface-variant">{subtitle}</span>
      <span className="text-[11px] text-on-surface-variant/80">{meta}</span>
    </button>
  )
}

