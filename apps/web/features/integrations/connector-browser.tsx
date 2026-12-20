"use client"

import { useState } from "react"
import { Search } from "lucide-react"

import { Button } from "@/components/ui/button"
import { PageHeading } from "@/components/ui/page-heading"
import { Card, CardContent } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { EmptyState, PageError, QueryState } from "@/components/ui/async-states"
import { StatusChip } from "@/components/ui/status-chip"
import { connectionCardStatus, CONNECTION_STATUS_META, type ConnectionCardStatusKey } from "@/lib/status"
import { ConnectorIcon } from "@/components/ui/connector-icon"
import type { Integration } from "@/lib/api/integrations"
import { useIntegrations } from "@/features/integrations/use-integrations"
import { useConnectionAccount } from "@/features/integrations/use-connection-account"
import { ConnectDialog, type ConnectTarget } from "@/features/integrations/connect-dialog"
import { ManageConnectionDialog, type ManagedConnector } from "@/features/integrations/manage-connection-dialog"
import type { ConnectionStatus } from "@/lib/sdk"

type ConnectorCardModel = Integration & { status: ConnectionCardStatusKey }

export function ConnectorBrowserScreen() {
  const [search, setSearch] = useState("")
  const [connectTarget, setConnectTarget] = useState<ConnectTarget | null>(null)
  const [manageTarget, setManageTarget] = useState<ManagedConnector | null>(null)
  const [statusOverrides, setStatusOverrides] = useState<Record<string, ConnectionCardStatusKey>>({})
  const integrationsQuery = useIntegrations()
  const accountQuery = useConnectionAccount()

  function updateStatus(status: ConnectionStatus) {
    setStatusOverrides((current) => ({ ...current, [status.connector]: connectionCardStatus(status.status) }))
  }

  return (
    <div className="mx-auto flex w-full max-w-[90vw] flex-col gap-6 px-4 py-6 md:px-8">
      <PageHeading
        title="Connectors"
        description="Connect the services your workflows can use."
      />

      <div className="relative max-w-md">
        <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-on-surface-variant" />
        <Input value={search} onChange={(event) => setSearch(event.target.value)} className="pl-9" placeholder="Search connectors" />
      </div>

      <QueryState
        isLoading={integrationsQuery.isLoading}
        isError={integrationsQuery.isError}
        data={integrationsQuery.data?.items}
        error={<PageError message="Could not load connectors." onRetry={() => void integrationsQuery.refetch()} className="min-h-64" />}
        empty={<EmptyState icon={Search} title="No connectors available" hint="Connectors will appear here when the catalog is ready." />}
      >
        {(items) => {
          const connectors = items.map((item) => ({ ...item, status: statusOverrides[item.connector] ?? item.status }))
          const filtered = connectors.filter((connector) => {
            const query = search.trim().toLowerCase()
            return !query || connector.name.toLowerCase().includes(query) || connector.description.toLowerCase().includes(query)
          })
          return filtered.length ? (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {filtered.map((connector) => (
                <ConnectorCard
                  key={connector.id}
                  connector={connector}
                  accountReady={Boolean(accountQuery.data)}
                  onConnect={() => setConnectTarget({ connector: connector.connector, name: connector.name })}
                  onManage={() => setManageTarget({ connector: connector.connector, name: connector.name, status: connector.status })}
                />
              ))}
            </div>
          ) : <EmptyState icon={Search} title="No matching connectors" hint="Try a different service name." />
        }}
      </QueryState>

      <ConnectDialog open={Boolean(connectTarget)} target={connectTarget} accountId={accountQuery.data} onClose={() => setConnectTarget(null)} onStatus={updateStatus} />
      <ManageConnectionDialog
        open={Boolean(manageTarget)}
        connector={manageTarget}
        accountId={accountQuery.data}
        onClose={() => setManageTarget(null)}
        onReconnect={() => { if (manageTarget) setConnectTarget({ connector: manageTarget.connector, name: manageTarget.name }); setManageTarget(null) }}
        onStatus={updateStatus}
      />
    </div>
  )
}

function ConnectorCard({ connector, accountReady, onConnect, onManage }: { connector: ConnectorCardModel; accountReady: boolean; onConnect: () => void; onManage: () => void }) {
  const builtIn = connector.connectionType === "platform"
  const isConnected = connector.status === "connected" || connector.status === "broken"
  // Public APIs, webhook-delivered providers and pure utilities take no
  // credential. There is no state to report and nothing to connect, so the card
  // shows neither a status chip nor an action — anything else invites a click
  // that does nothing.
  const needsNoSetup = connector.status === "not_required"
  return (
    <Card className="transition-shadow hover:shadow-sm">
      <CardContent className="flex min-h-48 flex-col gap-3 py-5">
        <div className="flex items-start justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            <ConnectorIcon connector={connector.connector} size={40} className="rounded-xl" />
            <div className="min-w-0"><h2 className="truncate text-sm font-semibold text-on-surface">{connector.name}</h2><p className="text-xs text-on-surface-variant">{connector.category}</p></div>
          </div>
          {needsNoSetup ? null : <StatusChip meta={CONNECTION_STATUS_META[connector.status]} size="xs" />}
        </div>
        <p className="flex-1 text-xs leading-relaxed text-on-surface-variant">{connector.description}</p>
        {connector.connectionType === "guided_login" ? <p className="text-xs text-on-surface-variant">Connect through a secure browser session.</p> : null}
        {needsNoSetup ? null : builtIn ? <span className="text-xs font-medium text-primary">Built in</span> : isConnected ? <Button variant="outline" size="sm" className="w-full" onClick={onManage} disabled={!accountReady}>Manage connection</Button> : <Button size="sm" className="w-full" onClick={onConnect} disabled={!accountReady}>{connector.connectionType === "guided_login" ? "Start browser login" : "Connect"}</Button>}
      </CardContent>
    </Card>
  )
}
