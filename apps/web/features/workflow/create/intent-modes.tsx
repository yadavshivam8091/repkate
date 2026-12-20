"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import {
  FileUp,
  LayoutGrid,
  Plus,
  Search,
  Video,
  X,
} from "lucide-react"

import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { TypewriterPlaceholder } from "./composer/typewriter"
import {
  FooterButton,
  Hint,
  ModeRow,
  ShowBody,
  Waveform,
  type IntentMode,
} from "./composer/parts"
import { useTranslations } from "next-intl"

import { useSpeechRecognition } from "@/hooks/use-speech-recognition"
import { useTemplates } from "@/lib/hooks/queries"
import { categoryMeta } from "@/lib/app-categories"
import { composerConfig } from "@/lib/config/composer"
import type { TemplateListItemOut } from "@/lib/api/templates"

/**
 * The composer: one box, a body that changes with the mode, and a footer that
 * holds everything you can do to it.
 *
 * The mode row lives INSIDE the box, along the bottom, the way Claude's desktop
 * composer carries its controls — so the thing you are writing and the way you
 * are writing it are one object, not a control floating above an unrelated
 * field. Switching mode swaps only the BODY; the footer never moves, which is
 * what makes the switch feel like changing a pen rather than changing a screen.
 *
 * `+` brings something TO the description — a template to start from, or a
 * recording of the task. Whatever you pick is ATTACHED and shown in the box; it
 * is never acted on immediately. Nothing happens until Build, so picking the
 * wrong template costs a click to remove rather than a workflow to delete. One
 * rule for every kind of attachment, which is why video can join later without
 * a new flow.
 */
export type { IntentMode }

/** What has been brought to the description. A template REPLACES describing (it
 *  already is a workflow); media DESCRIBES (it gets read on Build). */
type Attachment =
  | { kind: "template"; template: TemplateListItemOut }
  | { kind: "media"; file: File }

export function IntentModes({
  onIntent,
  onDraftChange,
  onUseTemplate,
  onBlankCanvas,
  busyTemplateId,
  busy,
  subject = "workflow",
  placeholders,
}: {
  /** A finished description — submit it and start the workflow. The mode comes
   *  with it so the builder can open the way you were describing. */
  onIntent: (text: string, mode: IntentMode) => void
  /** What is being written or said right now, for live template matching. */
  onDraftChange: (text: string) => void
  onUseTemplate?: (template: TemplateListItemOut) => void
  /** Skip describing entirely and open the builder on an empty canvas. */
  onBlankCanvas?: () => void
  busyTemplateId?: string | null
  busy?: boolean
  /** The noun in the spoken-word prompts and hints. The app create page says
   *  "app"; the default keeps every existing caller word-for-word. */
  subject?: string
  /** Typewriter sentences for the empty box. Default: the workflow set from
   *  the `composer` translations. */
  placeholders?: string[]
}) {
  const [mode, setMode] = useState<IntentMode>("chat")
  /** The template list, open BELOW the composer. Not inside it: the box is what
   *  you are writing, and browsing must not take the words away from you. */
  const [browsing, setBrowsing] = useState(false)
  const [attachment, setAttachment] = useState<Attachment | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)

  // Chat
  const [text, setText] = useState("")
  // Talk
  const [transcript, setTranscript] = useState("")
  const transcriptRef = useRef("")
  const speech = useSpeechRecognition((heard) => {
    // Append: a pause mid-sentence must not throw away the half already said.
    const next = transcriptRef.current ? `${transcriptRef.current} ${heard}` : heard
    transcriptRef.current = next
    setTranscript(next)
    onDraftChange(next)
  })

  const draft = mode === "talk" ? transcript : text
  // An attachment is enough on its own — "use this template" is a complete
  // instruction, and so is "use this recording" once it can be read.
  const ready = draft.trim().length > 0 || attachment !== null

  const submit = () => {
    if (!ready || busy) return
    // The attachment decides what Build means. Processing happens HERE, on the
    // click — never when the thing was picked.
    if (attachment?.kind === "template") {
      onUseTemplate?.(attachment.template)
      return
    }
    onIntent(draft.trim(), mode)
  }

  const clearTalk = () => {
    transcriptRef.current = ""
    setTranscript("")
    onDraftChange("")
  }

  /**
   * Attaching writes the instruction into the box for you.
   *
   * The chip carries the NAME; the sentence carries the intent — and it lands in
   * the box as ordinary, editable text rather than hidden state, so what will be
   * sent is the thing you can read. Typed words already there are kept: someone
   * mid-sentence who reaches for a template has not changed their mind about
   * what they wrote.
   */
  const attach = (next: Attachment) => {
    setAttachment(next)
    setMode("chat")
    const sentence =
      next.kind === "template"
        ? `Use this template and create the ${subject} for me.`
        : `Use this recording and create the ${subject} for me.`
    setText((current) => {
      const kept = current.trim()
      const merged = kept ? `${kept}\n\n${sentence}` : sentence
      onDraftChange(merged)
      return merged
    })
  }

  const busyOnAttachment =
    attachment?.kind === "template" && busyTemplateId === attachment.template.id

  // No template handler → nothing an attachment could mean, so the `+` menu
  // (and the shelf behind it) stays off. The app create page rides this.
  const canAttach = onUseTemplate !== undefined

  return (
    // No width of its own: the page decides how wide the composer is, so the
    // two can never disagree (a cap here was silently losing to the container).
    <div className="flex w-full flex-col gap-2">
      <div className="overflow-hidden rounded-2xl border border-outline-variant bg-card shadow-sm focus-within:border-primary/60">
        {/* BODY — the only part the mode changes */}
        <div className="min-h-[92px] px-3.5 pt-3.5">
          {mode === "chat" ? (
            <ChatBody
              value={text}
              onChange={(next) => {
                setText(next)
                onDraftChange(next)
              }}
              onSubmit={submit}
              placeholders={placeholders}
            />
          ) : mode === "talk" ? (
            <TalkBody speech={speech} transcript={transcript} subject={subject} />
          ) : (
            <ShowBody />
          )}

          {attachment ? (
            <AttachmentChip
              attachment={attachment}
              onRemove={() => setAttachment(null)}
            />
          ) : null}
        </div>

        {/* FOOTER — never moves */}
        <div className="mt-2 flex flex-wrap items-center gap-2 border-t border-outline-variant/70 px-2.5 py-2">
          {canAttach ? (
            <>
              <AddMenu
                onBrowseTemplates={() => setBrowsing((open) => !open)}
                onUpload={() => fileInput.current?.click()}
              />
              <input
                ref={fileInput}
                type="file"
                accept="audio/*,video/*"
                className="hidden"
                onChange={(event) => {
                  const file = event.target.files?.[0]
                  if (file) attach({ kind: "media", file })
                  event.target.value = ""
                }}
              />
            </>
          ) : null}

          <ModeRow mode={mode} onChange={setMode} onBlankCanvas={onBlankCanvas} />

          <div className="ml-auto flex items-center gap-1.5">
            {mode === "talk" ? (
              <>
                {transcript ? (
                  <FooterButton
                    onClick={clearTalk}
                    label="Start over"
                    hint="Throw away what you have said and start again"
                  />
                ) : null}
                {/* "Listen again" read like it would REPLAY your audio. What the
                    button actually does is reopen the mic so you can add to
                    what you already said — so it says that. */}
                <FooterButton
                  onClick={speech.toggle}
                  label={
                    speech.listening
                      ? "Stop listening"
                      : transcript
                        ? "Say more"
                        : "Start listening"
                  }
                  hint={
                    speech.listening
                      ? "Pause the mic — what you have said is kept"
                      : transcript
                        ? "Reopen the mic and add to what you said"
                        : `Open the mic and describe the ${subject}`
                  }
                />
              </>
            ) : null}
            <Hint
              label={
                ready
                  ? `Start building this ${subject}`
                  : canAttach
                    ? "Describe it, say it, or attach a template first"
                    : "Describe it or say it first"
              }
            >
              <button
                type="button"
                disabled={!ready || busy || busyOnAttachment}
                onClick={submit}
                className="flex items-center gap-1.5 rounded bg-primary px-3 py-1.5 text-xs font-medium text-on-primary transition-opacity disabled:opacity-40"
              >
                {busy || busyOnAttachment ? <Spinner className="size-3.5" /> : null}
                Build this
              </button>
            </Hint>
          </div>
        </div>
      </div>

      {/* The shelf, BELOW the composer — picking one attaches it rather than
          starting it, so the decision stays reversible until Build. */}
      {browsing ? (
        <TemplatePanel
          onPick={(template) => {
            attach({ kind: "template", template })
            setBrowsing(false)
          }}
          onClose={() => setBrowsing(false)}
        />
      ) : null}
    </div>
  )
}

/** What is attached: just its name, the way any composer shows a file it is
 *  carrying. What to DO with it is the sentence in the box, not a label here —
 *  saying both would say it twice. */
function AttachmentChip({
  attachment,
  onRemove,
}: {
  attachment: Attachment
  onRemove: () => void
}) {
  const isTemplate = attachment.kind === "template"
  const Icon = isTemplate ? LayoutGrid : Video
  const name = isTemplate ? attachment.template.name : attachment.file.name
  return (
    <div className="mt-2 inline-flex max-w-full items-center gap-1.5 rounded-lg border border-outline-variant bg-surface-container px-2 py-1">
      <Icon className="size-3.5 shrink-0 text-primary" />
      <span className="min-w-0 truncate text-[11px] font-medium text-on-surface">{name}</span>
      <button
        type="button"
        aria-label={`Remove ${name}`}
        onClick={onRemove}
        className="shrink-0 text-on-surface-variant hover:text-on-surface"
      >
        <X className="size-3" />
      </button>
    </div>
  )
}

function AddMenu({
  onBrowseTemplates,
  onUpload,
}: {
  onBrowseTemplates: () => void
  onUpload: () => void
}) {
  // Media rides the same switch as Show: nothing can read a recording yet, so
  // offering to attach one would promise a thing that quietly does nothing.
  const mediaReady = composerConfig.videoUpload
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          aria-label="Add a template or a recording"
          className="flex size-8 shrink-0 items-center justify-center rounded text-on-surface-variant transition-colors hover:bg-surface-container hover:text-on-surface"
        >
          <Plus className="size-4" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-56">
        <DropdownMenuItem onSelect={() => onBrowseTemplates()}>
          <LayoutGrid className="size-3.5" />
          Use a template
        </DropdownMenuItem>
        <DropdownMenuItem
          disabled={!mediaReady}
          onSelect={(event) => {
            if (!mediaReady) {
              event.preventDefault()
              return
            }
            onUpload()
          }}
        >
          <FileUp className="size-3.5" />
          {mediaReady ? "Upload audio or video" : "Upload audio or video (soon)"}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function ChatBody({
  value,
  onChange,
  onSubmit,
  placeholders,
}: {
  value: string
  onChange: (next: string) => void
  onSubmit: () => void
  placeholders?: string[]
}) {
  const tc = useTranslations("composer")
  const phrases = placeholders ?? (tc.raw("placeholders") as string[])
  return (
    // The typewriter is an OVERLAY, not the `placeholder` attribute: a native
    // placeholder cannot animate, and this is the one thing on an empty screen
    // that says what this box is capable of being told.
    <div className="relative">
      <textarea
        autoFocus
        rows={3}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => {
          // Enter sends, Shift+Enter breaks the line — the convention every chat
          // box uses, so muscle memory works on the first try.
          if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault()
            onSubmit()
          }
        }}
        className="relative z-10 w-full resize-none bg-transparent text-sm leading-relaxed text-on-surface outline-none"
      />
      {value.length === 0 ? <TypewriterPlaceholder phrases={phrases} /> : null}
    </div>
  )
}

/**
 * Talk — a conversation, not dictation into a box.
 *
 * Browser speech recognition, because there is no voice backend: honest about
 * what it is (speech → text → the same pipeline typing uses) and it upgrades to
 * a server voice model later without this surface changing. The transcript is
 * always on screen, so nothing you said lives only as audio.
 */
function TalkBody({
  speech,
  transcript,
  subject,
}: {
  speech: ReturnType<typeof useSpeechRecognition>
  transcript: string
  subject: string
}) {
  const { supported, listening, toggle } = speech
  const start = useCallback(() => {
    if (!listening) toggle()
  }, [listening, toggle])

  // Picking Talk IS the instruction to start listening; a second click to begin
  // would be a step that says nothing.
  const started = useRef(false)
  useEffect(() => {
    if (started.current || !supported) return
    started.current = true
    start()
  }, [supported, start])

  if (!supported) {
    return (
      <p className="py-4 text-sm text-on-surface-variant">
        This browser can&apos;t listen yet — Chrome handles it best. Switch to Chat and
        write it instead.
      </p>
    )
  }

  return (
    <div className="flex items-start gap-3 py-1">
      <Waveform active={listening} />
      <div className="min-w-0 flex-1">
        <p className="text-xs font-medium text-on-surface">
          {listening ? "Listening…" : transcript ? "Paused" : "Not listening"}
        </p>
        <p className="mt-1 line-clamp-4 text-sm leading-relaxed text-on-surface-variant">
          {transcript || `Say what the ${subject} should do.`}
        </p>
      </div>
    </div>
  )
}

/** The shelf, searchable, under the composer. Picking one ATTACHES it — Build
 *  is what sets it up. */
function TemplatePanel({
  onPick,
  onClose,
}: {
  onPick: (template: TemplateListItemOut) => void
  onClose: () => void
}) {
  const [search, setSearch] = useState("")
  const templates = useTemplates({ limit: 50 })
  const term = search.trim().toLowerCase()
  const rows = (templates.data?.items ?? []).filter(
    (template) =>
      !term ||
      `${template.name} ${template.description ?? ""} ${template.tags.join(" ")}`
        .toLowerCase()
        .includes(term),
  )

  return (
    <div className="flex flex-col gap-2 rounded-2xl border border-outline-variant bg-card p-2.5 shadow-sm">
      <div className="flex items-center gap-2">
        <div className="relative flex-1">
          <Search className="absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-on-surface-variant" />
          <Input
            autoFocus
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search templates…"
            className="h-8 pl-8 text-xs"
          />
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg px-2 py-1 text-xs text-on-surface-variant hover:text-on-surface"
        >
          Close
        </button>
      </div>

      <div className="max-h-64 overflow-y-auto">
        {templates.isLoading ? (
          <div className="flex justify-center py-5">
            <Spinner />
          </div>
        ) : rows.length === 0 ? (
          <p className="px-1 py-3 text-xs text-on-surface-variant">
            Nothing matches “{search.trim()}”.
          </p>
        ) : (
          rows.map((template) => {
            const meta = categoryMeta(template.category)
            const Icon = meta.icon
            return (
              <button
                key={template.id}
                type="button"
                onClick={() => onPick(template)}
                className="flex w-full items-center gap-2.5 rounded-lg px-1.5 py-2 text-left hover:bg-surface-container"
              >
                <span
                  className={`flex size-6 shrink-0 items-center justify-center rounded-md ${meta.solid}`}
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
              </button>
            )
          })
        )}
      </div>
    </div>
  )
}

