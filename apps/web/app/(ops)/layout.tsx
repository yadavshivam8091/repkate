import Link from "next/link"

import { auth } from "@/lib/auth"
import { AppProviders } from "@/components/providers"
import { OpsSignOutButton } from "@/features/ops/ops-sign-out-button"

export default async function OpsLayout({ children }: { children: React.ReactNode }) {
  const session = await auth()

  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="flex items-center gap-6 border-b border-border bg-surface-container-lowest px-6 py-3">
        <span className="text-sm font-bold tracking-tight">RepKate Ops</span>
        <nav className="flex items-center gap-4 text-sm text-muted-foreground">
          <Link href="/ops/templates" className="hover:text-foreground">
            Templates
          </Link>
          {session?.user?.platformRole === "super_admin" ? (
            <Link href="/ops/team" className="hover:text-foreground">
              Team
            </Link>
          ) : null}
        </nav>
        <div className="ml-auto flex items-center gap-3 text-xs text-muted-foreground">
          <span>{session?.user?.email}</span>
          <span className="rounded-full bg-muted px-2 py-0.5 font-medium uppercase tracking-wide">
            {session?.user?.platformRole ?? "ops"}
          </span>
          <OpsSignOutButton />
        </div>
      </header>
      <main className="flex-1">
        <AppProviders>{children}</AppProviders>
      </main>
    </div>
  )
}
