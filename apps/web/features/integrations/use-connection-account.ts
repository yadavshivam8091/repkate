"use client"

import { useQuery } from "@tanstack/react-query"

import { apiGet } from "@/lib/api/client"

type CurrentUser = { account: { id: string } }

export function useConnectionAccount() {
  return useQuery({
    queryKey: ["connection-account"],
    queryFn: async () => (await apiGet<CurrentUser>("/api/v1/auth/me")).account.id,
    staleTime: Infinity,
  })
}
