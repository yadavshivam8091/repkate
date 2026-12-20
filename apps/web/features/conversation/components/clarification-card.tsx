"use client";

/**
 * ClarificationCard — the intent agent needs values before it can act.
 *
 * v1 batches every missing value into ONE card (`items`), so the user answers
 * all of them at once rather than being asked serially. Answering just sends a
 * normal chat message: there is no respond-to-interaction endpoint in v1 — the
 * session is WAITING_FOR_USER, so the next turn's message IS the answer and the
 * intent agent folds it into the accumulated intent.
 *
 * Identity is the containing message's id (v1 has no card id), which is also why
 * `answered` is passed in rather than read off the payload.
 */

import { useState } from "react";
import { Check, ChevronDown } from "lucide-react";

import type { ClarificationItem } from "@/lib/sdk/contract/agui";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { ConnectionCard } from "./connection-card";

export interface ClarificationCardProps {
  items: ClarificationItem[];
  /** Sends the composed answer as the next chat message. */
  onAnswer: (text: string) => void | Promise<void>;
  /** Inert rendering — either already answered, or superseded by a newer card. */
  answered?: boolean;
  /** Shown instead of the form once answered. */
  answerText?: string | null;
}

/** The answer, sent back as the user's own message. One question → just the
 *  choice, the way a person would type it ("I'll add them myself"). Several →
 *  one line per question, labelled in words, never by the machine key: live,
 *  the bubble read "invoice_system: Quickbooks Online". */
function composeAnswer(
  items: ClarificationItem[],
  values: Record<string, string>,
): string {
  const answered = items
    .map((item) => [item, values[item.key]?.trim() ?? ""] as const)
    .filter(([, value]) => Boolean(value));
  if (answered.length === 1) return answered[0][1];
  return answered
    .map(([item, value]) => `${labelOf(item)}: ${value}`)
    .join("\n");
}

/** `invoice_system` → "Invoice system". */
function labelOf(item: ClarificationItem): string {
  const words = item.key.replace(/[_-]+/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : item.key;
}

export function ClarificationCard({
  items,
  onAnswer,
  answered = false,
  answerText,
}: ClarificationCardProps) {
  // Seeded from the backend's proposals, so a card the agent could answer itself
  // is one tap. Lazy init: later renders must not clobber what the user typed.
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(items.map((item) => [item.key, item.default ?? ""])),
  );
  const [submitting, setSubmitting] = useState(false);

  // Each type gets its own card: a connect gate is not a field, and an approval
  // is not a form. The backend declares which is which.
  const connections = items.filter((item) => item.clarification_type === "connection");
  const approvals = items.filter((item) => item.clarification_type === "approval");
  const fields = items.filter((item) => item.clarification_type === "general");

  const required = fields.filter((item) => item.required);
  const complete = required.every((item) => (values[item.key] ?? "").trim());
  const confirmation = approvals.length === 1 && fields.length === 0 ? approvals[0] : null;

  const submit = async (text: string) => {
    if (submitting || answered || !text.trim()) return;
    setSubmitting(true);
    try {
      await onAnswer(text);
    } finally {
      setSubmitting(false);
    }
  };

  if (answered) {
    return (
      <div className="rounded-2xl bg-surface-container-lowest px-4 py-3">
        <div className="flex items-center gap-2 text-sm text-on-surface-variant">
          <Check className="size-3.5 shrink-0 text-emerald-600" />
          <span className="min-w-0 truncate">
            {answerText?.trim() || "Answered"}
          </span>
        </div>
      </div>
    );
  }

  if (confirmation) {
    return (
      <div className="rounded-2xl bg-surface-container-lowest px-4 py-3.5">
        <p className="text-sm text-on-surface">{confirmation.question}</p>
        <div className="mt-3 flex gap-2">
          <Button
 type="button"
            size="sm"
            disabled={submitting}
            onClick={() => void submit("Yes")}
          >
            Yes
          </Button>
          <Button
 type="button"
            size="sm"
            variant="outline"
            disabled={submitting}
            onClick={() => void submit("No")}
          >
            No
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      {connections.length > 0 ? <ConnectionCard items={connections} /> : null}

      {fields.length > 0 ? (
        <form
          className="rounded-2xl bg-surface-container-lowest px-4 py-3.5"
          onSubmit={(event) => {
            event.preventDefault();
            void submit(composeAnswer(fields, values));
          }}
        >
          <p className="text-sm font-medium text-on-surface">
            {fields.length > 1
              ? "A few details before I continue"
              : "One detail before I continue"}
          </p>

          <div className="mt-3 space-y-3">
            {fields.map((item) => (
              <ClarificationField
                key={item.key}
                item={item}
                value={values[item.key] ?? ""}
                onChange={(value) =>
                  setValues((current) => ({ ...current, [item.key]: value }))
                }
              />
            ))}
          </div>

          <div className="mt-3.5 flex justify-end">
            <Button type="submit" size="sm" disabled={!complete || submitting}>
              {submitting ? "Sending…" : "Send"}
            </Button>
          </div>
        </form>
      ) : null}

      {approvals.map((item) => (
        <div
          key={item.key}
          className="rounded-2xl bg-surface-container-lowest px-4 py-3.5"
        >
          <p className="text-sm text-on-surface">{item.question}</p>
          <div className="mt-3 flex gap-2">
            <Button
 type="button"
              size="sm"
              disabled={submitting}
              onClick={() => void submit("Yes")}
            >
              Yes
            </Button>
            <Button
 type="button"
              size="sm"
              variant="outline"
              disabled={submitting}
              onClick={() => void submit("No")}
            >
              No
            </Button>
          </div>
        </div>
      ))}
    </div>
  );
}

// Sentinel for the dropdown's "type your own" row — never a real option value.
const OTHER = "__other__";

function ClarificationField({
  item,
  value,
  onChange,
}: {
  item: ClarificationItem;
  value: string;
  onChange: (value: string) => void;
}) {
  const id = `clarify-${item.key}`;
  const hasOptions = item.options.length > 0;
  const multiSelect = item.input_type === "multi_select";
  // The user picked "Something else…" — keep the box open even while empty.
  const [customOpen, setCustomOpen] = useState(false);
  // Drafted content (a message body) arrives long or multi-line; a one-line input
  // would hide most of what the user is being asked to approve.
  const multiline = value.includes("\n") || value.length > 80;

  // Single-choice options render as a proper dropdown. A combobox adds one
  // "Something else…" row that opens a text box — the answer we didn't list
  // has to stay typeable.
  const dropdown = hasOptions && !multiSelect && item.input_type !== "text_input";
  const custom = customOpen || (value !== "" && !item.options.includes(value));
  const selected = dropdown ? (custom ? OTHER : value || undefined) : undefined;

  return (
    <div className="space-y-1.5">
      <Label htmlFor={id} className="text-xs font-normal text-on-surface-variant">
        {item.question}
        {!item.required ? (
          <span className="ml-1 text-on-surface-variant/60">(optional)</span>
        ) : null}
      </Label>

      {dropdown ? (
        <Select
          value={selected}
          onValueChange={(next) => {
            if (next === OTHER) {
              setCustomOpen(true);
              onChange("");
            } else {
              setCustomOpen(false);
              onChange(next);
            }
          }}
        >
          <SelectTrigger id={id} className="h-9 w-full bg-surface text-sm">
            <SelectValue placeholder="Choose…" />
          </SelectTrigger>
          <SelectContent>
            {item.options.map((option) => (
              <SelectItem key={option} value={option}>
                {option}
              </SelectItem>
            ))}
            {item.input_type === "combobox" ? (
              <SelectItem value={OTHER} className="text-on-surface-variant">
                Something else…
              </SelectItem>
            ) : null}
          </SelectContent>
        </Select>
      ) : null}

      {multiSelect ? (
        // A dropdown of checkbox rows; the menu stays open across toggles so
        // picking three options is three clicks, not three reopens.
        <DropdownMenu>
          <DropdownMenuTrigger
            id={id}
            className={cn(
              "flex h-9 w-full items-center justify-between rounded-md border border-input",
              "bg-surface px-3 text-left text-sm shadow-xs outline-none",
              "focus-visible:ring-2 focus-visible:ring-ring/50",
              !value && "text-muted-foreground",
            )}
          >
            <span className="min-w-0 truncate">{value || "Choose…"}</span>
            <ChevronDown className="size-4 shrink-0 opacity-50" />
          </DropdownMenuTrigger>
          <DropdownMenuContent className="w-(--radix-dropdown-menu-trigger-width)">
            {item.options.map((option) => {
              const picked = value.split(", ").filter(Boolean);
              const active = picked.includes(option);
              return (
                <DropdownMenuCheckboxItem
                  key={option}
                  checked={active}
                  onSelect={(event) => event.preventDefault()}
                  onCheckedChange={(checked) =>
                    onChange(
                      (checked
                        ? [...picked, option]
                        : picked.filter((entry) => entry !== option)
                      ).join(", "),
                    )
                  }
                >
                  {option}
                </DropdownMenuCheckboxItem>
              );
            })}
          </DropdownMenuContent>
        </DropdownMenu>
      ) : null}

      {!hasOptions || (dropdown && custom) ? (
        multiline ? (
          <Textarea
            id={dropdown ? undefined : id}
            value={value}
            rows={3}
            onChange={(event) => onChange(event.target.value)}
            className="resize-y text-sm"
          />
        ) : (
          <Input
            id={dropdown ? undefined : id}
            autoFocus={dropdown && custom}
            value={value}
            placeholder={dropdown ? "Type your answer…" : undefined}
            onChange={(event) => onChange(event.target.value)}
            className="h-8 text-sm"
          />
        )
      ) : null}
    </div>
  );
}
