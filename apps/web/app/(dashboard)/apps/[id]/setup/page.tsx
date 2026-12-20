"use client"

import { useParams } from "next/navigation"

import { AppPage } from "@/features/apps/app-page"

/** An app's own page: what it is made of, what it still needs, and what it used
 *  to look like. The route keeps its `/setup` name for the links that already
 *  point at it. */
export default function AppOwnPage() {
  const params = useParams<{ id: string }>()
  return <AppPage appId={params.id} />
}
