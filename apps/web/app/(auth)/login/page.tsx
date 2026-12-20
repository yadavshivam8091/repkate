import { LoginForm } from "@/features/auth/login"

type LoginPageProps = {
  searchParams?: Promise<{
    callbackUrl?: string | string[]
    error?: string | string[]
  }>
}

export default async function LoginPage({ searchParams }: LoginPageProps) {
  const params = await searchParams
  const callbackUrl = Array.isArray(params?.callbackUrl)
    ? params?.callbackUrl[0]
    : params?.callbackUrl
  const error = Array.isArray(params?.error) ? params?.error[0] : params?.error

  return <LoginForm callbackUrl={callbackUrl} authError={error} />
}
