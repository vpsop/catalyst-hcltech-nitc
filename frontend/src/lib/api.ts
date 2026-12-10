import type {
  AnalysisResult, AuditRecord, FeedbackTarget, Health, LabelField, Mttr, ResolveResponse, Role,
  SearchResponse, Status, Taxonomy, TicketDetail, Verdict,
} from "@/lib/types"

export const API_URL = (import.meta.env.VITE_API_URL as string | undefined) ?? "http://localhost:8000"

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

// FastAPI errors are {"detail": "..."} or, for validation, {"detail": [{msg, loc}, ...]}
function detailOf(body: unknown): string | null {
  if (!body || typeof body !== "object" || !("detail" in body)) return null
  const d = (body as { detail: unknown }).detail
  if (typeof d === "string") return d
  if (Array.isArray(d)) return d.map((e) => `${(e.loc ?? []).slice(1).join(".")}: ${e.msg}`).join("; ")
  return null
}

async function request(path: string, role: Role, init: RequestInit = {}): Promise<Response> {
  let res: Response
  try {
    res = await fetch(API_URL + path, {
      ...init,
      headers: { "X-Role": role, ...(init.body ? { "Content-Type": "application/json" } : {}), ...init.headers },
    })
  } catch {
    throw new ApiError(0, `Cannot reach the API at ${API_URL}`)
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    throw new ApiError(res.status, detailOf(body) ?? `${res.status} ${res.statusText}`)
  }
  return res
}

const json = async <T,>(path: string, role: Role, init?: RequestInit) =>
  (await request(path, role, init)).json() as Promise<T>

export interface AnalyzeInput {
  title: string
  description: string
  symptoms?: string
  service?: string
  environment?: string
}

export interface SearchParams {
  q?: string
  category?: string
  subcategory?: string
  status?: Status[]
  service?: string
  environment?: string
  assignment_group?: string
  created_from?: string
  created_to?: string
  limit?: number
}

export interface ResolveInput {
  status: "resolved" | "closed"
  resolution_notes: string
  category?: string
  subcategory?: string
  intent?: string
  priority?: string
  assignment_group?: string
}

export const api = {
  health: (role: Role) => json<Health>("/health", role),
  taxonomy: (role: Role) => json<Taxonomy>("/taxonomy", role),

  analyze: (role: Role, body: AnalyzeInput, dryRun: boolean) =>
    json<AnalysisResult>(`/analyze${dryRun ? "?dry_run=true" : ""}`, role, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  feedback: (role: Role, body: {
    analysis_id: string; target_type: FeedbackTarget; target_id: string; verdict: Verdict; comment?: string
  }) => json<{ feedback_id: number; created_at: string }>("/feedback", role, {
    method: "POST",
    body: JSON.stringify(body),
  }),

  search: (role: Role, p: SearchParams) => {
    const qs = new URLSearchParams()
    for (const [k, v] of Object.entries(p)) {
      if (v === undefined || v === "") continue
      if (Array.isArray(v)) v.forEach((x) => qs.append(k, x))
      else qs.set(k, String(v))
    }
    return json<SearchResponse>(`/tickets/search?${qs}`, role)
  },

  ticket: (role: Role, id: string) => json<TicketDetail>(`/tickets/${encodeURIComponent(id)}`, role),

  resolve: (role: Role, id: string, body: ResolveInput) =>
    json<ResolveResponse>(`/tickets/${encodeURIComponent(id)}/resolve`, role, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  mttr: (role: Role) => json<Mttr>("/metrics/mttr", role),

  audit: async (role: Role, limit = 200): Promise<{ text: string; records: AuditRecord[] }> => {
    const text = await (await request(`/audit/export?limit=${limit}`, role)).text()
    const records = text.split("\n").filter(Boolean).map((l) => JSON.parse(l) as AuditRecord)
    return { text, records }
  },
}

export type { LabelField }
