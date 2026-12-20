"use client"

import { useParams } from "next/navigation"
import { useQuery } from "@tanstack/react-query"

import { InstallApp } from "@/features/apps/install-app"
import { listGallery } from "@/lib/api/apps"

/** Adding a gallery app: its setup cards, then the copy. */
export default function InstallAppRoute() {
  const params = useParams<{ id: string }>()
  const { data } = useQuery({
    queryKey: ["apps", "gallery"],
    queryFn: listGallery,
    staleTime: 30_000,
  })
  const item = data?.find((app) => app.id === params.id)
  return <InstallApp appId={params.id} appName={item?.name ?? "this app"} />
}
