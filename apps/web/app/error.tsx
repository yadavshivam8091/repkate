"use client"

import Link from "next/link"
import { CircleAlert } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"

export default function AppError({
  error,
  reset,
}: {
  error: Error & { digest?: string }
  reset: () => void
}) {
  return (
    <main className="flex min-h-[calc(100vh-4rem)] items-center justify-center px-4 py-10">
      <Card className="w-full max-w-lg">
        <CardContent className="flex flex-col items-center gap-4 py-10 text-center">
          <span className="flex size-12 items-center justify-center rounded-full bg-error-container text-error">
            <CircleAlert className="size-6" />
          </span>
          <div>
            <h1 className="text-xl font-semibold text-on-surface">Something went wrong</h1>
            <p className="mt-2 text-sm text-on-surface-variant">
              This page could not load correctly. You can retry, or go back to the dashboard.
            </p>
            {error.digest ? (
              <p className="mt-2 text-xs text-on-surface-variant">Error reference: {error.digest}</p>
            ) : null}
          </div>
          <div className="flex flex-wrap justify-center gap-2">
            <Button type="button" onClick={reset}>
              Retry
            </Button>
            <Button asChild variant="outline">
              <Link href="/dashboard">Go to dashboard</Link>
            </Button>
          </div>
        </CardContent>
      </Card>
    </main>
  )
}
