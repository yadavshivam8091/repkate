"use client"

import { useState } from "react"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Globe } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
} from "@/components/ui/dialog"
import { Spinner } from "@/components/ui/spinner"
import { setGalleryListing } from "@/lib/api/apps"
import { APP_CATEGORIES, CATEGORY_CHIP } from "@/lib/app-categories"
import { cn } from "@/lib/utils"

/**
 * Listing an app in the marketplace, or taking it back off.
 *
 * This is why marketplace categories were empty: `POST /apps/{id}/gallery` and
 * its client both existed, and NOTHING in the product called either. The one
 * public app got there by hand, so every category filter would have had exactly
 * one shelf on it.
 *
 * Choosing the category is the whole reason this is a dialog and not a toggle:
 * "publish" is one bit, but a listing nobody can find is not published in any
 * useful sense, and the moment of listing is the only moment the owner is
 * thinking about where it belongs.
 */
export function ListOnMarketplaceDialog({
  app,
  open,
  onOpenChange,
}: {
  app: { id: string; name: string; is_published: boolean; category?: string | null }
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const queryClient = useQueryClient()
  // Pre-selected from what it already says, so "Manage listing" opens on the
  // truth rather than making the owner re-pick what they picked last time.
  const [category, setCategory] = useState<string | null>(app.category ?? null)

  const save = useMutation({
    mutationFn: (next: { public: boolean; category?: string | null }) =>
      setGalleryListing(app.id, next),
    onSuccess: async (_data, next) => {
      await queryClient.invalidateQueries({ queryKey: ["apps"] })
      onOpenChange(false)
      toast.success(
        next.public ? `${app.name} is in the marketplace` : `${app.name} is no longer listed`,
      )
    },
    onError: (error: Error) => toast.error(error.message || "Couldn't change the listing"),
  })

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        className="max-w-[calc(100%-2rem)] sm:max-w-lg"
        overlayClassName="bg-black/25 supports-backdrop-filter:backdrop-blur-none"
      >
        <div className="flex items-center gap-2.5 pr-8">
          <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-surface-container">
            <Globe className="size-4 text-on-surface-variant" />
          </span>
          <DialogTitle className="text-base font-semibold text-on-surface">
            {app.is_published ? "Marketplace listing" : `List ${app.name} publicly`}
          </DialogTitle>
        </div>

        {/* Said plainly, because the fear is always the same one: publishing an
            app must never publish what it has processed. */}
        <DialogDescription className="text-body-sm leading-relaxed text-on-surface-variant">
          Other teams can install their own copy. They see its name, description, parts and
          connectors — never your data, and never your workflows.
        </DialogDescription>

        <div className="flex flex-col gap-2">
          <span className="ui-label">Category</span>
          <div className="flex flex-wrap gap-1.5">
            {APP_CATEGORIES.map((name) => (
              <button
                key={name}
                type="button"
                aria-pressed={category === name}
                onClick={() => setCategory(name)}
                className={cn(
                  CATEGORY_CHIP,
                  "transition-colors",
                  category === name
                    ? "border-transparent bg-primary text-primary-foreground"
                    : "border-outline-variant text-on-surface-variant hover:text-on-surface",
                )}
              >
                {name}
              </button>
            ))}
          </div>
          <span className="text-xs text-on-surface-variant">
            How people find it while browsing. Required.
          </span>
        </div>

        <DialogFooter>
          {app.is_published ? (
            <Button
 variant="outline"
              // Category kept, not cleared: the endpoint writes whatever it is
              // given, and re-listing later should not make you re-choose the
              // shelf you already picked.
              onClick={() => save.mutate({ public: false, category })}
              disabled={save.isPending}
            >
              Remove from marketplace
            </Button>
          ) : null}
          <Button
 onClick={() => save.mutate({ public: true, category })}
            disabled={save.isPending || !category}
          >
            {save.isPending ? <Spinner /> : null}
            {app.is_published ? "Save category" : "List in marketplace"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
