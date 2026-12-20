import { redirect } from "next/navigation"

import { auth } from "@/lib/auth"
import { OpsTeam } from "@/features/ops/team"

export default async function OpsTeamPage() {
  const session = await auth()
  // Granting/revoking ops access is super_admin only — everyone else gets bounced.
  if (session?.user?.platformRole !== "super_admin") {
    redirect("/ops/templates")
  }
  return <OpsTeam />
}
