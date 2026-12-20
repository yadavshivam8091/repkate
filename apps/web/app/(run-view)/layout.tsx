import { AppSidebar } from "@/components/layout/Sidebar"
import { AppProviders } from "@/components/providers"
import { TopNav } from "@/components/layout/TopNav"
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar"

/** Same frame as the dashboard: one top bar owning the sidebar toggle, the back
 *  arrow and the trail. The run page used to hand-roll its own header here,
 *  which is how the product ended up with two sidebar toggles. */
export default function RunViewLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <AppProviders>
      <SidebarProvider defaultOpen={false}>
        <AppSidebar />
        <SidebarInset className="flex h-screen w-auto min-w-0 flex-col overflow-hidden">
          <TopNav />
          <main className="flex min-h-0 flex-1 flex-col overflow-hidden bg-background">
            {children}
          </main>
        </SidebarInset>
      </SidebarProvider>
    </AppProviders>
  )
}
