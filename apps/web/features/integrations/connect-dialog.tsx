"use client"

import { useEffect, useState } from "react"
import { AlertCircle, ExternalLink, Loader2, MonitorSmartphone } from "lucide-react"
import { toast } from "sonner"
import { useQuery, useQueryClient } from "@tanstack/react-query"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { PageError, PageLoading, QueryState } from "@/components/ui/async-states"
import { ApiError } from "@/lib/api/client"
import { createConnectSession } from "@/lib/api/connect"
import {
  beginConnection,
  completeConnection,
  getConnectionConfig,
  type ConnectionStatus,
} from "@/lib/sdk"
import { connectionOutcome } from "@/lib/status"

export type ConnectTarget = {
  connector: string
  name: string
}

function oauthState(authorizeUrl: string, returnedState: string | null) {
  return returnedState ?? new URL(authorizeUrl).searchParams.get("state")
}

export function ConnectDialog({
  open,
  target,
  accountId,
  onClose,
  onStatus,
}: {
  open: boolean
  target: ConnectTarget | null
  accountId: string | undefined
  onClose: () => void
  onStatus: (status: ConnectionStatus) => void
}) {
  const queryClient = useQueryClient()
  const configQuery = useQuery({
    queryKey: ["connection-config", accountId, target?.connector],
    queryFn: () => getConnectionConfig(accountId!, target!.connector),
    enabled: open && Boolean(accountId && target),
    staleTime: 60_000,
  })
  const [fields, setFields] = useState<Record<string, string>>({})
  const [submitting, setSubmitting] = useState(false)
  const [invalidReason, setInvalidReason] = useState<string | null>(null)
  const [browserSessionStarted, setBrowserSessionStarted] = useState(false)

  useEffect(() => {
    setFields({})
    setInvalidReason(null)
    setBrowserSessionStarted(false)
  }, [target?.connector, open])

  function close() {
    if (!submitting) onClose()
  }

  async function completeFields() {
    if (!target || !accountId || submitting) return
    setSubmitting(true)
    setInvalidReason(null)
    try {
      const status = await completeConnection(accountId, target.connector, { fields })
      onStatus(status)
      await queryClient.invalidateQueries({ queryKey: ["integrations"] })
      const outcome = connectionOutcome(status, target.name)
      toast[outcome.tone](outcome.message)
      onClose()
    } catch (error) {
      setInvalidReason(
        error instanceof ApiError && error.status === 422
          ? error.message
          : "Could not connect this account. Please try again.",
      )
    } finally {
      setSubmitting(false)
    }
  }

  async function beginOAuth() {
    if (!target || !accountId || submitting) return
    setSubmitting(true)
    try {
      const begun = await beginConnection(accountId, target.connector)
      if (!begun.authorizeUrl) throw new Error("No authorization URL was returned")
      const state = oauthState(begun.authorizeUrl, begun.state)
      if (state) {
        sessionStorage.setItem(`repkate.oauth-connector:${state}`, target.connector)
        sessionStorage.setItem(`repkate.oauth-provider:${state}`, target.name)
      }
      window.location.assign(begun.authorizeUrl)
    } catch {
      toast.error("Could not start the authorization flow. Please try again.")
      setSubmitting(false)
    }
  }

  async function startBrowserSession() {
    if (!target || submitting) return
    setSubmitting(true)
    try {
      await createConnectSession(target.name, target.name)
      setBrowserSessionStarted(true)
    } catch {
      toast.error("Could not start the browser session. Please try again.")
    } finally {
      setSubmitting(false)
    }
  }

  if (!target) return null

  return (
    <Dialog open={open} onOpenChange={(nextOpen) => { if (!nextOpen) close() }}>
      <DialogContent className="overflow-hidden sm:max-w-md">
        <QueryState
          isLoading={configQuery.isLoading || !accountId}
          isError={configQuery.isError}
          data={configQuery.data}
          loading={<PageLoading className="min-h-48" />}
          error={<PageError message="Could not load this connector's connection settings." onRetry={() => void configQuery.refetch()} className="min-h-48" />}
        >
          {(config) => {
            if (config.kind === "guided_login") {
              return (
                <GuidedLoginContent
                  name={target.name}
                  started={browserSessionStarted}
                  submitting={submitting}
                  onClose={close}
                  onStart={() => void startBrowserSession()}
                />
              )
            }

            if (config.kind === "oauth2") {
              return <OAuthContent name={target.name} submitting={submitting} onClose={close} onBegin={() => void beginOAuth()} />
            }

            return (
              <form className="min-w-0" onSubmit={(event) => { event.preventDefault(); void completeFields() }}>
                <DialogHeader>
                  <DialogTitle>Connect to {target.name}</DialogTitle>
                  <DialogDescription>
                    Enter the credentials requested by {target.name}. They are verified before anything is stored.
                  </DialogDescription>
                </DialogHeader>
                <div className="flex flex-col gap-4 py-4">
                  {config.fields.map((field) => (
                    <div key={field.name} className="flex flex-col gap-1.5">
                      <Label htmlFor={`connection-field-${field.name}`}>{field.label || field.name}</Label>
                      <Input
                        id={`connection-field-${field.name}`}
                        type={field.secret ? "password" : "text"}
                        value={fields[field.name] ?? ""}
                        onChange={(event) => setFields((current) => ({ ...current, [field.name]: event.target.value }))}
                        autoComplete={field.secret ? "new-password" : "off"}
                        required={field.required ?? false}
                      />
                    </div>
                  ))}
                  {invalidReason ? (
                    <div className="flex items-start gap-2 rounded-lg border border-destructive/25 bg-destructive/5 px-3 py-2.5 text-sm text-destructive">
                      <AlertCircle className="mt-0.5 size-4 shrink-0" />
                      <p className="min-w-0 flex-1 break-words">{invalidReason}</p>
                    </div>
                  ) : null}
                </div>
                <DialogFooter>
                  <Button type="button" variant="outline" onClick={close} disabled={submitting}>Cancel</Button>
                  <Button type="submit" disabled={submitting}>
                    {submitting ? <Loader2 className="animate-spin" /> : null}
                    Connect
                  </Button>
                </DialogFooter>
              </form>
            )
          }}
        </QueryState>
      </DialogContent>
    </Dialog>
  )
}

function OAuthContent({ name, submitting, onClose, onBegin }: { name: string; submitting: boolean; onClose: () => void; onBegin: () => void }) {
  return (
    <>
      <DialogHeader>
        <DialogTitle>Connect to {name}</DialogTitle>
        <DialogDescription>Authorize RepKate from {name}&apos;s secure sign-in page.</DialogDescription>
      </DialogHeader>
      <div className="rounded-lg border border-outline-variant bg-surface-container-high px-3 py-2.5 text-sm text-on-surface-variant">
        You&apos;ll return here once authorization is complete.
      </div>
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onClose} disabled={submitting}>Cancel</Button>
        <Button onClick={onBegin} disabled={submitting}>
          {submitting ? <Loader2 className="animate-spin" /> : <ExternalLink />}
          Connect with {name}
        </Button>
      </DialogFooter>
    </>
  )
}

function GuidedLoginContent({ name, started, submitting, onClose, onStart }: { name: string; started: boolean; submitting: boolean; onClose: () => void; onStart: () => void }) {
  return (
    <>
      <DialogHeader>
        <DialogTitle>Connect to {name}</DialogTitle>
        <DialogDescription>This portal requires a browser session instead of saved credentials.</DialogDescription>
      </DialogHeader>
      <div className="flex items-start gap-3 rounded-lg border border-outline-variant bg-surface-container-high px-3 py-3 text-sm text-on-surface-variant">
        <MonitorSmartphone className="mt-0.5 size-4 shrink-0 text-primary" />
        {started ? "Your browser session is ready for the runtime to pick up." : "Start a secure browser session and complete the provider login there."}
      </div>
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onClose} disabled={submitting}>{started ? "Done" : "Cancel"}</Button>
        {!started ? <Button onClick={onStart} disabled={submitting}>{submitting ? <Loader2 className="animate-spin" /> : <MonitorSmartphone />} Start browser session</Button> : null}
      </DialogFooter>
    </>
  )
}
