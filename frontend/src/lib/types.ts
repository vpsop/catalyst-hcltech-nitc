// Shapes returned by the FastAPI backend (backend/app). Responses are plain dicts,
// so these mirror app/pipeline.py, app/services.py and app/main.py.

export type Role = "analyst" | "security"
export type Status = "open" | "in_progress" | "resolved" | "closed"
export type Sensitivity = "public" | "internal" | "restricted"
export type Level = "HIGH" | "MEDIUM" | "LOW"
export type Decision = "recommend" | "recommend_with_caution" | "escalate"
export type Verdict = "useful" | "incorrect" | "unresolved"
export type FeedbackTarget = "similar_ticket" | "recommendation" | "classification"

export interface Health {
  status: string
  database: "ok" | "unavailable"
  llm_configured: boolean
}

export interface Taxonomy {
  categories: Record<string, { subcategories: string[]; assignment_groups: string[] }>
  intents: string[]
  priorities: string[]
  roles: Role[]
}

export interface Prediction {
  label: string | null
  confidence: number | null
}

export const LABEL_FIELDS = ["category", "subcategory", "intent", "priority", "assignment_group"] as const
export type LabelField = (typeof LABEL_FIELDS)[number]

export interface AnalysisResult {
  analysis_id: string
  ticket: {
    id: string | null
    title: string
    description: string
    symptoms: string | null
    service: string | null
    environment: string | null
  }
  classification: Record<LabelField, Prediction> & {
    source: "knn" | "llm" | "none"
    reason: string
    needs_review: boolean
    neighbours: string[]
  }
  similar_tickets: SimilarTicket[]
  recommendation: {
    status: "draft" | "needs_review" | "escalate"
    source: "llm" | "extractive" | "none"
    summary: string
    reasons: string[]
    steps: { text: string; evidence_ids: string[]; support: number }[]
    dropped_steps: { text: string; citations: string[]; reason: string }[]
  }
  evidence: EvidenceItem[]
  confidence: {
    level: Level
    decision: Decision
    reasons: string[]
    signals: Record<string, string | number | boolean | null>
    clarifying_questions: string[]
    escalation_group: string | null
    duplicate_of: string | null
  }
  timings_ms: Record<string, number>
}

export interface SimilarTicket {
  ticket_id: string
  title: string
  status: Status
  category: string | null
  subcategory: string | null
  score: number
  similarity: number | null
  is_duplicate: boolean
  match_reasons: string[]
}

export interface EvidenceItem {
  evidence_id: string
  source_type: "ticket" | "kb"
  title: string
  excerpt: string
  similarity: number | null
  match_reasons: string[]
  cited: boolean
}

export interface TicketRow {
  ticket_id: string
  title: string
  status: Status
  category: string | null
  subcategory: string | null
  intent: string | null
  priority: string | null
  service: string | null
  environment?: string | null
  assignment_group: string | null
  created_at: string
  resolved_at: string | null
  score?: number
  similarity?: number | null
  match_reasons?: string[]
}

export interface SearchResponse {
  mode: "list" | "search"
  results: TicketRow[]
}

export interface Ticket {
  id: string
  title: string
  description: string
  symptoms: string | null
  affected_services: string[]
  service: string | null
  environment: string | null
  assignment_group: string | null
  category: string | null
  subcategory: string | null
  intent: string | null
  priority: string | null
  status: Status
  sensitivity: Sensitivity
  resolution_notes: string | null
  created_at: string
  resolved_at: string | null
  is_synthetic: boolean
  is_reference: boolean
}

export interface TicketDetail {
  ticket: Ticket
  events: { event: string; assisted: boolean; at: string }[]
  analyses: { analysis_id: string; confidence_level: Level; decision: Decision; created_at: string }[]
  latest_analysis: AnalysisResult | null
}

export interface ResolveResponse {
  ticket_id: string
  status: Status
  resolved_at: string
  is_reference: boolean
  assisted: boolean
  sensitivity: Sensitivity
  labels: Record<LabelField, string | null>
  time_to_resolve_hours: number
}

export interface MttrStat {
  n: number
  mean_hours: number
  median_hours: number
}
export type MttrPair = { baseline?: MttrStat; assisted?: MttrStat }

export interface Mttr {
  note: string
  overall: MttrPair
  by_priority: Record<string, MttrPair>
  by_category: Record<string, MttrPair>
  time_to_recommendation: { n: number; mean_seconds: number | null }
}

export interface AuditRecord {
  analysis_id: string
  request_id: string | null
  ticket_id: string
  role: Role | null
  created_at: string
  confidence_level: Level
  decision: Decision
  model_versions: Record<string, string>
  input: AnalysisResult["ticket"]
  result: AnalysisResult
  feedback: { target_type: FeedbackTarget; target_id: string; verdict: Verdict; comment: string | null; analyst: string | null; at: string }[]
}
