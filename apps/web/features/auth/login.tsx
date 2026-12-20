"use client"

import { useState } from "react"
import { useForm } from "react-hook-form"
import { standardSchemaResolver } from "@hookform/resolvers/standard-schema"
import { z } from "zod"
import { signIn } from "next-auth/react"
import { useRouter } from "next/navigation"
import Link from "next/link"
import { Eye, EyeOff, Loader2 } from "lucide-react"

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
import { Separator } from "@/components/ui/separator"

const loginSchema = z.object({
  email: z.string().min(1, "Email is required").email("Enter a valid email"),
  password: z.string().min(1, "Password is required"),
})

type LoginValues = z.infer<typeof loginSchema>

function safeCallbackUrl(callbackUrl?: string | null) {
  if (!callbackUrl) return "/dashboard"
  if (!callbackUrl.startsWith("/") || callbackUrl.startsWith("//")) return "/dashboard"
  if (callbackUrl.startsWith("/login") || callbackUrl.startsWith("/signup")) return "/dashboard"
  return callbackUrl
}

function GoogleIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" fill="none">
      <path d="M17.64 9.205c0-.639-.057-1.252-.164-1.841H9v3.481h4.844a4.14 4.14 0 0 1-1.796 2.716v2.259h2.908c1.702-1.567 2.684-3.875 2.684-6.615Z" fill="#4285F4" />
      <path d="M9 18c2.43 0 4.467-.806 5.956-2.18l-2.908-2.259c-.806.54-1.837.86-3.048.86-2.344 0-4.328-1.584-5.036-3.711H.957v2.332A8.997 8.997 0 0 0 9 18Z" fill="#34A853" />
      <path d="M3.964 10.71A5.41 5.41 0 0 1 3.682 9c0-.593.102-1.17.282-1.71V4.958H.957A8.996 8.996 0 0 0 0 9c0 1.452.348 2.827.957 4.042l3.007-2.332Z" fill="#FBBC05" />
      <path d="M9 3.58c1.321 0 2.508.454 3.44 1.345l2.582-2.58C13.463.891 11.426 0 9 0A8.997 8.997 0 0 0 .957 4.958L3.964 7.29C4.672 5.163 6.656 3.58 9 3.58Z" fill="#EA4335" />
    </svg>
  )
}

function mapAuthError(error?: string | null) {
  if (!error) return null
  switch (error) {
    case "CredentialsSignin":
      return "Invalid email or password. Please try again."
    case "AccessDenied":
      return "Access denied. Please try again."
    case "Configuration":
      return "Authentication is not configured correctly."
    default:
      return "Login failed. Please try again."
  }
}

export function LoginForm({
  callbackUrl,
  authError,
}: {
  callbackUrl?: string
  authError?: string | null
}) {
  const router = useRouter()
  const redirectTo = safeCallbackUrl(callbackUrl)
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState<string | null>(mapAuthError(authError))
  const [googleLoading, setGoogleLoading] = useState(false)

  const form = useForm<LoginValues>({
    resolver: standardSchemaResolver(loginSchema),
    defaultValues: { email: "", password: "" },
  })

  const isSubmitting = form.formState.isSubmitting

  async function onSubmit(values: LoginValues) {
    setError(null)
    const result = await signIn("credentials", {
      email: values.email,
      password: values.password,
      redirect: false,
    })

    if (result?.error) {
      setError("Invalid email or password. Please try again.")
      return
    }

    router.push(redirectTo)
  }

  async function handleGoogleLogin() {
    setGoogleLoading(true)
    setError(null)
    try {
      const res = await fetch("/api/auth/oauth-start?provider=google")
      const data = await res.json()
      if (!res.ok || !data.url) {
        setError(data.error ?? "Failed to start Google sign-in.")
        setGoogleLoading(false)
        return
      }
      // Save provider so the callback page knows which backend endpoint to call
      sessionStorage.setItem("oauth_provider", "google")
      sessionStorage.setItem("oauth_callback_url", redirectTo)
      window.location.href = data.url
    } catch {
      setError("Failed to start Google sign-in. Please try again.")
      setGoogleLoading(false)
    }
  }

  return (
    <div className="flex flex-1 flex-col justify-center px-8 py-12 sm:px-12">
      <div className="mx-auto w-full max-w-sm">
        {/* Logo */}
        <div className="mb-8">
          <div className="flex items-center gap-2">
            <div className="flex size-8 items-center justify-center rounded-lg bg-foreground text-background">
              <span className="text-sm font-black">R</span>
            </div>
            <span className="text-lg font-bold">RepKate</span>
          </div>
        </div>

        <div className="mb-8 space-y-1.5">
          <h1 className="text-2xl font-bold tracking-tight">Login to your account</h1>
          <p className="text-sm text-muted-foreground">
            Enter your email below to login to your account
          </p>
        </div>

        <Form {...form}>
          <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4">
            <FormField
              control={form.control}
              name="email"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Email</FormLabel>
                  <FormControl>
                    <Input
                      type="email"
                      placeholder="m@example.com"
                      autoComplete="email"
                      {...field}
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />

            <FormField
              control={form.control}
              name="password"
              render={({ field }) => (
                <FormItem>
                  <div className="flex items-center justify-between">
                    <FormLabel>Password</FormLabel>
                    <Button
 variant="link"
                      asChild
                      className="h-auto p-0 text-xs font-normal">
                      <Link href="/forgot-password">Forgot your password?</Link>
                    </Button>
                  </div>
                  <FormControl>
                    <div className="relative">
                      <Input
                        type={showPassword ? "text" : "password"}
                        autoComplete="current-password"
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

            {error ? (
              <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">
                {error}
              </p>
            ) : null}

            <Button type="submit" size="lg" className="w-full" disabled={isSubmitting}>
              {isSubmitting ? <Loader2 className="animate-spin" /> : null}
              Login
            </Button>
          </form>
        </Form>

        <div className="my-6 flex items-center gap-3">
          <Separator className="flex-1" />
          <span className="text-xs text-muted-foreground">Or continue with</span>
          <Separator className="flex-1" />
        </div>

        <Button
 variant="outline"
          size="lg"
          className="w-full gap-2"
          onClick={handleGoogleLogin}
          disabled={googleLoading}>
          {googleLoading ? (
            <Loader2 className="animate-spin" />
          ) : (
            <GoogleIcon />
          )}
          Continue with Google
        </Button>

        <p className="mt-6 text-center text-sm text-muted-foreground">
          Don&apos;t have an account?{" "}
          <Button variant="link" asChild className="h-auto p-0 text-sm font-normal">
            <Link href="/signup">Sign up</Link>
          </Button>
        </p>
      </div>
    </div>
  )
}
