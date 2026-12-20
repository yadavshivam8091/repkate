import { redirect } from "next/navigation"

/** The marketplace is the Library's Apps shelf now — one shop, not two.
 *  Kept as a redirect because links to this URL are already out there. */
export default function MarketplaceRedirect() {
  redirect("/library/apps")
}
