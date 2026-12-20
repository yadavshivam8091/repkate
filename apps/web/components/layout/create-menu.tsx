"use client"

import { useState } from "react"
import Link from "next/link"

import {
  DropdownMenuContent,
  DropdownMenuItem,
} from "@/components/ui/dropdown-menu"
import { StartAppDialog } from "@/features/apps/start-app-dialog"
import { StartWorkflowDialog } from "@/features/workflow/start-workflow-dialog"
import { createMenu } from "@/lib/navigation"

/**
 * The Create menu's CONTENTS, shared by the sidebar's Create button and the
 * dashboard's. Extracted so the two cannot drift: they were duplicate markup,
 * and adding an item to config/app-shell.json only reached one of them.
 *
 * Only the panel is shared — each caller supplies its own trigger, because a
 * nav button and a page CTA want different shapes.
 *
 * Workflow and App raise the SAME chooser their own page buttons raise, rather
 * than jumping straight to one way of building. There is more than one way to
 * start either, and picking one on the user's behalf because they happened to
 * come from the nav made the nav a different product from the page.
 */
export function CreateMenuContent({
  align = "start",
}: {
  align?: "start" | "end"
}) {
  const [chooser, setChooser] = useState<"workflow" | "app" | null>(null)

  return (
    <>
      <DropdownMenuContent align={align} side="bottom" className="w-64">
        {createMenu.items.map((item) => {
          const label = (
            <>
              <item.icon className="mt-0.5 self-start text-muted-foreground" />
              <span className="flex min-w-0 flex-col">
                <span className="font-medium">{item.title}</span>
                {item.description ? (
                  <span className="text-label-sm text-muted-foreground">
                    {item.description}
                  </span>
                ) : null}
              </span>
            </>
          )
          return item.opens ? (
            <DropdownMenuItem
              key={item.href}
              className="gap-2 py-1.5"
              // Opened AFTER the menu has closed. A dialog raised in the same
              // tick fights the menu's focus return to its trigger, and loses:
              // Radix closes it again on the way out.
              onSelect={() => requestAnimationFrame(() => setChooser(item.opens ?? null))}
            >
              {label}
            </DropdownMenuItem>
          ) : (
            <DropdownMenuItem key={item.href} asChild className="gap-2 py-1.5">
              <Link href={item.href}>{label}</Link>
            </DropdownMenuItem>
          )
        })}
      </DropdownMenuContent>

      {/* Siblings of the menu content, not children: menu content is portaled
          and unmounts on close, which would take the dialog with it. */}
      <StartWorkflowDialog
        open={chooser === "workflow"}
        onOpenChange={(open) => setChooser(open ? "workflow" : null)}
      />
      <StartAppDialog
        open={chooser === "app"}
        onOpenChange={(open) => setChooser(open ? "app" : null)}
      />
    </>
  )
}
