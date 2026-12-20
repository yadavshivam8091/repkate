"use client"

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"

import { Spinner } from "@/components/ui/spinner"
import { PlanCardStack } from "@/features/plan-card"
import { getTemplateCard } from "@/lib/api/templates"
import { runWorkflowOperations, type WorkflowOperation } from "@/lib/api/workflow-operations"
import type { CardResponse, InteractionStatus } from "@/lib/sdk/contract/interactions"

/**
 * Setting up a template WITHOUT a chat session.
 *
 * The same card chat shows, because the plan is the same plan — a template's is
 * simply deterministic rather than a model's, so a plain GET serves it and there
 * is no paused call to resume. That is also why the button reads "Save as
 * draft": nothing was decided on the user's behalf, so there is nothing to
 * approve, only values to confirm.
 *
 * Used by the templates page and anywhere else a template becomes a workflow.
 * Each caller passes its own `onSaved` and its own button verb, because what
 * happens next differs — open the workflow, or move on to the next part.
 *
 * The app-creation wizard renders `PlanCardStack` directly instead: it collects
 * the same answers but must NOT save anything, since nothing exists until the
 * app is created. Same card, same labels-as-props, different terminal action.
 */
export function TemplateSetup({
  templateId,
  name,
  approveLabel = "Save as draft",
  showDecline = true,
  onSaved,
}: {
  templateId: string
  /** What to call the workflow. Defaults to the template's own name. */
  name?: string
  /** The primary button. The card's own default is "Approve & build", which is
   *  chat's verb — here nothing is approved, only confirmed, and elsewhere
   *  (the app wizard) nothing is even built yet. One component, the caller
   *  supplies the verb. */
  approveLabel?: string
  showDecline?: boolean
  /** Called with the new workflow id once it is saved as a draft. */
  onSaved: (workflowId: string) => void
}) {
  const [status, setStatus] = useState<InteractionStatus>("pending")
  const [error, setError] = useState<string | null>(null)

  const { data: card, isLoading, error: loadError } = useQuery({
    queryKey: ["templates", templateId, "card"],
    queryFn: () => getTemplateCard(templateId),
    // Deterministic: the same template always produces the same plan, so there
    // is nothing to refetch until the template itself changes.
    staleTime: Infinity,
  })

  const save = async (response: CardResponse) => {
    if (!response.approved) {
      setStatus("declined")
      return
    }
    setStatus("answered")
    setError(null)
    try {
      const result = await runWorkflowOperations({
        template_id: templateId,
        name,
        client_request_id: crypto.randomUUID(),
        operations: (response.operations ?? []) as WorkflowOperation[],
      })
      if (result.status !== "applied" || !result.workflow_id) {
        // Nothing was saved — put the card back so the values are not lost.
        setStatus("pending")
        setError(
          result.problems.map((problem) => problem.message).join("; ") ||
            "This couldn't be saved.",
        )
        return
      }
      onSaved(result.workflow_id)
    } catch {
      setStatus("pending")
      setError("This couldn't be saved.")
    }
  }

  if (isLoading) {
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <Spinner className="size-3.5" />
        Working out what this needs…
      </p>
    )
  }
  if (loadError || !card) {
    return <p className="text-sm text-destructive">Couldn&apos;t open this template.</p>
  }

  return (
    <div className="flex flex-col gap-2">
      <PlanCardStack
        // No `tool_call_id`: nothing is paused waiting on this answer. The card
        // uses it only to echo back, and an empty one is never matched against
        // a pending call.
        interaction={{ kind: "plan_approval", tool_call_id: "", ...card }}
        status={status}
        approveLabel={approveLabel}
        showDecline={showDecline}
        onRespond={save}
      />
      {error ? <p className="text-sm text-destructive">{error}</p> : null}
    </div>
  )
}
