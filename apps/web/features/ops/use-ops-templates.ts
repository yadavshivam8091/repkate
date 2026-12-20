"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import {
  editTemplateForOps,
  getTemplateForOps,
  listTemplatesForOps,
  type TemplateEdit,
} from "@/lib/api/ops"

export function useOpsTemplates(status?: string) {
  return useQuery({
    queryKey: ["ops", "templates", status ?? "all"],
    queryFn: () => listTemplatesForOps({ status, limit: 200 }),
    staleTime: 30_000,
  })
}

export function useOpsTemplate(templateId: string) {
  return useQuery({
    queryKey: ["ops", "template", templateId],
    queryFn: () => getTemplateForOps(templateId),
    staleTime: 30_000,
  })
}

/** Save the edited words. Invalidates the customer-facing template queries too:
 *  a rename that only refreshes the ops page is a rename the person cannot see
 *  the effect of. */
export function useEditOpsTemplate(templateId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (edit: TemplateEdit) => editTemplateForOps(templateId, edit),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["ops", "template", templateId] })
      void queryClient.invalidateQueries({ queryKey: ["ops", "templates"] })
      void queryClient.invalidateQueries({ queryKey: ["templates"] })
    },
  })
}
