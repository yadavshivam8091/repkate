"use client";

import { Loader2 } from "lucide-react";

import type { ConnectionRequirementOut } from "@/lib/api/workflows";
import type { Schedule } from "@/lib/api/schedules";
import type { WorkflowJson } from "@/lib/sdk/contract/workflow-json";
import { ConfigurationTab } from "./configuration-tab";
import { FlowCanvas, type FlowCanvasProps } from "./graph/FlowCanvas";
import { currentSchedule, summarizeSchedule } from "./graph/schedule-summary";
import { LifecycleBar } from "./LifecycleBar";
import { PermissionsTab } from "./permissions-tab";

/**
 * The right pane: the canvas, or whichever tab is open over it.
 *
 * Split out of `BuildSessionScreen` — it is the screen's other half rather than
 * part of its wiring, and keeping the two in one file made a 1,300-line module
 * where the layout and the state machine were hard to tell apart.
 */
export function FlowPane({
  tab,
  workflow,
  composingLabel,
  progress,
  live,
  setupRequirementRefs,
  missingRequirements,
  connectionRequirements,
  schedules,
  hasPendingDraft,
  workflowId,
  onConnect,
  onSchedulesChange,
  onEditInstruction,
  onSelectStep,
  selectedStepId,
  rightInset,
  highlightIds,
  authoring,
  onRenameWorkflow,
}: {
  tab: string;
  workflow: WorkflowJson | null;
  composingLabel: string | null;
  /** Authoring has begun in this session — the panel never shows templates again. */
  progress: import("@/features/conversation/stream/state").TurnProgressState | null;
  live: boolean;
  setupRequirementRefs: Set<string>;
  missingRequirements: ConnectionRequirementOut[];
  connectionRequirements: ConnectionRequirementOut[];
  schedules: Schedule[];
  hasPendingDraft: boolean;
  workflowId: string | null;
  onConnect: (ref: string) => void;
  onSchedulesChange: (s: Schedule[]) => void;
  onEditInstruction: (content: string) => void;
  /** A node was clicked. The screen owns which step is selected, because both
   *  panes need it. */
  onSelectStep: (stepId: string) => void;
  /** Which step the inspector sheet is open on. */
  selectedStepId?: string | null;
  rightInset?: number;
  /** Step ids a persisted write just touched — their nodes glow briefly. */
  highlightIds?: ReadonlySet<string>;
  /** A `+` on a connection was clicked — insert before that step. */
  authoring: FlowCanvasProps["authoring"];
  onRenameWorkflow: (name: string) => void;
}) {
  if (!workflow) {
    // Only reachable once authoring has started: phase one owns the truly empty
    // state, at full width, and templates are the Library's job now — a gallery
    // inside the build pane was a second shop.
    return (
      <div className="flex h-full min-h-0 flex-col bg-surface text-on-surface-variant">
        <LifecycleBar progress={progress} live={live} hasWorkflow={Boolean(workflow)} />
        <div className="flex min-h-0 flex-1 items-center justify-center">
          {composingLabel ? (
            <div className="flex flex-col items-center gap-3">
              <Loader2 className="h-6 w-6 animate-spin text-primary" />
              <span className="text-sm">{composingLabel}</span>
            </div>
          ) : (
            <span className="px-6 text-center text-sm">
              Answer in the chat and your workflow will appear here.
            </span>
          )}
        </div>
      </div>
    );
  }
  if (tab === "flow") {
    return (
      <div className="flex h-full min-h-0 flex-col bg-surface">
        <LifecycleBar progress={progress} live={live} hasWorkflow={Boolean(workflow)} />
        <div className="min-h-0 flex-1">
          <FlowCanvas
            workflow={workflow}
            setupRequirementRefs={setupRequirementRefs}
            missingRequirements={missingRequirements}
            onConnect={onConnect}
            onEditInstruction={onEditInstruction}
            onSelectStep={onSelectStep}
            selectedStepId={selectedStepId}
            rightInset={rightInset}
            highlightIds={highlightIds}
            authoring={authoring}
            onRenameWorkflow={onRenameWorkflow}
            scheduleSummary={summarizeSchedule(
              currentSchedule(workflow, schedules, hasPendingDraft),
            )}
            panelLabel={workflow.name ?? composingLabel ?? null}
          />
        </div>
      </div>
    );
  }
  return (
    <div className="h-full min-h-0 overflow-y-auto bg-surface">
      {tab === "configuration" ? (
        <ConfigurationTab
          workflow={workflow}
          workflowId={workflowId}
          schedules={schedules}
          hasPendingDraft={hasPendingDraft}
          onSchedulesChange={onSchedulesChange}
        />
      ) : null}
      {tab === "permissions" ? (
        <PermissionsTab requirements={connectionRequirements} />
      ) : null}
    </div>
  );
}

