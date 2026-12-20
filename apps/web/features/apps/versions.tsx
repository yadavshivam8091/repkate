"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { History, RotateCcw, TriangleAlert } from "lucide-react"
import { toast } from "sonner"

import { EmptyState } from "@/components/ui/async-states"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import {
  listAppVersions,
  restoreAppVersion,
  type AppVersion,
} from "@/lib/api/apps"
import { useApps, useMe } from "@/lib/hooks/queries"
import { versionReason } from "@/features/apps/version-reason"
import { useConfirm } from "@/lib/hooks/use-confirm"
import { cn } from "@/lib/utils"

/**
 * What an app was made of, over time.
 *
 * A page rather than a popover: it is a reading surface with actions on it, and
 * a menu that closes when you look away is the wrong container for something
 * you compare rows in.
 *
 * Only SHAPE changes are here — a part added or removed, a section re-designed
 * after its workflow was published, the app switched on. Renaming it or moving
 * a part is audited on the row and is not a version, because nothing about what
 * the app does changed.
 */

export function AppVersions({ appId }: { appId: string }) {
  const queryClient = useQueryClient()
  const { confirm, dialog } = useConfirm()

  const apps = useApps()
  const app = apps.data?.find((row) => row.id === appId)
  const me = useMe()

  const { data, isLoading, isError } = useQuery({
    queryKey: ["apps", appId, "versions"],
    queryFn: () => listAppVersions(appId),
    staleTime: 15_000,
  })

  const restore = useMutation({
    mutationFn: (version: number) => restoreAppVersion(appId, version),
    onSuccess: async (result) => {
      await queryClient.invalidateQueries({ queryKey: ["apps"] })
      await queryClient.invalidateQueries({ queryKey: ["apps", appId] })
      // The honest half of the outcome: screens went back, automations did not.
      if (result.workflows_moved_on.length > 0) {
        toast.warning(
          `Restored. ${result.workflows_moved_on.join(", ")} ${
            result.workflows_moved_on.length === 1 ? "has" : "have"
          } been changed since — their steps were left as they are.`,
        )
      } else {
        toast.success(`Restored version ${result.version}`)
      }
    },
    onError: (error: Error) => toast.error(error.message || "Couldn't restore that version"),
  })

  const versions = data ?? []

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-5 px-6 py-8">
      {dialog}

      <div>
        <h1 className="truncate text-title-lg text-on-surface">{`${app?.name ?? "App"} · versions`}</h1>
        <p className="mt-1 text-body-sm text-on-surface-variant">
          Every time what this app is made of changed. Renaming it or moving a part is not a
          version — nothing it does changed.
        </p>
      </div>

      {isError ? (
        <p className="text-sm text-destructive">Couldn&apos;t load the history.</p>
      ) : isLoading ? (
        <p className="text-sm text-on-surface-variant">Loading…</p>
      ) : versions.length === 0 ? (
        <EmptyState
          boxed
          icon={History}
          title="Nothing recorded yet"
          hint="A version is written when a part is added or removed, when one is redesigned, and when the app is switched on."
        />
      ) : (
        <div className="card-raised divide-y divide-outline-variant/70 overflow-hidden rounded-xl border border-outline-variant bg-card">
          {versions.map((version) => (
            <VersionRow
              key={version.version}
              version={version}
              // The app's own version number, not "the newest row" — after a
              // restore those are the same, but the app is the authority.
              current={version.version === (app?.version ?? -1)}
              actor={
                version.created_by
                  ? version.created_by === me.data?.id
                    ? "you"
                    : "a teammate"
                  : "automatically"
              }
              busy={restore.isPending}
              onRestore={async () => {
                const ok = await confirm({
                  title: `Restore version ${version.version}?`,
                  description:
                    "This puts the parts, their names and their screens back the way they were. It does NOT rewind a workflow that has changed since — those are named afterwards.",
                  confirmLabel: "Restore",
                })
                if (ok) restore.mutate(version.version)
              }}
            />
          ))}
        </div>
      )}

      <p className="flex items-start gap-2 text-xs text-on-surface-variant">
        <TriangleAlert className="mt-0.5 size-3.5 shrink-0" />
        Restoring changes what the app SHOWS. A workflow is a running automation and may back
        other things, so rewinding one is a separate, deliberate act on the workflow itself.
      </p>
    </div>
  )
}

function VersionRow({
  version,
  current,
  actor,
  busy,
  onRestore,
}: {
  version: AppVersion
  current: boolean
  actor: string
  busy: boolean
  onRestore: () => void
}) {
  const manifest = version.manifest as {
    sections?: Array<{ name?: string }>
  }
  const parts = (manifest.sections ?? []).map((section) => section.name).filter(Boolean)

  return (
    <div className="flex flex-wrap items-start gap-3 px-4 py-3">
      <span
        className={cn(
          "mt-0.5 shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold tabular-nums",
          current
            ? "bg-primary text-primary-foreground"
            : "bg-surface-container text-on-surface-variant",
        )}
      >
        v{version.version}
      </span>

      <div className="min-w-0 flex-1">
        <p className="text-sm text-on-surface">
          {versionReason(version.reason)}
        </p>
        <p className="text-xs text-on-surface-variant">
          {new Date(version.created_at).toLocaleString(undefined, {
            month: "short",
            day: "numeric",
            hour: "2-digit",
            minute: "2-digit",
          })}{" "}
          · by {actor}
        </p>
        {parts.length > 0 ? (
          <p className="mt-1 line-clamp-2 text-xs text-on-surface-variant">
            {parts.length} {parts.length === 1 ? "part" : "parts"} · {parts.join(", ")}
          </p>
        ) : (
          <p className="mt-1 text-xs text-on-surface-variant">Nothing in it at this point.</p>
        )}
      </div>

      {current ? (
        <span className="shrink-0 self-center text-xs text-on-surface-variant">Current</span>
      ) : (
        <Button
 variant="outline"
          size="sm"
          className="shrink-0 self-center"
          onClick={onRestore}
          disabled={busy}>
          {busy ? <Spinner /> : <RotateCcw />}
          Restore
        </Button>
      )}
    </div>
  )
}
