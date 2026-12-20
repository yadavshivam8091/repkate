import { withReticle } from "@reticlehq/next"
import type { NextConfig } from "next"
import createNextIntlPlugin from "next-intl/plugin"

const nextConfig: NextConfig = {
  /* config options here */
}

// Cookie/profile-based locale (no URL routing). Request config in ./i18n/request.ts.
const withNextIntl = createNextIntlPlugin("./i18n/request.ts")

// `withReticle` is dev-only: it adds source mapping so an agent driving the app
// can point at the component behind a pixel. No effect on a production build.
export default withReticle(withNextIntl(nextConfig))
