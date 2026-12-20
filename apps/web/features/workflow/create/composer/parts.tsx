"use client"

import { useMemo } from "react"
import { AudioLines, GitBranch, MessageSquare, Video } from "lucide-react"

import { Hint } from "@/components/ui/hint"
import { composerConfig } from "@/lib/config/composer"
import { cn } from "@/lib/utils"

/**
 * The parts both composers share.
 *
 * There are two composers — a plain textarea on the create page and the rich
 * editor in the builder's chat — and they must look and behave like the same
 * object, because to a person they ARE: the box you tell Lavanya things in. The
 * bodies differ (the builder needs @-mentions of connectors, the create page
 * does not), so what is shared is everything AROUND the body: the mode row, the
 * waveform, the tooltips.
 *
 * Shared rather than copied so the two cannot drift — a mode row that grew a
 * fourth button in one place and not the other would teach two different
 * products.
 */

/** How you are telling it what you want. One axis, three answers. */
export type IntentMode = "chat" | "talk" | "show"

/** Hover-intent wait for the ICON-ONLY row (the builder's compact composer).
 *  The labelled row keeps zero: its buttons already say what they are, so its
 *  tooltips only add detail and can afford to be instant. */
const ICON_ROW_DELAY = 400

export { Hint }

export const MODES: Array<{
  key: IntentMode
  label: string
  icon: typeof MessageSquare
  hint: string
  soon?: string
}> = [
  { key: "chat", label: "Chat", icon: MessageSquare, hint: "Type what it should do" },
  { key: "talk", label: "Talk", icon: AudioLines, hint: "Say it out loud instead of typing" },
  {
    key: "show",
    label: "Show",
    icon: Video,
    hint: "Record your screen doing the task once",
    soon: "Recording is coming — type it or say it out loud for now.",
  },
]

/**
 * The mode row: one bordered group, solid fill on the one you are in.
 *
 * `onBlankCanvas` adds Canvas as a fourth button, for the create page only —
 * in the builder the canvas is already on screen, and a button pointing at a
 * thing you are looking at is noise.
 */
export function ModeRow({
  mode,
  onChange,
  onBlankCanvas,
  compact = false,
}: {
  mode: IntentMode
  onChange: (mode: IntentMode) => void
  onBlankCanvas?: () => void
  /**
   * Icons only, no words.
   *
   * For the builder, where the composer lives in a third of the split and the
   * labelled row ate the width the message itself needs. Safe to drop the words
   * HERE and not on the create page: by the time you are in the builder you have
   * already picked a mode once on a labelled row, so the icons are a reminder
   * rather than a first introduction — and every one still carries its tooltip.
   */
  compact?: boolean
}) {
  return (
    <div
      role="tablist"
      aria-label="How to describe it"
      className={cn(
        "flex items-center gap-0.5 rounded-md border border-outline-variant bg-surface-container-low/60",
        compact ? "p-0.5" : "p-1",
      )}
    >
      {MODES.map((entry) => {
        // Show ships disabled until there is something behind it — visible,
        // with its reason, rather than hidden: an option you cannot see teaches
        // nothing about what this will do.
        const off = entry.key === "show" && !composerConfig.videoUpload
        const active = entry.key === mode
        const Icon = entry.icon
        return (
          <Hint
            key={entry.key}
            label={off ? (entry.soon ?? entry.hint) : entry.hint}
            delay={compact ? ICON_ROW_DELAY : 0}
          >
            <button
              type="button"
              role="tab"
              aria-selected={active}
              disabled={off}
              onClick={() => onChange(entry.key)}
              className={cn(
                "flex items-center gap-1.5 rounded text-xs font-medium transition-colors",
                compact ? "size-7 justify-center" : "px-2.5 py-1.5",
                // Solid fill for the one you are in — at a glance the row should
                // answer "which mode am I?" without comparing shades.
                active
                  ? "bg-primary text-on-primary"
                  : "text-on-surface-variant hover:text-on-surface",
                off && "cursor-not-allowed opacity-40 hover:text-on-surface-variant",
              )}
            >
              <Icon className="size-3.5" />
              {compact ? null : entry.label}
            </button>
          </Hint>
        )
      })}

      {onBlankCanvas ? (
        <>
          <span className="mx-0.5 h-4 w-px bg-outline-variant" aria-hidden />
          <Hint
            label="Skip describing — open a blank canvas and add the steps yourself"
            delay={compact ? ICON_ROW_DELAY : 0}
          >
            <button
              type="button"
              onClick={onBlankCanvas}
              className={cn(
                "flex items-center gap-1.5 rounded text-xs font-medium text-on-surface-variant transition-colors hover:text-on-surface",
                compact ? "size-7 justify-center" : "px-2.5 py-1.5",
              )}
            >
              <GitBranch className="size-3.5" />
              {compact ? null : "Canvas"}
            </button>
          </Hint>
        </>
      ) : null}
    </div>
  )
}

/** Twelve bars that move only while listening — a still waveform would claim it
 *  is hearing you when it is not. */
export function Waveform({ active }: { active: boolean }) {
  const bars = useMemo(() => [3, 7, 4, 9, 5, 11, 6, 8, 4, 7, 3, 5], [])
  return (
    <span className="flex h-9 shrink-0 items-end gap-[3px]" aria-hidden>
      {bars.map((height, index) => (
        <span
          key={index}
          className={cn(
            "w-[3px] rounded-full",
            active ? "animate-pulse bg-primary" : "bg-outline-variant",
          )}
          style={{
            height: `${active ? height * 3 : 6}px`,
            animationDelay: `${index * 70}ms`,
          }}
        />
      ))}
    </span>
  )
}

export function ShowBody() {
  return (
    <div className="flex flex-col items-center gap-1.5 py-4 text-center">
      <Video className="size-5 text-on-surface-variant" />
      <p className="text-sm font-medium text-on-surface">Record your screen</p>
      <p className="max-w-sm text-xs leading-relaxed text-on-surface-variant">
        Do the task once, the way you always do it, and it builds the workflow from
        what it watched. Coming soon.
      </p>
    </div>
  )
}

export function FooterButton({
  onClick,
  label,
  hint,
}: {
  onClick: () => void
  label: string
  hint: string
}) {
  return (
    <Hint label={hint}>
      <button
        type="button"
        onClick={onClick}
        className="rounded border border-outline-variant px-2.5 py-1.5 text-xs font-medium text-on-surface-variant transition-colors hover:border-primary hover:text-primary"
      >
        {label}
      </button>
    </Hint>
  )
}
