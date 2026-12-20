"use client"

import { useState, useTransition } from "react"
import { useSearchParams } from "next/navigation"
import {
  ArrowDown,
  ArrowUp,
  ExternalLink,
  Loader2,
  Settings2,
  Shield,
  Table2,
  Users,
  type LucideIcon,
} from "lucide-react"

import { Avatar, AvatarFallback } from "@/components/ui/avatar"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { AppGlyph, AppGlyphPicker } from "@/components/ui/app-glyph"
import { KIND_ICON } from "./kind-icon"
import { updateAppAction, updateSectionAction } from "@/workflow-app/server/actions"
import type { AppMember, AppView, SectionView } from "@/workflow-app/server/api"
import { APP_ACCENTS } from "@/lib/app-accent"
import { platformUrl } from "@/lib/app-urls"
import { cn } from "@/lib/utils"

/**
 * Manage app — everything about how this app is PRESENTED.
 *
 * Laid out as the platform's Settings page, part for part: tab rail on a grey
 * bed with a raised white pill for the active one, then a double-framed card —
 * a white frame carrying the header and the actions, holding a grey inset panel
 * carrying the content. Groups inside it are separated by the tick rule, a seam
 * between them rather than a box around each.
 *
 * The line this page draws: presentation lives here (name, tile, address,
 * order), behaviour lives in RepKate (steps, schedules, connections). Neither
 * page needs a field the other has, which is what stops them competing.
 */

const TABS = [
  { id: "details", label: "Details" },
  { id: "sections", label: "Sections" },
  { id: "access", label: "Access" },
] as const

type Tab = (typeof TABS)[number]["id"]

export function ManagePage({
  view,
  members,
  viewerId,
}: {
  view: AppView
  members: AppMember[]
  viewerId: string | null
}) {
  // Initialised from `?tab=`, so a link can land on one and a reload keeps it.
  // Clicking stays local state rather than a navigation: the forms below hold
  // unsaved edits, and a route change would throw them away.
  const requested = useSearchParams().get("tab")
  const [tab, setTab] = useState<Tab>(
    TABS.some((entry) => entry.id === requested) ? (requested as Tab) : "details",
  )

  return (
    <main className="flex w-full flex-col gap-5 px-6 py-8 md:px-10">
      {/* The rail is the grey; the ACTIVE tab is the raised white pill. A dark
          filled pill reads as a primary action rather than as "you are here". */}
      <div className="flex flex-wrap gap-1 rounded-xl bg-surface-container/70 p-1.5">
        {TABS.map((entry) => (
          <button
            key={entry.id}
            type="button"
            onClick={() => setTab(entry.id)}
            aria-pressed={tab === entry.id}
            className={cn(
              "flex h-8 items-center rounded-lg px-3 text-sm transition-colors",
              tab === entry.id
                ? "bg-card font-medium text-on-surface shadow-sm"
                : "text-on-surface-variant hover:text-on-surface",
            )}
          >
            {entry.label}
          </button>
        ))}
      </div>

      {tab === "details" ? (
        <DetailsTab view={view} />
      ) : tab === "sections" ? (
        <SectionsTab view={view} />
      ) : (
        <AccessTab view={view} members={members} viewerId={viewerId} />
      )}
    </main>
  )
}

/** The settings card: a white FRAME holding a grey inset panel. The frame
 *  carries the header and the actions; the panel carries the content. */
function Card({
  icon: Icon,
  title,
  description,
  footer,
  count,
  children,
}: {
  icon: LucideIcon
  title: string
  description: string
  footer?: React.ReactNode
  count?: number
  children: React.ReactNode
}) {
  return (
    <div className="mx-auto w-full max-w-3xl">
      <div className="card-raised flex flex-col rounded-xl border border-outline-variant bg-card p-2.5">
        <div className="flex flex-col gap-1 px-3.5 pt-2.5 pb-3">
          <div className="flex items-center gap-2.5">
            <span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
              <Icon className="size-4" />
            </span>
            <h2 className="ui-panel-title">{title}</h2>
            {count !== undefined ? (
              <Badge className="ml-auto rounded-full bg-surface-container-high text-xs font-medium text-on-surface-variant">
                {count}
              </Badge>
            ) : null}
          </div>
          <p className="text-body-sm text-on-surface-variant">{description}</p>
        </div>

        {/* Inputs get `bg-card` here rather than at every call site: the panel
            is grey, and a transparent input on grey reads as disabled. */}
        <div className="flex flex-col gap-6 rounded-lg bg-surface-container px-4 py-4 [&_input]:bg-card [&_textarea]:bg-card">
          {children}
        </div>

        {footer ? (
          <div className="flex items-center justify-end gap-2 px-3.5 pt-3 pb-1">{footer}</div>
        ) : null}
      </div>
    </div>
  )
}

/** A labelled band inside the card, separated by the tick rule. */
function Group({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-col gap-2 first:-mt-1">
        <span className="rule-ticks w-full" aria-hidden />
        <span className="ui-label tracking-wide uppercase">{label}</span>
      </div>
      {children}
    </section>
  )
}

function DetailsTab({ view }: { view: AppView }) {
  const [name, setName] = useState(view.name)
  const [description, setDescription] = useState(view.description ?? "")
  const [icon, setIcon] = useState(view.icon ?? null)
  const [accent, setAccent] = useState(view.accent ?? null)
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  const [pending, start] = useTransition()

  const dirty =
    name !== view.name ||
    description !== (view.description ?? "") ||
    icon !== (view.icon ?? null) ||
    accent !== (view.accent ?? null)

  const save = () => {
    setError(null)
    setSaved(false)
    start(async () => {
      const result = await updateAppAction(view.id, view.slug, {
        name: name.trim(),
        description: description.trim(),
        icon,
        accent,
      })
      if (!result.ok) {
        setError(result.error ?? "That didn't save.")
        return
      }
      setSaved(true)
    })
  }

  const undo = () => {
    setName(view.name)
    setDescription(view.description ?? "")
    setIcon(view.icon ?? null)
    setAccent(view.accent ?? null)
    setError(null)
  }

  return (
    <Card
      icon={Settings2}
      title="This app"
      description="Its name, what it is for, and its tile."
      footer={
        <>
          {error ? (
            <span className="mr-auto text-sm font-medium text-error">{error}</span>
          ) : saved ? (
            <span className="mr-auto text-sm font-medium text-success">Saved.</span>
          ) : null}
          {dirty ? (
            <Button variant="ghost" onClick={undo} disabled={pending}>
              Undo
            </Button>
          ) : null}
          <Button onClick={save} disabled={!dirty || pending || !name.trim()}>
            {pending ? <Loader2 className="animate-spin" /> : null}
            Save
          </Button>
        </>
      }
    >
      <Group label="Name">
        <Input
          aria-label="Name"
          value={name}
          onChange={(event) => setName(event.target.value)}
          maxLength={200}
        />
      </Group>

      <Group label="Description">
        <div className="flex flex-col gap-1.5">
          <Textarea
            aria-label="Description"
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            rows={2}
            maxLength={2000}
          />
          <p className="text-xs text-on-surface-variant">
            Shown under the heading on Overview.
          </p>
        </div>
      </Group>

      <Group label="Tile">
        <div className="flex flex-col gap-3">
          <div className="flex items-center gap-3">
            {/* The live tile, so a choice is visible before it is saved. */}
            <AppGlyph app={{ ...view, icon, accent }} size="md" />
            <p className="text-xs text-on-surface-variant">
              The same tile shows in the nav, the apps list and this app&apos;s own
              header.
            </p>
          </div>
          <AppGlyphPicker value={icon} onChange={setIcon} />
          <div className="flex items-center gap-2">
            {APP_ACCENTS.map((option) => (
              <button
                key={option.value}
                type="button"
                aria-label={option.value}
                aria-pressed={accent === option.value}
                onClick={() => setAccent(option.value)}
                className={cn(
                  "size-6 rounded-full transition-transform",
                  option.swatch,
                  accent === option.value
                    ? "ring-on-surface/40 ring-offset-surface-container ring-2 ring-offset-2"
                    : "hover:scale-110",
                )}
              />
            ))}
          </div>
        </div>
      </Group>

    </Card>
  )
}

function SectionsTab({ view }: { view: AppView }) {
  const [pending, start] = useTransition()
  const [error, setError] = useState<string | null>(null)

  /** Up and down rather than drag: it works with a keyboard, on a phone and
   *  with a screen reader, and the numbered column makes the order a fact you
   *  can read rather than one you infer from vertical position. */
  const move = (sectionId: string, to: number) => {
    setError(null)
    start(async () => {
      const result = await updateSectionAction(view.id, view.slug, sectionId, {
        position: to,
      })
      if (!result.ok) setError(result.error ?? "That didn't save.")
    })
  }

  return (
    <div className="flex flex-col gap-5">
      <Card
        icon={Table2}
        title="Sections"
        description="Their order here is their order everywhere."
        count={view.sections.length}
      >
        {error ? <p className="text-sm font-medium text-error">{error}</p> : null}
        <div className="-mx-1 overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="ui-label border-b border-outline-variant/70">
                <th className="w-8 px-2 py-2 text-left font-medium">#</th>
                <th className="px-2 py-2 text-left font-medium">Name</th>
                <th className="px-2 py-2 text-left font-medium">Kind</th>
                <th className="px-2 py-2 text-left font-medium">State</th>
                <th className="px-2 py-2 text-right font-medium">Move</th>
              </tr>
            </thead>
            <tbody>
              {view.sections.map((section, index) => (
                <tr
                  key={section.id}
                  className="border-b border-outline-variant/40 last:border-b-0"
                >
                  <td className="px-2 py-2 text-on-surface-variant tabular-nums">
                    {index + 1}
                  </td>
                  <td className="min-w-0 px-2 py-2">
                    <SectionName view={view} section={section} />
                  </td>
                  <td className="px-2 py-2 whitespace-nowrap">
                    <Kind section={section} />
                  </td>
                  <td className="px-2 py-2 whitespace-nowrap">
                    {section.is_live ? (
                      <span className="text-xs text-success">Live</span>
                    ) : (
                      <span className="text-xs text-error">
                        {section.dormant_reason ?? "Not set up yet"}
                      </span>
                    )}
                  </td>
                  <td className="px-2 py-2">
                    <div className="flex items-center justify-end gap-0.5">
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={`Move ${section.name} up`}
                        disabled={index === 0 || pending}
                        onClick={() => move(section.id, index - 1)}
                      >
                        <ArrowUp />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={`Move ${section.name} down`}
                        disabled={index === view.sections.length - 1 || pending}
                        onClick={() => move(section.id, index + 1)}
                      >
                        <ArrowDown />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-on-surface-variant">
          Click a name to rename it. Order is saved as you move.
        </p>
      </Card>

      <Card
        icon={ExternalLink}
        title="Changing what a section does"
        description="Steps, schedules and connected accounts."
        footer={
          <Button variant="outline" asChild>
            <a href={platformUrl("/apps")}>
              Manage in RepKate
              <ExternalLink />
            </a>
          </Button>
        }
      >
        <p className="text-sm text-on-surface-variant">
          Adding a step, editing what runs, or connecting another account are
          managed in RepKate, where this app was built.
        </p>
      </Card>
    </div>
  )
}

function Kind({ section }: { section: SectionView }) {
  const Icon = KIND_ICON[section.kind] ?? KIND_ICON.workflow
  const label = section.kind[0].toUpperCase() + section.kind.slice(1)
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-on-surface-variant">
      <Icon className="size-3.5 shrink-0" />
      {label}
    </span>
  )
}

function SectionName({ view, section }: { view: AppView; section: SectionView }) {
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState(section.name)
  const [pending, start] = useTransition()

  if (!editing) {
    return (
      <button
        type="button"
        onClick={() => setEditing(true)}
        className="min-w-0 truncate text-left text-sm font-medium hover:text-primary"
      >
        {section.name}
      </button>
    )
  }

  const commit = () => {
    const next = name.trim()
    if (!next || next === section.name) {
      setName(section.name)
      setEditing(false)
      return
    }
    start(async () => {
      await updateSectionAction(view.id, view.slug, section.id, { name: next })
      setEditing(false)
    })
  }

  return (
    <Input
      autoFocus
      value={name}
      disabled={pending}
      onChange={(event) => setName(event.target.value)}
      onBlur={commit}
      onKeyDown={(event) => {
        if (event.key === "Enter") commit()
        if (event.key === "Escape") {
          setName(section.name)
          setEditing(false)
        }
      }}
      className="h-8 text-sm"
      maxLength={200}
    />
  )
}

/**
 * Who can open this app — a statement, not a control.
 *
 * Access is the ACCOUNT's: everyone in it can open every app in it, and there
 * is no per-app permission model to expose. So this lists the people and stops
 * there. Inviting, removing and changing a role all live in RepKate, where the
 * account does — offering them twice would mean two places that disagree.
 */
function AccessTab({
  view,
  members,
  viewerId,
}: {
  view: AppView
  members: AppMember[]
  viewerId: string | null
}) {
  return (
    <Card
      icon={Users}
      title="Who can open this app"
      description={`Everyone in ${view.name}'s account. Managed in RepKate.`}
      count={members.length}
      footer={
        <Button variant="outline" asChild>
          <a href={platformUrl("/settings")}>
            Manage people in RepKate
            <ExternalLink />
          </a>
        </Button>
      }
    >
      {members.length === 0 ? (
        <p className="text-sm text-on-surface-variant">
          Nobody else has been added to this account yet.
        </p>
      ) : (
        <div className="-mx-1 overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="ui-label border-b border-outline-variant/70">
                <th className="px-2 py-2 text-left font-medium">Member</th>
                <th className="px-2 py-2 text-left font-medium">Role</th>
                <th className="px-2 py-2 text-left font-medium">Status</th>
              </tr>
            </thead>
            <tbody>
              {members.map((member) => (
                <tr
                  key={member.user_id}
                  className="border-b border-outline-variant/40 last:border-b-0"
                >
                  <td className="min-w-0 px-2 py-2">
                    <div className="flex min-w-0 items-center gap-2.5">
                      <Avatar className="size-7">
                        <AvatarFallback className="bg-surface-container-high text-[11px] font-medium text-on-surface">
                          {initials(member.name)}
                        </AvatarFallback>
                      </Avatar>
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium">
                          {member.name}
                          {member.user_id === viewerId ? " (You)" : ""}
                        </p>
                        {member.email && member.email !== member.name ? (
                          <p className="truncate text-xs text-on-surface-variant">
                            {member.email}
                          </p>
                        ) : null}
                      </div>
                    </div>
                  </td>
                  <td className="px-2 py-2 whitespace-nowrap">
                    <Badge variant="secondary" className="gap-1 capitalize">
                      {member.role}
                      {member.role === "owner" ? <Shield className="size-3" /> : null}
                    </Badge>
                  </td>
                  <td className="px-2 py-2 whitespace-nowrap">
                    {member.status === "invited" ? (
                      <span className="text-xs text-on-surface-variant">
                        Invited — cannot open it yet
                      </span>
                    ) : (
                      <span className="text-xs text-success">Can open and run</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}

function initials(name: string): string {
  return (
    name
      .split(/\s+/)
      .map((part) => part[0])
      .filter(Boolean)
      .slice(0, 2)
      .join("")
      .toUpperCase() || "?"
  )
}
