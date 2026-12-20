"use client"

import { useCountUp } from "@/lib/hooks/use-count-up"

/**
 * A metric that counts up to its value on first sight.
 *
 * A client component so a server-rendered surface (the workflow-app dashboard)
 * can drop it into an otherwise static tile without becoming a client component
 * itself. The counted string ends byte-identical to `value`, so the resting
 * look is unchanged — see `useCountUp`.
 */
export function CountUp({ value }: { value: string }) {
  return <>{useCountUp(value)}</>
}
