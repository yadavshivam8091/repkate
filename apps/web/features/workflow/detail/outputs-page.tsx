"use client"

/**
 * Workflow outputs — the files this workflow has produced.
 *
 * Keyed by FILE, grouped by month, each stamped with the run that made it.
 * Outputs are genuinely run-level, but "get me last month's GST sheet" is the
 * question people arrive with, so the file is the subject and the run is the
 * provenance rather than the other way round.
 *
 * Grouping by month also keeps two files from ONE run adjacent — a flat sort by
 * filename scatters them, which reads as unrelated artifacts.
 */

import { useMemo, useState } from "react"
import Link from "next/link"
import { useQueries } from "@tanstack/react-query"
import { Download, FileText, Search } from "lucide-react"

import { PageError, PageLoading } from "@/components/ui/async-states"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { getRun } from "@/lib/api/runs"
import { useWorkflow, useWorkflowRuns } from "@/lib/hooks/queries"
import { SearchField } from "@/components/ui/search-field"

/** Completed runs to open. Each costs one request — the run LIST carries no
 *  outputs — so this is the ceiling on the fan-out, not a page size. */
const RUN_DEPTH = 40

type OutputFile = {
  key: string
  name: string
  url: string | null
  size: number | null
  runId: string
  at: string
}

/** Outputs are free-form JSON, so every field is read defensively and falls
 *  back to something honest rather than rendering "undefined". */
function toFile(
  output: Record<string, unknown>,
  index: number,
  runId: string,
  at: string,
): OutputFile {
  const name =
    (typeof output.name === "string" && output.name) ||
    (typeof output.filename === "string" && output.filename) ||
    (typeof output.path === "string" && output.path.split("/").pop()) ||
    `Output ${index + 1}`
  return {
    key: `${runId}:${index}`,
    name,
    url: typeof output.url === "string" ? output.url : null,
    size: typeof output.size === "number" ? output.size : null,
    runId,
    at,
  }
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function WorkflowOutputsView({ workflowId }: { workflowId: string }) {
  const [query, setQuery] = useState("")

  const workflowQuery = useWorkflow(workflowId)
  const runsQuery = useWorkflowRuns(workflowId, { limit: 100 })

  const completed = useMemo(
    () =>
      (runsQuery.data?.items ?? [])
        .filter((run) => run.status === "completed")
        .slice(0, RUN_DEPTH),
    [runsQuery.data],
  )

  const details = useQueries({
    queries: completed.map((run) => ({
      queryKey: ["run-outputs", run.id],
      queryFn: () => getRun(run.id),
      staleTime: 5 * 60_000,
    })),
  })

  const files = useMemo(() => {
    const rows = details.flatMap((detail, index) => {
      const run = completed[index]
      if (!run) return []
      return (detail.data?.outputs_json ?? []).map((output, position) =>
        toFile(output, position, run.id, run.ended_at ?? run.created_at),
      )
    })
    const needle = query.trim().toLowerCase()
    return rows
      .filter((file) => needle === "" || file.name.toLowerCase().includes(needle))
      .sort((a, b) => b.at.localeCompare(a.at))
  }, [details, completed, query])

  const months = useMemo(() => {
    const groups: Array<{ label: string; rows: OutputFile[] }> = []
    for (const file of files) {
      const label = new Date(file.at).toLocaleDateString(undefined, {
        month: "long",
        year: "numeric",
      })
      const last = groups[groups.length - 1]
      if (last && last.label === label) last.rows.push(file)
      else groups.push({ label, rows: [file] })
    }
    return groups
  }, [files])

  const loading = runsQuery.isLoading || details.some((detail) => detail.isLoading)
  const downloadable = files.filter((file) => file.url)

  if (workflowQuery.isLoading) return <PageLoading />
  if (workflowQuery.isError || !workflowQuery.data) {
    return (
      <PageError
        message="Could not load this workflow."
        backHref="/workflows"
        backLabel="Back to workflows"
      />
    )
  }

  return (
    <div className="flex w-full flex-col gap-4 px-4 py-5 md:px-8">
      <div>
        <h1 className="truncate text-title-lg text-on-surface">
          {workflowQuery.data.name} · Outputs
        </h1>
        <p className="mt-1 text-body-sm text-on-surface-variant">
          Files this workflow has produced.
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <SearchField
          value={query}
          onChange={setQuery}
          placeholder="Search files…"
          className="min-w-52 flex-1 sm:max-w-80 sm:flex-none"
          inputClassName="h-8 bg-card"
        />
        {/* Only offered when something is actually downloadable — outputs may
            carry no URL at all, and a button that downloads nothing is worse
            than no button. Opens each in turn; there is no archive endpoint. */}
        {downloadable.length > 0 ? (
          <Button
 variant="outline"
            size="sm"
            className="ml-auto h-8 bg-card"
            onClick={() => downloadable.forEach((file) => window.open(file.url as string, "_blank"))}
          >
            <Download />
            Download all ({downloadable.length})
          </Button>
        ) : null}
      </div>

      <section className="card-raised overflow-hidden rounded-xl border border-outline-variant bg-card">
        {loading ? (
          <p className="px-4 py-10 text-center text-sm text-on-surface-variant">
            Loading outputs…
          </p>
        ) : months.length === 0 ? (
          <p className="px-4 py-10 text-center text-sm text-on-surface-variant">
            {query
              ? "No files match that search."
              : "No outputs yet — they appear here once a run completes."}
          </p>
        ) : (
          months.map((month) => (
            <div key={month.label}>
              <div className="flex items-center justify-between border-b border-outline-variant/50 bg-surface-container/40 px-4 py-1.5">
                <span className="ui-label">{month.label}</span>
                <span className="ui-label">
                  {month.rows.length} {month.rows.length === 1 ? "file" : "files"}
                </span>
              </div>
              <ul className="divide-y divide-outline-variant/50">
                {month.rows.map((file) => (
                  <li key={file.key} className="flex items-center gap-3 px-4 py-2.5">
                    <FileText className="size-4 shrink-0 text-on-surface-variant" />
                    <span className="min-w-0 flex-1 truncate text-sm text-on-surface">
                      {file.name}
                    </span>
                    {file.size !== null ? (
                      <span className="shrink-0 text-xs tabular-nums text-on-surface-variant">
                        {formatSize(file.size)}
                      </span>
                    ) : null}
                    <span className="shrink-0 text-xs text-on-surface-variant">
                      {new Date(file.at).toLocaleString(undefined, {
                        day: "numeric",
                        month: "short",
                        hour: "2-digit",
                        minute: "2-digit",
                      })}
                    </span>
                    <Link
                      href={`/runs/${file.runId}`}
                      className="shrink-0 text-xs text-on-surface-variant hover:text-on-surface hover:underline"
                    >
                      run
                    </Link>
                    {file.url ? (
                      <a
                        href={file.url}
                        className="shrink-0 rounded-md p-1 text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface"
                        aria-label={`Download ${file.name}`}
                      >
                        <Download className="size-3.5" />
                      </a>
                    ) : null}
                  </li>
                ))}
              </ul>
            </div>
          ))
        )}
        <p className="border-t border-outline-variant/70 px-4 py-2.5 text-xs text-on-surface-variant">
          From the last {RUN_DEPTH} completed runs
        </p>
      </section>
    </div>
  )
}
