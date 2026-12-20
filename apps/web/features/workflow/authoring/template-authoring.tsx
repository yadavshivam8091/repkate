"use client"

import { useRouter } from "next/navigation"
import { useQuery } from "@tanstack/react-query"
import { ListChecks } from "lucide-react"

import { TemplateSetup } from "@/features/plan-card"
import { getTemplate } from "@/lib/api/templates"
import type { WorkflowJson } from "@/lib/sdk/contract/workflow-json"

import { AuthoringScreen } from "./authoring-screen"
import { useScratch } from "./scratch"

/**
 * Setting up a template — the form on the left, the workflow on the right.
 *
 * It used to be the form ALONE, centred on an empty page: you answered six
 * questions about a workflow you could not see, having just come from a page that
 * showed it. The canvas is the template's own document, so the thing you are
 * filling in is on screen while you fill it in.
 *
 * The form is `TemplateSetup` unchanged — the same card chat shows and the app
 * wizard shows. One field renderer, so a fix to how a field asks lands
 * everywhere; that is worth more than a bespoke pane per entry point.
 */
export function TemplateAuthoring({
  templateId,
  name,
  category,
  stepCount,
}: {
  templateId: string
  name: string
  category: string
  stepCount: number
}) {
  const router = useRouter()
  // Only the cursor is kept here — the answers are committed by the card itself.
  const { scratch, patch } = useScratch(`template:${templateId}`, "form")

  /** The template's document, for the canvas. Deterministic and immutable, so it
   *  is cached hard. */
  const detail = useQuery({
    queryKey: ["templates", templateId, "detail"],
    queryFn: () => getTemplate(templateId),
    staleTime: 5 * 60_000,
  })

  return (
    <AuthoringScreen
      title={name}
      subtitle={`${category} · ${stepCount} ${stepCount === 1 ? "step" : "steps"} · nothing saved yet`}
      back={{ href: `/templates/${templateId}`, label: name }}
      document={detail.data?.workflow_json as WorkflowJson | undefined}
      active={scratch.tab}
      onTabChange={(tab) => patch({ tab })}
      tabs={[
        {
          key: "form",
          label: "Form",
          icon: ListChecks,
          render: () => (
            <div className="p-4">
              <TemplateSetup
                templateId={templateId}
                name={name}
                approveLabel="Save and continue"
                showDecline={false}
                // Saved as a draft: it goes live from the workflow's own publish,
                // which is where connecting accounts is asked for.
                onSaved={(workflowId) => router.push(`/workflows/${workflowId}`)}
              />
            </div>
          ),
        },
      ]}
    />
  )
}
