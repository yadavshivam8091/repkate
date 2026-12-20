"use client"

import { useState } from "react"
import { CheckCircle2, Key, Loader2, Lock } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { createCredential, type CredentialItem, type CredentialType } from "@/lib/api/credentials"

type Field = {
  key: string
  label: string
  placeholder: string
  /** Masked input + no autofill. Off for the half of a pair that is not secret. */
  secret?: boolean
  multiline?: boolean
}

/**
 * What each credential type actually asks for.
 *
 * The form is GENERATED from this, because a single "Secret" box was wrong for
 * three of the four types: a username/password pair needs two inputs, and a
 * service-account key is a JSON document, not a one-line password.
 *
 * `POST /credentials` takes ONE opaque `secret` string, so a multi-field type is
 * serialised to JSON on submit (see `composeSecret`) and the dialog says so.
 */
const CREDENTIAL_TYPES: {
  value: CredentialType
  label: string
  fields: Field[]
  hint?: string
}[] = [
  {
    value: "api_key",
    label: "API Key",
    fields: [{ key: "api_key", label: "API key", placeholder: "Paste the key", secret: true }],
  },
  {
    value: "oauth2",
    label: "OAuth2 Token",
    fields: [
      { key: "access_token", label: "Access token", placeholder: "Paste the access token", secret: true },
      { key: "refresh_token", label: "Refresh token (optional)", placeholder: "Paste the refresh token", secret: true },
    ],
    hint: "Stored as JSON with both tokens, so a refresh does not need re-entering the pair.",
  },
  {
    value: "username_password",
    label: "Username / Password",
    fields: [
      { key: "username", label: "Username", placeholder: "e.g. ops@company.com" },
      { key: "password", label: "Password", placeholder: "Paste the password", secret: true },
    ],
    hint: "Stored as JSON: username and password.",
  },
  {
    value: "service_account",
    label: "Service Account JSON",
    fields: [
      {
        key: "service_account",
        label: "Service account key",
        placeholder: '{\n  "type": "service_account",\n  "project_id": "…"\n}',
        secret: true,
        multiline: true,
      },
    ],
    hint: "Paste the whole JSON key file.",
  },
]

/** One field → the raw value. Several fields → a JSON object, which is what the
 *  connection engine parses on redemption. */
function composeSecret(fields: Field[], values: Record<string, string>): string {
  if (fields.length === 1) return values[fields[0].key]?.trim() ?? ""
  const filled = Object.fromEntries(
    fields
      .map((f) => [f.key, values[f.key]?.trim() ?? ""])
      .filter(([, v]) => v !== ""),
  )
  return JSON.stringify(filled)
}

export function AddCredentialDialog({
  open,
  onClose,
  onAdded,
}: {
  open: boolean
  onClose: () => void
  onAdded: (cred: CredentialItem) => void
}) {
  const [name, setName] = useState("")
  const [credentialType, setCredentialType] = useState<CredentialType>("api_key")
  const [values, setValues] = useState<Record<string, string>>({})
  const [submitting, setSubmitting] = useState(false)
  const [done, setDone] = useState(false)

  const spec = CREDENTIAL_TYPES.find((t) => t.value === credentialType) ?? CREDENTIAL_TYPES[0]
  // Every required field filled — "required" is every field except the ones
  // whose label says otherwise.
  const complete = spec.fields
    .filter((f) => !f.label.includes("optional"))
    .every((f) => (values[f.key] ?? "").trim() !== "")

  function reset() {
    setName("")
    setCredentialType("api_key")
    setValues({})
    setSubmitting(false)
    setDone(false)
  }

  function handleClose() {
    reset()
    onClose()
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!name.trim() || !complete || submitting) return
    setSubmitting(true)
    try {
      const cred = await createCredential({
        name: name.trim(),
        credential_type: credentialType,
        secret: composeSecret(spec.fields, values),
      })
      toast.success(`"${cred.name}" saved`)
      onAdded(cred)
      setDone(true)
    } catch {
      toast.error("Failed to save credential. Please try again.")
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(v) => { if (!v) handleClose() }}>
      <DialogContent className="sm:max-w-md">

        {done ? (
          <div className="flex flex-col items-center gap-4 py-6 text-center">
            <CheckCircle2 className="size-12 text-primary" />
            <div>
              <p className="text-base font-semibold text-on-surface">Credential saved</p>
              <p className="mt-1 text-sm text-on-surface-variant">
                Encrypted at rest and ready to use in your workflows.
              </p>
            </div>
            <Button onClick={handleClose} className="mt-2">Done</Button>
          </div>
        ) : (
          <form onSubmit={(e) => void handleSubmit(e)}>
            <DialogHeader>
              <div className="flex items-center gap-2.5">
                <div className="flex size-8 items-center justify-center rounded-lg bg-primary/10">
                  <Key className="size-4 text-primary" />
                </div>
                <DialogTitle>Add Credential</DialogTitle>
              </div>
              <DialogDescription>
                Store an API key, OAuth token, or service account without needing a
                registered connector. Encrypted with a per-account key.
              </DialogDescription>
            </DialogHeader>

            <div className="flex flex-col gap-4 py-4">
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="cred-name">Name</Label>
                <Input
                  id="cred-name"
                  placeholder="e.g. Notion API Key, My Razorpay Key"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  autoComplete="off"
                  required
                />
              </div>

              <div className="flex flex-col gap-1.5">
                <Label htmlFor="cred-type">Type</Label>
                <Select
                  value={credentialType}
                  onValueChange={(v) => {
                    setCredentialType(v as CredentialType)
                    // The next type asks different questions — carrying over a
                    // password as an API key is how the wrong secret gets saved.
                    setValues({})
                  }}
                >
                  <SelectTrigger id="cred-type">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {CREDENTIAL_TYPES.map((t) => (
                      <SelectItem key={t.value} value={t.value}>
                        {t.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              {spec.fields.map((field) => (
                <div key={field.key} className="flex flex-col gap-1.5">
                  <Label htmlFor={`cred-${field.key}`}>{field.label}</Label>
                  {field.multiline ? (
                    <textarea
                      id={`cred-${field.key}`}
                      rows={6}
                      placeholder={field.placeholder}
                      value={values[field.key] ?? ""}
                      onChange={(e) => setValues((v) => ({ ...v, [field.key]: e.target.value }))}
                      className="w-full rounded-lg border border-input bg-transparent px-3 py-2 font-mono text-xs text-on-surface outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
                      autoComplete="off"
                      spellCheck={false}
                    />
                  ) : (
                    <div className="relative">
                      {field.secret ? (
                        <Lock className="absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-on-surface-variant" />
                      ) : null}
                      <Input
                        id={`cred-${field.key}`}
                        type={field.secret ? "password" : "text"}
                        placeholder={field.placeholder}
                        value={values[field.key] ?? ""}
                        onChange={(e) => setValues((v) => ({ ...v, [field.key]: e.target.value }))}
                        className={field.secret ? "pl-9" : undefined}
                        autoComplete={field.secret ? "new-password" : "off"}
                      />
                    </div>
                  )}
                </div>
              ))}

              <p className="text-[11px] text-on-surface-variant">
                {spec.hint ? `${spec.hint} ` : ""}Write-only — never returned by the API after
                saving.
              </p>
            </div>

            <DialogFooter>
              <Button type="button" variant="outline" onClick={handleClose} disabled={submitting}>
                Cancel
              </Button>
              <Button
 type="submit"
                disabled={submitting || !name.trim() || !complete}
              >
                {submitting && <Loader2 className="animate-spin" />}
                Save Credential
              </Button>
            </DialogFooter>
          </form>
        )}

      </DialogContent>
    </Dialog>
  )
}
