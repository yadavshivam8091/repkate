import { redirect } from "next/navigation"

/**
 * `/` is the dashboard.
 *
 * It used to render the create-a-workflow screen, so opening the app with no
 * path put you on a blank composer instead of on your own account — a create
 * form is where you go on purpose, not where you land.
 *
 * A redirect rather than rendering `AnalyticsDashboard` here as well: two URLs
 * rendering the same page means the sidebar cannot tell which one is active, and
 * breadcrumbs would have to special-case one of them. The create screen moved to
 * `/workflows/new`.
 */
export default function HomePage() {
  redirect("/dashboard")
}
