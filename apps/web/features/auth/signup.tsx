"use client"

import { useState } from "react"
import { useForm } from "react-hook-form"
import { standardSchemaResolver } from "@hookform/resolvers/standard-schema"
import { z } from "zod"
import { signIn } from "next-auth/react"
import { useRouter } from "next/navigation"
import Link from "next/link"
import {
  ArrowLeft,
  Briefcase,
  Check,
  Eye,
  EyeOff,
  Loader2,
  Mail,
  User,
} from "lucide-react"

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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Separator } from "@/components/ui/separator"
import { authApi, type EmailVerificationStartOut } from "@/lib/api-client"
import { cn } from "@/lib/utils"

// ─── Types ───────────────────────────────────────────────────────────────────

type AccountType = "individual" | "organization"

const BUSINESS_TYPES = [
  "CA / Accounting Firm",
  "Tax Consultancy",
  "Enterprise Finance",
  "IT / Software Services",
  "E-commerce",
  "Manufacturing",
  "Import / Export",
  "Retail",
  "Other",
]

const WORKFLOW_OPTIONS = [
  { id: "gst", label: "GST Filing & Returns" },
  { id: "tds", label: "TDS / TCS Compliance" },
  { id: "payroll", label: "Payroll & PF / ESI" },
  { id: "bank", label: "Bank Reconciliation" },
  { id: "invoice", label: "Invoice Processing" },
  { id: "reports", label: "Financial Reporting" },
  { id: "custom", label: "Custom Automation" },
]

// ─── Schemas ─────────────────────────────────────────────────────────────────

// Backend requires: 8+ chars, 1 uppercase, 1 lowercase, 1 digit
const passwordSchema = z
  .string()
  .min(8, "Password must be at least 8 characters")
  .refine((v) => /[A-Z]/.test(v), { message: "Must include at least one uppercase letter" })
  .refine((v) => /[a-z]/.test(v), { message: "Must include at least one lowercase letter" })
  .refine((v) => /\d/.test(v), { message: "Must include at least one digit" })

const personalSchema = z
  .object({
    firstName: z.string().min(1, "First name is required"),
    lastName: z.string().min(1, "Last name is required"),
    email: z.string().min(1, "Email is required").email("Enter a valid email"),
    mobile: z
      .string()
      .min(10, "Enter a valid mobile number")
      .max(15, "Enter a valid mobile number")
      .optional()
      .or(z.literal("")),
    password: passwordSchema,
    confirmPassword: z.string().min(1, "Please confirm your password"),
  })
  .refine((d) => d.password === d.confirmPassword, {
    message: "Passwords do not match",
    path: ["confirmPassword"],
  })

const businessSchema = z.object({
  businessName: z.string().min(1, "Business name is required"),
  businessType: z.string().min(1, "Please select a business type"),
})

type PersonalValues = z.infer<typeof personalSchema>
type BusinessValues = z.infer<typeof businessSchema>

// ─── Icons ────────────────────────────────────────────────────────────────────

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

// ─── Step Indicator ───────────────────────────────────────────────────────────

function StepIndicator({
  current,
  accountType,
}: {
  current: number
  accountType: AccountType | null
}) {
  const steps =
    accountType === "individual"
      ? ["Account type", "Your info", "Preferences", "Verify email"]
      : ["Account type", "Your info", "Business", "Preferences", "Verify email"]

  return (
    <div className="mb-8 flex items-center gap-0">
      {steps.map((label, i) => {
        const stepNum = i + 1
        const isDone = stepNum < current
        const isActive = stepNum === current

        return (
          <div key={label} className="flex flex-1 items-center last:flex-none">
            <div className="flex flex-col items-center gap-1">
              <div
                className={cn(
                  "flex size-7 items-center justify-center rounded-full text-xs font-semibold transition-colors",
                  isDone
                    ? "bg-foreground text-background"
                    : isActive
                      ? "border-2 border-foreground bg-background text-foreground"
                      : "border-2 border-border bg-background text-muted-foreground"
                )}
              >
                {isDone ? <Check className="size-3.5 stroke-[3]" /> : stepNum}
              </div>
              <span
                className={cn(
                  "hidden text-[10px] font-medium sm:block",
                  isActive ? "text-foreground" : "text-muted-foreground"
                )}
              >
                {label}
              </span>
            </div>
            {i < steps.length - 1 ? (
              <div
                className={cn(
                  "mb-5 h-px flex-1",
                  isDone ? "bg-foreground" : "bg-border"
                )}
              />
            ) : null}
          </div>
        )
      })}
    </div>
  )
}

// ─── Step 1 — Account Type ────────────────────────────────────────────────────

function AccountTypeStep({ onSelect }: { onSelect: (type: AccountType) => void }) {
  return (
    <div className="space-y-6">
      <div className="space-y-1.5">
        <h2 className="text-xl font-bold">Choose account type</h2>
        <p className="text-sm text-muted-foreground">
          This helps us tailor your experience from the start.
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        {(
          [
            {
              type: "individual" as AccountType,
              icon: <User className="size-5" />,
              title: "Individual",
              desc: "Freelancer, developer, or solo professional managing your own accounts.",
              badge: "Personal use",
            },
            {
              type: "organization" as AccountType,
              icon: <Briefcase className="size-5" />,
              title: "Business",
              desc: "CA firm, enterprise, or team automating workflows across client accounts.",
              badge: "Team & multi-account",
            },
          ] as const
        ).map(({ type, icon, title, desc, badge }) => (
          <button
            key={type}
            type="button"
            onClick={() => onSelect(type)}
            className="group flex flex-col gap-4 rounded-2xl border-2 border-border bg-card p-6 text-left transition-all hover:border-foreground hover:shadow-sm"
          >
            <div className="flex size-11 items-center justify-center rounded-xl bg-muted text-foreground transition-colors group-hover:bg-foreground group-hover:text-background">
              {icon}
            </div>
            <div className="space-y-1">
              <div className="font-semibold">{title}</div>
              <div className="text-sm text-muted-foreground">{desc}</div>
            </div>
            <Badge variant="secondary" className="w-fit text-xs">{badge}</Badge>
          </button>
        ))}
      </div>
    </div>
  )
}

// ─── Step 2 — Personal Info ───────────────────────────────────────────────────

function PersonalInfoStep({
  onContinue,
  onBack,
  defaultValues,
}: {
  onContinue: (data: PersonalValues) => void
  onBack: () => void
  defaultValues: Partial<PersonalValues>
}) {
  const [showPw, setShowPw] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)
  const [googleLoading, setGoogleLoading] = useState(false)

  const form = useForm<PersonalValues>({
    resolver: standardSchemaResolver(personalSchema),
    defaultValues: {
      firstName: "",
      lastName: "",
      email: "",
      mobile: "",
      password: "",
      confirmPassword: "",
      ...defaultValues,
    },
  })

  async function handleGoogleSignup() {
    setGoogleLoading(true)
    try {
      const res = await fetch("/api/auth/oauth-start?provider=google")
      const data = await res.json()
      if (!res.ok || !data.url) {
        setGoogleLoading(false)
        return
      }
      sessionStorage.setItem("oauth_provider", "google")
      window.location.href = data.url
    } catch {
      setGoogleLoading(false)
    }
  }

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(onContinue)} className="space-y-4">
        <div className="space-y-1.5">
          <h2 className="text-xl font-bold">Your information</h2>
          <p className="text-sm text-muted-foreground">Tell us a bit about yourself.</p>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <FormField
            control={form.control}
            name="firstName"
            render={({ field }) => (
              <FormItem>
                <FormLabel>First name</FormLabel>
                <FormControl><Input placeholder="Rajesh" {...field} /></FormControl>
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
                <FormControl><Input placeholder="Kumar" {...field} /></FormControl>
                <FormMessage />
              </FormItem>
            )}
          />
        </div>

        <FormField
          control={form.control}
          name="email"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Email</FormLabel>
              <FormControl>
                <Input type="email" placeholder="rajesh@example.com" {...field} />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="mobile"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Mobile number <span className="text-muted-foreground">(optional)</span></FormLabel>
              <FormControl>
                <Input type="tel" placeholder="+91 98765 43210" {...field} />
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
              <FormLabel>Password</FormLabel>
              <FormControl>
                <div className="relative">
                  <Input
                    type={showPw ? "text" : "password"}
                    placeholder="Min. 8 chars, uppercase, lowercase, digit"
                    className="pr-10"
                    {...field}
                  />
                  <Button
 type="button"
                    variant="ghost"
                    size="icon"
                    className="absolute top-1/2 right-1 size-7 -translate-y-1/2 text-muted-foreground"
                    onClick={() => setShowPw((v) => !v)}
                    tabIndex={-1}
                  >
                    {showPw ? <EyeOff /> : <Eye />}
                  </Button>
                </div>
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="confirmPassword"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Confirm password</FormLabel>
              <FormControl>
                <div className="relative">
                  <Input
                    type={showConfirm ? "text" : "password"}
                    placeholder="Re-enter password"
                    className="pr-10"
                    {...field}
                  />
                  <Button
 type="button"
                    variant="ghost"
                    size="icon"
                    className="absolute top-1/2 right-1 size-7 -translate-y-1/2 text-muted-foreground"
                    onClick={() => setShowConfirm((v) => !v)}
                    tabIndex={-1}
                  >
                    {showConfirm ? <EyeOff /> : <Eye />}
                  </Button>
                </div>
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />

        <div className="flex gap-3 pt-2">
          <Button type="button" variant="outline" className="flex-1" onClick={onBack}>
            <ArrowLeft />
            Back
          </Button>
          <Button type="submit" className="flex-1">Continue</Button>
        </div>

        <div className="flex items-center gap-3">
          <Separator className="flex-1" />
          <span className="text-xs text-muted-foreground">Or sign up with</span>
          <Separator className="flex-1" />
        </div>

        <Button
 type="button"
          variant="outline"
          className="w-full gap-2"
          onClick={handleGoogleSignup}
          disabled={googleLoading}>
          {googleLoading ? <Loader2 className="animate-spin" /> : <GoogleIcon />}
          Continue with Google
        </Button>
      </form>
    </Form>
  )
}

// ─── Step 3 — Business Details ────────────────────────────────────────────────

function BusinessDetailsStep({
  onContinue,
  onBack,
  defaultValues,
}: {
  onContinue: (data: BusinessValues) => void
  onBack: () => void
  defaultValues: Partial<BusinessValues>
}) {
  const form = useForm<BusinessValues>({
    resolver: standardSchemaResolver(businessSchema),
    defaultValues: { businessName: "", businessType: "", ...defaultValues },
  })

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(onContinue)} className="space-y-4">
        <div className="space-y-1.5">
          <h2 className="text-xl font-bold">Business details</h2>
          <p className="text-sm text-muted-foreground">
            Help us set up the right workflows for your organisation.
          </p>
        </div>

        <FormField
          control={form.control}
          name="businessName"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Business name</FormLabel>
              <FormControl>
                <Input placeholder="Acme Accounting LLP" {...field} />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />

        <FormField
          control={form.control}
          name="businessType"
          render={({ field }) => (
            <FormItem>
              <FormLabel>Type of business</FormLabel>
              <Select onValueChange={field.onChange} defaultValue={field.value}>
                <FormControl>
                  <SelectTrigger>
                    <SelectValue placeholder="Select your business type" />
                  </SelectTrigger>
                </FormControl>
                <SelectContent>
                  {BUSINESS_TYPES.map((type) => (
                    <SelectItem key={type} value={type}>{type}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <FormMessage />
            </FormItem>
          )}
        />

        <div className="flex gap-3 pt-2">
          <Button type="button" variant="outline" className="flex-1" onClick={onBack}>
            <ArrowLeft />
            Back
          </Button>
          <Button type="submit" className="flex-1">Continue</Button>
        </div>
      </form>
    </Form>
  )
}

// ─── Step 4 — Workflow Preferences ───────────────────────────────────────────

function PreferencesStep({
  onSubmit,
  onBack,
  isLoading,
  error,
}: {
  onSubmit: (selected: string[], termsAccepted: boolean) => void
  onBack: () => void
  isLoading: boolean
  error: string | null
}) {
  const [selected, setSelected] = useState<string[]>([])
  const [termsAccepted, setTermsAccepted] = useState(false)
  const [termsError, setTermsError] = useState(false)

  function toggle(id: string) {
    setSelected((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    )
  }

  function handleSubmit(skipPrefs: boolean) {
    if (!termsAccepted) {
      setTermsError(true)
      return
    }
    setTermsError(false)
    onSubmit(skipPrefs ? [] : selected, termsAccepted)
  }

  return (
    <div className="space-y-4">
      <div className="space-y-1.5">
        <h2 className="text-xl font-bold">What will you automate?</h2>
        <p className="text-sm text-muted-foreground">
          Select the workflows you care about. You can change this anytime.
        </p>
      </div>

      <div className="grid gap-2.5 sm:grid-cols-2">
        {WORKFLOW_OPTIONS.map((opt) => {
          const checked = selected.includes(opt.id)
          return (
            <button
              key={opt.id}
              type="button"
              onClick={() => toggle(opt.id)}
              className={cn(
                "flex items-center gap-3 rounded-xl border-2 px-4 py-3 text-left text-sm font-medium transition-all",
                checked
                  ? "border-foreground bg-foreground/5"
                  : "border-border bg-card hover:border-foreground/40"
              )}
            >
              <div
                className={cn(
                  "flex size-5 shrink-0 items-center justify-center rounded-md border-2 transition-colors",
                  checked ? "border-foreground bg-foreground" : "border-border"
                )}
              >
                {checked ? <Check className="size-3 text-background stroke-[3]" /> : null}
              </div>
              {opt.label}
            </button>
          )
        })}
      </div>

      {/* Terms of service */}
      <div className="pt-2">
        <button
          type="button"
          onClick={() => { setTermsAccepted((v) => !v); setTermsError(false) }}
          className={cn(
            "flex items-start gap-3 rounded-xl border-2 p-4 text-left transition-all w-full",
            termsAccepted ? "border-foreground bg-foreground/5" : "border-border",
            termsError ? "border-destructive" : ""
          )}
        >
          <div
            className={cn(
              "mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-md border-2 transition-colors",
              termsAccepted ? "border-foreground bg-foreground" : "border-border"
            )}
          >
            {termsAccepted ? <Check className="size-3 text-background stroke-[3]" /> : null}
          </div>
          <p className="text-sm text-muted-foreground">
            I agree to the{" "}
            <a
              href="/terms"
              target="_blank"
              className="text-foreground underline underline-offset-2"
              onClick={(e) => e.stopPropagation()}
            >
              Terms of Service
            </a>{" "}
            and{" "}
            <a
              href="/privacy"
              target="_blank"
              className="text-foreground underline underline-offset-2"
              onClick={(e) => e.stopPropagation()}
            >
              Privacy Policy
            </a>
          </p>
        </button>
        {termsError && (
          <p className="mt-1 text-xs text-destructive">
            You must accept the terms of service to register.
          </p>
        )}
      </div>

      {error ? (
        <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {error}
        </p>
      ) : null}

      <div className="flex gap-3 pt-2">
        <Button type="button" variant="outline" className="flex-1" onClick={onBack}>
          <ArrowLeft />
          Back
        </Button>
        <Button
 type="button"
          className="flex-1"
          onClick={() => handleSubmit(false)}
          disabled={isLoading}
        >
          {isLoading ? <Loader2 className="animate-spin" /> : null}
          Create Account
        </Button>
      </div>

      <Button
 type="button"
        variant="ghost"
        className="w-full text-muted-foreground"
        onClick={() => handleSubmit(true)}
        disabled={isLoading}
      >
        Skip preferences for now
      </Button>
    </div>
  )
}

function EmailVerificationStep({
  email,
  onConfirm,
  onBack,
  onResend,
  isLoading,
  isResending,
  error,
}: {
  email: string
  onConfirm: (code: string) => void
  onBack: () => void
  onResend: () => void
  isLoading: boolean
  isResending: boolean
  error: string | null
}) {
  const [code, setCode] = useState("")

  return (
    <div className="space-y-5">
      <div className="space-y-2">
        <div className="flex size-10 items-center justify-center rounded-xl bg-muted">
          <Mail className="size-5" />
        </div>
        <h2 className="text-xl font-bold">Verify your email</h2>
        <p className="text-sm text-muted-foreground">
          We sent a 6-digit code to <span className="font-medium text-foreground">{email}</span>.
        </p>
      </div>

      <div className="space-y-2">
        <label className="text-sm font-medium" htmlFor="email-code">
          Verification code
        </label>
        <Input
          id="email-code"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={6}
          value={code}
          onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 6))}
          placeholder="123456"
        />
      </div>

      {error ? (
        <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {error}
        </p>
      ) : null}

      <div className="flex gap-3 pt-1">
        <Button type="button" variant="outline" className="flex-1" onClick={onBack}>
          <ArrowLeft />
          Back
        </Button>
        <Button
 type="button"
          className="flex-1"
          onClick={() => onConfirm(code)}
          disabled={isLoading || code.length !== 6}
        >
          {isLoading ? <Loader2 className="animate-spin" /> : null}
          Verify & create
        </Button>
      </div>

      <Button
 type="button"
        variant="ghost"
        className="w-full text-muted-foreground"
        onClick={onResend}
        disabled={isLoading || isResending}>
        {isResending ? <Loader2 className="animate-spin" /> : null}
        Resend code
      </Button>
    </div>
  )
}

// ─── Main wizard ──────────────────────────────────────────────────────────────

export function SignupWizard() {
  const router = useRouter()
  const [accountType, setAccountType] = useState<AccountType | null>(null)
  const [personalData, setPersonalData] = useState<Partial<PersonalValues>>({})
  const [businessData, setBusinessData] = useState<Partial<BusinessValues>>({})
  const [step, setStep] = useState(1)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [isResendingVerification, setIsResendingVerification] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [emailVerification, setEmailVerification] =
    useState<EmailVerificationStartOut | null>(null)
  const [termsAcceptedForRegistration, setTermsAcceptedForRegistration] = useState(false)

  function getDisplayStep() {
    if (accountType === "individual") {
      const map: Record<number, number> = { 1: 1, 2: 2, 4: 3, 5: 4 }
      return map[step] ?? step
    }
    return step
  }

  function handleAccountTypeSelect(type: AccountType) {
    setAccountType(type)
    setStep(2)
  }

  function handlePersonalContinue(data: PersonalValues) {
    setPersonalData(data)
    setStep(accountType === "organization" ? 3 : 4)
  }

  function handleBusinessContinue(data: BusinessValues) {
    setBusinessData(data)
    setStep(4)
  }

  async function handleFinalSubmit(_workflowPrefs: string[], termsAccepted: boolean) {
    if (!accountType || !personalData.email || !personalData.password) return

    setIsSubmitting(true)
    setSubmitError(null)

    try {
      const challenge = await authApi.startEmailVerification(personalData.email)
      setEmailVerification(challenge)
      setTermsAcceptedForRegistration(termsAccepted)
      setStep(5)
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : "Could not send a verification email. Please try again."
      setSubmitError(msg)
    } finally {
      setIsSubmitting(false)
    }
  }

  async function completeRegistration(emailVerificationToken: string) {
    if (!accountType || !personalData.email || !personalData.password) return

    const result = await signIn("credentials", {
      mode: "register",
      account_type: accountType,
      email: personalData.email,
      password: personalData.password,
      email_verification_token: emailVerificationToken,
      terms_accepted: String(termsAcceptedForRegistration),
      phone: personalData.mobile || "",
      country: "IN",
      first_name: personalData.firstName ?? "",
      last_name: personalData.lastName ?? "",
      company_name:
        accountType === "organization" ? (businessData.businessName ?? "") : "",
      redirect: false,
    })

    if (result?.error) {
      throw new Error("Registration failed. Check your details and try again.")
    }

    router.push("/dashboard")
  }

  async function handleEmailVerificationConfirm(code: string) {
    if (!personalData.email || !emailVerification) return

    setIsSubmitting(true)
    setSubmitError(null)

    try {
      const confirmed = await authApi.confirmEmailVerification({
        email: personalData.email,
        code,
        verification_token: emailVerification.verification_token,
      })
      await completeRegistration(confirmed.registration_token)
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : "Could not verify that code. Please try again."
      setSubmitError(msg)
    } finally {
      setIsSubmitting(false)
    }
  }

  async function handleResendVerification() {
    if (!personalData.email) return

    setIsResendingVerification(true)
    setSubmitError(null)

    try {
      const challenge = await authApi.startEmailVerification(personalData.email)
      setEmailVerification(challenge)
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : "Could not resend the verification email. Please try again."
      setSubmitError(msg)
    } finally {
      setIsResendingVerification(false)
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

        <StepIndicator current={getDisplayStep()} accountType={accountType} />

        {step === 1 ? (
          <AccountTypeStep onSelect={handleAccountTypeSelect} />
        ) : step === 2 ? (
          <PersonalInfoStep
            onContinue={handlePersonalContinue}
            onBack={() => setStep(1)}
            defaultValues={personalData}
          />
        ) : step === 3 ? (
          <BusinessDetailsStep
            onContinue={handleBusinessContinue}
            onBack={() => setStep(2)}
            defaultValues={businessData}
          />
        ) : step === 4 ? (
          <PreferencesStep
            onSubmit={handleFinalSubmit}
            onBack={() => setStep(accountType === "organization" ? 3 : 2)}
            isLoading={isSubmitting}
            error={submitError}
          />
        ) : (
          <EmailVerificationStep
            email={personalData.email ?? ""}
            onConfirm={handleEmailVerificationConfirm}
            onBack={() => {
              setSubmitError(null)
              setStep(4)
            }}
            onResend={handleResendVerification}
            isLoading={isSubmitting}
            isResending={isResendingVerification}
            error={submitError}
          />
        )}

        <p className="mt-8 text-center text-sm text-muted-foreground">
          Already have an account?{" "}
          <Button variant="link" asChild className="h-auto p-0 text-sm font-normal">
            <Link href="/login">Log in</Link>
          </Button>
        </p>
      </div>
    </div>
  )
}
