"use client";

import { PageHeading } from "@/components/ui/page-heading"
import { useMe, ME_KEY } from "@/lib/hooks/queries"

/**
 * Settings, as a horizontal tab strip over one card per tab.
 *
 * Four tabs, not six. Password & Security, Billing and Danger Zone are in the
 * reference set but have NO endpoints behind them (`user_service` exposes only
 * an email-link password reset, there is no billing module, and ownership
 * transfer exists only as a recovery flow). A tab of controls that cannot work
 * is worse than a tab that is not there yet — a Delete Account button that
 * silently does nothing is the dangerous kind of placeholder.
 *
 * Everything here uses the shared layer: Button and Input at their scale
 * sizes, theme tokens for colour, `rule-ticks` from globals.css for the group
 * seams. No local status maps and no hand-rolled control heights.
 */

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Bell,
  Building2,
  Eye,
  EyeOff,
  Save,
  ShieldCheck,
  TriangleAlert,
  UserRound,
  type LucideIcon,
} from "lucide-react";

import { updateProfile } from "@/lib/api/settings";
import {
  cancelAccountDeletion,
  changePassword,
  getNotificationPrefs,
  removeNonOwnerMembers,
  requestAccountDeletion,
  updateNotificationPrefs,
  type NotificationPrefs,
} from "@/lib/api/user-management";
import { ApiError } from "@/lib/api/client";
import { useSettings } from "@/features/settings/use-settings";
import { UserManagementSettings } from "@/features/settings/team/user-management";
import { AppearanceSettings } from "@/features/settings/appearance";
import { PageLoading } from "@/components/ui/async-states";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";

type TabId =
  | "general"
  | "profile"
  | "security"
  | "notifications"
  | "team"
  | "danger";

const TABS: { id: TabId; label: string }[] = [
  { id: "general", label: "General" },
  { id: "profile", label: "Profile" },
  { id: "security", label: "Password & Security" },
  { id: "notifications", label: "Notifications" },
  { id: "team", label: "Team" },
  { id: "danger", label: "Danger Zone" },
];

type FormState = {
  fullName: string;
  email: string;
  phone: string;
  businessName: string;
  gstNumber: string;
  state: string;
};

const EMPTY_FORM: FormState = {
  fullName: "",
  email: "",
  phone: "",
  businessName: "",
  gstNumber: "",
  state: "",
};

export function SettingsScreen() {
  const { data } = useSettings();
  const [tab, setTab] = useState<TabId>("general");
  const [form, setForm] = useState<FormState>(EMPTY_FORM);

  useEffect(() => {
    if (!data) return;
    setForm({
      fullName: data.profile.fullName,
      email: data.profile.email,
      phone: data.profile.phone,
      businessName: data.business.name,
      gstNumber: data.business.gstNumber,
      state: data.business.state,
    });
  }, [data]);

  return (
    <div className="flex w-full flex-col gap-5 px-6 py-8 md:px-10">
      <PageHeading
        title="Settings"
        description="Manage your account, profile and notification preferences."
      />

      {/* The rail is the grey; the ACTIVE tab is the raised white pill. A dark
          filled pill (what this had) reads as a primary action rather than as
          "you are here". */}
      <div className="flex flex-wrap gap-1 rounded-xl bg-surface-container/70 p-1.5">
        {TABS.map((entry) => (
          <button
            key={entry.id}
            type="button"
            onClick={() => setTab(entry.id)}
            aria-pressed={tab === entry.id}
            className={cn(
              "flex h-8 items-center rounded-lg px-3 text-sm transition-colors",
              tab === entry.id
                ? "bg-card font-medium text-on-surface shadow-sm"
                : "text-on-surface-variant hover:text-on-surface",
            )}
          >
            {entry.label}
          </button>
        ))}
      </div>

      {!data ? (
        <PageLoading className="py-20" />
      ) : tab === "general" ? (
        <GeneralTab form={form} />
      ) : tab === "profile" ? (
        <ProfileTab form={form} setForm={setForm} />
      ) : tab === "security" ? (
        <SecurityTab email={form.email} />
      ) : tab === "notifications" ? (
        <NotificationsTab />
      ) : tab === "danger" ? (
        <DangerZoneTab />
      ) : (
        <UserManagementSettings />
      )}
    </div>
  );
}

/**
 * The settings card: a centred column with a glyph-and-subtitle header and an
 * optional in-card footer for its actions.
 *
 * Not `SectionCard` — that one is a panel INSIDE a page (dashboard, run page),
 * so its header is a dense title bar. A settings card is the page's whole
 * content, so it carries the title, the sentence under it, and the buttons that
 * commit it.
 */
function SettingsCard({
  icon: Icon,
  title,
  description,
  footer,
  children,
}: {
  icon: LucideIcon;
  title: string;
  description: string;
  footer?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <div className="mx-auto w-full max-w-3xl">
      {/* The same double-framed card the workflow detail page uses: a white
          bordered FRAME holding a grey inset panel. The frame carries the
          header and the actions; the panel carries the content. */}
      <div className="card-raised flex flex-col rounded-xl border border-outline-variant bg-card p-2.5">
        <div className="flex flex-col gap-1 px-3.5 pb-3 pt-2.5">
          <div className="flex items-center gap-2.5">
            <span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
              <Icon className="size-4" />
            </span>
            <h2 className="ui-panel-title">{title}</h2>
          </div>
          <p className="text-body-sm text-on-surface-variant">{description}</p>
        </div>

        {/* Inputs get `bg-card` here rather than at every call site: the panel
            is grey, and a transparent input on grey reads as disabled. */}
        <div className="flex flex-col gap-6 rounded-lg bg-surface-container px-4 py-4 [&_input]:bg-card [&_textarea]:bg-card">
          {children}
        </div>

        {footer ? (
          <div className="flex items-center justify-end gap-2 px-3.5 pb-1 pt-3">{footer}</div>
        ) : null}
      </div>
    </div>
  );
}

/** A labelled band inside the card, separated by the tick rule rather than a
 *  solid hairline — a seam between groups, not a box around each one. */
function Group({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-col gap-2 first:-mt-1">
        <span className="rule-ticks w-full" aria-hidden />
        <span className="ui-label uppercase tracking-wide">{label}</span>
      </div>
      {children}
    </section>
  );
}

function Field({
  label,
  hint,
  className,
  children,
}: {
  label: string;
  hint?: string;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    // flex-col, NOT grid: a grid stretches its rows to fill the cell, so a field
    // WITH a hint (three rows) and one without (two rows) sized their inputs
    // differently — which is why Full name and Email sat at different heights.
    // Flex keeps each child at its natural height and packs from the top.
    <div className={cn("flex min-w-0 flex-col gap-1.5", className)}>
      <Label className="text-on-surface">{label}</Label>
      {children}
      {hint ? <span className="text-xs text-on-surface-variant">{hint}</span> : null}
    </div>
  );
}

/** A password input with its own reveal toggle.
 *
 *  Per-field, not one switch for the form: confirming a password you cannot see
 *  is the point of the confirm box, and revealing all three at once defeats it.
 *  The button is `tabIndex={-1}` so tabbing runs straight down the form. */
function PasswordField({
  label,
  hint,
  value,
  onChange,
  autoComplete,
  className,
}: {
  label: string;
  hint?: string;
  value: string;
  onChange: (value: string) => void;
  autoComplete: string;
  className?: string;
}) {
  const [shown, setShown] = useState(false);
  return (
    <Field label={label} hint={hint} className={className}>
      <div className="relative">
        <Input
          size="lg"
          type={shown ? "text" : "password"}
          autoComplete={autoComplete}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="pr-10"
        />
        <button
          type="button"
          tabIndex={-1}
          onClick={() => setShown((v) => !v)}
          aria-label={shown ? `Hide ${label}` : `Show ${label}`}
          className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md p-1 text-on-surface-variant transition-colors hover:text-on-surface"
        >
          {shown ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
        </button>
      </div>
    </Field>
  );
}

/* ───────────────────────────── General ───────────────────────────── */

function GeneralTab({ form }: { form: FormState }) {
  const t = useTranslations("settings");

  return (
    <SettingsCard
      icon={Building2}
      title="General Settings"
      description="Manage your account configuration"
    >
        <Group label="Account">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label={t("account.businessName")}
              className="sm:col-span-2"
              hint="Set when the account was created — editing it needs an account endpoint that does not exist yet."
            >
              <Input size="lg" value={form.businessName} readOnly />
            </Field>
            <Field label={t("account.gst")}>
              <Input size="lg" value={form.gstNumber} readOnly />
            </Field>
            <Field label={t("account.state")}>
              <Input size="lg" value={form.state} readOnly />
            </Field>
          </div>
        </Group>

        {/* Theme and palette persist the moment they are clicked, so this group
            carries no Save of its own. */}
      <Group label="Appearance & region">
        <AppearanceSettings />
      </Group>
    </SettingsCard>
  );
}

/* ───────────────────────────── Profile ───────────────────────────── */

function ProfileTab({
  form,
  setForm,
}: {
  form: FormState;
  setForm: React.Dispatch<React.SetStateAction<FormState>>;
}) {
  const t = useTranslations("settings");
  const [saving, setSaving] = useState(false);
  const set = (key: keyof FormState) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm((s) => ({ ...s, [key]: e.target.value }));

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    const [firstName, ...rest] = form.fullName.trim().split(" ");
    try {
      await updateProfile({
        first_name: firstName || null,
        last_name: rest.join(" ") || null,
        phone: form.phone || null,
      });
      toast.success(t("account.saved"));
    } catch {
      toast.error("Failed to save profile");
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={(e) => void handleSubmit(e)}>
      <SettingsCard
        icon={UserRound}
        title="Profile Settings"
        description="Manage your personal information"
        footer={
          <Button type="submit" disabled={saving}>
            <Save />
            {t("account.save")}
          </Button>
        }
      >
        <Group label="Identity">
          <div className="flex flex-col gap-5 sm:flex-row">
            <Avatar className="size-16 shrink-0">
              <AvatarFallback className="bg-primary text-lg font-semibold text-on-primary">
                {initials(form.fullName)}
              </AvatarFallback>
            </Avatar>
            <div className="grid flex-1 gap-4 sm:grid-cols-2">
              <Field label={t("account.fullName")}>
                <Input size="lg" value={form.fullName} onChange={set("fullName")} />
              </Field>
              {/* Email is the login identity; changing it needs a verification
                  flow that does not exist, so it is shown, not edited. */}
              <Field label={t("account.email")} hint="Used to sign in">
                <Input size="lg" value={form.email} readOnly />
              </Field>
              <Field label={t("account.phone")}>
                <Input size="lg" value={form.phone} onChange={set("phone")} />
              </Field>
            </div>
          </div>
        </Group>
      </SettingsCard>
    </form>
  );
}

/* ─────────────────────────── Notifications ─────────────────────────── */

/**
 * Channels and events, in two groups — NOT the event×channel matrix from the
 * reference. `GET /auth/settings/notifications` returns two channel switches
 * and three event switches as independent booleans; there is no per-pair flag,
 * so a matrix would need 6 cells backed by 5 values and two of them would have
 * to lie. Two honest groups, and the matrix lands when the pairs do.
 */
function NotificationsTab() {
  const queryClient = useQueryClient();
  const prefsQuery = useQuery({
    queryKey: ["notification-prefs"],
    queryFn: getNotificationPrefs,
  });

  const CHANNELS: { key: keyof NotificationPrefs; title: string; description: string }[] = [
    {
      key: "email_enabled",
      title: "Email",
      description: "Send the events below to your email address.",
    },
    {
      key: "in_app_enabled",
      title: "In-app",
      description: "Show them in the notifications panel inside Repkate.",
    },
  ];

  const EVENTS: { key: keyof NotificationPrefs; title: string; description: string }[] = [
    {
      key: "run_failed",
      title: "Run failed",
      description: "A workflow run stopped with an error.",
    },
    {
      key: "run_completed",
      title: "Run completed",
      description: "A workflow run finished successfully.",
    },
    {
      key: "deploy_failed",
      title: "Deploy failed",
      description: "Publishing a workflow version failed.",
    },
  ];

  const mutation = useMutation({
    mutationFn: updateNotificationPrefs,
    onMutate: async (partial) => {
      await queryClient.cancelQueries({ queryKey: ["notification-prefs"] });
      const previous = queryClient.getQueryData<NotificationPrefs>(["notification-prefs"]);
      if (previous) {
        queryClient.setQueryData<NotificationPrefs>(["notification-prefs"], {
          ...previous,
          ...partial,
        });
      }
      return { previous };
    },
    onError: (_error, _partial, context) => {
      if (context?.previous) {
        queryClient.setQueryData(["notification-prefs"], context.previous);
      }
      toast.error("Failed to save preferences");
    },
    onSuccess: (updated) => {
      queryClient.setQueryData(["notification-prefs"], updated);
    },
  });

  const prefs = prefsQuery.data;

  return (
    <SettingsCard
      icon={Bell}
      title="Notifications"
      description="Choose how and when you get notified"
    >
      {!prefs ? (
        <PageLoading className="py-10" />
      ) : (
        <>
          <Group label="Channels">
            <ToggleRows
              rows={CHANNELS}
              prefs={prefs}
              pending={mutation.isPending}
              onChange={(key, value) => mutation.mutate({ [key]: value })}
            />
          </Group>
          <Group label="Events">
            <ToggleRows
              rows={EVENTS}
              prefs={prefs}
              pending={mutation.isPending}
              onChange={(key, value) => mutation.mutate({ [key]: value })}
            />
          </Group>
        </>
      )}
    </SettingsCard>
  );
}

function ToggleRows({
  rows,
  prefs,
  pending,
  onChange,
}: {
  rows: { key: keyof NotificationPrefs; title: string; description: string }[];
  prefs: NotificationPrefs;
  pending: boolean;
  onChange: (key: keyof NotificationPrefs, value: boolean) => void;
}) {
  return (
    <div className="divide-y divide-outline-variant/50 overflow-hidden rounded-xl border border-outline-variant bg-card">
      {rows.map((row) => (
        <div key={row.key} className="flex items-center justify-between gap-4 px-4 py-3">
          <div className="min-w-0">
            <p className="text-sm font-medium text-on-surface">{row.title}</p>
            <p className="text-xs text-on-surface-variant">{row.description}</p>
          </div>
          <Toggle
            checked={prefs[row.key]}
            disabled={pending}
            label={row.title}
            onChange={(value) => onChange(row.key, value)}
          />
        </div>
      ))}
    </div>
  );
}

/* ───────────────────── Password & Security ───────────────────── */

/**
 * The signed-in password change, and nothing it cannot actually do.
 *
 * `POST /auth/me/password` requires the current password even though the
 * session already proves identity — a stolen session must not be enough to
 * lock the owner out. 2FA and active sessions are absent because no endpoint
 * serves them; the note says so rather than showing dead toggles.
 */
function SecurityTab({ email }: { email: string }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [saving, setSaving] = useState(false);

  const mismatch = confirm.length > 0 && next !== confirm;
  const tooShort = next.length > 0 && next.length < 8;
  const ready = current.length > 0 && next.length >= 8 && next === confirm;

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!ready || saving) return;
    setSaving(true);
    try {
      await changePassword({ current_password: current, new_password: next });
      setCurrent("");
      setNext("");
      setConfirm("");
      toast.success("Password changed");
    } catch (error) {
      // 401 is the expected failure — a wrong current password, not an outage.
      toast.error(
        error instanceof ApiError && error.status === 401
          ? "That current password is not right"
          : "Could not change the password",
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={(e) => void handleSubmit(e)}>
      <SettingsCard
        icon={ShieldCheck}
        title="Password & Security"
        description="Manage your password, and see what this build can and cannot do yet"
        footer={
          <Button type="submit" disabled={!ready || saving}>
            <ShieldCheck />
            {saving ? "Changing…" : "Change password"}
          </Button>
        }
      >
        <Group label="Login email">
          <Field
            label="Email"
            hint="Changing the login address needs a verification flow that does not exist yet."
          >
            <Input size="lg" value={email} readOnly />
          </Field>
        </Group>

        <Group label="Password">
          <div className="grid gap-4 sm:grid-cols-2">
            <PasswordField
              label="Current password"
              className="sm:col-span-2"
              autoComplete="current-password"
              value={current}
              onChange={setCurrent}
            />
            <PasswordField
              label="New password"
              hint={tooShort ? "At least 8 characters" : undefined}
              autoComplete="new-password"
              value={next}
              onChange={setNext}
            />
            <PasswordField
              label="Confirm new password"
              hint={mismatch ? "These do not match" : undefined}
              autoComplete="new-password"
              value={confirm}
              onChange={setConfirm}
            />
          </div>
          <p className="text-xs text-on-surface-variant">
            Two-factor authentication and active-session management need endpoints that do not
            exist yet — they are not shown rather than shown inert.
          </p>
        </Group>
      </SettingsCard>
    </form>
  );
}

/* ──────────────────────────── Danger Zone ──────────────────────────── */

/**
 * Only the irreversible actions that are actually wired.
 *
 * Deletion is a REQUEST with a reversible window (the account row is flagged,
 * nothing is destroyed on the call), and removing members SUSPENDS them so the
 * membership row survives as the record of who had access. Export and the
 * reference's password-confirmed ownership transfer have no endpoints — stated,
 * not faked.
 */
function DangerZoneTab() {
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState<"delete" | "members" | null>(null);
  const meQuery = useMe();
  const isOwner = meQuery.data?.membership?.role_key === "owner";
  const pendingDeletion = meQuery.data?.account?.status === "deletion_requested";

  const deletionMutation = useMutation({
    mutationFn: requestAccountDeletion,
    onSuccess: () => {
      toast.success("Deletion requested — you can still cancel it");
      void queryClient.invalidateQueries({ queryKey: ME_KEY });
    },
    onError: () => toast.error("Could not request deletion"),
  });

  const cancelMutation = useMutation({
    mutationFn: cancelAccountDeletion,
    onSuccess: () => {
      toast.success("Deletion cancelled");
      void queryClient.invalidateQueries({ queryKey: ME_KEY });
    },
    onError: () => toast.error("Could not cancel the deletion"),
  });

  const removeMembersMutation = useMutation({
    mutationFn: removeNonOwnerMembers,
    onSuccess: (result) => {
      toast.success(
        result.removed === 0
          ? "No members needed removing"
          : `Access revoked for ${result.removed} member${result.removed === 1 ? "" : "s"}`,
      );
      void queryClient.invalidateQueries({ queryKey: ["user-management", "members"] });
    },
    onError: () => toast.error("Could not remove members"),
  });

  return (
    <SettingsCard
      icon={TriangleAlert}
      title="Danger Zone"
      description="These actions are irreversible. Please read carefully before proceeding."
    >
      <div className="flex items-start gap-2 rounded-xl border border-destructive/25 bg-destructive/5 px-4 py-3">
        <TriangleAlert className="mt-0.5 size-4 shrink-0 text-destructive" />
        <p className="text-sm text-on-surface">
          These actions affect the whole account. Only the owner can run them.
        </p>
      </div>

      {!isOwner ? (
        <p className="text-sm text-on-surface-variant">
          You are not the owner of this account, so these actions are unavailable.
        </p>
      ) : (
        <div className="divide-y divide-outline-variant/60 overflow-hidden rounded-xl border border-outline-variant bg-card">
          <DangerRow
            title="Remove all non-owner members"
            description="Revokes access for everyone except owners and you. Workflows and their history stay."
            action={
              confirming === "members" ? (
                <div className="flex gap-2">
                  <Button variant="outline" size="sm" onClick={() => setConfirming(null)}>
                    Cancel
                  </Button>
                  <Button
                    size="sm"
                    variant="destructive"
                    disabled={removeMembersMutation.isPending}
                    onClick={() => {
                      removeMembersMutation.mutate();
                      setConfirming(null);
                    }}
                  >
                    Yes, revoke access
                  </Button>
                </div>
              ) : (
                <Button variant="outline" size="sm" onClick={() => setConfirming("members")}>
                  Remove all members
                </Button>
              )
            }
          />

          <DangerRow
            title="Delete account"
            description={
              pendingDeletion
                ? "Deletion is requested. Nothing has been removed yet — you can still cancel."
                : "Flags the account for deletion. Reversible until an operator completes it."
            }
            action={
              pendingDeletion ? (
                <Button
                  variant="outline"
                  size="sm"
                  disabled={cancelMutation.isPending}
                  onClick={() => cancelMutation.mutate()}
                >
                  Cancel deletion
                </Button>
              ) : confirming === "delete" ? (
                <div className="flex gap-2">
                  <Button variant="outline" size="sm" onClick={() => setConfirming(null)}>
                    Cancel
                  </Button>
                  <Button
                    size="sm"
                    variant="destructive"
                    disabled={deletionMutation.isPending}
                    onClick={() => {
                      deletionMutation.mutate();
                      setConfirming(null);
                    }}
                  >
                    Yes, request deletion
                  </Button>
                </div>
              ) : (
                <Button variant="destructive" size="sm" onClick={() => setConfirming("delete")}>
                  Delete account
                </Button>
              )
            }
          />
        </div>
      )}

      <p className="text-xs text-on-surface-variant">
        Data export and ownership transfer are not here: export has no endpoint, and transfer runs
        through the ownership-recovery flow rather than a password-confirmed dialog.
      </p>
    </SettingsCard>
  );
}

function DangerRow({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
      <div className="min-w-0">
        <p className="text-sm font-medium text-on-surface">{title}</p>
        <p className="text-xs text-on-surface-variant">{description}</p>
      </div>
      {action}
    </div>
  );
}

/** Themed on/off switch (no ui/switch primitive exists yet). */
function Toggle({
  checked,
  onChange,
  label,
  disabled = false,
}: {
  checked: boolean;
  onChange: (value: boolean) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cn(
        "relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors disabled:cursor-not-allowed disabled:opacity-60",
        checked ? "bg-primary" : "bg-surface-container-highest",
      )}
    >
      <span
        className={cn(
          "inline-block size-5 transform rounded-full bg-white shadow transition-transform",
          checked ? "translate-x-[22px]" : "translate-x-0.5",
        )}
      />
    </button>
  );
}

function initials(name: string) {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "U";
  return (parts[0][0] + (parts[1]?.[0] ?? "")).toUpperCase();
}
