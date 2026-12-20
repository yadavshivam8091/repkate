"use client"

import { useState } from "react"
import { Plus } from "lucide-react"

import { Button } from "@/components/ui/button"
import { StartWorkflowDialog } from "@/features/workflow/start-workflow-dialog"

/**
 * Every "new workflow" entry point, so the four ways in are offered once from one
 * place — the same reason `CreateAppButton` exists.
 *
 * It replaces a dropdown that listed three destinations as text rows. A row of
 * words cannot say what "build your own" involves, which is why two of the four
 * options here carry a picture and all four carry a sentence.
 */
export function CreateWorkflowButton({
  label = "Create Workflow",
  variant,
  className,
}: {
  label?: string
  variant?: "default" | "outline"
  className?: string
}) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <Button variant={variant} className={className} onClick={() => setOpen(true)}>
        <Plus />
        {label}
      </Button>
      <StartWorkflowDialog open={open} onOpenChange={setOpen} />
    </>
  )
}
