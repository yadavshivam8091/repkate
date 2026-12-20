"use client"

import { useState } from "react"
import { useQueryClient } from "@tanstack/react-query"
import { AlertCircle, Check, Clock, KeyRound, Plug, X } from "lucide-react"
import { toast } from "sonner"

import { QueryState } from "@/components/ui/async-states"
import { Button } from "@/components/ui/button"
import { respondToInboxItem, type InboxItem } from "@/lib/api/apps"
import { useAppInbox } from "@/lib/hooks/queries"
import { relativeTime } from "@/lib/format"
import { cn } from "@/lib/utils"

/** What the app has stopped and is waiting on a person for.
 *
 *  The backend has had `/inbox` and `/inbox/{id}/respond` for a while with no
 *  screen in front of them, which made "asks you first" a promise nothing could
 *  keep: a run parked for approval and the only way to know was that nothing
 *  happened. Everything here is waiting — nothing in this list has been sent.
 */
export function InboxPanel({ appId }: { appId: string }) {
  const query = useAppInbox(appId)

  return (
    <QueryState
      isLoading={query.isLoading}
      isError={query.isError}
      data={query.data}
      empty={
        <p className="px-1 py-6 text-center text-sm text-on-surface-variant">
          Nothing waiting on you.
        </p>
      }
    >
      {(items) => (
        <ul className="flex flex-col gap-2">
          {items.map((item) => (
            <li key={item.id}>
              <InboxRow appId={appId} item={item} />
            </li>
          ))}
        </ul>
      )}
    </QueryState>
  )
}

/** How many things are waiting, for a tab badge. Returns 0 while loading — a
 *  count that flickers in is worse than one that arrives. */
export function useInboxCount(appId: string | null): number {
  const { data } = useAppInbox(appId)
  return data?.length ?? 0
}

const KIND_META: Record<
  InboxItem["kind"],
  { icon: typeof Check; label: string; approve?: string; decline?: string }
> = {
  approval: { icon: Check, label: "Needs your approval", approve: "Approve", decline: "Don't send" },
  sign_in: { icon: KeyRound, label: "Needs you to sign in" },
  code: { icon: KeyRound, label: "Needs a code" },
  connect: { icon: Plug, label: "Needs an account connected" },
  input: { icon: AlertCircle, label: "Needs a value" },
}

function InboxRow({ appId, item }: { appId: string; item: InboxItem }) {
  const queryClient = useQueryClient()
  const [busy, setBusy] = useState<"approve" | "decline" | null>(null)
  const meta = KIND_META[item.kind] ?? KIND_META.input
  const Icon = meta.icon

  async function respond(decision: "approve" | "decline") {
    setBusy(decision)
    try {
      // `{ approved: boolean }` is the runtime gate's own answer schema — the
      // same shape `run-gate-card` sends. The engine does not define an
      // approval payload centrally ("the engine does not distinguish approval
      // from input — the payload does"), so matching the one proven caller is
      // the only way to be right rather than plausible.
      await respondToInboxItem(appId, item.id, { approved: decision === "approve" })
      // The list is the source of truth for the badge too, so one invalidate
      // updates both.
      await queryClient.invalidateQueries({ queryKey: ["apps", appId, "inbox"] })
      toast.success(decision === "approve" ? "Approved" : "Not sent")
    } catch {
      toast.error("That didn't go through. Try again.")
    } finally {
      setBusy(null)
    }
  }

  const expiring = item.expires_at ? new Date(item.expires_at) : null
  const canDecide = item.kind === "approval"

  return (
    <div className="rounded-lg border border-outline-variant bg-card px-3 py-2.5">
      <div className="flex items-center gap-2">
        <Icon className="size-3.5 shrink-0 text-on-surface-variant" />
        <span className="ui-label text-xs">{meta.label}</span>
        {item.section_name ? (
          <span className="truncate text-xs text-on-surface-variant">· {item.section_name}</span>
        ) : null}
        {expiring ? (
          <span
            className={cn(
              "ml-auto flex shrink-0 items-center gap-1 text-xs",
              "text-on-surface-variant",
            )}
          >
            <Clock className="size-3" />
            {relativeTime(expiring.toISOString())}
          </span>
        ) : null}
      </div>

      <p className="mt-1 text-sm font-medium">{item.title}</p>
      {item.detail ? (
        <p className="mt-0.5 whitespace-pre-wrap text-sm text-on-surface-variant">{item.detail}</p>
      ) : null}

      {canDecide ? (
        <div className="mt-2.5 flex gap-2">
          <Button size="sm" onClick={() => respond("approve")} disabled={busy !== null}>
            {busy === "approve" ? "Sending…" : (meta.approve ?? "Approve")}
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => respond("decline")}
            disabled={busy !== null}
          >
            <X className="mr-1 size-3.5" />
            {meta.decline ?? "Decline"}
          </Button>
        </div>
      ) : (
        // Sign-in, codes and connections are answered where they live — an
        // approve button here would claim a power this screen does not have.
        <p className="mt-2 text-xs text-on-surface-variant">
          Open the part to finish this.
        </p>
      )}
    </div>
  )
}
