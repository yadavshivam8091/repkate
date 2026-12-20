import { Badge } from "@/components/ui/badge"

const STATUS_VARIANT: Record<string, "default" | "secondary" | "destructive" | "outline"> = {
  active: "default",
  draft: "secondary",
  deprecated: "destructive",
  needs_fix: "destructive",
}

export function TemplateStatusBadge({ status }: { status: string }) {
  return <Badge variant={STATUS_VARIANT[status] ?? "outline"}>{status}</Badge>
}
