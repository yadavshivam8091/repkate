"use client"

import { useState } from "react"
import Link from "next/link"

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { TemplateStatusBadge } from "@/features/ops/status-badge"
import { useOpsTemplates } from "@/features/ops/use-ops-templates"

export function OpsTemplatesList() {
  const [status, setStatus] = useState<string>("all")
  const { data, isLoading, error } = useOpsTemplates(status === "all" ? undefined : status)

  return (
    <div className="mx-auto max-w-5xl px-6 py-8">
      <div className="mb-5 flex items-center justify-between">
        <div>
          <h1 className="text-lg font-bold">Templates</h1>
          <p className="text-sm text-muted-foreground">
            Every template, any status, any owning account — for visual QA before it ships.
          </p>
        </div>
        <Select value={status} onValueChange={setStatus}>
          <SelectTrigger className="w-40">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All statuses</SelectItem>
            <SelectItem value="active">Active</SelectItem>
            <SelectItem value="draft">Draft</SelectItem>
            <SelectItem value="needs_fix">Needs fix</SelectItem>
            <SelectItem value="deprecated">Deprecated</SelectItem>
          </SelectContent>
        </Select>
      </div>

      {error ? (
        <p className="text-sm text-destructive">Couldn&apos;t load templates.</p>
      ) : isLoading ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : !data?.items.length ? (
        <p className="text-sm text-muted-foreground">No templates match this filter.</p>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead>Slug</TableHead>
              <TableHead>Category</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Tags</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.items.map((template) => (
              <TableRow key={template.id} className="cursor-pointer">
                <TableCell className="font-medium">
                  <Link href={`/ops/templates/${template.id}`} className="hover:underline">
                    {template.name}
                  </Link>
                </TableCell>
                <TableCell className="font-mono text-xs text-muted-foreground">
                  {template.slug}
                </TableCell>
                <TableCell className="text-sm">{template.category}</TableCell>
                <TableCell>
                  <TemplateStatusBadge status={template.status} />
                </TableCell>
                <TableCell className="text-xs text-muted-foreground">
                  {template.tags.join(", ") || "—"}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  )
}
