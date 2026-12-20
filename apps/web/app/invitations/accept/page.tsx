"use client"

import { Suspense, useMemo, useState } from "react"
import { useForm } from "react-hook-form"
import { standardSchemaResolver } from "@hookform/resolvers/standard-schema"
import { useQuery } from "@tanstack/react-query"
import { useRouter, useSearchParams } from "next/navigation"
import { signIn } from "next-auth/react"
import { CheckCircle2, Loader2 } from "lucide-react"
import { z } from "zod"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form"
import { Input } from "@/components/ui/input"
import { authApi } from "@/lib/api-client"

function invitationRoleLabel(roleId: string) {
  if (roleId === "role_admin" || roleId === "admin") return "Admin"
  if (roleId === "role_owner" || roleId === "owner") return "Owner"
  if (roleId === "role_member" || roleId === "member") return "Member"
  return "Custom role"
}

const acceptSchema = z.object({
  firstName: z.string().min(1, "First name is required"),
  lastName: z.string().min(1, "Last name is required"),
  password: z
    .string()
    .min(8, "Password must be at least 8 characters")
    .refine((value) => /[A-Z]/.test(value), {
      message: "Password must include an uppercase letter",
    })
    .refine((value) => /[a-z]/.test(value), {
      message: "Password must include a lowercase letter",
    })
    .refine((value) => /\d/.test(value), {
      message: "Password must include a digit",
    }),
})

type AcceptValues = z.infer<typeof acceptSchema>

function AcceptInvitationContent() {
  const router = useRouter()
  const params = useSearchParams()
  const token = params.get("token") ?? ""
  const [submitError, setSubmitError] = useState<string | null>(null)

  const invitationQuery = useQuery({
    queryKey: ["invitation", token],
    queryFn: () => authApi.resolveInvitation(token),
    enabled: !!token,
    retry: false,
  })
  const invitation = invitationQuery.data ?? null
  const isResolving = !!token && invitationQuery.isLoading
  const resolveError = !token
    ? "Invitation token is missing."
    : invitationQuery.isError
      ? "This invitation is expired, revoked, or no longer available."
      : null
  const error = resolveError ?? submitError

  const form = useForm<AcceptValues>({
    resolver: standardSchemaResolver(acceptSchema),
    defaultValues: {
      firstName: "",
      lastName: "",
      password: "",
    },
  })

  const expiry = useMemo(() => {
    if (!invitation) return null
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    }).format(new Date(invitation.expires_at))
  }, [invitation])

  async function onSubmit(values: AcceptValues) {
    if (!token) return
    setSubmitError(null)

    const result = await signIn("credentials", {
      mode: "accept-invitation",
      invitation_token: token,
      first_name: values.firstName,
      last_name: values.lastName,
      password: values.password,
      redirect: false,
    })

    if (result?.error) {
      setSubmitError("Could not accept this invitation. It may have expired or already been used.")
      return
    }

    router.push("/dashboard")
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-muted/30 px-6 py-12">
      <div className="w-full max-w-md rounded-lg border bg-background p-6 shadow-sm">
        <div className="mb-6 flex items-start justify-between gap-4">
          <div>
            <div className="mb-4 flex items-center gap-2">
              <div className="flex size-8 items-center justify-center rounded-lg bg-foreground text-background">
                <span className="text-sm font-black">R</span>
              </div>
              <span className="text-lg font-bold">RepKate</span>
            </div>
            <h1 className="text-2xl font-semibold tracking-tight">Accept invitation</h1>
            <p className="mt-1 text-sm text-muted-foreground">
              Join your RepKate workspace and create your login.
            </p>
          </div>
        </div>

        {isResolving ? (
          <div className="flex items-center gap-3 rounded-lg border bg-muted/40 p-4 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" />
            Checking invitation
          </div>
        ) : error && !invitation ? (
          <div className="space-y-4">
            <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">
              {error}
            </p>
            <Button className="w-full" variant="outline" onClick={() => router.push("/login")}>
              Back to login
            </Button>
          </div>
        ) : invitation ? (
          <>
            <div className="mb-5 rounded-lg border bg-muted/30 p-4">
              <div className="flex items-center gap-2 text-sm font-medium">
                <CheckCircle2 className="size-4 text-emerald-600" />
                Invitation verified
              </div>
              <div className="mt-3 space-y-1 text-sm text-muted-foreground">
                <p>
                  Workspace:{" "}
                  <span className="font-medium text-foreground">
                    {invitation.organization_name}
                  </span>
                </p>
                <p>
                  Email: <span className="font-medium text-foreground">{invitation.email}</span>
                </p>
                <p>
                  Expires: <span className="font-medium text-foreground">{expiry}</span>
                </p>
              </div>
              <div className="mt-3 flex items-center gap-2">
                <Badge variant="secondary">
                  {invitationRoleLabel(invitation.role_id)}
                </Badge>
              </div>
            </div>

            <Form {...form}>
              <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-2">
                  <FormField
                    control={form.control}
                    name="firstName"
                    render={({ field }) => (
                      <FormItem>
                        <FormLabel>First name</FormLabel>
                        <FormControl>
                          <Input autoComplete="given-name" {...field} />
                        </FormControl>
                        <FormMessage />
                      </FormItem>
                    )}
                  />
                  <FormField
                    control={form.control}
                    name="lastName"
                    render={({ field }) => (
                      <FormItem>
                        <FormLabel>Last name</FormLabel>
                        <FormControl>
                          <Input autoComplete="family-name" {...field} />
                        </FormControl>
                        <FormMessage />
                      </FormItem>
                    )}
                  />
                </div>

                <FormField
                  control={form.control}
                  name="password"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Password</FormLabel>
                      <FormControl>
                        <Input
                          type="password"
                          autoComplete="new-password"
                          placeholder="Min. 8 chars, uppercase, lowercase, digit"
                          {...field}
                        />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />

                {error ? (
                  <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">
                    {error}
                  </p>
                ) : null}

                <Button className="w-full" type="submit" disabled={form.formState.isSubmitting}>
                  {form.formState.isSubmitting ? (
                    <Loader2 className="size-4 animate-spin" />
                  ) : null}
                  Accept invitation
                </Button>
              </form>
            </Form>
          </>
        ) : null}
      </div>
    </main>
  )
}

export default function AcceptInvitationPage() {
  return (
    <Suspense
      fallback={
        <main className="flex min-h-screen items-center justify-center">
          <Loader2 className="size-5 animate-spin text-muted-foreground" />
        </main>
      }
    >
      <AcceptInvitationContent />
    </Suspense>
  )
}
