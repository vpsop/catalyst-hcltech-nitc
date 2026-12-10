import { createContext, useContext, useState, type ReactNode } from "react"
import type { Role } from "@/lib/types"

// The backend trusts the X-Role header (no login). The choice is kept in localStorage.
const KEY = "ticket-assistant.role"
const RoleContext = createContext<{ role: Role; setRole: (r: Role) => void } | null>(null)

export function RoleProvider({ children }: { children: ReactNode }) {
  const [role, setRoleState] = useState<Role>(() =>
    localStorage.getItem(KEY) === "security" ? "security" : "analyst",
  )
  const setRole = (r: Role) => {
    localStorage.setItem(KEY, r)
    setRoleState(r)
  }
  return <RoleContext.Provider value={{ role, setRole }}>{children}</RoleContext.Provider>
}

export function useRole() {
  const ctx = useContext(RoleContext)
  if (!ctx) throw new Error("useRole outside RoleProvider")
  return ctx
}
