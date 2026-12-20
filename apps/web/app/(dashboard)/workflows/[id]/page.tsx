"use client"

import { Suspense } from "react"
import { useParams } from "next/navigation"

import { WorkflowDetailView } from "@/features/workflow/detail"

function WorkflowDetailContent() {
  const { id } = useParams<{ id: string }>()
  return <WorkflowDetailView workflowId={id} />
}

export default function WorkflowDetailPage() {
  return (
    <Suspense>
      <WorkflowDetailContent />
    </Suspense>
  )
}
