"use client"

import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import {
  grantPlatformRole,
  listPlatformMemberships,
  revokePlatformRole,
  type PlatformRole,
} from "@/lib/api/ops"

const ROLES: PlatformRole[] = ["super_admin", "ops_admin", "ops_member", "ops_viewer"]

export function OpsTeam() {
  const queryClient = useQueryClient()
  const [email, setEmail] = useState("")
  const [role, setRole] = useState<PlatformRole>("ops_viewer")

  const { data: members, isLoading } = useQuery({
    queryKey: ["ops", "platform-memberships"],
    queryFn: listPlatformMemberships,
  })

  const grant = useMutation({
    mutationFn: () => grantPlatformRole(email, role),
    onSuccess: () => {
      toast.success(`Granted ${role} to ${email}`)
      setEmail("")
      void queryClient.invalidateQueries({ queryKey: ["ops", "platform-memberships"] })
    },
    onError: () => toast.error("Couldn't grant that role — check the email exists"),
  })

  const revoke = useMutation({
    mutationFn: (userId: string) => revokePlatformRole(userId),
    onSuccess: () => {
      toast.success("Ops access revoked")
      void queryClient.invalidateQueries({ queryKey: ["ops", "platform-memberships"] })
    },
    onError: () => toast.error("Couldn't revoke access"),
  })

  return (
    <div className="mx-auto max-w-3xl px-6 py-8">
      <h1 className="mb-1 text-lg font-bold">Ops team</h1>
      <p className="mb-5 text-sm text-muted-foreground">
        Internal Repkate operators — separate from customer account roles.
      </p>

      <form
        className="mb-6 flex items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          if (email.trim()) grant.mutate()
        }}
      >
        <div className="flex-1">
          <Input
            type="email"
            placeholder="teammate@repkate.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </div>
        <Select value={role} onValueChange={(v) => setRole(v as PlatformRole)}>
          <SelectTrigger className="w-40">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {ROLES.map((r) => (
              <SelectItem key={r} value={r}>
                {r}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Button type="submit" disabled={grant.isPending || !email.trim()}>
          Grant
        </Button>
      </form>

      {isLoading ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : !members?.length ? (
        <p className="text-sm text-muted-foreground">No ops members yet.</p>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Email</TableHead>
              <TableHead>Role</TableHead>
              <TableHead className="text-right">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {members.map((member) => (
              <TableRow key={member.user_id}>
                <TableCell>{member.email}</TableCell>
                <TableCell>
                  <Badge variant="outline">{member.role}</Badge>
                </TableCell>
                <TableCell className="text-right">
                  <Button
 variant="ghost"
                    size="sm"
                    disabled={revoke.isPending}
                    onClick={() => {
                      if (confirm(`Revoke ops access for ${member.email}?`)) {
                        revoke.mutate(member.user_id)
                      }
                    }}
                  >
                    Revoke
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  )
}
