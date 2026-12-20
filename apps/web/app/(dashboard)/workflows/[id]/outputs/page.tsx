"use client"

import { Suspense } from "react"
import { useParams } from "next/navigation"

import { WorkflowOutputsView } from "@/features/workflow/detail/outputs-page"

function Content() {
  const { id } = useParams<{ id: string }>()
  return <WorkflowOutputsView workflowId={id} />
}

export default function WorkflowOutputsPage() {
  return (
    <Suspense>
      <Content />
    </Suspense>
  )
}
