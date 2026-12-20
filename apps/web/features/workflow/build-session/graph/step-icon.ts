/**
 * A generic glyph for a step, from whatever the document says about it.
 *
 * Lives here because the graph's node card is the only thing that needs it. It
 * used to sit in `StepCard.tsx` — a 101-line component that nothing rendered any
 * more, kept alive by this one function.
 *
 * Guessed from words on purpose: a connector step gets its brand icon from
 * `ConnectorIcon`, so this is the fallback for everything else — a human gate,
 * an extraction, a step whose provider we do not recognise.
 */

import {
  CloudUpload,
  Download,
  FileText,
  Globe,
  LogIn,
  MessageSquare,
  Plug,
  ScanText,
  UserCheck,
  type LucideIcon,
} from "lucide-react"

import type { WorkflowStep } from "@/lib/sdk/contract/workflow-json"

export function stepIcon(step: WorkflowStep): LucideIcon {
  const key =
    `${step.provider ?? ""} ${step.action ?? ""} ${step.tool?.name ?? ""} ${step.name ?? ""}`.toLowerCase()
  if (/login|sign|auth/.test(key)) return LogIn
  if (/fetch|download|get|export/.test(key)) return Download
  if (/save|upload|drive|cloud/.test(key)) return CloudUpload
  if (/message|notify|whatsapp|email|send/.test(key)) return MessageSquare
  switch (step.category ?? step.kind) {
    case "browser":
      return Globe
    case "connector":
      return Plug
    case "human":
      return UserCheck
    case "extraction":
      return ScanText
    default:
      return FileText
  }
}
