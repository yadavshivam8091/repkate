# RepKate Web Platform — Pages & Features

A reference of every page (route) in `repkate-web-platform`, the feature
component each one renders, and what the user does there.

> **App in one line:** RepKate lets back-office teams build and run AI agents that
> automate browser-based workflows (GST filing, downloads, portal logins). Users
> describe a task in plain language, the agent builds a workflow, and they monitor
> live runs — with human-in-the-loop steps (OTP, approvals) when needed.

---

## Route map at a glance

```
app/
├── (auth)/                     ← logged-out shell (centered card, no sidebar)
│   ├── login                   /login
│   ├── signup                  /signup
│   └── callback                /callback         (OAuth return handler)
│
├── invitations/accept          /invitations/accept   (standalone, token-gated)
│
├── (dashboard)/                ← main app shell (expanded sidebar + topbar)
│   ├── page                    /                 New Workflow (home)
│   ├── dashboard               /dashboard        Analytics
│   ├── workflows               /workflows        Saved workflows
│   ├── templates               /templates        Template gallery
│   │   └── [id]                /templates/:id    Template preview
│   ├── runs                    /runs             Runs list/dashboard
│   ├── integrations            /integrations     Connectors, profiles, credentials
│   │   └── connectors          /integrations/connectors   Connector browser
│   ├── chat/[id]               /chat/:id         Build session (author a workflow)
│   └── settings                /settings         Account / notifications / team
│
└── (run-view)/                 ← focused shell (sidebar collapsed, full-height)
    └── runs/[runId]            /runs/:runId      Live run monitor
```

Two things share the sidebar shell differently:
- **`(dashboard)`** — sidebar expanded; the everyday app.
- **`(run-view)`** — sidebar collapsed to its icon rail (`defaultOpen={false}`) and a
  fixed-height `h-screen` container, so the run monitor's three panels scroll
  independently for a full-screen "watch it work" experience.

---

## 1. Authentication

### `/login` → `LoginForm`
**File:** `app/(auth)/login/page.tsx` · `features/auth/login.tsx`
Email + password sign-in (zod-validated) plus **Continue with Google** OAuth. Reads
`?callbackUrl` and `?error` query params; `safeCallbackUrl()` sanitises redirect
targets (blocks open redirects and login/signup loops). Friendly error mapping for
`CredentialsSignin` / `AccessDenied`.

### `/signup` → `SignupWizard`
**File:** `app/(auth)/signup/page.tsx` · `features/auth/signup.tsx`
Multi-step new-account wizard.

### `/callback` → OAuth handler
**File:** `app/(auth)/callback/page.tsx`
No UI to speak of — a spinner. Reads `?code&state` from the provider redirect, pulls
the provider name from `sessionStorage`, and signs in via Auth.js `CredentialsProvider`
(`mode=oauth-callback`). The backend exchanges the code and returns a TokenPair, then
the user is routed to `/dashboard` (or `/signup` if `is_new_user`).

### `/invitations/accept` → invite acceptance
**File:** `app/invitations/accept/page.tsx`
Standalone (outside both shells). Resolves an invitation token, then collects first
name, last name, and a password (zod rules: 8+ chars, upper/lower/digit) to finish
provisioning the invited teammate and sign them in.

---

## 2. Workflow authoring

### `/` → `NewWorkflowScreen` (home)
**File:** `app/(dashboard)/page.tsx` · `features/workflow/create/index.tsx`
The landing screen. Two stacked pieces:
- **`NewWorkflowComposer`** — a rich text composer where the user types what they want
  the agent to do (with `@`-style suggestion popups). Submitting calls
  `useStartWorkflow().startFromText` → kicks off a build session.
- **`TemplatesGrid`** (`variant="home"`) — a one-row strip of starter templates with a
  "Build Your Own" affordance and the enterprise promo banner.

### `/chat/[id]` → `BuildSessionScreen`
**File:** `app/(dashboard)/chat/[id]/page.tsx` · `features/workflow/build-session/`
The conversational **author** experience. The left nav auto-collapses to focus the
session. Layout is two-pane:
- **ChatPane** — the assistant ("Priya") narrates as it builds the workflow step by
  step (simulating `STEP_STARTED → STATE_SNAPSHOT` streaming). A checklist reveals
  steps one at a time as `done / active / pending`.
- **FlowPane** (`FlowStepper`) — opens once all steps are revealed. Tabs:
  - **Configuration** — inputs + schedule for the workflow.
  - **Permissions** — connected refs (profiles/credentials) each step needs; user wires
    up any missing connections inline.

This is where a plain-text request becomes a structured `WorkflowJson` draft.

### `/templates` → `TemplatesGrid`
**File:** `app/(dashboard)/templates/page.tsx` · `features/workflow/create/templates/`
Full template gallery with sticky category filter chips, a typewriter subtitle, and an
enterprise promo banner. **Use** (`startTemplate`) launches a build session pre-seeded
from the template; **Preview** (`previewTemplate`) opens the detail page.

### `/templates/[id]` → `TemplatePreviewPage`
**File:** `app/(dashboard)/templates/[id]/page.tsx` · `features/workflow/template-preview/`
Full preview of one template (fetched by id via React Query: `getTemplate` +
`getTemplatePreview`). Shows the step sequence, descriptive content blocks with
illustrations, and a **Set up** CTA that starts the workflow. Skeleton while loading,
not-found fallback otherwise.

### `/workflows` → `EmptyOnboarding` (variant `workflow`)
**File:** `app/(dashboard)/workflows/page.tsx` · `features/workflow/empty.tsx`
The saved-workflows list. Currently shows the empty/onboarding state — "No workflows
yet" with primary/secondary CTAs to create one. (The same `EmptyOnboarding` component
also backs an empty-runs variant.)

---

## 3. Monitoring & operations

### `/dashboard` → `AnalyticsDashboard`
**File:** `app/(dashboard)/dashboard/page.tsx` · `features/dashboard/`
Analytics & operational overview. `DashboardViewTabs` switch between views;
`operational-cards.tsx` renders the metric/health cards. Data via `use-dashboard.ts`.

### `/runs` → Runs dashboard
**File:** `app/(dashboard)/runs/page.tsx`
The runs list. Top **stats bar** (total runs, success rate, avg duration, active
agents), **filter tabs** (All / Running / Completed / Failed), and a **table** with:
workflow + run id, started time, duration, a thin **step-progress bar** (`N/N`), and a
**status badge** (dot + pill). Pagination + bottom insight cards (Operational Health,
AI Optimization Tip). Clicking a row navigates to the live run monitor. Colors use the
app's Material-3 tokens: Completed→`primary`, Failed→`error`, Running→`tertiary`.

### `/runs/[runId]` → `RunMonitorView`  *(run-view shell)*
**File:** `app/(run-view)/runs/[runId]/page.tsx` · `features/runs/index.tsx`
The live **run monitor** — full-screen, three independently-scrolling panels:
- **Left** — step list with status indicators + a timestamped activity log.
- **Center** — collapsible **browser preview** (the agent's live view; minimizable for
  jobs that don't need a browser) and, below it, the run's **artifacts** (downloadable
  outputs — xlsx/pdf/csv with size + description).
- **Right** — **Action Required** panel, rendered *only* when a step `needsInput` (e.g.
  enter OTP, with a WhatsApp "reply there to resume" notice). Hidden otherwise.

`?state=running` shows the running variant; default is waiting-for-input. Footer shows
run state, current step, elapsed time, and progress.

---

## 4. Integrations

### `/integrations` → `IntegrationsScreen`
**File:** `app/(dashboard)/integrations/page.tsx` · `features/integrations/index.tsx`
The connect-your-stack hub. Sections, top to bottom:
- **Getting-started banner** — shown only when nothing is set up yet. A light teal hero
  ("Ready to connect Autonoma?") plus three cards: Configure Profiles, Connect Tools,
  Manage Credentials (locked until the first two are done).
- **Connector Credits** — Gmail / Slack / WhatsApp / Google Drive cards with
  connected-state dot, linked-account line, and Connect/Manage buttons. Header has a
  **Browse more connectors** button → `/integrations/connectors`.
- **Profiles** — agent login profiles (e.g. GST Profile) for portal workflows. Empty
  state is a dashed "No Profiles Configured" card; configured state shows profile cards
  with a **Runtime Only** toggle and Configure / View Logs / Add Custom Profile.
- **Credentials** — empty state is a dashed "No Credentials Found" card; configured
  state shows credential cards (OAuth 2.0 Flow / Direct API Keys) with masked,
  reveal-on-click fields, env badges (Production/Staging), and Test Connection / Edit /
  Rotate Key actions.

The view is interactive: connecting a tool / creating a profile / adding a credential
flips each section into its configured form and dismisses the getting-started banner.

### `/integrations/connectors` → `ConnectorBrowserScreen`
**File:** `app/(dashboard)/integrations/connectors/page.tsx` · `features/integrations/connector-browser.tsx`
A searchable catalog of all available connectors. Search box + category filter chips
(All / Finance / Communication / Storage / Government / Payments) over a grid of
connector cards (icon, description, connection type — Guided Login / OAuth 2.0 / Direct
API Keys — and a connected badge). Connectors span finance (Tally, Zoho, QuickBooks),
comms (Gmail, Slack, WhatsApp), storage (Drive, OneDrive, S3), government (GST, TRACES,
MCA), and payments (Razorpay, Stripe). "Back" returns to `/integrations`.

---

## 5. Settings

### `/settings` → `SettingsScreen`
**File:** `app/(dashboard)/settings/page.tsx` · `features/settings/index.tsx`
Tabbed settings with three panels:
- **Account** — profile/account details.
- **Notifications** — per-event notification toggles.
- **Team** — teammates table + invite management (`features/settings/team/`).

Data via `use-settings.ts`.

---

## Shared shell & navigation

- **Sidebar** (`components/layout/Sidebar.tsx`, config in `lib/navigation.ts` +
  `mock/app-shell.json`):
  - **Primary nav:** New Workflow (`/`), Dashboard, Workflows, Templates, Runs,
    Integrations.
  - **Footer nav:** Live run (→ `/runs`), Settings.
  - **Brand:** "RepKate · Enterprise AI". **Topbar:** search (`⌘K`) + notifications.
- **Theme:** teal `--primary #005c55` Material-3 token system (see `app/globals.css`);
  custom UI uses surface/role tokens (`text-on-surface`, `bg-surface-container-*`,
  `border-outline-variant`, `tertiary`, `error`).
- **Data:** mock JSON fixtures under `mock/` (`app-shell`, `runs-list`, `run-detail`,
  `dashboard`, `home-composer`) drive the UI today; real data arrives via the SDK +
  AG-UI SSE stream (see `docs/FRONTEND_INTEGRATION.md`).

> **Security note:** `NEXT_PUBLIC_BYPASS_AUTH=true` is **dev-only**. The middleware has a
> hard guard (`process.env.NODE_ENV !== "production"`) and must never ship to production.
