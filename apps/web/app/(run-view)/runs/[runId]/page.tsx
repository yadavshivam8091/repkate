"use client"

import { Suspense } from "react"
import { useParams } from "next/navigation"
import { RunMonitorView } from "@/features/runs"

function RunDetailContent() {
  const { runId } = useParams<{ runId: string }>()
  return <RunMonitorView runId={runId} />
}

export default function RunDetailPage() {
  return (
    <Suspense>
      <RunDetailContent />
    </Suspense>
  )
}
