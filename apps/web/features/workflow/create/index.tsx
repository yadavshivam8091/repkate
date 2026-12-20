"use client"

import { useMemo, useState } from "react"
import Link from "next/link"
import { ArrowRight, LayoutGrid, Sparkles } from "lucide-react"

import { useStartWorkflow } from "@/features/workflow/use-start-workflow"
import { useMe, useTemplates } from "@/lib/hooks/queries"
import { categoryMeta } from "@/lib/app-categories"
import { IntentModes } from "./intent-modes"
import { matchTemplates } from "./template-match"

/**
 * "Build your own", before anything exists.
 *
 * The page asks ONE question and offers three ways to answer it — Type, Talk,
 * Show — as segments over a surface that swaps in place. Under that sit the two
 * ways to SKIP answering: a blank canvas, or a ready-made template. That split
 * is the whole layout: how you describe it above, how you avoid describing it
 * below.
 *
 * There is no mode switch any more. Chat/Build/Voice were never three places —
 * they were one question and two shortcuts, and presenting them as peers made
 * people choose a "mode" before they had said anything.
 */

/**
 * Starter sentences — three, not five.
 *
 * A list you scan is a list you don't read: past three or four the suggestions
 * stop being examples and become a menu, and a menu invites choosing from it
 * rather than typing your own. Three is enough to teach the SHAPE of a sentence
 * that works (a trigger, then what happens), which is all they are for.
 *
 * Deliberately specific and Indian-SMB shaped: "automate my work" teaches
 * nothing about what this can actually be told.
 */
const SUGGESTIONS = [
  "When a client emails me, post the subject to our Slack",
  "Every Monday 9am, send me a summary of last week's orders",
  "Every morning, compare Tally stock against Flipkart and flag what differs",
]

export function NewWorkflowScreen() {
  const { startFromText, startBlank, startTemplate, busyTemplateId, starting } =
    useStartWorkflow()
  /** What is being described right now — typed or spoken. Drives the match
   *  panel, and nothing else: it is never submitted on its own. */
  const [draft, setDraft] = useState("")

  /** The shelf, for matching. Fetched once and ranked in the browser — the
   *  catalog is a few dozen rows, so a search round trip per keystroke would
   *  cost more than holding it. */
  const templates = useTemplates({ limit: 50 })
  const shelf = useMemo(() => templates.data?.items ?? [], [templates.data])
  const matches = useMemo(() => matchTemplates(draft, shelf), [draft, shelf])

  /** The three promoted ones, for when nothing is being described yet. */
  const featured = useTemplates({ limit: 3, featured: true })
  const starters = featured.data?.items ?? []

  const me = useMe()
  const firstName = me.data?.profile?.first_name?.trim() || null

  return (
    // 806px, not the 672 of `max-w-2xl`: the composer is the subject of this
    // page and was being clamped by a container sized for prose.
    <div className="mx-auto flex w-full max-w-[806px] flex-1 flex-col justify-center gap-5 px-6 py-10">
      <div className="text-center">
        {/* The greeting carries the name when we have it. `/auth/me` decrypts
            your own profile, so this is the one place a first name is readable
            without a PII round trip — everywhere else resolves actors to "you"
            or "a teammate". No name yet → no empty "Hello ,". */}
        {firstName ? (
          <p className="text-body-base text-on-surface-variant">Hello {firstName} 👋</p>
        ) : null}
        <h1 className="mt-0.5 text-headline-lg text-on-surface">
          What should this workflow do?
        </h1>
        <p className="mt-1 text-body-base text-on-surface-variant">
          Describe it the way you would to a colleague. You can change anything afterwards.
        </p>
      </div>

      <IntentModes
        onIntent={(text, mode) => startFromText(text, mode)}
        onDraftChange={setDraft}
        onUseTemplate={(template) => void startTemplate(template)}
        onBlankCanvas={() => void startBlank("canvas")}
        busyTemplateId={busyTemplateId}
        busy={starting}
      />

      {/* Already built? Say so before they build it again. Appears only once
          what they have said actually matches something — a panel that shows a
          weak guess mid-sentence is noise, so `matchTemplates` stays quiet
          until it is confident. */}
      {matches.length > 0 ? (
        <div className="flex flex-col gap-1.5">
          <p className="text-xs text-on-surface-variant">
            {matches.length === 1
              ? "There's already one that does this:"
              : "There are already ones that do this:"}
          </p>
          {matches.map(({ template, score }) => {
            const meta = categoryMeta(template.category)
            const Icon = meta.icon
            return (
              <button
                key={template.id}
                type="button"
                disabled={busyTemplateId === template.id}
                onClick={() => void startTemplate(template)}
                className="group flex items-center gap-2.5 rounded-xl border border-primary/40 bg-primary/[0.04] p-2.5 text-left transition-colors hover:border-primary disabled:opacity-60"
              >
                <span
                  className={`flex size-7 shrink-0 items-center justify-center rounded-md ${meta.solid}`}
                >
                  <Icon className="size-3.5" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-xs font-medium text-on-surface">
                    {template.name}
                  </span>
                  <span className="block truncate text-[11px] text-on-surface-variant">
                    {template.description ?? `${template.step_count} steps, ready to run.`}
                  </span>
                </span>
                <span className="shrink-0 text-[10px] font-medium text-primary">{score}%</span>
                <ArrowRight className="size-3.5 shrink-0 text-primary opacity-0 transition-opacity group-hover:opacity-100" />
              </button>
            )
          })}
        </div>
      ) : null}

      {/* Suggestions: examples of the INPUT, so they follow it. One tap sends
          them — a starter you have to retype is a screenshot, not a starter. */}
      <div className="flex flex-col gap-1.5">
        {SUGGESTIONS.map((suggestion) => (
          <button
            key={suggestion}
            type="button"
            disabled={starting}
            onClick={() => startFromText(suggestion)}
            className="group flex items-center gap-2 rounded-lg border border-transparent px-3 py-2 text-left text-body-sm text-on-surface-variant transition-colors hover:border-outline-variant hover:bg-card hover:text-on-surface"
          >
            <Sparkles className="size-3.5 shrink-0 text-on-surface-variant/60" />
            <span className="min-w-0 flex-1 truncate">{suggestion}</span>
            <ArrowRight className="size-3.5 shrink-0 opacity-0 transition-opacity group-hover:opacity-60" />
          </button>
        ))}
      </div>

      {/* ONE section below the composer: three real templates and a fourth card
          that opens the rest.

          The two "ways to skip describing it" cards that used to sit here are
          gone — building by hand and picking a template both live in the
          composer's `+` now, beside the other things you can bring to a
          description. A row of cards that each did something structurally
          different was a menu of unlike things; this row is one kind of thing.

          Hidden while the match panel is showing, which is the same job done
          better: those are templates chosen for what you actually typed. */}
      {matches.length === 0 && starters.length > 0 ? (
        <div className="flex flex-col gap-2">
          <div className="flex items-center gap-3">
            <span className="h-px flex-1 bg-outline-variant" />
            <span className="text-xs text-on-surface-variant">or start from one of these</span>
            <span className="h-px flex-1 bg-outline-variant" />
          </div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {starters.map((template) => {
              const meta = categoryMeta(template.category)
              const Icon = meta.icon
              return (
                <Link
                  key={template.id}
                  href={`/templates/${template.id}`}
                  className="flex flex-col gap-1.5 rounded-lg border border-outline-variant bg-card p-2.5 transition-colors hover:border-primary"
                >
                  <span
                    className={`flex size-6 shrink-0 items-center justify-center rounded-md ${meta.solid}`}
                  >
                    <Icon className="size-3.5" />
                  </span>
                  <span className="truncate text-xs font-medium text-on-surface">
                    {template.name}
                  </span>
                  <span className="line-clamp-2 min-h-[2.25rem] text-[11px] leading-relaxed text-on-surface-variant">
                    {template.description ?? `${template.step_count} steps, ready to run.`}
                  </span>
                </Link>
              )
            })}
            {/* The fourth card is the rest of the shelf — same shape as the
                three beside it, so the row reads as one set. */}
            <Link
              href="/library/workflows"
              className="group flex flex-col gap-1.5 rounded-lg border border-dashed border-outline-variant p-2.5 transition-colors hover:border-primary"
            >
              <span className="flex size-6 shrink-0 items-center justify-center rounded-md bg-surface-container text-on-surface-variant transition-colors group-hover:text-primary">
                <LayoutGrid className="size-3.5" />
              </span>
              <span className="truncate text-xs font-medium text-on-surface">Browse more</span>
              <span className="line-clamp-2 min-h-[2.25rem] text-[11px] leading-relaxed text-on-surface-variant">
                Every ready-made workflow in the Library.
              </span>
            </Link>
          </div>
        </div>
      ) : null}
    </div>
  )
}
