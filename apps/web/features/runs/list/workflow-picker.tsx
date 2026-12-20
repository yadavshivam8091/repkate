"use client"

import { useMemo, useState } from "react"
import { ChevronDown, X } from "lucide-react"

import {
  Command,
  CommandEmpty,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { useWorkflows } from "@/lib/hooks/queries"
import { cn } from "@/lib/utils"

export type WorkflowPickerValue = { id: string; name: string }

export function WorkflowPicker({
  value,
  onSelect,
}: {
  value: WorkflowPickerValue | null
  onSelect: (workflow: WorkflowPickerValue) => void
}) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState("")
  const { data } = useWorkflows({ limit: 100 })

  const matches = useMemo(() => {
    const items = data?.items ?? []
    const normalized = query.trim().toLowerCase()
    if (!normalized) return items
    return items.filter((wf) => wf.name.toLowerCase().includes(normalized))
  }, [data, query])

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          className={cn(
            "flex h-8 items-center gap-1.5 rounded-lg border border-outline-variant bg-surface-container-lowest px-2.5 text-xs font-medium text-on-surface-variant transition-colors hover:text-on-surface",
          )}
        >
          {value ? value.name : "Filter by workflow"}
          <ChevronDown className="size-3.5" />
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-72 p-0" align="start">
        <Command shouldFilter={false}>
          <CommandInput
            placeholder="Search workflows…"
            value={query}
            onValueChange={setQuery}
          />
          <CommandList>
            <CommandEmpty>No workflows found.</CommandEmpty>
            {matches.map((wf) => (
              <CommandItem
                key={wf.id}
                value={wf.id}
                onSelect={() => {
                  onSelect({ id: wf.id, name: wf.name })
                  setOpen(false)
                  setQuery("")
                }}
              >
                {wf.name}
              </CommandItem>
            ))}
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  )
}

export function ActiveWorkflowFilterChip({
  name,
  onClear,
}: {
  name: string
  onClear: () => void
}) {
  return (
    <span className="inline-flex h-8 items-center gap-1.5 rounded-full border border-primary/20 bg-primary/10 px-2.5 text-xs font-medium text-primary">
      {name}
      <button
        type="button"
        onClick={onClear}
        aria-label="Clear workflow filter"
        className="rounded-full p-0.5 hover:bg-primary/15"
      >
        <X className="size-3" />
      </button>
    </span>
  )
}
