/**
 * A tool call, in the person's words — the line under the progress headline
 * that says what the agent is doing right now. Null means not worth a line.
 * Args arrive after the call starts, so the same name is described twice:
 * once bare, once with what it was called with.
 */
export function describeToolCall(
  name: string,
  args: Record<string, unknown> | null,
): string | null {
  const text = (key: string): string | null => {
    const value = args?.[key];
    return typeof value === "string" && value.trim() ? value.trim() : null;
  };
  const count = (key: string): number =>
    Array.isArray(args?.[key]) ? (args[key] as unknown[]).length : 0;

  switch (name) {
    case "get_app_state":
      return "Checking what the app already has";
    case "find_ready_made": {
      const what = text("description");
      return what ? `Looking for a ready-made for “${lowerFirst(clip(what, 70))}”` : "Looking for a ready-made";
    }
    case "instantiate_template":
      return "Setting up the ready-made";
    case "propose_plan": {
      const parts = count("parts");
      const app = text("name");
      return parts > 0
        ? `Drawing up the plan for ${app ?? "your app"} — ${parts} part${parts === 1 ? "" : "s"}`
        : `Drawing up the plan${app ? ` for ${app}` : ""}`;
    }
    case "compose_automation": {
      // The brief names the part in quotes; failing that, its first sentence says what it does.
      const brief = text("description");
      const named = brief?.match(/'([^']{2,60})'/)?.[1] ?? null;
      if (named) return `Working out how '${named}' will work`;
      const what = brief?.split(/(?<=[.!?])\s/)[0] ?? null;
      return what ? `Working out how to ${lowerFirst(clip(what, 70))}` : "Working out this part";
    }
    case "apply_workflow_operations":
    case "apply_agent_operations": {
      const steps = Array.isArray(args?.operations)
        ? (args.operations as { op?: string }[]).filter((op) => op.op === "add_step").length
        : 0;
      return steps > 0 ? `Laying out ${steps} step${steps === 1 ? "" : "s"}` : "Laying out the steps";
    }
    case "ask_user":
      return "Have a question for you";
    case "search_providers": {
      const what = text("query");
      return what ? `Checking what ${upperFirst(clip(what, 50))} can do` : "Checking the available connections";
    }
    case "list_actions":
    case "capability_details":
      return "Checking what this connection can do";
    case "list_workflows":
    case "get_workflow":
      return "Looking at what is already built";
    case "list_runs":
      return "Looking at recent runs";
    case "set_focus":
      return null;
    default:
      // pydantic-ai's structured-output tool, and anything unnamed here.
      return name.startsWith("final_result") ? null : humanize(name);
  }
}

function upperFirst(value: string): string {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

function lowerFirst(value: string): string {
  return value.charAt(0).toLowerCase() + value.slice(1).replace(/[.。]+$/, "");
}

function clip(value: string, max: number): string {
  if (value.length <= max) return value;
  const cut = value.slice(0, max);
  return `${cut.slice(0, Math.max(cut.lastIndexOf(" "), 40))}…`;
}

function humanize(name: string): string {
  const words = name.replace(/[_-]+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}
