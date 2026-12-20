"use client"

import Link from "next/link"
import { useParams, useRouter, useSearchParams } from "next/navigation"
import { useQuery } from "@tanstack/react-query"
import { ArrowLeft } from "lucide-react"

import { getTemplatePreview } from "@/lib/api/templates"
import { TemplateAuthoring } from "@/features/workflow/authoring/template-authoring"
import { TemplatePreviewPage } from "@/features/workflow/template-preview"
import { Skeleton } from "@/components/ui/skeleton"

/**
 * Setting a template up happens HERE, not in a chat session.
 *
 * A template's plan is deterministic — nothing is decided on the user's behalf
 * — so there is no conversation to have. The card is the same one chat shows;
 * only the way in differs. Starting from chat still works, and still routes
 * through the chat turn.
 */
export default function TemplatePreviewRoute() {
  const params = useParams<{ id: string }>()
  const router = useRouter()
  const id = params.id
  /**
   * Setting up lives in the URL, not in component state.
   *
   * It was `useState`, which meant the two halves of this route shared one
   * address: the back button left the page entirely instead of returning to the
   * listing, and a half-finished setup could not be linked, reloaded or reopened
   * in another tab.
   */
  const searchParams = useSearchParams()
  const setup = searchParams.get("setup") === "1"

  const previewQuery = useQuery({
    queryKey: ["template-preview", id],
    queryFn: () => getTemplatePreview(id),
    enabled: Boolean(id),
  })

  if (previewQuery.isLoading) return <PreviewSkeleton />

  const preview = previewQuery.data
  if (!preview) return <NotFound />

  if (setup) {
    // The authoring surface, not a bare form: the workflow is on the right while
    // you answer for it.
    return (
      <TemplateAuthoring
        templateId={preview.id}
        name={preview.name}
        category={preview.category}
        stepCount={preview.step_count}
      />
    )
  }

  return (
    <TemplatePreviewPage
      preview={preview}
      busy={false}
      onSetup={() => router.push(`/templates/${id}?setup=1`)}
    />
  )
}

function PreviewSkeleton() {
  return (
    <div className="mx-auto w-full max-w-[90vw] px-6 py-10">
      <Skeleton className="mb-6 size-12 rounded-xl" />
      <Skeleton className="mb-4 h-9 w-2/3" />
      <Skeleton className="mb-8 h-16 w-full" />
      <div className="flex gap-4">
        <Skeleton className="h-11 w-48" />
        <Skeleton className="h-11 w-32" />
      </div>
    </div>
  )
}

function NotFound() {
  return (
    <div className="mx-auto flex w-full max-w-[90vw] flex-col items-start gap-4 px-6 py-16">
      <p className="text-on-surface-variant">This template preview isn&apos;t available.</p>
      <Link href="/library/workflows" className="flex items-center gap-1 text-sm font-medium text-primary">
        <ArrowLeft className="size-4" />
        Back to Templates
      </Link>
    </div>
  )
}
