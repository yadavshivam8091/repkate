"use client";

/**
 * Accounts that must be linked before the workflow can run. Connecting opens the
 * same `ConnectDialog` the Integrations page uses, against live status.
 */

import { useMemo, useState } from "react";
import { CheckCircle2, Plug } from "lucide-react";

import type { ClarificationItem } from "@/lib/sdk/contract/agui";
import { connectionCardStatus, type ConnectionCardStatusKey } from "@/lib/status";
import type { ConnectionStatus } from "@/lib/sdk/connections/client";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useIntegrations } from "@/features/integrations/use-integrations";
import { useConnectionAccount } from "@/features/integrations/use-connection-account";
import {
  ConnectDialog,
  type ConnectTarget,
} from "@/features/integrations/connect-dialog";

interface ConnectionCardProps {
  items: ClarificationItem[];
}

/** `key` is the connector the backend asked for ("slack", "connector_ref:slack"). */
function connectorKey(value: string): string {
  return value.split(":").pop() ?? value;
}

/** Needed to publish or run — anything deferred to runtime can be linked later. */
function isRequired(item: ClarificationItem): boolean {
  return item.required || item.resolve_at === "provisioning";
}

export function ConnectionCard({ items }: ConnectionCardProps) {
  const { data } = useIntegrations();
  const accountQuery = useConnectionAccount();
  const [target, setTarget] = useState<ConnectTarget | null>(null);
  const [overrides, setOverrides] = useState<Record<string, ConnectionCardStatusKey>>({});

  const rows = useMemo(() => {
    const integrations = data?.items ?? [];
    return items.map((item) => {
      const integration = integrations.find(
        (candidate) => connectorKey(candidate.ref) === connectorKey(item.key),
      );
      return {
        item,
        integration,
        status: integration
          ? (overrides[integration.connector] ?? integration.status)
          : undefined,
      };
    });
  }, [items, data?.items, overrides]);

  if (rows.length === 0) return null;

  return (
    <div className="rounded-2xl bg-surface-container-lowest px-4 py-3.5">
      <p className="text-sm font-medium text-on-surface">
        {rows.length > 1 ? "Connect these accounts" : "Connect your account"}
      </p>

      <div className="mt-3 flex flex-col gap-2.5">
        {rows.map(({ item, integration, status }) => {
          const required = isRequired(item);
          return (
            <div
              key={item.key}
              className="flex items-center justify-between gap-3 rounded-lg border border-outline-variant bg-surface px-3 py-2"
            >
              <div className="flex min-w-0 items-center gap-2 text-sm text-on-surface">
                <Plug className="size-3.5 shrink-0 text-on-surface-variant" />
                <span className="min-w-0 truncate">
                  {required ? (
                    <span className="mr-0.5 text-primary" aria-hidden>
                      *
                    </span>
                  ) : null}
                  {integration?.name ?? item.question}
                  {!required ? (
                    <span className="ml-1 text-xs text-on-surface-variant/60">
                      (optional)
                    </span>
                  ) : null}
                </span>
              </div>
              {status === "connected" ? (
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
      </div>

      <ConnectDialog
        open={Boolean(target)}
        target={target}
        accountId={accountQuery.data}
        onClose={() => setTarget(null)}
        onStatus={(status: ConnectionStatus) =>
          setOverrides((current) => ({
            ...current,
            [status.connector]: connectionCardStatus(status.status),
          }))
        }
      />
    </div>
  );
}
