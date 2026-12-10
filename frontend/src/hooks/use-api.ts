import { useCallback, useEffect, useState } from "react"
import { useRole } from "@/lib/role"
import type { Role } from "@/lib/types"

// Loads data for the current role and reloads when the role or deps change.
export function useApi<T>(load: (role: Role) => Promise<T>, deps: unknown[] = []) {
  const { role } = useRole()
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<Error | null>(null)
  const [loading, setLoading] = useState(true)
  const [tick, setTick] = useState(0)

  useEffect(() => {
    let live = true
    setLoading(true)
    setError(null)
    load(role)
      .then((d) => live && setData(d))
      .catch((e: Error) => {
        if (!live) return
        setData(null)
        setError(e)
      })
      .finally(() => live && setLoading(false))
    return () => {
      live = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [role, tick, ...deps])

  const reload = useCallback(() => setTick((t) => t + 1), [])
  return { data, error, loading, reload, setData }
}
