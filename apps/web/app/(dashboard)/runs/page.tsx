"use client"

import { Suspense } from "react"

import { RunsFeedView } from "@/features/runs/list"

export default function RunsPage() {
  return (
    <Suspense>
      <RunsFeedView />
    </Suspense>
  )
}
