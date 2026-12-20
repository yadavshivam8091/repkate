import { AppSidebar } from "@/components/layout/Sidebar"
import { AppProviders } from "@/components/providers"
import { TopNav } from "@/components/layout/TopNav"
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar"

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <AppProviders>
      <SidebarProvider>
        <AppSidebar />
        <SidebarInset className="flex h-screen w-auto min-w-0 flex-col overflow-hidden">
          <TopNav />
          <main className="flex min-h-0 flex-1 flex-col overflow-y-auto bg-background">
            {children}
          </main>
        </SidebarInset>
      </SidebarProvider>
    </AppProviders>
  )
}
