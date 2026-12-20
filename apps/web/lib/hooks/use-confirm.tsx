"use client"

import { useCallback, useRef, useState } from "react"

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { cn } from "@/lib/utils"

/**
 * `await confirm({...})` — an async confirmation, without threading dialog
 * state through every caller.
 *
 *   const { confirm, dialog } = useConfirm()
 *   ...
 *   if (!(await confirm({ title: "Run now?" }))) return
 *   ...
 *   return <>{rows}{dialog}</>
 *
 * Replaces `window.confirm`, which is unstyled, unthemeable, blocks the main
 * thread, and is suppressible by the browser after repeated use — the last of
 * which turns a destructive action into a silent one.
 *
 * The promise resolver is held in a ref rather than state: resolving must not
 * depend on a re-render having happened, or a fast double-click can settle the
 * wrong promise.
 */
export type ConfirmOptions = {
  title: string
  description?: string
  /** Defaults to "Continue". */
  confirmLabel?: string
  cancelLabel?: string
  /** Red confirm button, for anything that destroys or interrupts. */
  destructive?: boolean
}

export function useConfirm() {
  const [options, setOptions] = useState<ConfirmOptions | null>(null)
  const resolver = useRef<((ok: boolean) => void) | null>(null)

  const settle = useCallback((ok: boolean) => {
    resolver.current?.(ok)
    resolver.current = null
    setOptions(null)
  }, [])

  const confirm = useCallback((next: ConfirmOptions) => {
    // A pending prompt that gets replaced must resolve false, or its awaiting
    // caller hangs forever holding whatever lock it took.
    resolver.current?.(false)
    setOptions(next)
    return new Promise<boolean>((resolve) => {
      resolver.current = resolve
    })
  }, [])

  const dialog = (
    <AlertDialog
      open={options !== null}
      // Covers Esc and overlay clicks, which must read as "no".
      onOpenChange={(open) => {
        if (!open) settle(false)
      }}
    >
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{options?.title}</AlertDialogTitle>
          {options?.description ? (
            <AlertDialogDescription>{options.description}</AlertDialogDescription>
          ) : null}
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel onClick={() => settle(false)}>
            {options?.cancelLabel ?? "Cancel"}
          </AlertDialogCancel>
          <AlertDialogAction
            onClick={() => settle(true)}
            className={cn(
              options?.destructive &&
                "bg-destructive text-white hover:bg-destructive/90",
            )}
          >
            {options?.confirmLabel ?? "Continue"}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )

  return { confirm, dialog }
}
