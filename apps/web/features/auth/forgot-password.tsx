"use client"

import { useState } from "react"
import { useForm } from "react-hook-form"
import { standardSchemaResolver } from "@hookform/resolvers/standard-schema"
import { z } from "zod"
import { useRouter } from "next/navigation"
import Link from "next/link"
import { ArrowLeft, Eye, EyeOff, Loader2 } from "lucide-react"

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

/**
 * The page the login screen's "Forgot your password?" link points at.
 *
 * It pointed at `/forgot-password`, which never existed — so the click 404'd.
 * This is that route: the two calls the backend already exposed
 * (`password-reset/start` then `/confirm`), wired to the same form styling as
 * login.
 *
 * One screen, two phases, not two routes — the reset token from phase one has to
 * survive into phase two, and a navigation would drop it. `start` always returns
 * 202 for any address (the backend refuses to reveal which emails exist), so the
 * UI cannot and does not tell the user whether the account was found; it just
 * moves on to "enter the code we sent".
 */
const emailSchema = z.object({
  email: z.string().min(1, "Email is required").email("Enter a valid email"),
})
const resetSchema = z
  .object({
    code: z.string().length(6, "The code is 6 digits"),
    password: z.string().min(8, "At least 8 characters"),
    confirm: z.string().min(1, "Confirm your password"),
  })
  .refine((v) => v.password === v.confirm, {
    message: "Passwords do not match",
    path: ["confirm"],
  })

type EmailValues = z.infer<typeof emailSchema>
type ResetValues = z.infer<typeof resetSchema>

export function ForgotPasswordForm() {
  const router = useRouter()
  const [phase, setPhase] = useState<"email" | "reset">("email")
  const [email, setEmail] = useState("")
  const [resetToken, setResetToken] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState(false)

  const emailForm = useForm<EmailValues>({
    resolver: standardSchemaResolver(emailSchema),
    defaultValues: { email: "" },
  })
  const resetForm = useForm<ResetValues>({
    resolver: standardSchemaResolver(resetSchema),
    defaultValues: { code: "", password: "", confirm: "" },
  })
  const [showPassword, setShowPassword] = useState(false)

  async function requestCode(values: EmailValues) {
    setError(null)
    try {
      const challenge = await authApi.startPasswordReset(values.email)
      setEmail(values.email)
      setResetToken(challenge.reset_token)
      setPhase("reset")
    } catch {
      // start is 202 for any email, so a failure here is the network or the
      // server being down — never "no such account".
      setError("Couldn't reach the server. Please try again.")
    }
  }

  async function setNewPassword(values: ResetValues) {
    setError(null)
    try {
      await authApi.confirmPasswordReset({
        email,
        code: values.code,
        reset_token: resetToken,
        new_password: values.password,
      })
      setDone(true)
      // A reset revokes every session, so there is nothing to be logged into —
      // send them to log in fresh, after a beat to read the confirmation.
      setTimeout(() => router.push("/login"), 1500)
    } catch {
      setError("That code is wrong or has expired. Ask for a new one.")
    }
  }

  return (
    <div className="flex flex-1 flex-col justify-center px-8 py-12 sm:px-12">
      <div className="mx-auto w-full max-w-sm">
        <div className="mb-8">
          <div className="flex items-center gap-2">
            <div className="flex size-8 items-center justify-center rounded-lg bg-foreground text-background">
              <span className="text-sm font-black">R</span>
            </div>
            <span className="text-lg font-bold">RepKate</span>
          </div>
        </div>

        {done ? (
          <div className="space-y-3">
            <h1 className="text-2xl font-bold tracking-tight">Password changed</h1>
            <p className="text-sm text-muted-foreground">
              Taking you to the login screen…
            </p>
          </div>
        ) : phase === "email" ? (
          <>
            <div className="mb-8 space-y-1.5">
              <h1 className="text-2xl font-bold tracking-tight">Reset your password</h1>
              <p className="text-sm text-muted-foreground">
                Enter your email and we&apos;ll send you a 6-digit code.
              </p>
            </div>
            <Form {...emailForm}>
              {/* `key` per phase: both phases render an <Input> in the same
                  position, so without distinct keys React reuses the same DOM
                  input across the phase change — the code field then inherits the
                  email field's node and its controlled value, and keystrokes into
                  the OTP field appear to do nothing. Distinct keys force a fresh
                  mount. */}
              <form
                key="request-code"
                onSubmit={emailForm.handleSubmit(requestCode)}
                className="space-y-4"
              >
                <FormField
                  control={emailForm.control}
                  name="email"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Email</FormLabel>
                      <FormControl>
                        <Input type="email" placeholder="m@example.com" autoComplete="email" {...field} />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                {error ? <ErrorNote>{error}</ErrorNote> : null}
                <Button
                  type="submit"
                  size="lg"
                  className="w-full"
                  disabled={emailForm.formState.isSubmitting}
                >
                  {emailForm.formState.isSubmitting ? <Loader2 className="animate-spin" /> : null}
                  Send code
                </Button>
              </form>
            </Form>
          </>
        ) : (
          <>
            <div className="mb-8 space-y-1.5">
              <h1 className="text-2xl font-bold tracking-tight">Enter your code</h1>
              <p className="text-sm text-muted-foreground">
                We sent a 6-digit code to {email}. It expires in 10 minutes.
              </p>
            </div>
            <Form {...resetForm}>
              <form
                key="set-password"
                onSubmit={resetForm.handleSubmit(setNewPassword)}
                className="space-y-4"
              >
                <FormField
                  control={resetForm.control}
                  name="code"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>6-digit code</FormLabel>
                      <FormControl>
                        <Input
                          inputMode="numeric"
                          autoComplete="one-time-code"
                          maxLength={6}
                          placeholder="123456"
                          {...field}
                          onChange={(event) =>
                            // Keep only digits: a code pasted from an email, an
                            // SMS or the dev log often carries a trailing space or
                            // a dash, and `.length(6)` would then reject a code
                            // that is, to the eye, exactly right.
                            field.onChange(event.target.value.replace(/\D/g, "").slice(0, 6))
                          }
                        />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <FormField
                  control={resetForm.control}
                  name="password"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>New password</FormLabel>
                      <FormControl>
                        <div className="relative">
                          <Input
                            type={showPassword ? "text" : "password"}
                            autoComplete="new-password"
                            className="pr-10"
                            {...field}
                          />
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            className="absolute top-1/2 right-1 size-7 -translate-y-1/2 text-muted-foreground"
                            onClick={() => setShowPassword((v) => !v)}
                            tabIndex={-1}
                          >
                            {showPassword ? <EyeOff /> : <Eye />}
                          </Button>
                        </div>
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                <FormField
                  control={resetForm.control}
                  name="confirm"
                  render={({ field }) => (
                    <FormItem>
                      <FormLabel>Confirm new password</FormLabel>
                      <FormControl>
                        <Input type="password" autoComplete="new-password" {...field} />
                      </FormControl>
                      <FormMessage />
                    </FormItem>
                  )}
                />
                {error ? <ErrorNote>{error}</ErrorNote> : null}
                <Button
                  type="submit"
                  size="lg"
                  className="w-full"
                  disabled={resetForm.formState.isSubmitting}
                >
                  {resetForm.formState.isSubmitting ? <Loader2 className="animate-spin" /> : null}
                  Set new password
                </Button>
                <Button
                  type="button"
                  variant="link"
                  className="h-auto p-0 text-xs font-normal text-muted-foreground"
                  onClick={() => {
                    setError(null)
                    setPhase("email")
                  }}
                >
                  Use a different email
                </Button>
              </form>
            </Form>
          </>
        )}

        {!done ? (
          <div className="mt-8">
            <Button variant="link" asChild className="h-auto gap-1 p-0 text-sm text-muted-foreground">
              <Link href="/login">
                <ArrowLeft className="size-3.5" />
                Back to login
              </Link>
            </Button>
          </div>
        ) : null}
      </div>
    </div>
  )
}

function ErrorNote({ children }: { children: React.ReactNode }) {
  return (
    <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">{children}</p>
  )
}
