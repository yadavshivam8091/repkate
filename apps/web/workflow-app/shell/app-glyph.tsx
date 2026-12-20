import { appInitials } from "@/lib/app-accent"
import { APP_GLYPHS } from "@/lib/app-glyphs"
import { cn } from "@/lib/utils"

/** The app's tile in its own accent — the glyph, or its initials. */
export function AppMark({
  app,
  className,
}: {
  app: { name: string; icon?: string | null }
  className?: string
}) {
  const Glyph = app.icon ? APP_GLYPHS[app.icon] : undefined
  return (
    <span
      className={cn(
        "flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary text-[10px] font-semibold tracking-wide text-primary-foreground",
        className,
      )}
    >
      {Glyph ? <Glyph className="size-4" /> : appInitials(app.name)}
    </span>
  )
}
