/**
 * Official brand hex per connector — sourced from simple-icons' own data
 * (https://cdn.jsdelivr.net/npm/simple-icons@latest/_data/simple-icons.json),
 * plus 3 Microsoft products simple-icons dropped from their color dataset but
 * still serves the outline SVG for (their well-known, stable brand colors).
 *
 * Needed because simple-icons ships its SVGs with NO fill at all (deliberately
 * colorless — meant to be inlined and colored via CSS `currentColor`, not used
 * via `<img src>`, which always renders them black). `<ConnectorIcon>` fetches
 * the raw SVG text and colors it using this map; see connector-icon.tsx.
 */
export const CONNECTOR_BRAND_COLORS: Record<string, string> = {
  slack: "#4A154B",
  gmail: "#EA4335",
  notion: "#000000",
  google_drive: "#4285F4",
  google_sheets: "#34A853",
  google_calendar: "#4285F4",
  google_docs: "#4285F4",
  outlook: "#0078D4",
  microsoft_teams: "#6264A7",
  microsoft_excel: "#217346",
  razorpay: "#0C2451",
  hubspot: "#FF7A59",
  shopify: "#7AB55C",
  whatsapp: "#25D366",
  woocommerce: "#96588A",
  amazon_sp_api: "#FF9900",
  zoho_books: "#E42527",
  zoho_crm: "#E42527",
  zoho_inventory: "#E42527",
  zoho_recruit: "#E42527",
}
