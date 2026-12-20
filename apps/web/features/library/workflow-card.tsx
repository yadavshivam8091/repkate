"use client"

import type { TemplateListItemOut } from "@/lib/api/templates"
import { LibraryCard } from "@/features/library/library-card"
import { categoryMeta } from "@/lib/app-categories"

/**
 * One workflow template, on the library's card.
 *
 * The same layout an app gets, because the questions are the same in the same
 * order. What differs is only the data behind each slot: an app lists its parts
 * and how many teams run it; a template lists its first steps and how long it
 * takes to set up.
 *
 * The category's icon rides in the tile on its own tone — the tile is where
 * identity lives on every other card in the product (an app's glyph), so a
 * template gets the same treatment rather than the 160px colour band it used to
 * carry.
 */
export function WorkflowTemplateCard({
  template,
  busy,
  onPreview,
  onUse,
}: {
  template: TemplateListItemOut
  busy?: boolean
  onPreview: (template: TemplateListItemOut) => void
  onUse: (template: TemplateListItemOut) => void
}) {
  const meta = categoryMeta(template.category)
  const Icon = meta.icon

  return (
    <LibraryCard
      // The SAME tile an app gets from `AppGlyph`: size-9, rounded-xl, a solid
      // tone with a white glyph. Templates used to carry a pale tint with a
      // coloured glyph, so the two shelves' cards read as two products.
      tile={
        <span
          className={`flex size-9 shrink-0 items-center justify-center rounded-xl ${meta.solid}`}
        >
          <Icon className="size-4.5" />
        </span>
      }
      name={template.name}
      meta={[
        template.category,
        template.step_count > 0
          ? `${template.step_count} ${template.step_count === 1 ? "step" : "steps"}`
          : null,
      ]
        .filter(Boolean)
        .join(" · ")}
      description={template.description ?? `Runs ${template.step_count} steps end to end.`}
      // What it actually does, step by step — the same slot an app fills with
      // its parts. Real step names, from the list payload.
      bullets={template.step_labels}
      providers={template.required_connectors}
      featured={template.is_featured}
      footnote={
        template.estimated_time ? `About ${template.estimated_time} to set up` : "Ready to use"
      }
      onOpen={() => onPreview(template)}
      secondary={{ label: "Preview", onClick: () => onPreview(template) }}
      primary={{ label: busy ? "Starting…" : "Use", onClick: () => onUse(template) }}
      busy={busy}
    />
  )
}
