import { redirect } from "next/navigation"

/** Templates are the Library's Workflows shelf now. Redirected rather than
 *  removed: the dashboard row, the empty states and the composer all link here,
 *  and so do any bookmarks. */
export default function TemplatesRedirect() {
  redirect("/library/workflows")
}
