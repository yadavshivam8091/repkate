"use client"

import { useMemo, useState } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { ArrowRight, LayoutGrid, Sparkles } from "lucide-react"
import { nanoid } from "nanoid"
import { toast } from "sonner"

import { AppGlyph } from "@/components/ui/app-glyph"
import { seedChat } from "@/features/conversation"
import { IntentModes, type IntentMode } from "@/features/workflow/create/intent-modes"
import type { TemplateListItemOut } from "@/lib/api/templates"
import { createSession } from "@/lib/api/conversations"
import { useGallery, useMe } from "@/lib/hooks/queries"

/**
 * "New app", before anything exists — the same page shape the workflow door
 * has, because to a person they are the same act: say what you need, in the
 * way you prefer to say it.
 *
 * The composer IS the page (chat/talk/show, shared with the workflow door so
 * the two cannot drift). Under it: sentences that teach the shape of a good
 * ask, then the ready-made shelf. Building by hand survives as one quiet line
 * at the bottom — the wizard is untouched, it just stopped being the front
 * door.
 */

/** Typewriter sentences for the empty box — whole businesses, not tasks.
 *  An app is a place you work IN, so the examples name the work, never the
 *  machinery underneath it. */
const PLACEHOLDERS = [
  "Keep track of every candidate we're hiring",
  "One place to see which customers still owe us",
  "Track every service request from first call to closed",
  "Watch stock across the shop and what's listed online",
]

/** Department starters. Each is ONE app of the same shape — a list the team
 *  opens, an alert that chases, a summary that lands in the inbox — written
 *  as the person would say it, naming where the records live so the plan
 *  never has to ask. Picking a department shows its sentence and the map of
 *  what it becomes; the button sends it as the opener, word for word. */
type Starter = {
  id: string
  label: string
  prompt: string
  sources: string[]
  parts: string[]
  opens: string
}

const STARTERS: Starter[] = [
  {
    id: "ops",
    label: "Ops",
    prompt:
      "Track service requests from WhatsApp in a Google Sheet, assign each one to a technician, alert me on WhatsApp when a request is open for more than 2 days, and email me a summary every evening.",
    sources: ["WhatsApp", "Google Sheets", "Email"],
    parts: ["Service request tracker", "Overdue request alert", "Evening summary"],
    opens: "Service requests",
  },
  {
    id: "sales",
    label: "Sales",
    prompt:
      "Keep every lead from our website form and WhatsApp in a Google Sheet, remind the salesperson on WhatsApp when a lead has had no follow-up for 3 days, and email me a pipeline summary every Monday.",
    sources: ["Website form", "WhatsApp", "Google Sheets", "Email"],
    parts: ["Lead tracker", "Follow-up reminder", "Monday pipeline summary"],
    opens: "Leads",
  },
  {
    id: "finance",
    label: "Finance",
    prompt:
      "Track customer invoices from our Tally exports in a Google Sheet, send a polite WhatsApp reminder when an invoice is 7 days overdue, and email me every Friday who still owes us.",
    sources: ["Tally", "Google Sheets", "WhatsApp", "Email"],
    parts: ["Invoice tracker", "Overdue reminder", "Friday dues summary"],
    opens: "Invoices",
  },
  {
    id: "support",
    label: "Support",
    prompt:
      "Log customer complaints from email and WhatsApp in a Google Sheet, alert the owner on WhatsApp when a complaint is unresolved after 24 hours, and send me a daily summary of open complaints.",
    sources: ["Email", "WhatsApp", "Google Sheets"],
    parts: ["Complaint log", "Unresolved complaint alert", "Daily summary"],
    opens: "Complaints",
  },
  {
    id: "hiring",
    label: "Hiring",
    prompt:
      "Track candidates from job-portal emails in a Google Sheet through screening, interview and offer, remind me on WhatsApp the day before each interview, and email me a weekly hiring summary.",
    sources: ["Job-portal email", "Google Sheets", "WhatsApp"],
    parts: ["Candidate tracker", "Interview reminder", "Weekly hiring summary"],
    opens: "Candidates",
  },
  {
    id: "marketing",
    label: "Marketing",
    prompt:
      "Keep every enquiry from Instagram and our website in a Google Sheet, message the team on WhatsApp when a new enquiry lands, and email me a weekly summary of where enquiries came from.",
    sources: ["Instagram", "Website", "Google Sheets", "WhatsApp"],
    parts: ["Enquiry tracker", "New enquiry alert", "Weekly source summary"],
    opens: "Enquiries",
  },
  {
    id: "stock",
    label: "Stock",
    prompt:
      "Track stock across the shop and our online listings in a Google Sheet, alert me on WhatsApp when an item drops below its reorder level, and email me a stock summary every Saturday.",
    sources: ["Shop counter", "Online listings", "Google Sheets", "WhatsApp"],
    parts: ["Stock tracker", "Low-stock alert", "Saturday stock summary"],
    opens: "Stock items",
  },
]

function Starters({ busy, onPick }: { busy: boolean; onPick: (prompt: string) => void }) {
  const [picked, setPicked] = useState<string>(STARTERS[0].id)
  const starter = STARTERS.find((item) => item.id === picked) ?? STARTERS[0]
  return (
    <div className="flex flex-col gap-2.5">
      <div className="flex items-center gap-3">
        <span className="h-px flex-1 bg-outline-variant" />
        <span className="text-xs text-on-surface-variant">or start from what your team does</span>
        <span className="h-px flex-1 bg-outline-variant" />
      </div>
      <div role="tablist" aria-label="Department" className="flex flex-wrap justify-center gap-1.5">
        {STARTERS.map((item) => {
          const selected = item.id === picked
          return (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => setPicked(item.id)}
              className={
                selected
                  ? "rounded-full border border-primary bg-primary/10 px-3 py-1 text-xs font-medium text-primary"
                  : "rounded-full border border-outline-variant px-3 py-1 text-xs text-on-surface-variant transition-colors hover:border-outline hover:text-on-surface"
              }
            >
              {item.label}
            </button>
          )
        })}
      </div>
      <div
        role="tabpanel"
        className="flex flex-col gap-3 rounded-xl border border-outline-variant bg-card px-4 py-3.5"
      >
        <p className="text-body-sm text-on-surface">“{starter.prompt}”</p>
        <dl className="grid gap-x-6 gap-y-1.5 text-xs sm:grid-cols-3">
          <div>
            <dt className="font-semibold uppercase tracking-wider text-on-surface-variant/70">Connects to</dt>
            <dd className="mt-0.5 text-on-surface-variant">{starter.sources.join(" · ")}</dd>
          </div>
          <div>
            <dt className="font-semibold uppercase tracking-wider text-on-surface-variant/70">Working parts</dt>
            <dd className="mt-0.5 text-on-surface-variant">{starter.parts.join(" · ")}</dd>
          </div>
          <div>
            <dt className="font-semibold uppercase tracking-wider text-on-surface-variant/70">Your team opens</dt>
            <dd className="mt-0.5 text-on-surface-variant">{starter.opens}</dd>
          </div>
        </dl>
        <div className="flex justify-end">
          <button
            type="button"
            disabled={busy}
            onClick={() => onPick(starter.prompt)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-xs font-medium text-on-primary transition-opacity hover:opacity-90 disabled:opacity-50"
          >
            <Sparkles className="size-3.5" />
            Build this app
            <ArrowRight className="size-3.5" />
          </button>
        </div>
      </div>
    </div>
  )
}

export function NewAppScreen() {
  const router = useRouter()
  /** In flight between the click and the route change — same rule as the
   *  workflow door: createSession + push is a round trip with no visible
   *  change, and a second click would orphan a second session. */
  const [starting, setStarting] = useState(false)

  const start = (text: string, input?: IntentMode, metadata?: Record<string, unknown>) => {
    if (starting) return
    setStarting(true)
    ;(async () => {
      // The session is the app's conversation; the first line rides the same
      // seed handoff every other door uses, and `/chat/{id}` mounts the app
      // builder off the session's scope.
      const session = await createSession({ scope: "app" })
      seedChat(session.id, [
        { id: nanoid(), role: "user", content: text, ...(metadata ? { metadata } : {}) },
      ])
      const query = input && input !== "chat" ? `?input=${input}` : ""
      router.push(`/chat/${session.id}${query}`)
    })().catch(() => {
      toast.error("Couldn't start. Please try again.")
      // Only cleared on failure — on success this page unmounts mid-push.
      setStarting(false)
    })
  }

  /** Attaching a ready-made: the conversation opens naming it, so the first
   *  thing the app has is a piece that already works rather than a blank.
   *  The id rides `template_setup`, the same deterministic first turn the
   *  workflow door uses — the setup card appears without a model guessing
   *  which ready-made was meant, and approving it creates the app WITH that
   *  piece. */
  const startWithTemplate = (template: TemplateListItemOut) =>
    start(`Start this app with "${template.name}" — set that up first.`, undefined, {
      template_setup: template.id,
    })

  /** The ready-made shelf, promoted ones first. Three plus "Browse more" —
   *  the same row the workflow page ends on, so both doors close the same
   *  way. Renders whatever exists; an empty shelf renders nothing. */
  const gallery = useGallery()
  const ready = useMemo(() => {
    const items = gallery.data ?? []
    return [...items].sort((a, b) => Number(b.featured) - Number(a.featured)).slice(0, 3)
  }, [gallery.data])

  const me = useMe()
  const firstName = me.data?.profile?.first_name?.trim() || null

  return (
    // Same 806px stage as the workflow door — the composer is the subject.
    <div className="mx-auto flex w-full max-w-[806px] flex-1 flex-col justify-center gap-5 px-6 py-10">
      <div className="text-center">
        {firstName ? (
          <p className="text-body-base text-on-surface-variant">Hello {firstName} 👋</p>
        ) : null}
        <h1 className="mt-0.5 text-headline-lg text-on-surface">
          What should this app do?
        </h1>
        <p className="mt-1 text-body-base text-on-surface-variant">
          Describe it the way you would to a colleague. You can change anything afterwards.
        </p>
      </div>

      <IntentModes
        onIntent={(text, mode) => start(text, mode)}
        onDraftChange={() => {}}
        // `+` → browse the ready-made setups and attach one. An app is
        // ASSEMBLED from these, so attaching names the first piece rather than
        // replacing the description: what arrives in the box is "use this and
        // create the app for me", and the conversation takes it from there.
        onUseTemplate={(template) => startWithTemplate(template)}
        busy={starting}
        subject="app"
        placeholders={PLACEHOLDERS}
      />

      <Starters busy={starting} onPick={(prompt) => start(prompt)} />

      {ready.length > 0 ? (
        <div className="flex flex-col gap-2">
          <div className="flex items-center gap-3">
            <span className="h-px flex-1 bg-outline-variant" />
            <span className="text-xs text-on-surface-variant">or start from something ready</span>
            <span className="h-px flex-1 bg-outline-variant" />
          </div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {ready.map((item) => (
              <Link
                key={item.id}
                href={`/apps/gallery/${item.id}`}
                className="flex flex-col gap-1.5 rounded-lg border border-outline-variant bg-card p-2.5 transition-colors hover:border-primary"
              >
                <AppGlyph app={item} size="sm" />
                <span className="truncate text-xs font-medium text-on-surface">{item.name}</span>
                <span className="line-clamp-2 min-h-[2.25rem] text-[11px] leading-relaxed text-on-surface-variant">
                  {item.description ??
                    `Runs ${item.sections.map((section) => section.name).join(" and ")}.`}
                </span>
              </Link>
            ))}
            <Link
              href="/library/apps"
              className="group flex flex-col gap-1.5 rounded-lg border border-dashed border-outline-variant p-2.5 transition-colors hover:border-primary"
            >
              <span className="flex size-6 shrink-0 items-center justify-center rounded-md bg-surface-container text-on-surface-variant transition-colors group-hover:text-primary">
                <LayoutGrid className="size-3.5" />
              </span>
              <span className="truncate text-xs font-medium text-on-surface">Browse all</span>
              <span className="line-clamp-2 min-h-[2.25rem] text-[11px] leading-relaxed text-on-surface-variant">
                Every ready-made app in the Library.
              </span>
            </Link>
          </div>
        </div>
      ) : null}

      {/* Building by hand stays reachable from here, quietly. The chooser
          offers it too, but someone who came straight to this page should not
          have to go back out to find it. */}
      <p className="text-center text-xs text-on-surface-variant">
        Prefer to build it yourself?{" "}
        <Link href="/apps/new" className="font-medium text-primary hover:underline">
          Pick what goes in it, piece by piece
        </Link>
      </p>
    </div>
  )
}
