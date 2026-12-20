import type * as React from "react"

/**
 * A PAGE's heading: its name, one line about it, and an optional action.
 *
 * One component because the size had drifted five ways — `/apps`, `/workflows`
 * and the dashboard used `text-headline-lg`, the library used `text-lg
 * font-bold`, `/runs` used `text-3xl font-bold tracking-tight` and the
 * connectors page `text-2xl font-semibold`. All five are the same thing: the
 * name of the page you are on. Reading it at four sizes made the app feel like
 * four apps.
 *
 * Distinct from `SectionHeader`, which is an `<h2>` for a block WITHIN a page.
 * The distinction is the point: a page has exactly one of these.
 */
export function PageHeading({
  icon: Icon,
  title,
  description,
  action,
}: {
  /** Optional — used where the page's subject has a glyph of its own, like the
   *  library's shelves. */
  icon?: React.ElementType
  title: React.ReactNode
  /** One line. `ReactNode`, because several pages fold live counts into it. */
  description?: React.ReactNode
  action?: React.ReactNode
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <h1 className="flex items-center gap-2 text-headline-lg text-on-surface">
          {Icon ? <Icon className="size-5 shrink-0 text-on-surface-variant" /> : null}
          {title}
        </h1>
        {description ? (
          <p className="max-w-2xl text-body-base text-on-surface-variant">{description}</p>
        ) : null}
      </div>
      {action}
    </div>
  )
}
