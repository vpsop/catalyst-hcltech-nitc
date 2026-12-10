import { NavLink, Outlet } from "react-router-dom"
import { ShieldCheckIcon } from "lucide-react"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { useApi } from "@/hooks/use-api"
import { api } from "@/lib/api"
import { useRole } from "@/lib/role"
import { cn } from "@/lib/utils"
import type { Role } from "@/lib/types"

const NAV = [
  { to: "/", label: "Analyze", end: true },
  { to: "/tickets", label: "Tickets" },
  { to: "/metrics", label: "MTTR" },
  { to: "/audit", label: "Audit" },
]

function HealthDot() {
  const { data, error } = useApi(api.health)
  const ok = data?.database === "ok"
  const text = error ? "API offline" : !data ? "Checking…" : ok ? (data.llm_configured ? "Online" : "Online · no LLM key") : "Database down"
  return (
    <span className="hidden items-center gap-1.5 text-xs text-muted-foreground sm:flex">
      <span className={cn("size-2 rounded-full", error || (data && !ok) ? "bg-red-500" : ok ? "bg-emerald-500" : "bg-muted-foreground/40")} />
      {text}
    </span>
  )
}

export function Layout() {
  const { role, setRole } = useRole()
  return (
    <div className="min-h-svh bg-muted/40">
      <header className="sticky top-0 z-40 border-b bg-background">
        <div className="mx-auto flex h-14 max-w-7xl items-center gap-6 px-4 sm:px-6">
          <div className="flex items-center gap-2 font-semibold">
            <span className="flex size-7 items-center justify-center rounded-md bg-primary text-primary-foreground">
              <ShieldCheckIcon className="size-4" />
            </span>
            <span className="hidden md:inline">Ticket Assistant</span>
          </div>
          <nav className="flex items-center gap-1">
            {NAV.map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                end={n.end}
                className={({ isActive }) =>
                  cn("rounded-md px-3 py-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground",
                    isActive && "bg-muted font-medium text-foreground")
                }
              >
                {n.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-4">
            <HealthDot />
            <div className="flex items-center gap-2">
              <span className="text-xs text-muted-foreground">Role</span>
              <Select value={role} items={{ analyst: "Analyst", security: "Security" }} onValueChange={(v) => v && setRole(v as Role)}>
                <SelectTrigger size="sm" className="w-28"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="analyst">Analyst</SelectItem>
                  <SelectItem value="security">Security</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
        <Outlet />
      </main>
    </div>
  )
}
