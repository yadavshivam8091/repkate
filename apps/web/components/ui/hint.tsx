"use client"

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"

/**
 * A tooltip that appears the moment you point at something.
 *
 * Instant by default (`delay={0}`), overriding the app's 200ms: it labels
 * controls that are icon-only or whose behaviour is not obvious, and a label you
 * have to wait for is a label you never read. A row of adjacent icons is the
 * exception — see `delay`.
 *
 * The trigger wraps a span deliberately: a DISABLED button emits no hover
 * events of its own, and the reason a control is off is exactly when its label
 * matters most.
 */
export function Hint({
  label,
  children,
  delay = 0,
}: {
  label: string
  children: React.ReactNode
  /**
   * Milliseconds before it appears. Zero by default.
   *
   * Raise it for a ROW of adjacent icon buttons: sweeping the pointer across
   * three of them at zero delay flashes three tooltips on the way past, which
   * reads as flicker rather than help. A short wait means only the one you
   * stopped on speaks.
   */
  delay?: number
}) {
  return (
    <Tooltip delayDuration={delay}>
      <TooltipTrigger asChild>
        <span className="inline-flex">{children}</span>
      </TooltipTrigger>
      <TooltipContent sideOffset={6}>{label}</TooltipContent>
    </Tooltip>
  )
}
