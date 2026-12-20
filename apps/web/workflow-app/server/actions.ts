"use server"

import { revalidatePath } from "next/cache"

import {
  getSectionRow,
  getSectionRows,
  markReviewed,
  respondToItem,
  submitSectionAction,
  updateApp,
  updateSection,
  type RowDetail,
} from "@/workflow-app/server/api"

/** Words that would tell the user what this is built on. A backend message
 *  containing one is replaced rather than shown. */
const MACHINE_WORDS = /\b(workflow|run|runs|step|steps|trigger|execution|queued|job|pipeline)\b/i

/** Mark a changed section as seen. */
export async function markReviewedAction(
  appId: string,
  sectionId: string,
  slug: string,
): Promise<{ ok: boolean }> {
  const ok = await markReviewed(appId, sectionId)
  if (ok) revalidatePath(`/workflowapp/${slug}`)
  return { ok }
}

/** Answer something the app is waiting on. Whatever was parked on it resumes
 *  backend-side; this only carries the answer and refreshes the page. */
export async function respondAction(
  appId: string,
  itemId: string,
  slug: string,
  response: Record<string, unknown>,
): Promise<{ ok: boolean; error?: string }> {
  const result = await respondToItem(appId, itemId, response)
  if (result.ok) {
    revalidatePath(`/workflowapp/${slug}`)
    return result
  }
  const error = result.error ?? ""
  return {
    ok: false,
    error: !error || MACHINE_WORDS.test(error) ? "That didn't go through." : error,
  }
}

/** Continue a section's rows. A read, not a mutation — no revalidate, the
 *  caller holds the accumulated list in its own state. */
export async function loadMoreRowsAction(appId: string, sectionId: string, cursor: string) {
  return getSectionRows(appId, sectionId, cursor)
}

/** One row, expanded. A read: the caller holds it for as long as the sheet
 *  showing it is open. */
export async function getRowDetailAction(
  appId: string,
  sectionId: string,
  ref: string,
): Promise<RowDetail | null> {
  return getSectionRow(appId, sectionId, ref)
}

/** The only mutation an app page exposes. Field values arrive from the
 *  generated form; the backing workflow is resolved backend-side. */
export async function submitSectionActionAction(
  appId: string,
  sectionId: string,
  slug: string,
  inputs: Record<string, unknown>,
): Promise<{ ok: boolean; error?: string }> {
  const result = await submitSectionAction(appId, sectionId, inputs)
  if (result.ok) {
    revalidatePath(`/workflowapp/${slug}`)
    return result
  }
  const error = result.error ?? ""
  return {
    ok: false,
    error: !error || MACHINE_WORDS.test(error) ? "That didn't go through." : error,
  }
}


/** The app's own details. Its address is not among them — see `updateApp`. */
export async function updateAppAction(
  appId: string,
  slug: string,
  body: {
    name?: string
    description?: string | null
    icon?: string | null
    accent?: string | null
  },
): Promise<{ ok: boolean; error?: string }> {
  const result = await updateApp(appId, body)
  if (!result.ok) {
    return {
      ok: false,
      error: MACHINE_WORDS.test(result.error) ? "That didn't save." : result.error,
    }
  }
  // Both, because the rail on every page of the app carries the name and tile.
  revalidatePath(`/workflowapp/${slug}/manage`)
  revalidatePath(`/workflowapp/${slug}`)
  return { ok: true }
}

/** Rename a section, or move it up or down the app. */
export async function updateSectionAction(
  appId: string,
  slug: string,
  sectionId: string,
  body: { name?: string; position?: number },
): Promise<{ ok: boolean; error?: string }> {
  const result = await updateSection(appId, sectionId, body)
  if (!result.ok) {
    return {
      ok: false,
      error: MACHINE_WORDS.test(result.error) ? "That didn't save." : result.error,
    }
  }
  // Both, because the rail on every page of the app shows this order.
  revalidatePath(`/workflowapp/${slug}/manage`)
  revalidatePath(`/workflowapp/${slug}`)
  return { ok: true }
}
