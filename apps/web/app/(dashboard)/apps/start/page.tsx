import { NewAppScreen } from "@/features/apps/create-page"

/** The app front door — describe it, like `/workflows/new`. The 5-step wizard
 *  keeps `/apps/new` (draft resume links point there) and is reachable from
 *  this page's footnote. */
export default function StartAppPage() {
  return <NewAppScreen />
}
