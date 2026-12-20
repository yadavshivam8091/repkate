import { Bot, Plug, Workflow, type LucideIcon } from "lucide-react"

/** One glyph per source kind, used by the rail and the sections table so the
 *  two can never disagree about what a section is. */
export const KIND_ICON: Record<string, LucideIcon> = {
  workflow: Workflow,
  connector: Plug,
  agent: Bot,
}
