"use client";

/**
 * The one confirmation for taking a workflow live, raised from both places that
 * can ask: the toolbar's Publish button and the chat's execution card.
 *
 * It reads the CURRENT workflow state rather than trusting whoever asked. A chat
 * card can sit in the scrollback for ten minutes while the user connects an
 * account or authors another draft — anything it decided when it was emitted
 * would be stale by the time it is clicked.
 */

import { useState } from "react";
import { CheckCircle2, Plug } from "lucide-react";

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useIntegrations } from "@/features/integrations/use-integrations";
import { useConnectionAccount } from "@/features/integrations/use-connection-account";
import {
  ConnectDialog,
  type ConnectTarget,
} from "@/features/integrations/connect-dialog";
import type { ConnectionStatus } from "@/lib/sdk/connections/client";
import type { ConnectionRequirementOut, ReadinessOut } from "@/lib/api/workflows";

/** What the user asked for; null when no dialog is open. */
export type PublishRequest = { action: "publish" | "run" } | null;

export interface PublishConfirmDialogProps {
  request: PublishRequest;
  workflowName: string;
  /** A version is provisioned and running — publishing replaces it. */
  isLive: boolean;
  readiness: ReadinessOut | null;
  busy: boolean;
  onCancel: () => void;
  onPublish: () => void;
  onRun: () => void;
  /** Re-fetch readiness after an account is linked, so the gate can clear. */
  onRecheck: () => void;
}

/** Accounts to link before this can publish — each one actionable. */
function blockingConnections(
  readiness: ReadinessOut | null,
): ConnectionRequirementOut[] {
  if (!readiness || readiness.ready) return [];
  return readiness.connections.filter((connection) => connection.blocks_provisioning);
}

/**
 * Blockers that are NOT an account — a required input, an approval ref. No
 * Connect button applies, so these render as plain text.
 *
 * A provider that needs connecting appears in BOTH lists: once grouped in
 * `connections[]` and once raw in `missing[]`. They are matched on
 * `provider_ref`, which both carry — `requirement_refs` is a different
 * namespace (`credential_ref:gmail`, not `connector_ref:gmail`), so comparing
 * against it silently matched nothing and showed Gmail twice.
 */
function otherBlockers(readiness: ReadinessOut | null): string[] {
  if (!readiness || readiness.ready) return [];
  const covered = new Set(
    readiness.connections.flatMap((connection) =>
      [connection.provider_ref, connection.key, ...connection.requirement_refs].filter(Boolean),
    ),
  );
  return readiness.missing
    .filter(
      (requirement) =>
        requirement.required &&
        !covered.has(requirement.key) &&
        !(requirement.provider_ref && covered.has(requirement.provider_ref)),
    )
    .map((requirement) => requirement.label ?? requirement.key);
}

/** `provider_ref` is "connector_ref:gmail" / "gmail" — the connector is the tail. */
function connectorKey(value: string): string {
  return value.split(":").pop() ?? value;
}

/**
 * The blockers, each with its own Connect button, plus a live ✓ as they land.
 *
 * Connecting happens HERE rather than sending the user to Integrations: they
 * came to publish, and navigating away loses that. `ConnectDialog` stacks on
 * top and dismisses back to this list.
 */
function ConnectBlockers({
  connections,
  others,
  onConnected,
}: {
  connections: ConnectionRequirementOut[];
  others: string[];
  onConnected: () => void;
}) {
  const { data } = useIntegrations();
  const accountQuery = useConnectionAccount();
  const [target, setTarget] = useState<ConnectTarget | null>(null);
  const [linked, setLinked] = useState<Record<string, boolean>>({});

  const integrations = data?.items ?? [];

  return (
    <>
      <span className="block">Connect these to publish:</span>
      <div className="mt-2 flex flex-col gap-2">
        {connections.map((connection) => {
          const integration = integrations.find(
            (candidate) =>
              connectorKey(candidate.ref) === connectorKey(connection.provider_ref),
          );
          const connected = linked[connection.key] ?? false;
          return (
            <div
              key={connection.key}
              className="flex items-center justify-between gap-3 rounded-lg border border-outline-variant bg-surface px-3 py-2"
            >
              <div className="flex min-w-0 items-center gap-2 text-sm text-on-surface">
                <Plug className="size-3.5 shrink-0 text-on-surface-variant" />
                <span className="min-w-0 truncate">{connection.label}</span>
              </div>
              {connected ? (
                <Badge
                  variant="outline"
                  className="h-5 shrink-0 gap-1 border-emerald-500/40 px-1.5 text-[10px] uppercase text-emerald-600 dark:text-emerald-400"
                >
                  <CheckCircle2 className="size-3" />
                  Connected
                </Badge>
              ) : (
                <Button
 type="button"
                  size="sm"
                  variant="outline"
                  className="shrink-0"
                  disabled={!integration || !accountQuery.data}
                  onClick={() =>
                    integration &&
                    setTarget({
                      connector: integration.connector,
                      name: integration.name,
                    })
                  }
                >
                  {integration?.connectionType === "guided_login"
                    ? "Start browser login"
                    : "Connect"}
                </Button>
              )}
            </div>
          );
        })}

        {others.length > 0 ? (
          <ul className="mt-1 list-disc space-y-1 ps-5 text-on-surface-variant">
            {others.map((blocker) => (
              <li key={blocker}>{blocker}</li>
            ))}
          </ul>
        ) : null}
      </div>

      <ConnectDialog
        open={Boolean(target)}
        target={target}
        accountId={accountQuery.data}
        onClose={() => setTarget(null)}
        onStatus={(status: ConnectionStatus) => {
          if (status.status !== "connected") return;
          // Flip the row immediately, then re-check readiness server-side: the
          // optimistic tick is a convenience, the authoritative answer is the
          // backend's — a connection can succeed here and still fail provisioning.
          const match = connections.find(
            (connection) =>
              connectorKey(connection.provider_ref) === connectorKey(status.connector),
          );
          if (match) setLinked((current) => ({ ...current, [match.key]: true }));
          onConnected();
        }}
      />
    </>
  );
}

export function PublishConfirmDialog({
  request,
  workflowName,
  isLive,
  readiness,
  busy,
  onCancel,
  onPublish,
  onRun,
  onRecheck,
}: PublishConfirmDialogProps) {
  if (!request) return null;

  // A run on a workflow that was never published has nothing to run — so it
  // becomes the publish conversation rather than an error.
  const publishing = request.action === "publish" || !isLive;
  const connections = publishing ? blockingConnections(readiness) : [];
  const others = publishing ? otherBlockers(readiness) : [];
  const name = workflowName || "This workflow";

  const content = (() => {
    if (connections.length > 0 || others.length > 0) {
      return {
        title: "Almost ready",
        body: (
          <ConnectBlockers
            connections={connections}
            others={others}
            onConnected={onRecheck}
          />
        ),
        // Publish stays VISIBLE but disabled: a missing button reads as broken,
        // whereas a disabled one beside its blockers teaches what is needed.
        // It enables itself when the next readiness check comes back clean.
        confirm: null,
      };
    }
    if (!publishing) {
      return {
        title: `Run ${name} now?`,
        body: <>It will run once, immediately, using the live version.</>,
        confirm: { label: "Run now", destructive: false, act: onRun },
      };
    }
    if (isLive) {
      return {
        title: "A version is running right now",
        body: (
          <>
            Publishing replaces it. The current version stops taking new runs and
            this one takes over — runs already in flight finish on the old version.
          </>
        ),
        confirm: { label: "Publish anyway", destructive: true, act: onPublish },
      };
    }
    return {
      title: `Publish ${name}?`,
      body: <>It goes live and starts running on its trigger.</>,
      confirm: { label: "Publish", destructive: false, act: onPublish },
    };
  })();

  return (
    <AlertDialog open onOpenChange={(open) => !open && onCancel()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{content.title}</AlertDialogTitle>
          <AlertDialogDescription asChild>
            <div className="text-sm">{content.body}</div>
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>
            {content.confirm ? "Cancel" : "Close"}
          </AlertDialogCancel>
          {content.confirm ? (
            <AlertDialogAction
              disabled={busy}
              className={
                content.confirm.destructive
                  ? "bg-destructive text-white hover:bg-destructive/90"
                  : undefined
              }
              onClick={() => {
                onCancel();
                content.confirm?.act();
              }}
            >
              {content.confirm.label}
            </AlertDialogAction>
          ) : null}
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
