import { ThemeToggle } from "@/components/ui/theme-toggle"

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen">
      {/* Left — form panel */}
      <div className="relative flex w-full flex-col lg:w-1/2">
        <div className="absolute top-4 right-4 z-10">
          <ThemeToggle />
        </div>
        {children}
      </div>

      {/* Right — branded panel */}
      <div className="relative hidden overflow-hidden bg-slate-950 lg:flex lg:w-1/2">
        {/* grid pattern */}
        <div
          className="absolute inset-0 opacity-[0.07]"
          style={{
            backgroundImage:
              "linear-gradient(to right, #fff 1px, transparent 1px), linear-gradient(to bottom, #fff 1px, transparent 1px)",
            backgroundSize: "48px 48px",
          }}
        />
        {/* radial glow */}
        <div className="absolute inset-0 bg-[radial-gradient(ellipse_80%_80%_at_50%_-20%,rgba(120,87,255,0.3),transparent)]" />

        <div className="relative flex flex-1 flex-col items-center justify-center gap-8 p-12 text-center">
          <div className="flex size-16 items-center justify-center rounded-2xl bg-white/10 backdrop-blur-sm ring-1 ring-white/20">
            <span className="text-3xl font-black text-white">R</span>
          </div>
          <div className="space-y-3">
            <h2 className="text-3xl font-bold text-white">
              Automate anything.
              <br />
              In your own accounts.
            </h2>
            <p className="text-lg text-slate-400">
              Browser-native automation that works inside the portals
              your team already uses — no API keys required.
            </p>
          </div>

          {/* feature pills */}
          <div className="flex flex-wrap justify-center gap-2">
            {[
              "GST Portal",
              "Bank Downloads",
              "Tally Sync",
              "Invoice Upload",
              "PF Challan",
              "WhatsApp Alerts",
            ].map((label) => (
              <span
                key={label}
                className="rounded-full border border-white/10 bg-white/5 px-4 py-1.5 text-sm text-slate-300 backdrop-blur-sm"
              >
                {label}
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
