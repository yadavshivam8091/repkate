import { AppProviders } from "@/components/providers"

/**
 * The app surface uses the PLATFORM's appearance — same palette, same fonts,
 * same theme.
 *
 * It used to wear its own ("Ledger": warm paper, indigo, IBM Plex), on the
 * argument that an app looking different from the builder says "you made a real
 * thing". In practice the two surfaces sit one click apart and a person crosses
 * between them constantly, so two palettes read as two products with a bug
 * rather than as one product with range. The platform's system already handles
 * light and dark, Devanagari, and every shadcn part; a second one only had to
 * be kept in step with it forever.
 *
 * So there is nothing to scope here. Tokens come from `app/globals.css` and the
 * font from the root layout, exactly as on every platform page.
 */
export default function WorkflowAppLayout({ children }: { children: React.ReactNode }) {
  return <AppProviders>{children}</AppProviders>
}
