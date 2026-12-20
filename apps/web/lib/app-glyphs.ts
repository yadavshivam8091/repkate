/**
 * The one glyph registry: keys the app author may choose (what the app keeps —
 * leads, invoices, tickets…) plus the settings picker's own keys, so a glyph
 * chosen either way draws the same everywhere. Unknown keys fall back to initials.
 */
import {
  Boxes,
  Building2,
  CalendarDays,
  ClipboardList,
  Contact,
  FileCheck2,
  FileText,
  IndianRupee,
  Landmark,
  ListChecks,
  MessageSquare,
  Package,
  Receipt,
  ShoppingCart,
  Table2,
  Ticket,
  Truck,
  UserRoundSearch,
  Users,
  Wallet,
  Warehouse,
  type LucideIcon,
} from "lucide-react"

export const APP_GLYPHS: Record<string, LucideIcon> = {
  leads: Users,
  invoices: Receipt,
  tickets: Ticket,
  hiring: UserRoundSearch,
  stock: Boxes,
  orders: ShoppingCart,
  filings: FileCheck2,
  calendar: CalendarDays,
  chat: MessageSquare,
  sheet: Table2,
  customers: Contact,
  payments: IndianRupee,
  tasks: ListChecks,
  warehouse: Warehouse,
  package: Package,
  boxes: Boxes,
  receipt: Receipt,
  wallet: Wallet,
  landmark: Landmark,
  file: FileText,
  clipboard: ClipboardList,
  cart: ShoppingCart,
  truck: Truck,
  users: Users,
  building: Building2,
}

/** The picker's set — the business glyphs a person chooses by hand. */
export const APP_GLYPH_PICKER = [
  "warehouse", "package", "boxes", "receipt", "wallet", "landmark",
  "file", "clipboard", "cart", "truck", "users", "building",
] as const
