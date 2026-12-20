"use client";

/** HITL gate card for the RUNS plane (approval / otp / credential / input).
 *
 *  Lives here because runs is now its only consumer: chat moved to
 *  conversation_service_v1, whose clarification card is a different contract
 *  (`ClarificationItem[]`, no interaction id) — see
 *  features/conversation/components/clarification-card.tsx.
 *
 *  Still speaks the v0 `InteractionValue` shape from lib/sdk/contract/events.ts,
 *  which the runs plane also still uses. When runs migrates to the same AG-UI
 *  shape as v1, this card and that contract go with it. */

import { useMemo, useState } from "react";
import {
  ArrowRight,
  Check,
  CheckCircle2,
  Eye,
  EyeOff,
  Loader2,
  Plug,
  ShieldAlert,
} from "lucide-react";

import type { InteractionField, InteractionValue } from "@/lib/sdk/contract";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";
import { connectionCardStatus, type ConnectionCardStatusKey } from "@/lib/status";
import { useIntegrations } from "@/features/integrations/use-integrations";
import { useConnectionAccount } from "@/features/integrations/use-connection-account";
import {
  ConnectDialog,
  type ConnectTarget,
} from "@/features/integrations/connect-dialog";

export function InteractionCard({
  interaction,
  onRespond,
}: {
  interaction: InteractionValue;
  /** value is kind-specific: {action} | {values} | {otp} | {values, save} */
  onRespond: (
    interactionId: string,
    value: Record<string, unknown>,
  ) => Promise<void> | void;
}) {
  const [submitting, setSubmitting] = useState(false);
  const answered = interaction.status === "answered";
  const respond = async (value: Record<string, unknown>) => {
    if (submitting || answered) return;
    setSubmitting(true);
    try {
      await onRespond(interaction.interaction_id, value);
      setSubmitting(false);
    } catch {
      setSubmitting(false);
    }
  };
  const highRisk = interaction.risk_level === "high";
  return (
    <div className="flex justify-start">
      <div
        className={cn(
          "w-full max-w-[92%] rounded-2xl rounded-bl-sm border bg-card",
          highRisk
            ? "border-l-2 border-l-red-500 border-outline-variant/60"
            : "border-outline-variant/60",
        )}
      >
        <div className="flex items-start gap-2.5 px-4 pt-3.5">
          <ShieldAlert
            className={cn(
              "mt-0.5 size-4 shrink-0",
              highRisk ? "text-red-500" : "text-primary",
            )}
          />
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <h4 className="text-sm font-semibold text-on-surface">
                {interaction.title}
              </h4>
              {interaction.risk_level ? (
                <Badge
                  variant="outline"
                  className={cn(
                    "h-4 px-1.5 text-[10px] uppercase",
                    highRisk &&
                      "border-red-500/40 text-red-600 dark:text-red-400",
                  )}
                >
                  {interaction.risk_level}
                </Badge>
              ) : null}
              {answered ? (
                <Badge
                  variant="outline"
                  className="h-4 border-emerald-500/40 px-1.5 text-[10px] uppercase text-emerald-600 dark:text-emerald-400"
                >
                  Answered
                </Badge>
              ) : null}
            </div>
            {interaction.prompt && interaction.prompt !== interaction.title ? (
              <p className="mt-0.5 text-xs text-on-surface-variant">
                {interaction.prompt}
              </p>
            ) : null}
          </div>
        </div>
        <div className="px-4 pb-3.5 pt-3">
          {answered && interaction.response_text?.startsWith("Superseded") ? (
            <p className="text-xs text-on-surface-variant">
              {interaction.response_text}
            </p>
          ) : answered && interaction.legacy_kind === "connect_ref" ? (
            <ConnectionAnsweredSummary interaction={interaction} />
          ) : (
            <GateBody
              interaction={interaction}
              respond={respond}
              submitting={submitting}
              answered={answered}
            />
          )}
        </div>
      </div>
    </div>
  );
}

/** connect_ref's answered state isn't "an answer was submitted" — it's "these
 *  connections are now set up." List what was connected, not generic wording. */
function ConnectionAnsweredSummary({
  interaction,
}: {
  interaction: InteractionValue;
}) {
  const connectorFields = (interaction.fields ?? []).filter(
    isConnectionField,
  );
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-emerald-500/20 bg-emerald-500/10 px-3 py-2 text-sm text-on-surface">
      <div className="flex items-center gap-2 font-medium text-emerald-700 dark:text-emerald-300">
        <CheckCircle2 className="size-3.5 shrink-0" />
        <span>
          {connectorFields.length > 0
            ? `Connected: ${connectorFields.map((f) => f.label).join(", ")}`
            : "Connected"}
        </span>
      </div>
    </div>
  );
}

function responseValues(
  interaction: InteractionValue,
): Record<string, string> {
  const values = interaction.response?.values;
  if (!values || typeof values !== "object") return {};
  return values as Record<string, string>;
}

function GateBody({
  interaction,
  respond,
  submitting,
  answered,
}: {
  interaction: InteractionValue;
  respond: (value: Record<string, unknown>) => Promise<void>;
  submitting: boolean;
  answered: boolean;
}) {
  // "connect_ref" doesn't map to a stable InteractionKind (see agui_translator's
  // _interaction_kind), so it normalizes to kind:"input" with legacy_kind set —
  // a plain text field per missing ref is the wrong UI for a credential/
  // integration ref (typing text into it never actually creates a vault
  // credential); route it to a real connect flow instead.
  if (interaction.kind === "input" && interaction.legacy_kind === "connect_ref") {
    return (
      <ConnectionGate
        fields={interaction.fields ?? []}
        respond={respond}
        submitting={submitting}
      />
    );
  }
  switch (interaction.kind) {
    case "approval":
      return (
        <ApprovalGate
          interaction={interaction}
          respond={respond}
          submitting={submitting}
          answered={answered}
        />
      );
    case "otp":
      return (
        <OtpGate respond={respond} submitting={submitting} answered={answered} />
      );
    case "credential":
      return (
        <FieldGate
          fields={interaction.fields ?? []}
          respond={respond}
          submitting={submitting}
          secret
          dedupeLabel={interaction.prompt ?? interaction.title}
          answered={answered}
          initialValues={responseValues(interaction)}
        />
      );
    case "input":
    default:
      return (
        <FieldGate
          fields={interaction.fields ?? []}
          respond={respond}
          submitting={submitting}
          dedupeLabel={interaction.prompt ?? interaction.title}
          answered={answered}
          initialValues={responseValues(interaction)}
        />
      );
  }
}

function isConnectionField(field: InteractionField): boolean {
  return (
    field.type === "provider" ||
    field.type === "credential" ||
    field.type === "integration"
  );
}

/** connect_ref gate body. Provider fields are the current catalog-owned
 *  connection contract; credential/integration remain accepted for persisted
 *  cards created before that contract was introduced. */
function ConnectionGate({
  fields,
  respond,
  submitting,
}: {
  fields: InteractionField[];
  respond: (value: Record<string, unknown>) => Promise<void>;
  submitting: boolean;
}) {
  const [connectorFields, otherFields] = useMemo(
    () => [
      fields.filter(isConnectionField),
      fields.filter((field) => !isConnectionField(field)),
    ],
    [fields],
  );
  const { data } = useIntegrations();
  const accountQuery = useConnectionAccount();
  const connectorKey = (ref: string) => ref.split(":").pop() ?? ref;
  const [statusOverrides, setStatusOverrides] = useState<
    Record<string, ConnectionCardStatusKey>
  >({});

  const rows = useMemo(() => {
    const integrations = data?.items ?? [];
    return connectorFields.map((field) => {
      const integration = integrations.find(
        (i) => connectorKey(i.ref) === connectorKey(field.name),
      );
      return {
        field,
        integration,
        status: integration
          ? (statusOverrides[integration.connector] ?? integration.status)
          : undefined,
      };
    });
  }, [connectorFields, data?.items, statusOverrides]);
  const allConnected =
    rows.length > 0 && rows.every((r) => r.status === "connected");

  const [target, setTarget] = useState<ConnectTarget | null>(null);

  return (
    <div className="flex flex-col gap-2.5">
      {rows.map(({ field, integration, status }) => {
        const connected = status === "connected";
        const comingSoon = status === "coming_soon";
        return (
          <div
            key={field.name}
            className="flex items-center justify-between gap-3 rounded-lg border border-outline-variant bg-surface px-3 py-2"
          >
            <div className="flex items-center gap-2 text-sm text-on-surface">
              <Plug className="size-3.5 text-on-surface-variant" />
              {field.label}
            </div>
            {connected ? (
              <Badge
                variant="outline"
                className="h-5 gap-1 border-emerald-500/40 px-1.5 text-[10px] uppercase text-emerald-600 dark:text-emerald-400"
              >
                <CheckCircle2 className="size-3" />
                Connected
              </Badge>
            ) : comingSoon ? (
              <Badge
                variant="outline"
                className="h-5 border-outline-variant px-1.5 text-[10px] uppercase text-on-surface-variant"
              >
                Coming soon
              </Badge>
            ) : (
              <Button
 type="button"
                size="sm"
                variant="outline"
                disabled={!integration}
                onClick={() =>
                  integration &&
                  setTarget({
                    connector: integration.connector,
                    name: integration.name,
                  })
                }
              >
                Connect
              </Button>
            )}
          </div>
        );
      })}

      {otherFields.length > 0 ? (
        <FieldGate
          fields={otherFields}
          respond={respond}
          submitting={submitting}
        />
      ) : (
        <Button
 type="button"
          size="sm"
          disabled={submitting || !allConnected}
          onClick={() => void respond({ action: "continue" })}
          className="self-start"
        >
          {submitting ? (
            <Loader2 className="animate-spin" />
          ) : (
            <Check />
          )}
          Continue
        </Button>
      )}

      <ConnectDialog
        open={!!target}
        target={target}
        accountId={accountQuery.data}
        onClose={() => setTarget(null)}
        onStatus={(status) =>
          setStatusOverrides((current) => ({
            ...current,
            [status.connector]: connectionCardStatus(status.status),
          }))
        }
      />
    </div>
  );
}

function ApprovalGate({
  interaction,
  respond,
  submitting,
  answered,
}: {
  interaction: InteractionValue;
  respond: (value: Record<string, unknown>) => Promise<void>;
  submitting: boolean;
  answered: boolean;
}) {
  const options =
    interaction.options && interaction.options.length > 0
      ? interaction.options
      : [
          { id: "approve", label: "Approve", style: "primary" as const },
          { id: "reject", label: "Reject", style: "destructive" as const },
        ];
  const [busy, setBusy] = useState<string | null>(null);
  const response = interaction.response;
  const selectedId = !response
    ? null
    : typeof response.action === "string"
      ? response.action
      : typeof response.approved === "boolean"
        ? options.find((o) => o.style === (response.approved ? "primary" : "destructive"))
            ?.id ?? null
        : null;
  const toolArgs = interaction.tool_call?.args;
  const requestedChange =
    typeof toolArgs === "object" &&
    toolArgs !== null &&
    "instruction" in toolArgs &&
    typeof toolArgs.instruction === "string"
      ? toolArgs.instruction.trim()
      : "";
  return (
    <div className="space-y-3">
      {interaction.change_set ? (
        <WorkflowChangePreview changeSet={interaction.change_set} />
      ) : requestedChange ? (
        <div className="border-l-2 border-primary/35 pl-3">
          <p className="text-[11px] font-medium uppercase text-on-surface-variant">
            Requested change
          </p>
          <p className="mt-1 text-sm text-on-surface">{requestedChange}</p>
        </div>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {options.map((o) => {
          const isSelected = answered && o.id === selectedId;
          return (
            <Button
 key={o.id}
              size="sm"
              variant={
                answered
                  ? isSelected
                    ? "secondary"
                    : "outline"
                  : o.style === "primary"
                    ? "default"
                    : o.style === "destructive"
                      ? "destructive"
                      : "outline"
              }
              className={cn(answered && !isSelected && "opacity-40")}
              disabled={submitting || answered}
              onClick={() => {
                setBusy(o.id);
                void respond(o.value ?? { action: o.id });
              }}
            >
              {submitting && busy === o.id ? (
                <Loader2 className="animate-spin" />
              ) : isSelected ? (
                <Check />
              ) : null}
              {o.label}
              {isSelected ? " · Submitted" : ""}
            </Button>
          );
        })}
      </div>
    </div>
  );
}

function WorkflowChangePreview({
  changeSet,
}: {
  changeSet: NonNullable<InteractionValue["change_set"]>;
}) {
  const visible = changeSet.changes.slice(0, 6);
  return (
    <div className="border-l-2 border-primary/35 pl-3">
      <p className="text-[11px] font-medium uppercase text-on-surface-variant">
        Proposed changes
      </p>
      <p className="mt-1 text-sm font-medium text-on-surface">
        {changeSet.summary}
      </p>
      {visible.length > 0 ? (
        <div className="mt-2.5 space-y-2">
          {visible.map((change) => (
            <div key={`${change.operation}:${change.path}`} className="min-w-0">
              <p className="truncate text-xs font-medium text-on-surface">
                {change.label}
              </p>
              <div className="mt-0.5 flex min-w-0 items-center gap-1.5 text-xs text-on-surface-variant">
                <span className="min-w-0 truncate">
                  {formatChangeValue(change.before, "Not set")}
                </span>
                <ArrowRight className="size-3 shrink-0 text-outline" />
                <span className="min-w-0 truncate font-medium text-on-surface">
                  {formatChangeValue(change.after, "Removed")}
                </span>
              </div>
            </div>
          ))}
          {changeSet.changes.length > visible.length ? (
            <p className="text-xs text-on-surface-variant">
              +{changeSet.changes.length - visible.length} more changes
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function formatChangeValue(value: unknown, emptyLabel: string): string {
  if (value === null || value === undefined || value === "") return emptyLabel;
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

function OtpGate({
  respond,
  submitting,
  answered,
}: {
  respond: (value: Record<string, unknown>) => Promise<void>;
  submitting: boolean;
  answered: boolean;
}) {
  const [otp, setOtp] = useState("");
  const submit = (code: string) => {
    void respond({ otp: code });
  };
  return (
    <div className="flex items-center gap-2">
      <Input
        inputMode="numeric"
        maxLength={6}
        placeholder="••••••"
        value={answered ? "••••••" : otp}
        onChange={(e) => {
          const next = e.target.value.replace(/\D/g, "").slice(0, 6);
          setOtp(next);
          if (next.length === 6) submit(next);
        }}
        className="w-32 text-center font-mono tracking-[0.3em]"
        aria-label="One-time passcode"
        disabled={submitting || answered}
      />
      <Button
 size="sm"
        variant={answered ? "secondary" : "default"}
        disabled={submitting || answered || otp.length < 4}
        onClick={() => submit(otp)}
      >
        {answered ? (
          <Check />
        ) : submitting ? (
          <Loader2 className="animate-spin" />
        ) : null}
        {answered ? "Submitted" : "Verify"}
      </Button>
    </div>
  );
}

function FieldGate({
  fields,
  respond,
  submitting,
  secret = false,
  dedupeLabel,
  answered = false,
  initialValues,
}: {
  fields: InteractionField[];
  respond: (value: Record<string, unknown>) => Promise<void>;
  submitting: boolean;
  secret?: boolean;
  /** Card title/prompt — a field label identical to it is noise, so it's hidden. */
  dedupeLabel?: string | null;
  /** Renders the same form read-only with the submitted values, instead of
   *  swapping to a separate summary — the card should look the same before
   *  and after, just greyed out with "Submitted" in place of "Submit". */
  answered?: boolean;
  /** Seeds `values` on mount for an already-answered gate (e.g. history reload) —
   *  a live answer already has the typed values in state, so this only matters
   *  for the first-render-already-answered case. */
  initialValues?: Record<string, string>;
}) {
  const [values, setValues] = useState<Record<string, string>>(
    initialValues ?? {},
  );
  const [reveal, setReveal] = useState(false);
  const [save, setSave] = useState(true);
  const set = (name: string, v: string) =>
    setValues((s) => ({ ...s, [name]: v }));
  const missing = fields.some((f) => f.required && !values[f.name]?.trim());
  const disabled = submitting || answered;

  return (
    <form
      className="flex flex-col gap-2.5"
      onSubmit={(e) => {
        e.preventDefault();
        void respond(secret ? { values, save } : { values });
      }}
    >
      {fields.map((f) => {
        const isSecret = secret && /pass|secret|token|otp|key/i.test(f.name);
        return (
          <div key={f.name} className="grid gap-1">
            {f.label && f.label !== dedupeLabel ? (
              <Label
                htmlFor={`gate-${f.name}`}
                className="text-xs text-on-surface-variant"
              >
                {f.label}
                {f.required ? <span className="text-red-500"> *</span> : null}
              </Label>
            ) : null}
            {f.options && f.options.length > 0 ? (
              <select
                id={`gate-${f.name}`}
                value={values[f.name] ?? ""}
                onChange={(e) => set(f.name, e.target.value)}
                disabled={disabled}
                className="h-9 rounded-lg border border-outline-variant bg-surface px-3 text-sm text-on-surface outline-none focus:border-primary disabled:opacity-60"
              >
                <option value="" disabled>
                  Select…
                </option>
                {f.options.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            ) : (
              <div className="relative">
                <Input
                  id={`gate-${f.name}`}
                  type={
                    isSecret && !reveal
                      ? "password"
                      : f.type === "date"
                        ? "date"
                        : "text"
                  }
                  value={values[f.name] ?? ""}
                  onChange={(e) => set(f.name, e.target.value)}
                  required={f.required}
                  disabled={disabled}
                  className="disabled:opacity-60"
                />
                {isSecret ? (
                  <button
                    type="button"
                    onClick={() => setReveal((v) => !v)}
                    className="absolute top-1/2 right-2.5 -translate-y-1/2 text-on-surface-variant hover:text-on-surface"
                    aria-label={reveal ? "Hide" : "Show"}
                  >
                    {reveal ? (
                      <EyeOff className="size-3.5" />
                    ) : (
                      <Eye className="size-3.5" />
                    )}
                  </button>
                ) : null}
              </div>
            )}
          </div>
        );
      })}

      {secret && !answered ? (
        <label className="flex items-center gap-2 text-xs text-on-surface-variant">
          <input
            type="checkbox"
            checked={save}
            onChange={(e) => setSave(e.target.checked)}
            disabled={disabled}
          />
          Save securely to the credential vault
        </label>
      ) : null}

      <Button
 type="submit"
        size="sm"
        variant={answered ? "secondary" : "default"}
        disabled={disabled || missing}
        className="self-start">
        {answered ? (
          <Check />
        ) : submitting ? (
          <Loader2 className="animate-spin" />
        ) : (
          <Check />
        )}
        {answered ? "Submitted" : "Submit"}
      </Button>
    </form>
  );
}
