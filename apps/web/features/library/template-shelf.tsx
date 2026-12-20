"use client"

import Link from "next/link"
import { Library } from "lucide-react"

import { CardSkeletons } from "@/components/ui/skeleton-card"
import { SectionHeader } from "@/components/ui/section-header"
import { WorkflowTemplateCard } from "@/features/library/workflow-card"
import { useStartWorkflow } from "@/features/workflow/use-start-workflow"
import { useTemplates } from "@/features/workflow/use-templates"

/**
 * A few things from the Library, on any page that wants to offer a starting
 * point — the dashboard's last band, the first-run screen.
 *
 * One component, and the Library's own card, because these surfaces had each
 * grown their own: a 104px tile here, a 108px button there, each with a
 * different icon treatment and a different subtitle, all showing the same rows
 * from the same endpoint. Side by side with the Library that read as three
 * products, and the fixes only ever landed on one of them.
 *
 * The Library is also the only name for the shelf now, so nothing here says
 * "templates" — the word describes what a row IS, not where you get it.
 */
export function TemplateShelf({
  title = "Start from Library",
  /** How many cards to show. Featured first — a promoted row is promoted
   *  everywhere, not only on the shelf it lives on. */
  count = 3,
}: {
  title?: string
  count?: number
}) {
  // Ask for more than we show: the sort is ours, so the featured ones have to be
  // in the page we fetched before we can put them first.
  const { data, isLoading } = useTemplates({ limit: Math.max(count * 2, 6) })
  const { startTemplate, busyTemplateId, previewTemplate } = useStartWorkflow()

  const items = [...(data?.items ?? [])]
    .sort((a, b) => Number(b.is_featured) - Number(a.is_featured))
    .slice(0, count)

  // Nothing to offer — drop the band rather than leave a heading over a hole.
  if (!isLoading && items.length === 0) return null

  return (
    <section className="flex flex-col gap-3">
      <SectionHeader
        icon={Library}
        title={title}
        action={
          <Link
            href="/library/workflows"
            className="text-xs font-medium text-on-surface-variant underline-offset-4 hover:text-on-surface hover:underline"
          >
            View all →
          </Link>
        }
      />

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {isLoading
          ? // The Library card's own height, so the band does not jump when the
            // real cards arrive.
            <CardSkeletons count={count} height="h-[236px]" />
          : items.map((template) => (
              <WorkflowTemplateCard
                key={template.id}
                template={template}
                busy={busyTemplateId === template.id}
                onPreview={previewTemplate}
                onUse={(chosen) => startTemplate({ id: chosen.id, name: chosen.name })}
              />
            ))}
      </div>
    </section>
  )
}
