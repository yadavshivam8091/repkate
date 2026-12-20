"use client"

/** Runs-page HITL gate, rendered with the runs-plane `InteractionCard`.
 *
 *  (That card used to be shared with chat; chat has since moved to
 *  conversation_service_v1 and its own clarification contract, so the card now
 *  lives beside this file and serves runs only.)
 *
 *  Two adapters bridge the surfaces:
 *   1. `toInteractionValue` — the runs API shape (`RunInteraction`) → the card's
 *      chat-plane `InteractionValue`.
 *   2. `toRuntimeAnswer` — the card emits CHAT-engine value shapes
 *      (`{action}` / `{values}`); a RUN gate is answered by the RUNTIME, whose
 *      schema is `{approved}` / `{otp}` / `{value}` / `{choice}`. We translate on
 *      submit so the same card works against a different consumer. */

import { InteractionCard } from "./interaction-card"
import type { InteractionField, InteractionKind, InteractionValue } from "@/lib/sdk/contract"
import { interactionPrompt, type RunInteraction } from "@/lib/api/interactions"

const KIND_MAP: Record<string, InteractionKind> = {
  approval: "approval",
  confirmation: "approval",
  otp: "otp",
  input: "input",
  credential: "credential",
  connect_ref: "input", // rendered via the card's ConnectionGate (legacy_kind)
}

function promptField<T>(interaction: RunInteraction, key: string): T | undefined {
  return (interaction.prompt_json as Record<string, unknown> | undefined)?.[key] as T | undefined
}

/** `RunInteraction` → the card's `InteractionValue`. */
function toInteractionValue(interaction: RunInteraction): InteractionValue {
  const rawKind = interaction.interaction_type
  const kind = KIND_MAP[rawKind] ?? "input"
  const prompt = interactionPrompt(interaction)
  // A runtime `input` gate answers with a single {value}; the card's FieldGate
  // renders per-field, so synthesize one field named "value" when none are given.
  const fields =
    promptField<InteractionField[]>(interaction, "fields") ??
    (kind === "input" && rawKind !== "connect_ref"
      ? [{ name: "value", label: prompt, type: "text", required: true }]
      : undefined)
  return {
    interaction_id: interaction.id,
    kind,
    legacy_kind: rawKind === "connect_ref" ? "connect_ref" : undefined,
    title: promptField<string>(interaction, "title") ?? prompt,
    prompt,
    fields,
    options: promptField<InteractionValue["options"]>(interaction, "options"),
    status: interaction.status === "pending" ? "pending" : "answered",
    response: interaction.response_json ?? undefined,
  }
}

/** Card (chat-shape) value → the runtime gate's answer schema. */
function toRuntimeAnswer(
  rawKind: string,
  cardValue: Record<string, unknown>,
): Record<string, unknown> {
  if (typeof cardValue.otp === "string") return { otp: cardValue.otp }
  if (rawKind === "approval" || rawKind === "confirmation") {
    if (typeof cardValue.approved === "boolean") return { approved: cardValue.approved }
    const action = cardValue.action
    return { approved: action === "approve" || action === "confirm" || action === "yes" }
  }
  const values = cardValue.values as Record<string, unknown> | undefined
  if (values) return { value: "value" in values ? values.value : Object.values(values)[0] }
  return cardValue // connect_ref / already-shaped values pass through
}

export function RunGateCard({
  interaction,
  onAnswer,
}: {
  interaction: RunInteraction
  onAnswer: (value: Record<string, unknown>) => Promise<void>
}) {
  return (
    <InteractionCard
      interaction={toInteractionValue(interaction)}
      onRespond={(_id, cardValue) =>
        onAnswer(toRuntimeAnswer(interaction.interaction_type, cardValue))
      }
    />
  )
}
