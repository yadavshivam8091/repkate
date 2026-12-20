"use client"

import { AppsLibrary, useAppShelfCategories } from "@/features/apps/marketplace"
import { BuildYourOwnButton, Library } from "@/features/library"

/** Published apps — what `/apps/marketplace` was. The shelf reads its search and
 *  category straight from the URL, so the Library's toolbar drives it without
 *  either side holding the other's state. */
export default function LibraryAppsPage() {
  const categories = useAppShelfCategories()
  return (
    <Library
      tab="apps"
      searchPlaceholder="Search apps…"
      categories={categories}
      action={<BuildYourOwnButton />}
    >
      <AppsLibrary />
    </Library>
  )
}
