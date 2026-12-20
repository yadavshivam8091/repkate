import type * as React from "react"

/**
 * The heading of a page section: icon, title, and an optional action on the
 * right.
 *
 * Extracted from the integrations page, which is where this shape was set. It
 * lives here so other pages adopt the pattern rather than inventing a fourth
 * heading style — the app already had `.ui-panel-title`, bare `<h1>`s and
 * ad-hoc flex rows doing the same job differently.
 */
export function SectionHeader({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon: React.ElementType
  title: string
  /** One line under the title. Status or purpose — never a paragraph. */
  description?: string
  action?: React.ReactNode
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex min-w-0 items-center gap-2.5">
        <Icon className="size-5 shrink-0 text-on-surface" />
        <div className="min-w-0">
          <h2 className="truncate text-lg font-bold text-on-surface">{title}</h2>
          {description ? (
            <p className="truncate text-body-sm text-on-surface-variant">{description}</p>
          ) : null}
        </div>
      </div>
      {action}
    </div>
  )
}
