"use client"

import { useState } from "react"
import Link from "next/link"
import { ChevronLeft, GitBranch, Maximize2, Minimize2 } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog"
import {
  ResizableHandle,
  ResizablePanel,
  ResizablePanelGroup,
} from "@/components/ui/resizable"
import { FlowCanvas } from "@/features/workflow/build-session/graph/FlowCanvas"
import { cn } from "@/lib/utils"
import type { WorkflowJson } from "@/lib/sdk/contract/workflow-json"

import type { AuthoringTab } from "./scratch"

/**
 * The authoring surface: how you're editing on the left, what you're editing on
 * the right.
 *
 * One screen for every way in — a template's form, a chat, a voice dictation, a
 * canvas edit — because they all write the same way: operations against a base
 * version, applied to the one mutable draft. Three screens doing that would drift
 * into three answers about what a workflow is.
 *
 * The canvas is ALWAYS the right pane and is never a mode. It renders the current
 * version, which makes it the thing that confirms whatever the left pane just
 * did: type "add an approval" and the proof is a node appearing. It is a view of
 * the truth, not the truth — so it re-reads after a write rather than optimistically
 * drawing what it hopes happened.
 *
 * Below `lg` there is no room for two panes, so the canvas becomes one more tab
 * rather than a 300px strip pretending to be a graph.
 */
export type AuthoringTabSpec = {
  key: AuthoringTab
  label: string
  icon: React.ElementType
  /** Rendered in the left pane when this tab is active. */
  render: () => React.ReactNode
  /** Something needs attention in here — a count on the tab, so switching away
   *  from a pane never hides that it is waiting on you. */
  badge?: number
}

export function AuthoringScreen({
  title,
  subtitle,
  back,
  tabs,
  active,
  onTabChange,
  document,
  action,
}: {
  title: string
  /** The line under the title — the document's state, in words. */
  subtitle?: string
  back?: { href: string; label: string }
  tabs: AuthoringTabSpec[]
  active: AuthoringTab
  onTabChange: (tab: AuthoringTab) => void
  /** The document the canvas draws. Undefined while it loads. */
  document: WorkflowJson | undefined
  /** The one committing action — Publish, or whatever this entry point calls it. */
  action?: React.ReactNode
}) {
  const [expanded, setExpanded] = useState(false)
  /** Below `lg` the canvas is a tab; above it, it is the right pane. */
  const [smallScreenCanvas, setSmallScreenCanvas] = useState(false)

  const current = tabs.find((tab) => tab.key === active) ?? tabs[0]

  const canvas = (
    <div className="relative h-full">
      {document ? (
        <>
          {/* Read-only interaction for now: selection and the step picker are the
              next stage. No connect handler and no requirements — connecting is a
              publish-time act, deliberately not an interruption mid-edit. */}
          <FlowCanvas
            workflow={document}
            setupRequirementRefs={new Set()}
            missingRequirements={[]}
          />
          <Button
 size="sm"
            onClick={() => setExpanded(true)}
            className="absolute right-3 top-3 z-10 border border-outline-variant bg-surface-container-high text-on-surface shadow-sm hover:bg-surface-container-highest"
          >
            <Maximize2 />
            Maximise
          </Button>
        </>
      ) : (
        <p className="p-6 text-sm text-on-surface-variant">Reading the workflow…</p>
      )}
    </div>
  )

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-outline-variant px-4 py-2.5">
        <div className="flex min-w-0 items-center gap-2">
          {back ? (
            <Link
              href={back.href}
              className="flex items-center gap-1 text-xs text-on-surface-variant transition-colors hover:text-on-surface"
            >
              <ChevronLeft className="size-3.5" />
              {back.label}
            </Link>
          ) : null}
          <span className="min-w-0">
            <span className="block truncate text-sm font-medium text-on-surface">{title}</span>
            {subtitle ? (
              <span className="block truncate text-xs text-on-surface-variant">{subtitle}</span>
            ) : null}
          </span>
        </div>
        {action}
      </header>

      <div className="flex min-h-0 flex-1 overflow-hidden">
        <ResizablePanelGroup direction="horizontal" className="min-h-0 flex-1">
          <ResizablePanel defaultSize={44} minSize={28} className="min-w-0">
            <div className="flex h-full min-h-0 flex-col">
              <div className="flex shrink-0 items-center gap-0.5 border-b border-outline-variant px-3 py-2">
                {tabs.map((tab) => (
                  <button
                    key={tab.key}
                    type="button"
                    aria-pressed={tab.key === active && !smallScreenCanvas}
                    onClick={() => {
                      setSmallScreenCanvas(false)
                      onTabChange(tab.key)
                    }}
                    className={cn(
                      "flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-sm transition-colors",
                      tab.key === active && !smallScreenCanvas
                        ? "bg-primary font-medium text-primary-foreground"
                        : "text-on-surface-variant hover:bg-surface-container hover:text-on-surface",
                    )}
                  >
                    <tab.icon className="size-4" />
                    {tab.label}
                    {tab.badge ? (
                      <span
                        className={cn(
                          "rounded px-1 text-[11px] tabular-nums",
                          tab.key === active
                            ? "bg-primary-foreground/20 text-primary-foreground"
                            : "bg-warning/15 text-warning",
                        )}
                      >
                        {tab.badge}
                      </span>
                    ) : null}
                  </button>
                ))}
                {/* The canvas as a tab, small screens only. */}
                <button
                  type="button"
                  aria-pressed={smallScreenCanvas}
                  onClick={() => setSmallScreenCanvas(true)}
                  className={cn(
                    "flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-sm transition-colors lg:hidden",
                    smallScreenCanvas
                      ? "bg-primary font-medium text-primary-foreground"
                      : "text-on-surface-variant hover:bg-surface-container hover:text-on-surface",
                  )}
                >
                  <GitBranch className="size-4" />
                  Canvas
                </button>
              </div>
              <div className="min-h-0 flex-1 overflow-y-auto">
                {smallScreenCanvas ? (
                  <div className="h-[70vh] lg:hidden">{canvas}</div>
                ) : (
                  current?.render()
                )}
              </div>
            </div>
          </ResizablePanel>
          <ResizableHandle withHandle className="hidden lg:flex" />
          <ResizablePanel defaultSize={56} minSize={30} className="hidden min-w-0 lg:block">
            {canvas}
          </ResizablePanel>
        </ResizablePanelGroup>
      </div>

      <Dialog open={expanded} onOpenChange={setExpanded}>
        <DialogContent
          className="bottom-4 left-4 right-4 top-4 flex h-auto w-auto max-w-none translate-x-0 translate-y-0 flex-col gap-2 p-3 sm:max-w-none lg:bottom-6 lg:left-[17rem] lg:right-6 lg:top-6"
          overlayClassName="bg-black/25 supports-backdrop-filter:backdrop-blur-none"
        >
          <DialogTitle className="flex items-center gap-2 pr-8 text-sm font-medium text-on-surface">
            <GitBranch className="size-4 text-on-surface-variant" />
            {title}
            <Button
 size="sm"
              onClick={() => setExpanded(false)}
              className="ml-auto border border-outline-variant bg-surface-container-high text-on-surface hover:bg-surface-container-highest"
            >
              <Minimize2 />
              Minimise
            </Button>
          </DialogTitle>
          <div className="min-h-0 flex-1 overflow-hidden rounded-lg border border-outline-variant">
            {document ? (
              <FlowCanvas
                workflow={document}
                setupRequirementRefs={new Set()}
                missingRequirements={[]}
              />
            ) : null}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  )
}
