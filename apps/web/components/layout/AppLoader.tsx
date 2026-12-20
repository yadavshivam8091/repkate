import { Spinner } from "@/components/ui/spinner"
import { cn } from "@/lib/utils"

type AppLoaderProps = {
  className?: string
  label?: string
}

export function AppLoader({ className, label = "Loading" }: AppLoaderProps) {
  return (
    <div
      className={cn(
        "flex min-h-[320px] flex-1 items-center justify-center bg-background text-on-surface",
        className,
      )}
    >
      <div className="flex flex-col items-center gap-3">
        <div className="flex size-11 items-center justify-center rounded-lg border border-outline-variant bg-card shadow-sm">
          <Spinner className="size-5 text-primary" />
        </div>
        <p className="text-body-sm text-on-surface-variant">{label}</p>
      </div>
    </div>
  )
}
