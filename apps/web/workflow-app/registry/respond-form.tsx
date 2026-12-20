"use client"

import { useState, useTransition } from "react"
import Link from "next/link"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { platformUrl } from "@/lib/app-urls"
import { respondAction } from "@/workflow-app/server/actions"

/**
 * How one waiting item gets answered. Client island: it receives an id and a
 * kind — never what is parked behind it.
 *
 * `connect` and `sign_in` are links, not answers: reconnecting an account
 * happens on the platform, and pretending otherwise would be a button that
 * cannot work.
 */
export function RespondForm({
  appId,
  slug,
  itemId,
  kind,
  disabled,
}: {
  appId: string
  slug: string
  itemId: string
  kind: "approval" | "code" | "sign_in" | "connect" | "input"
  disabled: boolean
}) {
  const [value, setValue] = useState("")
  const [pending, startTransition] = useTransition()

  const send = (response: Record<string, unknown>) => {
    startTransition(async () => {
      const result = await respondAction(appId, itemId, slug, response)
      if (result.ok) {
        toast.success("Thanks — carrying on.")
        setValue("")
      } else {
        toast.error(result.error ?? "That didn't go through.")
      }
    })
  }

  if (kind === "connect" || kind === "sign_in") {
    return (
      <Button size="sm" variant="outline" asChild>
        <Link href={platformUrl("/integrations")}>
          {kind === "connect" ? "Reconnect" : "Sign in"}
        </Link>
      </Button>
    )
  }

  if (kind === "approval") {
    return (
      <div className="flex shrink-0 gap-2">
        <Button
          size="sm"
          variant="outline"
          disabled={disabled || pending}
          onClick={() => send({ approved: false })}
        >
          No
        </Button>
        <Button size="sm" disabled={disabled || pending} onClick={() => send({ approved: true })}>
          {pending ? "Sending…" : "Yes"}
        </Button>
      </div>
    )
  }

  return (
    <form
      className="flex shrink-0 items-center gap-2"
      onSubmit={(event) => {
        event.preventDefault()
        if (!disabled && value) send({ value })
      }}
    >
      <Input
        value={value}
        onChange={(event) => setValue(event.target.value)}
        disabled={disabled || pending}
        className="h-8 w-32"
        aria-label={kind === "code" ? "Code" : "Answer"}
      />
      <Button type="submit" size="sm" disabled={disabled || pending || !value}>
        Send
      </Button>
    </form>
  )
}
