"use client"

import { useParams } from "next/navigation"

import { AppVersions } from "@/features/apps/versions"

/** What an app was made of, over time — a page rather than a popover, because
 *  it is read and compared, and it carries restore actions. */
export default function AppVersionsPage() {
  const params = useParams<{ id: string }>()
  return <AppVersions appId={params.id} />
}
