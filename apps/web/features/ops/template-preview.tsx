"use client"

import { useState } from "react"
import Link from "next/link"
import { ChevronLeft } from "lucide-react"

import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { FlowCanvas } from "@/features/workflow/build-session/graph/FlowCanvas"
import { TemplateStatusBadge } from "@/features/ops/status-badge"
import { OpsTemplateEditor } from "@/features/ops/template-editor"
import { OpsTemplateConfigView } from "@/features/ops/template-config-view"
import { useOpsTemplate } from "@/features/ops/use-ops-templates"
import type { WorkflowJson } from "@/lib/sdk/contract/workflow-json"

/**
 * One template, two ways: the canvas a customer will see, and the words they
 * will read.
 *
 * Tabs rather than two routes — reading the graph and fixing a name happen in the
 * same sitting, and a round trip through a URL would throw away an unsaved edit.
 */
export function OpsTemplatePreview({ templateId }: { templateId: string }) {
  const { data: template, isLoading, error } = useOpsTemplate(templateId)
  const [view, setView] = useState<"canvas" | "config" | "words">("canvas")

  if (isLoading) {
    return <p className="p-8 text-sm text-muted-foreground">Loading…</p>
  }
  if (error || !template) {
    return <p className="p-8 text-sm text-destructive">Couldn&apos;t load this template.</p>
  }

  return (
    <div className="flex h-[calc(100vh-3rem)] flex-col">
      <div className="flex flex-wrap items-center gap-3 border-b border-border px-6 py-3">
        <Link
          href="/ops/templates"
          className="flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
        >
          <ChevronLeft className="size-4" />
          Templates
        </Link>
        <div className="h-4 w-px bg-border" />
        <span className="text-sm font-semibold">{template.name}</span>
        <TemplateStatusBadge status={template.status} />
        <span className="font-mono text-xs text-muted-foreground">{template.slug}</span>
        <Tabs
          value={view}
          onValueChange={(next) => setView(next as "canvas" | "config" | "words")}
          className="ml-auto"
        >
          <TabsList>
            <TabsTrigger value="canvas">Canvas</TabsTrigger>
            <TabsTrigger value="config">Configuration</TabsTrigger>
            <TabsTrigger value="words">Edit wording</TabsTrigger>
          </TabsList>
        </Tabs>
      </div>
      {/* The canvas sizes itself to the pane, the editor scrolls — so the scroll
          container belongs to the editor branch, not to both. */}
      {view === "canvas" ? (
        <div className="min-h-0 flex-1">
          <FlowCanvas
            workflow={template.workflow_json as WorkflowJson}
            setupRequirementRefs={new Set()}
            missingRequirements={[]}
          />
        </div>
      ) : (
        <div className="min-h-0 flex-1 overflow-y-auto">
          {view === "config" ? (
            <OpsTemplateConfigView template={template} />
          ) : (
            <OpsTemplateEditor template={template} />
          )}
        </div>
      )}
    </div>
  )
}
