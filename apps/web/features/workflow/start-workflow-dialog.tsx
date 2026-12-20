"use client"

import { useRouter } from "next/navigation"
import { Mic, MousePointer2, Play, Sparkles, Waypoints } from "lucide-react"

import { ChooserCard, ChooserDialog } from "@/components/ui/chooser-dialog"
import { cn } from "@/lib/utils"

/**
 * How to start a workflow — asked once, in one place.
 *
 * Four ways in, two of them not built yet and shown anyway: a card that says
 * "coming soon" is information, where a hidden option is a surprise the day it
 * appears. The two live ones carry real counts so nobody is sent to an empty
 * shelf.
 *
 * The scrim does NOT blur. This is a question with four answers, not a takeover,
 * and the page behind it is useful context (what you already have); dimming says
 * "answer this first" without pretending the app went away.
 *
 * Art is drawn in our own components rather than shipped as images — it stays
 * correct in both themes, weighs nothing, and can show the actual UI rather than
 * a stock illustration of teamwork.
 */
export function StartWorkflowDialog({
  open,
  onOpenChange,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const router = useRouter()

  const choose = (href: string) => {
    onOpenChange(false)
    router.push(href)
  }

  return (
    <ChooserDialog
      open={open}
      onOpenChange={onOpenChange}
      icon={Sparkles}
      title="How would you like to build it?"
    >
      <ChooserCard
        title="Build your own"
        body="Drag the steps yourself, describe it in chat, or say it out loud — all three, on one screen."
        art={<BuildArt />}
        onSelect={() => choose("/workflows/new")}
      />
      <ChooserCard
        title="From Library"
        body="Start from one that already works, then change what you need. You get your own copy."
        art={<TemplateArt />}
        onSelect={() => choose("/library/workflows")}
      />
      <ChooserCard
        title="From a video"
        body="Upload a recording of someone doing the task, and we draft the steps from it."
        soon
        art={<VideoArt />}
      />
      <ChooserCard
        title="Record your screen"
        body="Do the task once while we watch, and we turn what you did into a workflow."
        soon
        art={<RecordArt />}
      />
    </ChooserDialog>
  )
}

/** The three ways to author, side by side: drag, type, speak. */
function BuildArt() {
  return (
    <div className="flex w-full max-w-[240px] items-center gap-2">
      <span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-card shadow-[0_1px_2px_rgb(0_0_0/.06)]">
        <Waypoints className="size-3.5 text-primary" />
      </span>
      <span className="flex flex-1 flex-col gap-1 rounded-md bg-card px-2 py-1.5 shadow-[0_1px_2px_rgb(0_0_0/.05)]">
        <span className="h-1.5 w-full rounded-full bg-on-surface/15" />
        <span className="h-1.5 w-2/3 rounded-full bg-on-surface/10" />
      </span>
      <span className="flex shrink-0 items-center gap-1 rounded-full bg-card px-2 py-1.5 shadow-[0_1px_2px_rgb(0_0_0/.05)]">
        <Mic className="size-3.5 text-primary" />
      </span>
    </div>
  )
}

/** A shelf of ready-made ones, one picked. */
function TemplateArt() {
  return (
    <div className="flex w-full max-w-[240px] items-center gap-2">
      {["bg-emerald-500", "bg-cyan-600", "bg-amber-500", "bg-indigo-500"].map((tone, index) => (
        <span
          key={tone}
          className={cn(
            "flex flex-1 flex-col gap-1 rounded-md bg-card p-1.5",
            index === 0
              ? "shadow-[0_2px_6px_rgb(0_0_0/.10)]"
              : "opacity-70 shadow-[0_1px_2px_rgb(0_0_0/.05)]",
          )}
        >
          <span className={cn("size-4 rounded", tone)} />
          <span className="h-1 w-full rounded-full bg-on-surface/15" />
        </span>
      ))}
    </div>
  )
}

/** A recording, becoming steps. */
function VideoArt() {
  return (
    <div className="flex w-full max-w-[240px] items-center gap-2">
      <span className="relative flex h-12 w-16 shrink-0 items-center justify-center rounded-md bg-card shadow-[0_1px_2px_rgb(0_0_0/.05)]">
        <Play className="size-5 text-primary" />
        <span className="absolute bottom-1.5 left-1.5 right-1.5 h-1 rounded-full bg-on-surface/10">
          <span className="block h-1 w-1/3 rounded-full bg-primary/50" />
        </span>
      </span>
      <span className="text-xs text-on-surface-variant">→</span>
      <span className="flex flex-1 flex-col gap-1">
        {[1, 2, 3].map((row) => (
          <span
            key={row}
            className="flex items-center gap-1.5 rounded bg-card px-1.5 py-1 shadow-[0_1px_2px_rgb(0_0_0/.05)]"
          >
            <span className="size-1.5 shrink-0 rounded-full bg-primary/60" />
            <span
              className="h-1 rounded-full bg-on-surface/15"
              style={{ width: `${[46, 34, 40][row - 1]}px` }}
            />
          </span>
        ))}
      </span>
    </div>
  )
}

/** A screen being recorded: the red dot, and a click. */
function RecordArt() {
  return (
    <div className="w-full max-w-[240px] rounded-md bg-card p-2 shadow-[0_1px_2px_rgb(0_0_0/.05)]">
      <div className="mb-1.5 flex items-center gap-1.5">
        <span className="size-2 animate-pulse rounded-full bg-red-500" />
        <span className="h-1 w-8 rounded-full bg-on-surface/20" />
        <span className="ml-auto h-1 w-5 rounded-full bg-on-surface/10" />
      </div>
      <div className="grid grid-cols-4 gap-1.5">
        {[0, 1, 2, 3].map((cell) => (
          <span
            key={cell}
            className={cn(
              "flex h-6 items-center justify-center rounded bg-surface-container",
              cell === 2 && "ring-2 ring-primary/60",
            )}
          >
            {cell === 2 ? <MousePointer2 className="size-3 text-primary" /> : null}
          </span>
        ))}
      </div>
    </div>
  )
}
