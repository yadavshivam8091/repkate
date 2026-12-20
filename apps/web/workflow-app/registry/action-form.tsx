"use client"

import { useState, useTransition } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { submitSectionActionAction } from "@/workflow-app/server/actions"
import type { FormField } from "./spec"

/**
 * Registry component ③, and the ONE client island on an app page. It receives
 * ids, a label and field names — never a spec, a binding path, or the backing
 * workflow id.
 *
 * `inline` is a utility section's form; `dialog` is a tracker's header button.
 */
export function ActionForm({
  appId,
  sectionId,
  slug,
  label,
  fields,
  mode,
  disabled,
  onSubmit,
}: {
  appId: string
  sectionId: string
  slug: string
  label: string
  fields: FormField[]
  mode: "inline" | "dialog"
  disabled: boolean
  /** Replaces the section's own run — a layout form whose submit is another action. */
  onSubmit?: (values: Record<string, string>) => Promise<{ ok: boolean; error?: string }>
}) {
  const [values, setValues] = useState<Record<string, string>>({})
  const [open, setOpen] = useState(false)
  const [pending, startTransition] = useTransition()

  const submit = () => {
    startTransition(async () => {
      const result = onSubmit
        ? await onSubmit(values)
        : await submitSectionActionAction(appId, sectionId, slug, values)
      if (result.ok) {
        toast.success("On it — this list updates when it's done.")
        setValues({})
        setOpen(false)
      } else {
        toast.error(result.error ?? "That didn't go through.")
      }
    })
  }

  const inputs = fields.map((field) => (
    <div key={field.name} className="flex flex-col gap-1.5">
      <Label htmlFor={`${sectionId}-${field.name}`} className="text-xs">
        {field.label}
      </Label>
      <Input
        id={`${sectionId}-${field.name}`}
        disabled={disabled || pending}
        value={values[field.name] ?? ""}
        onChange={(event) =>
          setValues((current) => ({ ...current, [field.name]: event.target.value }))
        }
      />
    </div>
  ))

  const form = (
    <form
      className="flex flex-col gap-3"
      onSubmit={(event) => {
        event.preventDefault()
        if (!disabled) submit()
      }}
    >
      {inputs}
      <Button type="submit" size="sm" disabled={disabled || pending} className="self-start">
        {pending ? "Sending…" : label}
      </Button>
    </form>
  )

  if (mode === "inline") return form

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm" disabled={disabled}>
          {label}
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{label}</DialogTitle>
        </DialogHeader>
        <form
          className="flex flex-col gap-3"
          onSubmit={(event) => {
            event.preventDefault()
            if (!disabled) submit()
          }}
        >
          {inputs}
          <DialogFooter>
            <Button type="submit" size="sm" disabled={disabled || pending}>
              {pending ? "Sending…" : label}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
