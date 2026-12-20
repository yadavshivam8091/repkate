"use client"

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { createPortal } from "react-dom"
import { EditorContent, NodeViewWrapper, ReactNodeViewRenderer, useEditor, useEditorState, type Editor, type NodeViewProps } from "@tiptap/react"
import StarterKit from "@tiptap/starter-kit"
import Mention from "@tiptap/extension-mention"
import { Streamdown } from "streamdown"
import {
  ArrowUp,
  AudioLines,
  Bold,
  Eye,
  EyeOff,
  Italic,
  List,
  ListOrdered,
  Mic,
  Plus,
  ScreenShare,
  Square,
  Strikethrough,
  type LucideIcon,
} from "lucide-react"

import type { CapabilityRef } from "@/features/capabilities/api/capabilities"
import { useCapabilities } from "@/features/capabilities/use-capabilities"
import { useTranslations } from "next-intl"
import {
  SuggestionEngine,
  capabilityProvider,
  type SuggestionItem,
} from "@/features/workflow/suggestion-engine"
import { useSpeechRecognition } from "@/hooks/use-speech-recognition"
import { composerConfig } from "@/lib/config/composer"
import { Button } from "@/components/ui/button"
import { ConnectorIcon } from "@/components/ui/connector-icon"
import { cn } from "@/lib/utils"
import { serializeMarkdown } from "./serialize-markdown"
import { SuggestionPopup } from "./suggestion-popup"
import { TypewriterPlaceholder } from "./typewriter"
import { ModeRow, ShowBody, Waveform, type IntentMode } from "./parts"

const WORD_BEFORE_CARET = /(?:^|\s)([A-Za-z][A-Za-z]+)$/

type ActiveSuggestion = {
  items: SuggestionItem[]
  range: { from: number; to: number }
  rect: { left: number; top: number }
}

type RichComposerProps = {
  busy?: boolean
  onSubmit: (text: string) => void
  /** Set while a reply runs: an empty composer offers Stop instead of Send. */
  onStop?: () => void
  /** Fires true once the user focuses/types — lets the page freeze its hero text. */
  onActiveChange?: (active: boolean) => void
  /** Floating treatment (rounder + elevated) for docked chat composers. */
  floating?: boolean
  /** Show the Chat/Talk/Show row in the footer. On by default in the builder;
   *  the create page has its own composer with a Canvas button beside them. */
  modes?: boolean
  /** Which mode to open in — carried from the create page, so a person who
   *  chose Talk there is still talking when they land here. */
  initialMode?: IntentMode
  /**
   * A fixed placeholder, INSTEAD of the cycling "Create a new workflow to…"
   * examples.
   *
   * Those examples exist to show someone facing an empty product what it can be
   * told; inside a workflow that already exists they are wrong — the next thing
   * you type is a change to THIS workflow, not a new one. So the builder passes
   * its own line and the create page keeps the typewriter.
   */
  placeholder?: string
  /** Text put into the editor for the person to finish — a picker's "Describe
   *  it" lands here. `key` changes on each request so the same words can be
   *  offered twice. */
  prefill?: { text: string; key: number } | null
}

function MentionView({ node }: NodeViewProps) {
  const icon = node.attrs.icon as string | undefined
  const label = node.attrs.label as string | undefined
  return (
    <NodeViewWrapper
      as="span"
      className="mention inline-flex items-center gap-1 rounded-md px-1.5 py-px align-middle text-xs font-medium"
    >
      {icon ? <ConnectorIcon connector={icon} size={14} /> : null}
      <span>{label ?? node.attrs.id}</span>
    </NodeViewWrapper>
  )
}

const CustomMention = Mention.extend({
  addAttributes() {
    return {
      ...this.parent?.(),
      icon: { default: null },
    }
  },
  addNodeView() {
    return ReactNodeViewRenderer(MentionView)
  },
})

export function RichComposer({
  busy,
  onSubmit,
  onStop,
  onActiveChange,
  floating,
  modes = false,
  initialMode = "chat",
  placeholder,
  prefill,
}: RichComposerProps) {
  const [mode, setMode] = useState<IntentMode>(initialMode)
  const [multiline, setMultiline] = useState(false)
  const [focused, setFocused] = useState(false)
  const [showPreview, setShowPreview] = useState(false)
  const [markdown, setMarkdown] = useState("")
  const [suggestion, setSuggestion] = useState<ActiveSuggestion | null>(null)
  const [selected, setSelected] = useState(0)

  const baseHeightRef = useRef<number | null>(null)
  const capabilitiesRef = useRef<CapabilityRef[]>([])
  const editorRef = useRef<Editor | null>(null)
  const submitRef = useRef<() => void>(() => {})
  const selectRef = useRef<(item: SuggestionItem) => void>(() => {})
  const suggestionRef = useRef<ActiveSuggestion | null>(null)
  const selectedRef = useRef(0)
  const previewRef = useRef(false)

  suggestionRef.current = suggestion
  selectedRef.current = selected
  previewRef.current = showPreview

  const { data: capabilities } = useCapabilities()
  const t = useTranslations("common")
  const tc = useTranslations("composer")

  useEffect(() => {
    capabilitiesRef.current = capabilities ?? []
  }, [capabilities])

  const engine = useMemo(
    () => new SuggestionEngine().register(capabilityProvider(() => capabilitiesRef.current)),
    [],
  )

  const measure = useCallback((editor: Editor) => {
    const dom = editor.view.dom as HTMLElement
    if (baseHeightRef.current == null) baseHeightRef.current = dom.clientHeight
    const grew = dom.scrollHeight > (baseHeightRef.current ?? 0) + 8
    setMultiline(grew || editor.state.doc.childCount > 1)
  }, [])

  const updateSuggestion = useCallback(
    (editor: Editor) => {
      const { selection } = editor.state
      if (!selection.empty) return setSuggestion(null)
      const $from = selection.$from
      const textBefore = $from.parent.textBetween(0, $from.parentOffset, undefined, "￼")
      const match = WORD_BEFORE_CARET.exec(textBefore)
      if (!match) return setSuggestion(null)
      const items = engine.query({ query: match[1] })
      if (items.length === 0) return setSuggestion(null)
      const to = $from.pos
      const from = to - match[1].length
      const coords = editor.view.coordsAtPos(from)
      setSuggestion({ items, range: { from, to }, rect: { left: coords.left, top: coords.bottom } })
      setSelected(0)
    },
    [engine],
  )

  const editor = useEditor({
    immediatelyRender: false,
    extensions: [
      StarterKit,
      CustomMention.configure({
        HTMLAttributes: { class: "mention" },
        renderText: ({ node }) => `@${node.attrs.label ?? node.attrs.id}`,
        suggestion: { items: () => [] },
      }),
    ],
    editorProps: {
      attributes: {
        class:
          "min-h-[24px] max-h-[220px] overflow-y-auto text-sm leading-5 text-on-surface focus:outline-none",
      },
      handleKeyDown: (_view, event) => {
        const active = suggestionRef.current
        if (active) {
          if (event.key === "ArrowDown") {
            setSelected((i) => (i + 1) % active.items.length)
            return true
          }
          if (event.key === "ArrowUp") {
            setSelected((i) => (i - 1 + active.items.length) % active.items.length)
            return true
          }
          if (event.key === "Enter") {
            const item = active.items[selectedRef.current]
            if (item) selectRef.current(item)
            return true
          }
          if (event.key === "Escape") {
            setSuggestion(null)
            return true
          }
        }
        if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
          submitRef.current()
          return true
        }
        if (event.key === "Enter" && !event.shiftKey) {
          const ed = editorRef.current
          if (
            ed &&
            (ed.isActive("listItem") ||
              ed.isActive("bulletList") ||
              ed.isActive("orderedList") ||
              ed.isActive("codeBlock") ||
              ed.isActive("blockquote"))
          ) {
            return false // continue the list/block
          }
          submitRef.current()
          return true
        }
        return false
      },
    },
    onCreate: ({ editor }) => {
      editorRef.current = editor
      measure(editor)
    },
    onUpdate: ({ editor }) => {
      measure(editor)
      updateSuggestion(editor)
      if (previewRef.current) setMarkdown(serializeMarkdown(editor))
    },
    onSelectionUpdate: ({ editor }) => updateSuggestion(editor),
    onFocus: () => setFocused(true),
    onBlur: () => {
      setFocused(false)
      setSuggestion(null)
    },
  })

  useEffect(() => {
    editorRef.current = editor
  }, [editor])

  const state = useEditorState({
    editor,
    selector: ({ editor }) =>
      editor
        ? {
            isEmpty: editor.isEmpty,
            isBold: editor.isActive("bold"),
            isItalic: editor.isActive("italic"),
            isStrike: editor.isActive("strike"),
            isBulletList: editor.isActive("bulletList"),
            isOrderedList: editor.isActive("orderedList"),
          }
        : null,
  })

  const isEmpty = state?.isEmpty ?? true
  const active = focused || !isEmpty
  useEffect(() => {
    onActiveChange?.(active)
  }, [active, onActiveChange])

  const selectItem = useCallback((item: SuggestionItem) => {
    const ed = editorRef.current
    const active = suggestionRef.current
    if (!ed || !active) return
    ed.chain()
      .focus()
      .insertContentAt(active.range, [
        { type: "mention", attrs: { id: item.id, label: item.label, icon: item.icon } },
        { type: "text", text: " " },
      ])
      .run()
    setSuggestion(null)
  }, [])
  selectRef.current = selectItem

  const submit = useCallback(() => {
    const ed = editorRef.current
    if (!ed || busy) return
    const text = serializeMarkdown(ed)
    if (!text) return
    onSubmit(text)
    ed.commands.clearContent()
    baseHeightRef.current = null
    setMultiline(false)
    setSuggestion(null)
    setShowPreview(false)
  }, [busy, onSubmit])
  submitRef.current = submit

  useEffect(() => {
    const ed = editorRef.current
    if (!prefill || !ed) return
    ed.chain().setContent(prefill.text).focus("end").run()
    measure(ed)
  }, [prefill, measure])

  const speech = useSpeechRecognition((text) => {
    editorRef.current?.chain().focus().insertContent(`${text} `).run()
  })

  /**
   * Talk opens the mic; leaving Talk closes it.
   *
   * The spoken words go into the EDITOR rather than a separate transcript pane,
   * unlike the create page: here you are sending a message into a thread, so
   * you want to read and fix it before it goes. The waveform above the editor
   * is what says the mic is live.
   */
  const listening = speech.listening
  const toggleSpeech = speech.toggle
  useEffect(() => {
    if (mode === "talk" && !listening) toggleSpeech()
    if (mode !== "talk" && listening) toggleSpeech()
    // Only react to the MODE changing — including `listening` here would
    // reopen the mic the moment the browser ends a recognition turn.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode])

  const togglePreview = () => {
    setShowPreview((prev) => {
      const next = !prev
      if (next && editorRef.current) setMarkdown(serializeMarkdown(editorRef.current))
      return next
    })
  }

  const placeholders = tc.raw("placeholders") as string[]

  return (
    <div
      className={cn(
        "w-full border border-outline-variant bg-surface-container-lowest p-4 transition-all duration-200 focus-within:border-primary focus-within:ring-2 focus-within:ring-primary/30",
        floating ? "rounded-2xl shadow-lg" : "rounded-xl shadow-sm",
      )}
    >
      {multiline ? (
        <div className="mb-2 flex items-center gap-1 border-b border-outline-variant/60 pb-2">
          <FormatButton label="Bold" icon={Bold} active={state?.isBold} onClick={() => editor?.chain().focus().toggleBold().run()} />
          <FormatButton label="Italic" icon={Italic} active={state?.isItalic} onClick={() => editor?.chain().focus().toggleItalic().run()} />
          <FormatButton label="Strikethrough" icon={Strikethrough} active={state?.isStrike} onClick={() => editor?.chain().focus().toggleStrike().run()} />
          <span className="mx-1 h-4 w-px bg-outline-variant/60" />
          <FormatButton label="Bullet list" icon={List} active={state?.isBulletList} onClick={() => editor?.chain().focus().toggleBulletList().run()} />
          <FormatButton label="Numbered list" icon={ListOrdered} active={state?.isOrderedList} onClick={() => editor?.chain().focus().toggleOrderedList().run()} />
        </div>
      ) : null}

      {mode === "show" ? (
        <ShowBody />
      ) : (
        <>
          {mode === "talk" ? (
            <div className="mb-1 flex items-center gap-2">
              <Waveform active={speech.listening} />
              <span className="text-xs text-on-surface-variant">
                {speech.listening ? "Listening — say what you want changed" : "Paused"}
              </span>
            </div>
          ) : null}
          <div className="relative">
            <EditorContent editor={editor} />
            {isEmpty ? (
              placeholder ? (
                <div className="pointer-events-none absolute inset-0 text-sm leading-relaxed text-on-surface-variant">
                  {placeholder}
                </div>
              ) : (
                <TypewriterPlaceholder phrases={placeholders} />
              )
            ) : null}
          </div>
        </>
      )}

      {showPreview && markdown ? (
        <div className="chat-md mt-3 rounded-lg border border-outline-variant/60 bg-surface-container-low p-3 text-sm text-on-surface">
          <Streamdown>{markdown}</Streamdown>
        </div>
      ) : null}

      <div className="mt-2 flex items-center justify-between pt-2">
        <div className="flex items-center gap-1.5">
          {/* Same row as the create page, minus Canvas: the canvas is already on
              screen here, so a button pointing at it would be noise. */}
          {modes ? <ModeRow mode={mode} onChange={setMode} compact /> : null}
          {/* No template shortcut here. Templates are the Library's shelf, the
              create dialog offers them as one of the four ways in, and the screen
              below this composer links to them — three doors was two too many. */}
          {composerConfig.videoUpload ? <ToolButton label={tc("tools.uploadVideo")} icon={Plus} /> : null}
          {composerConfig.shareScreen ? <ToolButton label={tc("tools.shareScreen")} icon={ScreenShare} /> : null}
          {composerConfig.audioTalk ? <TalkButton /> : null}
        </div>

        <div className="flex items-center gap-1.5">
          {composerConfig.preview && !isEmpty ? (
            <RoundIconButton
              label={tc("tools.preview")}
              icon={showPreview ? EyeOff : Eye}
              active={showPreview}
              onClick={togglePreview}
            />
          ) : null}
          {composerConfig.speechToText && speech.supported ? (
            <RoundIconButton
              label={speech.listening ? tc("tools.stopDictation") : tc("tools.dictate")}
              icon={Mic}
              active={speech.listening}
              onClick={speech.toggle}
            />
          ) : null}
          {onStop && isEmpty ? (
            <Button
              type="button"
              size="icon-lg"
              aria-label={t("stop")}
              onClick={onStop}
              className="rounded-full bg-foreground text-background hover:bg-foreground/85"
            >
              <Square className="fill-current" />
            </Button>
          ) : (
            <Button
              type="button"
              size="icon-lg"
              aria-label={t("send")}
              disabled={isEmpty || busy}
              onClick={submit}
              // Black disc, white arrow — pinned to foreground/background rather
              // than `primary` so it stays maximum-contrast in every palette
              // (primary is teal in one theme, purple in another) and flips to a
              // white disc on dark, where a black one would vanish.
              //
              // `disabled:opacity-100` because the base button fades to 50% when
              // empty, and 50% black on white is just grey. It stays black and
              // non-interactive; the base `pointer-events-none` still applies.
              className="rounded-full bg-foreground text-background hover:bg-foreground/85 disabled:opacity-100"
            >
              <ArrowUp />
            </Button>
          )}
        </div>
      </div>

      {suggestion && typeof document !== "undefined"
        ? createPortal(
            <SuggestionPopup
              items={suggestion.items}
              selected={selected}
              style={{ left: suggestion.rect.left, top: suggestion.rect.top + 6 }}
              onSelect={selectItem}
              onHover={setSelected}
            />,
            document.body,
          )
        : null}
    </div>
  )
}

function FormatButton({
  label,
  icon: Icon,
  active,
  onClick,
}: {
  label: string
  icon: LucideIcon
  active?: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      aria-label={label}
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        "flex size-8 items-center justify-center rounded-md transition-colors",
        active ? "bg-primary/12 text-primary" : "text-on-surface-variant hover:bg-surface-container",
      )}
    >
      <Icon className="size-4" />
    </button>
  )
}

function ToolButton({
  label,
  icon: Icon,
  onClick,
}: {
  label: string
  icon: LucideIcon
  onClick?: () => void
}) {
  return (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      className="group/btn flex h-9 max-w-10 items-center gap-2 overflow-hidden rounded-full px-2.5 text-on-surface-variant transition-[max-width,background-color] duration-300 hover:max-w-[160px] hover:bg-surface-container"
    >
      <Icon className="size-5 shrink-0" />
      <span className="text-[11px] font-medium whitespace-nowrap opacity-0 transition-opacity duration-300 group-hover/btn:opacity-100">
        {label}
      </span>
    </button>
  )
}

function TalkButton({ onClick }: { onClick?: () => void }) {
  return (
    <button
      type="button"
      aria-label="Talk"
      onClick={onClick}
      className="flex size-9 items-center justify-center rounded-full bg-gradient-to-br from-primary to-[#0f766e] text-on-primary shadow-sm transition-transform hover:scale-105"
    >
      <AudioLines className="size-4" />
    </button>
  )
}

function RoundIconButton({
  label,
  icon: Icon,
  active,
  onClick,
}: {
  label: string
  icon: LucideIcon
  active?: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      aria-label={label}
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        "flex size-9 items-center justify-center rounded-full transition-colors",
        active ? "bg-primary/15 text-primary" : "text-on-surface-variant hover:bg-surface-container",
      )}
    >
      <Icon className="size-5" />
    </button>
  )
}
