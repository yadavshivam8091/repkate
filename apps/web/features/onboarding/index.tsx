"use client"

import {
  Boxes,
  Compass,
  Play,
  ReceiptText,
  Wallet,
  type LucideIcon,
} from "lucide-react"
import { useSession } from "next-auth/react"

import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { cn } from "@/lib/utils"
import { useStartWorkflow } from "@/features/workflow/use-start-workflow"
import { RichComposer } from "@/features/workflow/create/composer/rich-composer"
import { TemplateShelf } from "@/features/library/template-shelf"

/**
 * The first-run screen: what to show someone who has not built anything yet.
 *
 * Surface-agnostic ON PURPOSE — it lives here rather than under any one
 * feature so it can be mounted wherever "nothing exists yet" needs answering.
 * Mounted today by /dashboard and /workflows. `/runs` deliberately keeps its
 * own small state (features/workflow/empty.tsx): someone with workflows but
 * no runs has already started, and a welcome screen would say otherwise.
 *
 * The prompt box IS the hero rather than a button that leads
 * to one: "describe it and we build it" is the product, so the empty state
 * should demonstrate that instead of describing it, and it saves a click.
 *
 * Replaces a static "Quick Start" list that read Connect Data Sources /
 * Define Rules / Deploy — copy for a more technical product than this one,
 * and decoration rather than help since none of it was clickable.
 */

/** Concrete enough to be picked as-is. A blank box on a blank page is the
 *  thing people bounce off; an example they can edit is not.
 *
 *  Each carries its own icon and accent, drawn from the same category palette
 *  the template catalog uses — so a payments example looks like a payments
 *  thing here and on /templates. Colour lives on the ICON, never the label:
 *  three lines of coloured text is a ransom note, three coloured glyphs is a
 *  legend. */
const EXAMPLE_PROMPTS: { text: string; icon: LucideIcon; color: string }[] = [
  {
    text: "Email me a summary of new Stripe payments",
    icon: Wallet,
    color: "text-[#16a34a]",
  },
  {
    text: "File GST returns every month",
    icon: ReceiptText,
    color: "text-primary",
  },
  {
    text: "Post daily stock counts to Slack",
    icon: Boxes,
    color: "text-[#2563eb]",
  },
]

const HOW_IT_WORKS = [
  {
    title: "Describe it, or pick one",
    detail: "Plain words. No diagrams to draw.",
  },
  {
    title: "Connect your accounts",
    detail: "Gmail, Slack, Sheets — whatever it needs.",
  },
  {
    title: "Switch it on",
    detail: "It runs without you from then on.",
  },
]

export function OnboardingScreen({ userName }: { userName?: string }) {
  const { data: session } = useSession()
  const displayName =
    userName ?? session?.user?.name ?? session?.user?.email?.split("@")[0] ?? null

  return (
    <div className="min-h-full">
      <div className="mx-auto flex w-full max-w-[1100px] flex-col gap-10 px-4 py-8 md:px-8">
        <PromptHero displayName={displayName} />

        <div className="flex items-center gap-3">
          <span className="h-px flex-1 bg-gradient-to-r from-transparent to-outline-variant" />
          <span className="text-xs text-on-surface-variant">
            or start from something ready
          </span>
          <span className="h-px flex-1 bg-gradient-to-l from-transparent to-outline-variant" />
        </div>

        <TemplateShelf title="Start from Library" count={3} />

        <div className="grid gap-4 lg:grid-cols-2">
          <DemoVideoCard />
          <HowItWorksCard />
        </div>
      </div>
    </div>
  )
}

/**
 * The primary on-ramp — the REAL composer from the create-workflow page
 * (`RichComposer`), not a lookalike input. Same @-mentions, same markdown,
 * same submit path, and it cannot drift from the composer users meet
 * everywhere else.
 *
 * Only the composer is borrowed: the create page also wraps it in a plan pill
 * and an animated headline, which belong to that page's hero, not here.
 */
function PromptHero({ displayName }: { displayName: string | null }) {
  const { startFromText, starting } = useStartWorkflow()

  return (
    // Centred and capped at the composer's own width, the way /workflows/new
    // does it. Bare, too — the composer already has its own frame, so a Card
    // around it was a box inside a box.
    <section className="mx-auto flex w-full max-w-[760px] flex-col items-center gap-5 pt-6">
      {/* The greeting IS the headline. As a separate left-aligned page header
          it fought the centred composer below it — two alignments, two things
          claiming to open the page. The question drops to the subline, which
          is also where it belongs: it is instruction, not identity. */}
      <div className="flex flex-col items-center gap-1 text-center">
        <h1 className="text-headline-lg text-on-surface">
          {displayName ? `Welcome, ${displayName}` : "Welcome"}
        </h1>
        <p className="text-body-base text-on-surface-variant">
          What do you want to automate? Describe it in plain words — most take
          about five minutes.
        </p>
      </div>

      <div className="w-full">
        <RichComposer onSubmit={startFromText} />
      </div>

      {/* "Try" reads as a label on the row, so it sits inline as the first
          item rather than as a heading above it — one line, not two. */}
      <div className="flex flex-wrap items-center justify-center gap-1.5">
        <span className="mr-0.5 text-xs font-medium text-on-surface-variant">
          Try
        </span>
        {EXAMPLE_PROMPTS.map((example) => (
          <button
            key={example.text}
            type="button"
            // Submits rather than filling the box: RichComposer owns its own
            // content and exposes no way to seed it, and reaching into a
            // shared 500-line editor to add one would cost more than it is
            // worth. Safe either way — the chat answers with a plan card, and
            // nothing is created until that is approved.
            disabled={starting}
            onClick={() => startFromText(example.text)}
            className="group inline-flex items-center gap-1.5 rounded-full border border-outline-variant bg-card px-2.5 py-1 transition-colors hover:border-outline hover:bg-surface-container disabled:pointer-events-none disabled:opacity-50"
          >
            <example.icon className={cn("size-3.5 shrink-0", example.color)} />
            <span className="text-xs text-on-surface-variant group-hover:text-on-surface">
              {example.text}
            </span>
          </button>
        ))}
      </div>
    </section>
  )
}

/**
 * Space held for the product tour video. Renders an honest "coming soon"
 * frame rather than a fake thumbnail with a play button that does nothing —
 * a dead control costs more trust than an empty one.
 *
 * ponytail: swap the placeholder for an <iframe> the moment a URL exists.
 */
function DemoVideoCard() {
  return (
    <Card>
      <CardContent className="flex flex-col gap-3 pt-5">
        <h2 className="text-title-lg text-on-surface">See how it works</h2>
        <div className="flex aspect-video items-center justify-center rounded-lg border border-dashed border-outline-variant bg-surface-container">
          <div className="flex flex-col items-center gap-2">
            <span className="flex size-10 items-center justify-center rounded-full bg-card border border-outline-variant">
              <Play className="size-4 text-on-surface-variant" />
            </span>
            <span className="text-xs text-on-surface-variant">
              Walkthrough video coming soon
            </span>
          </div>
        </div>
        <p className="text-body-sm text-on-surface-variant">
          A short tour of building your first automation, start to finish.
        </p>
      </CardContent>
    </Card>
  )
}

function HowItWorksCard() {
  const { startFromText } = useStartWorkflow()

  return (
    <Card>
      <CardContent className="flex h-full flex-col gap-4 pt-5">
        <h2 className="text-title-lg text-on-surface">How it works</h2>

        <ol className="flex flex-1 flex-col gap-3.5">
          {HOW_IT_WORKS.map((step, index) => (
            <li key={step.title} className="flex items-start gap-3">
              <span
                className="flex size-6 shrink-0 items-center justify-center rounded-full bg-surface-container text-xs font-semibold text-on-surface-variant border border-outline-variant"
              >
                {index + 1}
              </span>
              <span className="flex flex-col">
                <span className="text-sm font-medium text-on-surface">
                  {step.title}
                </span>
                <span className="text-xs text-on-surface-variant">{step.detail}</span>
              </span>
            </li>
          ))}
        </ol>

        {/* Until the guided-tour engine exists, this seeds a chat that asks for
            the walkthrough. Chat is already the authoring surface, so it cannot
            drift out of sync with the UI the way a hard-coded tour would. */}
        <Button
 variant="outline"
          className="self-start"
          onClick={() =>
            startFromText(
              "Walk me through building my first automation, step by step.",
            )
          }
        >
          <Compass />
          Walk me through it
        </Button>
      </CardContent>
    </Card>
  )
}
