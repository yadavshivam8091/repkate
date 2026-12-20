"use client"

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import {
  addRecordComment,
  deleteRecordComment,
  getAppSources,
  getRecordComments,
  getRecordHistory,
  getRecordRelated,
  getSectionRecords,
} from "@/lib/api/apps"
import type { RecordComment } from "@/lib/api/apps"

/** Client state as the server sees it: `{ "/tab": "open" }`. */
export type StateSnapshot = Record<string, unknown>

/** One `records` source, page by page. A 404 is an error the block draws as empty. */
export function useRecords(appId: string, sectionId: string | null, sourceName: string, state: StateSnapshot) {
  return useInfiniteQuery({
    queryKey: ["app-records", appId, sectionId, sourceName, state],
    queryFn: ({ pageParam }) =>
      getSectionRecords(appId, sectionId as string, { source: sourceName, cursor: pageParam, state }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    enabled: !!sectionId,
    retry: false,
  })
}

/** Every aggregate/series/groups/latest source a page reads, in one request. */
export function useSources(appId: string, names: string[], sectionId: string | null, state: StateSnapshot) {
  return useQuery({
    queryKey: ["app-sources", appId, sectionId, [...names].sort(), state],
    queryFn: () => getAppSources(appId, { names, section: sectionId, state }),
    enabled: names.length > 0,
    retry: false,
  })
}

/** What the automations did to one record, oldest first. */
export function useHistory(appId: string, ref: string | null, sectionId?: string | null, enabled = true) {
  return useQuery({
    queryKey: ["app-history", appId, ref, sectionId],
    queryFn: () => getRecordHistory(appId, ref as string, sectionId),
    enabled: enabled && !!ref,
    retry: false,
  })
}

/** The rows of every section that belongs to one record. */
export function useRelated(appId: string, ref: string | null, sectionId: string, enabled = true) {
  return useQuery({
    queryKey: ["app-related", appId, sectionId, ref],
    queryFn: () => getRecordRelated(appId, ref as string, sectionId),
    enabled: enabled && !!ref && !!sectionId,
    retry: false,
  })
}

/** What the team said about one record, oldest first. */
export function useComments(appId: string, ref: string | null, sectionId: string, enabled = true) {
  return useQuery({
    queryKey: ["app-comments", appId, sectionId, ref],
    queryFn: () => getRecordComments(appId, ref as string, sectionId),
    enabled: enabled && !!ref && !!sectionId,
    retry: false,
  })
}

type Thread = { comments: RecordComment[] }

/** Adds a note, showing it at once and taking it back if the server refuses. */
export function useAddComment(appId: string, ref: string | null, sectionId: string) {
  const client = useQueryClient()
  const key = ["app-comments", appId, sectionId, ref]
  return useMutation({
    mutationFn: (body: string) => addRecordComment(appId, ref as string, sectionId, body),
    onMutate: async (body: string) => {
      await client.cancelQueries({ queryKey: key })
      const previous = client.getQueryData<Thread>(key)
      const pending: RecordComment = {
        id: `pending-${Date.now()}`, body, at: new Date().toISOString(), by: null, mine: true,
      }
      client.setQueryData<Thread>(key, { comments: [...(previous?.comments ?? []), pending] })
      return { previous }
    },
    onError: (_error, _body, context) => client.setQueryData(key, context?.previous),
    onSettled: () => client.invalidateQueries({ queryKey: key }),
  })
}

/** Removes your own note, putting it back if the server refuses. */
export function useDeleteComment(appId: string, ref: string | null, sectionId: string) {
  const client = useQueryClient()
  const key = ["app-comments", appId, sectionId, ref]
  return useMutation({
    mutationFn: (commentId: string) => deleteRecordComment(appId, commentId),
    onMutate: async (commentId: string) => {
      await client.cancelQueries({ queryKey: key })
      const previous = client.getQueryData<Thread>(key)
      client.setQueryData<Thread>(key, {
        comments: (previous?.comments ?? []).filter((c) => c.id !== commentId),
      })
      return { previous }
    },
    onError: (_error, _id, context) => client.setQueryData(key, context?.previous),
    onSettled: () => client.invalidateQueries({ queryKey: key }),
  })
}
