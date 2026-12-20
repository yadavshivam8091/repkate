"use client"

import { useState } from "react"
import { Loader2, RefreshCw, Trash2 } from "lucide-react"
import { toast } from "sonner"
import { useQueryClient } from "@tanstack/react-query"

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { StatusChip } from "@/components/ui/status-chip"
import { ConnectorIcon } from "@/components/ui/connector-icon"
import { CONNECTION_STATUS_META, connectionOutcome, type ConnectionCardStatusKey } from "@/lib/status"
import {
  getConnectionUsage,
  revokeConnection,
  validateConnection,
  type ConnectionStatus,
  type ConnectionUsageWorkflow,
} from "@/lib/sdk"

export type ManagedConnector = {
  connector: string
  name: string
  status: ConnectionCardStatusKey
}

export function ManageConnectionDialog({
  open,
  connector,
  accountId,
  onClose,
  onReconnect,
  onStatus,
}: {
  open: boolean
  connector: ManagedConnector | null
  accountId: string | undefined
  onClose: () => void
  onReconnect: () => void
  onStatus: (status: ConnectionStatus) => void
}) {
  const queryClient = useQueryClient()
  const [testing, setTesting] = useState(false)
  const [removing, setRemoving] = useState(false)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [checkingUsage, setCheckingUsage] = useState(false)
  const [affected, setAffected] = useState<ConnectionUsageWorkflow[]>([])

  if (!connector) return null
  const { connector: connectorKey, name: connectorName } = connector

  /** Fetch the impact list first, then open the confirm dialog showing which
   *  workflows will stop working. Nothing is deleted until the user confirms. */
  async function openDisconnectConfirm() {
    if (!accountId || checkingUsage) return
    setCheckingUsage(true)
    try {
      const usage = await getConnectionUsage(accountId, connectorKey)
      setAffected(usage.workflows)
    } catch {
      // Usage lookup is best-effort; if it fails, still let the user disconnect
      // (the backend force-delete is the source of truth). Show an empty list.
      setAffected([])
    } finally {
      setCheckingUsage(false)
      setConfirmOpen(true)
    }
  }

  async function testConnection() {
    if (!accountId || testing) return
    setTesting(true)
    try {
      const status = await validateConnection(accountId, connectorKey)
      onStatus(status)
      await queryClient.invalidateQueries({ queryKey: ["integrations"] })
      const outcome = connectionOutcome(status, connectorName)
      toast[outcome.tone](outcome.message)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not test the connection.")
    } finally {
      setTesting(false)
    }
  }

  async function disconnect() {
    if (!accountId || removing) return
    setRemoving(true)
    try {
      // The user has now seen the impact list (if any) and confirmed → force
      // delete only the credential. The affected workflows are NOT modified.
      const status = await revokeConnection(accountId, connectorKey, true)
      onStatus(status)
      await queryClient.invalidateQueries({ queryKey: ["integrations"] })
      toast.success(`${connectorName} disconnected`)
      setConfirmOpen(false)
      onClose()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not disconnect this connector.")
    } finally {
      setRemoving(false)
    }
  }

  return (
    <>
      <Dialog open={open} onOpenChange={(nextOpen) => { if (!nextOpen) onClose() }}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <div className="flex items-center gap-3">
              <ConnectorIcon connector={connector.connector} size={32} />
              <div className="min-w-0 flex-1">
                <DialogTitle className="truncate">{connector.name}</DialogTitle>
                <div className="mt-1">
                  <StatusChip meta={CONNECTION_STATUS_META[connector.status]} />
                </div>
              </div>
            </div>
            <DialogDescription className="sr-only">
              Test, reconnect, or disconnect {connector.name}.
            </DialogDescription>
          </DialogHeader>
          <div className="flex flex-col gap-0.5 py-1">
            <button
              type="button"
              onClick={() => void testConnection()}
              disabled={testing || !accountId}
              className="flex items-center gap-3 rounded-lg px-3 py-2.5 text-left text-sm font-medium text-on-surface transition-colors hover:bg-surface-container-low disabled:pointer-events-none disabled:opacity-50"
            >
              {testing ? <Loader2 className="size-4 animate-spin text-on-surface-variant" /> : <RefreshCw className="size-4 text-on-surface-variant" />}
              Test connection
            </button>
            <button
              type="button"
              onClick={onReconnect}
              className="flex items-center gap-3 rounded-lg px-3 py-2.5 text-left text-sm font-medium text-on-surface transition-colors hover:bg-surface-container-low"
            >
              <RefreshCw className="size-4 text-on-surface-variant" />
              Reconnect with new credentials
            </button>
            <button
              type="button"
              onClick={() => void openDisconnectConfirm()}
              disabled={!accountId || checkingUsage}
              className="flex items-center gap-3 rounded-lg px-3 py-2.5 text-left text-sm font-medium text-destructive transition-colors hover:bg-destructive/10 disabled:pointer-events-none disabled:opacity-50"
            >
              {checkingUsage ? <Loader2 className="size-4 animate-spin" /> : <Trash2 className="size-4" />}
              Disconnect
            </button>
          </div>
        </DialogContent>
      </Dialog>

      <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Disconnect {connector.name}?</AlertDialogTitle>
            <AlertDialogDescription>
              This deletes the stored credential. {affected.length > 0
                ? `${affected.length} workflow${affected.length === 1 ? "" : "s"} use${affected.length === 1 ? "s" : ""} this connection and will start failing until you reconnect it.`
                : "New runs will no longer be able to use it."}
            </AlertDialogDescription>
          </AlertDialogHeader>

          {affected.length > 0 ? (
            <div className="max-h-40 overflow-y-auto rounded-md border border-destructive/30 bg-destructive/5 p-3">
              <p className="mb-2 text-xs font-medium text-destructive">Affected workflows</p>
              <ul className="flex flex-col gap-1.5">
                {affected.map((wf) => (
                  <li key={wf.workflowId} className="flex items-center justify-between gap-2 text-sm">
                    <span className="truncate text-on-surface">{wf.name}</span>
                    <span className="shrink-0 text-xs text-on-surface-variant">{wf.status}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          <AlertDialogFooter>
            <AlertDialogCancel disabled={removing}>Cancel</AlertDialogCancel>
            <AlertDialogAction className="bg-destructive text-destructive-foreground hover:bg-destructive/90" disabled={removing} onClick={(event) => { event.preventDefault(); void disconnect() }}>
              {removing ? <Loader2 className="size-4 animate-spin" /> : null}
              {affected.length > 0 ? "Disconnect anyway" : "Disconnect"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  )
}
