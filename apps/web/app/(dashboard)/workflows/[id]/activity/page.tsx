"use client"

import { Suspense } from "react"
import { useParams } from "next/navigation"

import { WorkflowActivityView } from "@/features/workflow/detail/activity-page"

function Content() {
  const { id } = useParams<{ id: string }>()
  return <WorkflowActivityView workflowId={id} />
}

export default function WorkflowActivityPage() {
  return (
    <Suspense>
      <Content />
    </Suspense>
  )
}
