"use client"

import { useEffect, useRef, useState } from "react"
import { useSearchParams } from "next/navigation"
import {
  Check,
  ChevronDown,
  FileText,
  Key,
  Network,
  PlugZap,
  Plus,
  RotateCw,
  Search,
  Shield,
  ShieldCheck,
  Trash2,
  UserPlus,
} from "lucide-react"
import { toast } from "sonner"
import { useQuery, useQueryClient } from "@tanstack/react-query"

import { Button } from "@/components/ui/button"
import { SearchField } from "@/components/ui/search-field"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent } from "@/components/ui/card"
import { ConnectorIcon } from "@/components/ui/connector-icon"
import { Input } from "@/components/ui/input"
import { SectionHeader } from "@/components/ui/section-header"
import { Skeleton } from "@/components/ui/skeleton"
import { EmptyState, PageError, QueryState } from "@/components/ui/async-states"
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
import { ApiError } from "@/lib/api/client"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { deleteCredential, listCredentials, type CredentialItem } from "@/lib/api/credentials"
import { listProfiles, type BrowserProfile } from "@/lib/api/profiles"
import { getConnectorCapabilities, type Integration } from "@/lib/api/integrations"
import { formatDate } from "@/lib/format"
import { connectionCardStatus, type ConnectionCardStatusKey } from "@/lib/status"
import { useIntegrationsInfinite } from "@/features/integrations/use-integrations"
import { useConnectionAccount } from "@/features/integrations/use-connection-account"
import { ConnectDialog, type ConnectTarget } from "@/features/integrations/connect-dialog"
import { AddCredentialDialog } from "@/features/integrations/add-credential-dialog"
import { ManageConnectionDialog, type ManagedConnector } from "@/features/integrations/manage-connection-dialog"
import type { ConnectionStatus } from "@/lib/sdk"
import { cn } from "@/lib/utils"

// ─── Page ─────────────────────────────────────────────────────────────────────

type ConnectorDef = {
  id: string
  ref: string
  connector: string
  name: string
  account: string
  status: ConnectionCardStatusKey
  connectionType: Integration["connectionType"]
  featuredTier: string | null
}

export function IntegrationsScreen() {
  const queryClient = useQueryClient()
  const searchParams = useSearchParams()
  const accountQuery = useConnectionAccount()
  const [deletingCredentialId, setDeletingCredentialId] = useState<string | null>(null)
  const [connectTarget, setConnectTarget] = useState<ConnectTarget | null>(null)
  const [manageTarget, setManageTarget] = useState<ManagedConnector | null>(null)
  const [addCredentialOpen, setAddCredentialOpen] = useState(false)
  const [statusOverrides, setStatusOverrides] = useState<Record<string, ConnectionCardStatusKey>>({})
  const [forceDeleteTarget, setForceDeleteTarget] = useState<{ id: string; message: string } | null>(null)
  const [detailTarget, setDetailTarget] = useState<ConnectorDef | null>(null)

  /**
   * `?connect=<slug>` opens that connector's dialog straight away.
   *
   * Several places already linked here with this parameter — an app's "before
   * this can run" panel, and the outstanding list after a failed publish — and
   * nothing read it, so "Connect" dropped you on a page of forty connectors to
   * find yours by eye. The dialog only needs the slug.
   */
  useEffect(() => {
    const wanted = searchParams.get("connect")
    if (!wanted) return
    setConnectTarget({ connector: wanted, name: wanted.split(":").pop() ?? wanted })
    const url = new URL(window.location.href)
    url.searchParams.delete("connect")
    window.history.replaceState({}, "", url.toString())
  }, [searchParams])

  // Show toast when returning from OAuth redirect
  useEffect(() => {
    const oauthCode = searchParams.get("oauth_code")
    const oauthState = searchParams.get("oauth_state")
    if (oauthCode && oauthState) {
      window.location.replace(`/integrations/callback?code=${encodeURIComponent(oauthCode)}&state=${encodeURIComponent(oauthState)}`)
      return
    }
    if (searchParams.get("oauth_success") === "1") {
      const provider = searchParams.get("provider") ?? "Service"
      toast.success(`${provider.split(":").pop()} connected successfully`)
      const connector = searchParams.get("connector")
      if (connector) setStatusOverrides((current) => ({ ...current, [connector]: "connected" }))
      // Prefix key: refreshes the plain list AND every paged variant, so the
      // just-connected provider shows as connected without a reload.
      void queryClient.invalidateQueries({ queryKey: ["integrations"] })
      // Clean up query params without re-rendering
      const url = new URL(window.location.href)
      url.searchParams.delete("oauth_success")
      url.searchParams.delete("provider")
      window.history.replaceState({}, "", url.toString())
    }
    if (searchParams.get("oauth_error")) {
      toast.error(`OAuth failed: ${searchParams.get("oauth_error")}`)
      const url = new URL(window.location.href)
      url.searchParams.delete("oauth_error")
      window.history.replaceState({}, "", url.toString())
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const profilesQuery = useQuery({
    queryKey: ["profiles"],
    queryFn: listProfiles,
    staleTime: 60_000,
  })
  const credentialsQuery = useQuery({
    queryKey: ["credentials"],
    queryFn: listCredentials,
    staleTime: 60_000,
  })
  const profiles = profilesQuery.data ?? []
  const credentials = credentialsQuery.data ?? []

  const deleteCredentialById = async (id: string, force = false) => {
    setDeletingCredentialId(id)
    try {
      await deleteCredential(id, { force })
      queryClient.setQueryData<CredentialItem[]>(["credentials"], (prev) =>
        (prev ?? []).filter((credential) => credential.id !== id),
      )
      toast.success("Credential deleted")
      setForceDeleteTarget(null)
    } catch (error) {
      if (!force && error instanceof ApiError && error.status === 409) {
        setForceDeleteTarget({ id, message: error.message })
      } else {
        toast.error(error instanceof ApiError ? error.message : "Failed to delete credential")
      }
    } finally {
      setDeletingCredentialId(null)
    }
  }

  return (
    <div className="flex w-full flex-col gap-10 px-6 py-8 md:px-10">
      <IntegrationsSections
        statusOverrides={statusOverrides}
        onOpenDetail={(c) => setDetailTarget(c)}
        profiles={profiles}
        credentials={credentials}
        credentialsLoading={credentialsQuery.isLoading}
        deletingCredentialId={deletingCredentialId}
        onDeleteCredential={deleteCredentialById}
        onAddCredential={() => setAddCredentialOpen(true)}
      />

      <ConnectorDetailDialog
        open={!!detailTarget}
        connector={detailTarget}
        onClose={() => setDetailTarget(null)}
        onConnect={(c) => setConnectTarget({ connector: c.connector, name: c.name })}
        onManage={(c) => setManageTarget({ connector: c.connector, name: c.name, status: c.status })}
      />

      <ConnectDialog
        open={!!connectTarget}
        target={connectTarget}
        accountId={accountQuery.data}
        onClose={() => setConnectTarget(null)}
        onStatus={(status: ConnectionStatus) => setStatusOverrides((current) => ({ ...current, [status.connector]: connectionCardStatus(status.status) }))}
      />
      <ManageConnectionDialog
        open={!!manageTarget}
        connector={manageTarget}
        accountId={accountQuery.data}
        onClose={() => setManageTarget(null)}
        onReconnect={() => {
          if (manageTarget) setConnectTarget({ connector: manageTarget.connector, name: manageTarget.name })
          setManageTarget(null)
        }}
        onStatus={(status: ConnectionStatus) => setStatusOverrides((current) => ({ ...current, [status.connector]: connectionCardStatus(status.status) }))}
      />
      <AddCredentialDialog
        open={addCredentialOpen}
        onClose={() => setAddCredentialOpen(false)}
        onAdded={(cred) => {
          queryClient.setQueryData<CredentialItem[]>(["credentials"], (prev) => [
            cred,
            ...(prev ?? []),
          ])
          setAddCredentialOpen(false)
        }}
      />

      <AlertDialog open={!!forceDeleteTarget} onOpenChange={(next) => { if (!next) setForceDeleteTarget(null) }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>This credential is in use</AlertDialogTitle>
            <AlertDialogDescription>{forceDeleteTarget?.message}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={!!deletingCredentialId}>Cancel</AlertDialogCancel>
            <AlertDialogAction
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
              disabled={!!deletingCredentialId}
              onClick={(event) => {
                event.preventDefault()
                if (forceDeleteTarget) void deleteCredentialById(forceDeleteTarget.id, true)
              }}
            >
              Delete anyway
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}

function toConnectorDef(integration: Integration): ConnectorDef {
  return {
    id: integration.id,
    ref: integration.ref,
    connector: integration.connector,
    name: integration.name,
    account: integration.description,
    status: integration.status,
    connectionType: integration.connectionType,
    featuredTier: integration.featuredTier,
  }
}

// ─── Connector detail (capability preview) ────────────────────────────────────

function ConnectorDetailDialog({
  open,
  connector,
  onClose,
  onConnect,
  onManage,
}: {
  open: boolean
  connector: ConnectorDef | null
  onClose: () => void
  onConnect: (c: ConnectorDef) => void
  onManage: (c: ConnectorDef) => void
}) {
  const capabilitiesQuery = useQuery({
    queryKey: ["connector-capabilities", connector?.ref],
    queryFn: () => getConnectorCapabilities(connector!.ref),
    enabled: open && !!connector,
    staleTime: 60_000,
  })

  if (!connector) return null
  const isConnected = connector.status === "connected"

  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next) onClose() }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <div className="flex items-center gap-3">
            <ConnectorIcon connector={connector.connector} size={32} />
            <div className="min-w-0 flex-1">
              <DialogTitle className="truncate">{connector.name}</DialogTitle>
              <DialogDescription className="mt-0.5 line-clamp-2">{connector.account}</DialogDescription>
            </div>
          </div>
        </DialogHeader>

        <QueryState
          isLoading={capabilitiesQuery.isLoading}
          isError={capabilitiesQuery.isError}
          data={capabilitiesQuery.data}
          loading={
            <div className="flex flex-col gap-1.5 py-1">
              {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-11 rounded-lg" />)}
            </div>
          }
          error={<p className="py-2 text-sm text-on-surface-variant">Could not load this connector&apos;s capabilities.</p>}
          empty={<p className="py-2 text-sm text-on-surface-variant">No capability details available for this connector.</p>}
        >
          {(actions) => (
            <div className="flex max-h-72 flex-col gap-0.5 overflow-y-auto py-1">
              {actions.map((a) => (
                <div
                  key={a.id}
                  className="rounded-lg px-3 py-2 transition-colors hover:bg-surface-container-low"
                >
                  <p className="text-sm font-medium text-on-surface">{a.label}</p>
                  {a.description ? (
                    <p className="mt-0.5 text-xs leading-snug text-on-surface-variant">{a.description}</p>
                  ) : null}
                </div>
              ))}
            </div>
          )}
        </QueryState>

        <DialogFooter>
          <Button type="button" variant="outline" onClick={onClose}>Close</Button>
          {isConnected ? (
            <Button onClick={() => { onManage(connector); onClose() }}>Manage</Button>
          ) : (
            <Button onClick={() => { onConnect(connector); onClose() }}>Connect</Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ─── Section header ───────────────────────────────────────────────────────────

// ─── Connector Credits ────────────────────────────────────────────────────────

type ConnectorTab = "connected" | "marketplace" | "connectors" | "credentials"

/**
 * The page's four sections.
 *
 *   connected    what this account can already reach
 *   marketplace  the whole connector catalog (server-paged)
 *   connectors   connectors this account BUILT, as opposed to installed
 *   credentials  secrets and browser profiles, by id — never by value
 */
const CONNECTOR_TABS: { key: ConnectorTab; label: string }[] = [
  { key: "connected", label: "Connected" },
  { key: "marketplace", label: "Marketplace" },
  { key: "connectors", label: "Connectors" },
  { key: "credentials", label: "Credentials" },
]

/** Rows fetched per page — enough to fill a wide screen before the first scroll. */
const CONNECTORS_PAGE_SIZE = 40

function IntegrationsSections({
  statusOverrides,
  onOpenDetail,
  profiles,
  credentials,
  credentialsLoading,
  deletingCredentialId,
  onDeleteCredential,
  onAddCredential,
}: {
  statusOverrides: Record<string, ConnectionCardStatusKey>
  onOpenDetail: (c: ConnectorDef) => void
  profiles: BrowserProfile[]
  credentials: CredentialItem[]
  credentialsLoading: boolean
  deletingCredentialId: string | null
  onDeleteCredential: (id: string) => void
  onAddCredential: () => void
}) {
  const [tab, setTab] = useState<ConnectorTab>("connected")
  const [search, setSearch] = useState("")
  const sentinelRef = useRef<HTMLDivElement>(null)

  // Only the two catalog sections page and search.
  const isCatalogTab = tab === "connected" || tab === "marketplace"
  // Server-paged: the catalog is ~8,300 rows and this renders ~50, so pages
  // arrive as the user scrolls instead of downloading the lot up front.
  const query = useIntegrationsInfinite(search, CONNECTORS_PAGE_SIZE)
  const { fetchNextPage, hasNextPage, isFetchingNextPage } = query
  const connectors: ConnectorDef[] = query.items.map((item: Integration) => {
    const def = toConnectorDef(item)
    return { ...def, status: statusOverrides[def.connector] ?? def.status }
  })

  const filtered = connectors
    // `search` is applied server-side (it is part of the query key), so only
    // the tab needs filtering here — filtering by search again would hide rows
    // the server already matched on description.
    // Connected shows only what is connected; marketplace shows everything.
    .filter((c) => !(tab === "connected" && c.status !== "connected"))

  const visible = filtered

  useEffect(() => {
    const sentinel = sentinelRef.current
    // Re-check every render rather than bailing on a stale count: the guard has
    // to reflect the CURRENT page state, or the observer stays detached after
    // the first fetch and scrolling silently stops loading.
    if (!sentinel || !isCatalogTab || !hasNextPage || isFetchingNextPage) return

    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting) void fetchNextPage()
      },
      // The page scrolls inside <main class="overflow-y-auto"> (see the
      // dashboard layout), so the observer must watch THAT element — with the
      // default viewport root it never fires reliably.
      { root: sentinel.closest("main"), rootMargin: "300px" },
    )

    observer.observe(sentinel)
    return () => observer.disconnect()
  }, [isCatalogTab, hasNextPage, isFetchingNextPage, fetchNextPage])

  const changeTab = (next: ConnectorTab) => {
    setTab(next)
  }

  return (
    <section id="integrations" className="flex scroll-mt-6 flex-col gap-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        {/* Same geometry as the Library switch: 36px outer to match the search
            field and the button beside it, 4px of padding so the filled segment
            reads as sitting INSIDE the outline (this had 1px, which made the two
            edges look welded), and concentric radii — 8px outer − 4px = 4px. */}
        <div className="inline-flex h-9 flex-wrap items-center gap-0.5 rounded-lg border border-outline-variant bg-surface-container-lowest p-1">
          {CONNECTOR_TABS.map((t) => (
            <button
              key={t.key}
              type="button"
              onClick={() => changeTab(t.key)}
              className={cn(
                "flex h-7 items-center rounded px-3 text-sm font-medium transition-colors",
                tab === t.key
                  ? "bg-primary text-primary-foreground"
                  : "text-on-surface-variant hover:bg-surface-container-low hover:text-on-surface",
              )}
            >
              {t.label}
            </button>
          ))}
        </div>
        {isCatalogTab ? (
          <div className="flex items-center gap-2">
          {tab === "connected" ? (
            <Button variant="outline" size="lg" onClick={() => setTab("marketplace")}>
              <Network />
              Browse library
            </Button>
          ) : null}
          {/* Changing `search` changes the query key, which restarts pagination
              from page 1 — no manual window to reset. */}
          <SearchField
            value={search}
            onChange={setSearch}
            placeholder="Search connectors"
            className="w-full sm:w-64"
            inputClassName="h-9"
          />
          </div>
        ) : null}
      </div>

      {tab === "credentials" ? (
        <CredentialsTab
          profiles={profiles}
          credentials={credentials}
          loading={credentialsLoading}
          deletingCredentialId={deletingCredentialId}
          onDelete={onDeleteCredential}
          onAdd={onAddCredential}
          // Reconnecting happens in the catalog, so this jumps there with the
          // connector's name already in the search box.
          onReconnect={(name) => {
            setSearch(name)
            setTab("marketplace")
          }}
        />
      ) : tab === "connectors" ? (
        <CustomConnectorsTab />
      ) : (
        <>
          <QueryState
            isLoading={query.isLoading}
            isError={query.isError}
            data={visible}
            loading={<div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">{Array.from({ length: 10 }).map((_, i) => <Skeleton key={i} className="h-24 rounded-xl" />)}</div>}
            error={<PageError message="Could not load connectors." onRetry={() => void query.refetch()} className="min-h-40" />}
            empty={
              tab === "connected" ? (
                <EmptyState
                  boxed
                  icon={Network}
                  title="Nothing connected yet"
                  hint="Connect a service from the marketplace and it will appear here."
                  action={
                    <Button variant="outline" onClick={() => setTab("marketplace")}>
                      <Network />
                      Browse library
                    </Button>
                  }
                />
              ) : (
                <EmptyState boxed icon={Network} title="No connectors match." />
              )
            }
          >
            {(items) => <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">{items.map((c) => <ConnectorCard key={c.id} connector={c} onOpenDetail={onOpenDetail} />)}</div>}
          </QueryState>

          <div ref={sentinelRef} className="h-px" />
        </>
      )}
    </section>
  )
}

function ConnectorCard({
  connector,
  onOpenDetail,
}: {
  connector: ConnectorDef
  onOpenDetail: (c: ConnectorDef) => void
}) {
  const comingSoon = connector.status === "coming_soon"
  const isPlatform = connector.connectionType === "platform"
  // Public APIs, webhook-delivered providers and pure utilities take no
  // credential: no badge and no connect affordance, and the card does not open
  // a connect dialog — there is nothing to connect.
  const needsNoSetup = connector.status === "not_required"
  const clickable = !comingSoon && !isPlatform && !needsNoSetup

  const handleClick = () => {
    if (!clickable) return
    onOpenDetail(connector)
  }

  return (
    <Card
      role={clickable ? "button" : undefined}
      tabIndex={clickable ? 0 : undefined}
      onClick={handleClick}
      onKeyDown={(e) => {
        if (clickable && (e.key === "Enter" || e.key === " ")) {
          e.preventDefault()
          handleClick()
        }
      }}
      className={cn(
        "group overflow-hidden transition-colors",
        comingSoon ? "opacity-60" : clickable ? "cursor-pointer hover:bg-surface-container-low" : "",
      )}
    >
      <CardContent className="flex items-start gap-3 p-3">
        <ConnectorIcon connector={connector.connector} size={36} className="mt-0.5" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <span className="truncate text-sm font-semibold text-on-surface">
              {connector.name}
            </span>
            {needsNoSetup ? null : isPlatform ? (
              <Badge className="shrink-0 rounded-full border-0 bg-primary/10 px-1.5 text-[9px] font-semibold uppercase text-primary">
                Built-in
              </Badge>
            ) : comingSoon ? (
              <Badge className="shrink-0 rounded-full border-0 bg-surface-container-high px-1.5 text-[9px] font-semibold uppercase text-on-surface-variant">
                Soon
              </Badge>
            ) : connector.status === "connected" ? (
              <Badge className="pointer-events-none shrink-0 gap-1 rounded-full border-0 bg-emerald-500/15 px-1.5 text-[9px] font-semibold uppercase text-emerald-600 dark:text-emerald-400">
                <Check className="size-2.5" />
                Connected
              </Badge>
            ) : (
              <span
                title="Connect"
                className="pointer-events-none flex shrink-0 items-center justify-center rounded-full bg-surface-container-high p-1.5 text-[10px] font-semibold uppercase text-on-surface-variant transition-all duration-200 group-hover:bg-primary/10 group-hover:px-2 group-hover:text-primary"
              >
                <Plus className="size-3.5 shrink-0" />
                <span className="max-w-0 overflow-hidden whitespace-nowrap opacity-0 transition-all duration-200 group-hover:ml-1 group-hover:max-w-[3.5rem] group-hover:opacity-100">
                  Connect
                </span>
              </span>
            )}
          </div>
          <p className="mt-0.5 line-clamp-2 text-xs leading-snug text-on-surface-variant">
            {connector.account}
          </p>
        </div>
      </CardContent>
    </Card>
  )
}

/**
 * Credentials, in three parts: the credentials connectors manage, the browser
 * profiles a portal login produced, and the ones someone added by hand.
 *
 * Every row shows an IDENTIFIER — name, type, key version, profile ref — and
 * nothing else. The secret is never fetched, so it cannot leak through this
 * screen even if the row is wrong.
 */
function CredentialsTab({
  profiles,
  credentials,
  loading,
  deletingCredentialId,
  onDelete,
  onAdd,
  onReconnect,
}: {
  profiles: BrowserProfile[]
  credentials: CredentialItem[]
  loading: boolean
  deletingCredentialId: string | null
  onDelete: (id: string) => void
  onAdd: () => void
  onReconnect: (name: string) => void
}) {
  // A credential someone typed in is `api_key` / `username_password` /
  // `service_account`; the rest are produced by a connector's own flow. Split
  // on that, because the two are managed in completely different places.
  const CUSTOM_TYPES = new Set(["api_key", "username_password", "service_account"])
  const custom = credentials.filter((c) => CUSTOM_TYPES.has(c.credentialType))
  const managed = credentials.filter((c) => !CUSTOM_TYPES.has(c.credentialType))

  return (
    <div className="flex flex-col gap-10">
      <CredentialsSection
        title="Credentials"
        hint="Issued by a connector when you connected it."
        credentials={managed}
        loading={loading}
        deletingCredentialId={deletingCredentialId}
        onDelete={onDelete}
        onReconnect={onReconnect}
      />
      <ProfilesSection profiles={profiles} />
      <CredentialsSection
        title="Custom credentials"
        hint="Keys and tokens you added yourself."
        credentials={custom}
        loading={loading}
        deletingCredentialId={deletingCredentialId}
        onDelete={onDelete}
        onReconnect={onReconnect}
        onAdd={onAdd}
      />
    </div>
  )
}

/**
 * Connectors this account BUILT. There is no endpoint for them yet — the
 * custom-connector service exists but nothing on the platform API lists its
 * output — so this says so rather than showing an empty grid that looks like
 * "you have none".
 */
function CustomConnectorsTab() {
  return (
    <section className="flex flex-col gap-4">
      <SectionHeader icon={Network} title="Custom connectors" />
      <EmptyState
        boxed
        icon={Network}
        title="Nothing here yet"
        hint="Connectors you build for your own systems will be listed here, separately from the marketplace catalog."
      />
    </section>
  )
}

// ─── Profiles ─────────────────────────────────────────────────────────────────

function ProfilesSection({ profiles }: { profiles: BrowserProfile[] }) {
  return (
    <section className="flex flex-col gap-4">
      <SectionHeader icon={UserPlus} title="Profiles" />

      {profiles.length > 0 ? (
        <ul className="divide-y divide-outline-variant/60 overflow-hidden rounded-xl border border-outline-variant bg-card">
          {profiles.map((profile) => (
            <li key={profile.id} className="flex items-center gap-3 px-4 py-2.5">
              <FileText aria-hidden className="size-4 shrink-0 text-on-surface-variant" />
              {/* Same shape as a credential row: the portal's name, and the date
                  under it rather than out at the far edge. */}
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="min-w-0 truncate text-sm text-on-surface first-letter:uppercase">
                  {profile.portalName}
                </span>
                <span className="truncate text-xs text-on-surface-variant">
                  added {formatDate(profile.createdAt)}
                </span>
              </span>
              <span className="hidden min-w-0 shrink-0 truncate font-mono text-xs text-on-surface-variant sm:block">
                {profile.profileRef}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <div className="rounded-xl border border-dashed border-outline-variant bg-surface-container-lowest px-4 py-6 text-sm text-on-surface-variant">
          No browser profiles yet — one is created the first time a portal login succeeds.
        </div>
      )}
    </section>
  )
}

// ─── Credentials ─────────────────────────────────────────────────────────────

function CredentialsSection({
  title,
  hint,
  credentials,
  loading,
  deletingCredentialId,
  onDelete,
  onReconnect,
  onAdd,
}: {
  title: string
  hint: string
  credentials: CredentialItem[]
  loading: boolean
  deletingCredentialId: string | null
  onDelete: (id: string) => void
  onReconnect: (name: string) => void
  /** Only the hand-added list can be added to. */
  onAdd?: () => void
}) {
  return (
    <section className="flex flex-col gap-4">
      <SectionHeader
        icon={Key}
        title={title}
        action={
          onAdd ? (
            <Button variant="outline" onClick={onAdd}>
              <Plus />
              Add credential
            </Button>
          ) : undefined
        }
      />
      <p className="-mt-2 text-sm text-on-surface-variant">{hint}</p>

      {loading ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-12 rounded-xl" />
          ))}
        </div>
      ) : credentials.length > 0 ? (
        <ul className="divide-y divide-outline-variant/60 overflow-hidden rounded-xl border border-outline-variant bg-card">
          {credentials.map((cred) => (
            <CredentialRow
              key={cred.id}
              credential={cred}
              deleting={deletingCredentialId === cred.id}
              onDelete={() => onDelete(cred.id)}
              onReconnect={onReconnect}
            />
          ))}
        </ul>
      ) : (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-dashed border-outline-variant bg-surface-container-lowest px-4 py-6">
          <Shield className="size-4 shrink-0 text-on-surface-variant" />
          <p className="min-w-0 flex-1 text-sm text-on-surface-variant">
            {onAdd
              ? "Nothing stored yet. Keys and tokens you add are encrypted and referenced by id."
              : "No credentials issued by a connector yet."}
          </p>
          {onAdd ? (
            <Button variant="outline" onClick={onAdd}>
              <Plus />
              Add credential
            </Button>
          ) : null}
        </div>
      )}
    </section>
  )
}

/**
 * One credential: a compact row that opens for its details and its actions.
 *
 * The row itself always carries the two things you scan for — name and TYPE —
 * so the type never hides behind a click. Everything else (version, dates, id,
 * rotate, reconnect) lives in the open state, which is how the list stays ~40px
 * a row and still offers the actions.
 *
 * Nothing here is a secret: the list endpoint returns identifiers only.
 */
function CredentialRow({
  credential,
  deleting,
  onDelete,
  onReconnect,
}: {
  credential: CredentialItem
  deleting: boolean
  onDelete: () => void
  /** Takes the user to the connector that issued this, to connect it again. */
  onReconnect: (name: string) => void
}) {
  const [open, setOpen] = useState(false)
  // A connector's own flow produced these, so re-running that flow is what
  // "reconnect" means. A hand-typed key has no flow to re-run.
  const fromConnector = !["api_key", "username_password", "service_account"].includes(
    credential.credentialType,
  )

  return (
    <li>
      <div className="flex items-center gap-3 px-4 py-2.5">
        <button
          type="button"
          onClick={() => setOpen(!open)}
          aria-expanded={open}
          className="flex min-w-0 flex-1 items-center gap-3 text-left"
        >
          <ChevronDown
            aria-hidden
            className={cn(
              "size-3.5 shrink-0 text-on-surface-variant transition-transform",
              !open && "-rotate-90",
            )}
          />
          <ShieldCheck aria-hidden className="size-4 shrink-0 text-on-surface-variant" />
          {/* Name over date, not name beside date. The date belongs TO the
              connection, so it reads as a second line under its name; out on the
              right it was competing with the actions for the same edge, and it
              was hidden below lg because there was no room for both. */}
          <span className="flex min-w-0 flex-1 flex-col">
            <span className="flex min-w-0 items-center gap-2">
              <span className="min-w-0 truncate text-sm text-on-surface first-letter:uppercase">
                {credential.name}
              </span>
              <Badge
                variant="outline"
                className="shrink-0 rounded-full text-[10px] font-medium capitalize"
              >
                {credential.credentialType.replace(/_/g, " ")}
              </Badge>
            </span>
            <span className="truncate text-xs text-on-surface-variant">
              {credential.lastRotatedAt
                ? `rotated ${formatDate(credential.lastRotatedAt)}`
                : `added ${formatDate(credential.createdAt)}`}
            </span>
          </span>
        </button>

        {/* All three actions in one cluster, LABELLED: an icon alone cannot say
            which of "rotate" and "reconnect" it is, and these are the two things
            someone opens this page to do. */}
        <Button
          variant="outline"
          size="sm"
          className="shrink-0"
          disabled
          title="Rotation happens per workflow — open the workflow's connection to replace this secret."
        >
          <RotateCw />
          Rotate
        </Button>
        {fromConnector ? (
          <Button
            variant="outline"
            size="sm"
            className="shrink-0"
            onClick={() => onReconnect(credential.name)}
            title="Re-run this connector's login flow"
          >
            {/* A plug, not the Network glyph: `Network` is a topology diagram —
                it reads as "connector", not as "connect this again". */}
            <PlugZap />
            Reconnect
          </Button>
        ) : null}
        <Button
          variant="ghost"
          size="sm"
          className="shrink-0 text-destructive hover:text-destructive"
          disabled={deleting}
          onClick={onDelete}
        >
          <Trash2 />
          Delete
        </Button>
      </div>

      {open ? (
        <div className="border-t border-outline-variant/60 bg-surface-container/40 px-4 py-3 pl-11">
          <div className="flex flex-wrap gap-x-8 gap-y-2">
            <MetaPair label="Key version" value={credential.keyVersion} mono />
            <MetaPair label="Added" value={formatDate(credential.createdAt)} />
            <MetaPair
              label="Last rotated"
              value={credential.lastRotatedAt ? formatDate(credential.lastRotatedAt) : "never"}
            />
            <MetaPair label="Credential id" value={credential.id} mono />
          </div>

          {/* No buttons down here any more — they are in the row. What stays is
              the sentence that explains them, including why Rotate is disabled:
              rotation replaces the secret for ONE workflow binding
              (`PUT /credentials/{id}/secret` takes a workflow_id), so it cannot
              be driven from an account-wide list. */}
          <p className="mt-3 text-xs text-on-surface-variant">
            {fromConnector
              ? "Reconnect re-runs the connector's own login flow. Rotating a secret happens per workflow — open the workflow's connection to replace it."
              : "Added by hand — replace it by adding a new credential and deleting this one."}
          </p>
        </div>
      ) : null}
    </li>
  )
}

function MetaPair({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <span className="flex min-w-0 flex-col gap-0.5">
      <span className="ui-label">{label}</span>
      <span className={cn("truncate text-xs text-on-surface", mono && "font-mono")}>{value}</span>
    </span>
  )
}
