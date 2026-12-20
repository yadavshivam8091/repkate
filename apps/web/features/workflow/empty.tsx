"use client"

import Link from "next/link"
import { CirclePlay, FileText, Plus, Workflow, type LucideIcon } from "lucide-react"
import { useSession } from "next-auth/react"

import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { cn } from "@/lib/utils"
import { useTemplates } from "@/features/workflow/use-templates"
import { categoryMeta } from "@/lib/app-categories"

const STEPS = [
  { label: "Connect Data Sources", description: "Link your ERP or database." },
  { label: "Define Rules", description: "Set validation and extraction logic." },
  { label: "Deploy", description: "Run your workflow in staging." },
]

type Variant = "workflow" | "run"

const VARIANT_CONFIG: Record<
  Variant,
  { icon: LucideIcon; title: string; description: string; primaryLabel: string; secondaryLabel: string }
> = {
  workflow: {
    icon: Workflow,
    title: "No workflows yet",
    description:
      "Start building automated processes for data entry, document processing, and reconciliation. Pick one from the Library or start from scratch.",
    primaryLabel: "Create workflow",
    secondaryLabel: "Browse the Library",
  },
  run: {
    icon: CirclePlay,
    title: "No runs yet",
    description:
      "Runs appear here once you deploy a workflow and trigger it manually or on a schedule.",
    primaryLabel: "Create workflow",
    secondaryLabel: "Browse the Library",
  },
}

type EmptyOnboardingProps = {
  variant: Variant
  userName?: string
}

export function EmptyOnboarding({ variant, userName }: EmptyOnboardingProps) {
  const { icon: Icon, title, description, primaryLabel, secondaryLabel } = VARIANT_CONFIG[variant]
  const { data: session } = useSession()
  // Real signed-in user; fall back to a name-less greeting rather than a placeholder.
  const displayName =
    userName ?? session?.user?.name ?? session?.user?.email?.split("@")[0] ?? null
  const primaryHref = "/"
  const secondaryHref = "/library/workflows"
  return (
    <div className="mx-auto flex w-full max-w-[1200px] flex-col gap-6 px-4 py-8 md:px-8">
      {/* Welcome header */}
      <div>
        <h1 className="text-3xl font-bold tracking-tight text-on-surface">
          {displayName ? `Welcome, ${displayName}` : "Welcome"}
        </h1>
        <p className="mt-1 text-base text-on-surface-variant">
          Let&apos;s automate your first back-office process.
        </p>
      </div>

      {/* Main layout */}
      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[1fr_320px]">
        {/* Empty state card */}
        <Card className="flex items-center justify-center py-20 ring-outline-variant/40">
          <div className="flex max-w-sm flex-col items-center gap-5 text-center">
            <div className="flex size-24 items-center justify-center rounded-full bg-surface-container-high">
              <Icon className="size-10 text-primary" />
            </div>
            <div>
              <h2 className="text-2xl font-bold text-on-surface">{title}</h2>
              <p className="mt-2 text-sm leading-relaxed text-on-surface-variant">{description}</p>
            </div>
            <div className="flex flex-wrap justify-center gap-3">
              <Button size="lg" asChild>
                <Link href={primaryHref}>
                  <Plus />
                  {primaryLabel}
                </Link>
              </Button>
              <Button size="lg" variant="outline" asChild>
                <Link href={secondaryHref}>
                  <FileText />
                  {secondaryLabel}
                </Link>
              </Button>
            </div>
          </div>
        </Card>

        {/* Side cards */}
        <div className="flex flex-col gap-4">
          {/* Quick start */}
          <Card className="ring-outline-variant/40">
            <CardContent className="pt-5">
              <p className="mb-4 text-[11px] font-semibold tracking-widest text-on-surface-variant">
                QUICK START
              </p>
              <ol className="flex flex-col gap-4">
                {STEPS.map((step, i) => (
                  <li key={step.label} className="flex items-start gap-3">
                    <div
                      className={cn(
                        "flex size-7 shrink-0 items-center justify-center rounded-full text-sm font-semibold",
                        i === 0
                          ? "bg-primary text-on-primary"
                          : "border border-outline-variant text-on-surface-variant",
                      )}
                    >
                      {i + 1}
                    </div>
                    <div>
                      <div className="text-sm font-semibold text-on-surface">{step.label}</div>
                      <div className="text-xs text-on-surface-variant">{step.description}</div>
                    </div>
                  </li>
                ))}
              </ol>
            </CardContent>
          </Card>

          {/* Recommended templates (real catalog) */}
          <RecommendedTemplates />
        </div>
      </div>
    </div>
  )
}

/** The onboarding side card — the real template catalog, featured first. */
function RecommendedTemplates() {
  const { data, isLoading } = useTemplates({ limit: 6 })
  const items = data?.items ?? []
  // Featured first, then fill to 3 so the card always feels populated when data exists.
  const recommended = [...items]
    .sort((a, b) => Number(b.is_featured) - Number(a.is_featured))
    .slice(0, 3)

  // Nothing to recommend yet — drop the card rather than show placeholders.
  if (!isLoading && recommended.length === 0) return null

  return (
    <Card className="ring-outline-variant/40">
      <CardContent className="pt-5">
        <p className="mb-4 text-[11px] font-semibold tracking-widest text-on-surface-variant">
          FROM THE LIBRARY
        </p>
        <div className="flex flex-col gap-3">
          {isLoading
            ? Array.from({ length: 2 }).map((_, i) => (
                <div
                  key={i}
                  className="flex items-start gap-3 rounded-xl border border-outline-variant/40 p-3"
                >
                  <div className="size-9 shrink-0 animate-pulse rounded-lg bg-surface-container-high" />
                  <div className="flex-1 space-y-2 py-0.5">
                    <div className="h-3.5 w-2/3 animate-pulse rounded bg-surface-container-high" />
                    <div className="h-3 w-full animate-pulse rounded bg-surface-container-high" />
                  </div>
                </div>
              ))
            : recommended.map((tmpl) => {
                const TmplIcon = categoryMeta(tmpl.category).icon
                return (
                  <Link
                    key={tmpl.id}
                    href={`/templates/${tmpl.id}`}
                    className="flex items-start gap-3 rounded-xl border border-outline-variant/40 p-3 transition-colors hover:bg-surface-container-low"
                  >
                    <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-surface-container-high">
                      <TmplIcon className="size-4 text-on-surface-variant" />
                    </div>
                    <div className="min-w-0">
                      <div className="text-sm font-semibold text-on-surface">{tmpl.name}</div>
                      {tmpl.description ? (
                        <div className="line-clamp-2 text-xs text-on-surface-variant">
                          {tmpl.description}
                        </div>
                      ) : null}
                    </div>
                  </Link>
                )
              })}
        </div>
        <Link
          href="/library/workflows"
          className="mt-4 inline-flex items-center gap-1 text-sm text-primary hover:underline"
        >
          Open the Library →
        </Link>
      </CardContent>
    </Card>
  )
}
