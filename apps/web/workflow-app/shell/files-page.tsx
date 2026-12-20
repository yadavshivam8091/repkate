import { FileBox } from "lucide-react"

import { Card, CardContent } from "@/components/ui/card"
import type { AppView } from "@/workflow-app/server/api"

/**
 * What this app produced, grouped by month and named by the section that made
 * it — because a person looks for "the August bill list", never for "the file
 * run_0041 produced". The run stays reachable from the row.
 *
 * It renders empty, and that is not a bug: `AppRecord` carries a file slot and
 * NOTHING writes to it. There is no artifact upload in the engine and none in
 * the API, so this page has a shape and no data. It is here rather than absent
 * so the rail is complete and the empty state says what will fill it — a blank
 * page a person cannot explain is worse than one that explains itself.
 */
export function FilesPage({ view }: { view: AppView }) {
  const sections = view.sections.filter((section) => section.is_live)

  return (
    <main className="flex w-full flex-col gap-5 px-6 py-8 md:px-10">
      <Card className="border-outline-variant transition-shadow duration-150">
        <CardContent className="flex flex-col items-center gap-3 py-12 text-center">
          <span className="grid size-10 place-items-center rounded-xl bg-surface-container text-on-surface-variant">
            <FileBox className="size-5" />
          </span>
          <p className="text-sm font-medium">Nothing here yet</p>
          <p className="max-w-sm text-sm text-on-surface-variant">
            When a section produces a file — a spreadsheet, an advice note, a
            report — it will be kept here, newest first.
          </p>
          {sections.length > 0 ? (
            <p className="text-xs text-on-surface-variant">
              Watching {sections.length} section{sections.length === 1 ? "" : "s"}
            </p>
          ) : null}
        </CardContent>
      </Card>
    </main>
  )
}
