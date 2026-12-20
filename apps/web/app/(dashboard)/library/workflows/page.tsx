"use client"

import { BuildYourOwnButton, Library, useWorkflowShelfCategories } from "@/features/library"
import { TemplatesGrid } from "@/features/workflow/create/templates"
import { useStartWorkflow } from "@/features/workflow/use-start-workflow"

/** Workflow templates — the shelf that was `/templates`. The grid keeps its
 *  progressive reveal; search and category come from the Library's toolbar via
 *  the URL, so this shelf and the apps shelf filter identically. */
export default function LibraryWorkflowsPage() {
  const { startTemplate, previewTemplate, busyTemplateId } = useStartWorkflow()
  const categories = useWorkflowShelfCategories()
  return (
    <Library
      tab="workflows"
      searchPlaceholder="Search workflows…"
      categories={categories}
      action={<BuildYourOwnButton />}
    >
      <TemplatesGrid
        busyTemplateId={busyTemplateId}
        onUse={startTemplate}
        onPreview={previewTemplate}
      />
    </Library>
  )
}
