import { Link } from "react-router-dom"
import { AlertTriangleIcon, ArrowUpRightIcon, BookOpenIcon, CopyIcon, TicketIcon } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Separator } from "@/components/ui/separator"
import { DraftBadge, DuplicateBadge, LevelBadge, StatusBadge } from "@/components/badges"
import { Feedback } from "@/components/feedback"
import { humanize, pct } from "@/lib/format"
import { cn } from "@/lib/utils"
import { LABEL_FIELDS, type AnalysisResult, type EvidenceItem } from "@/lib/types"

const DECISION_TEXT = {
  recommend: "Recommend",
  recommend_with_caution: "Recommend with caution",
  escalate: "Escalate",
}

const SOURCE_TEXT = { knn: "Similar-ticket vote", llm: "LLM fallback", none: "No match" }

const anchor = (id: string) => `ev-${id.replace(/[^A-Za-z0-9-]/g, "-")}`

function TicketLink({ id, className }: { id: string; className?: string }) {
  return (
    <Link to={`/tickets/${id}`} className={cn("font-mono text-xs font-medium underline-offset-4 hover:underline", className)}>
      {id}
    </Link>
  )
}

function CitationChip({ id }: { id: string }) {
  return (
    <a
      href={`#${anchor(id)}`}
      className="inline-flex items-center rounded border bg-background px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground hover:border-foreground/30 hover:text-foreground"
    >
      {id}
    </a>
  )
}

// ----------------------------------------------------------------- decision
function DecisionCard({ r }: { r: AnalysisResult }) {
  const c = r.confidence
  const t = r.timings_ms
  const total = Object.values(t).reduce((a, b) => a + b, 0)
  return (
    <Card>
      <CardHeader>
        <CardDescription>Overall confidence</CardDescription>
        <CardTitle className="flex flex-wrap items-center gap-3 text-lg">
          <LevelBadge level={c.level} />
          {DECISION_TEXT[c.decision]}
          {c.escalation_group && (
            <span className="text-sm font-normal text-muted-foreground">
              to <span className="font-medium text-foreground">{c.escalation_group}</span>
            </span>
          )}
        </CardTitle>
        <CardAction className="text-right text-xs text-muted-foreground">
          {r.ticket.id ? <>Stored as <TicketLink id={r.ticket.id} className="text-foreground" /></> : "Dry run · not stored"}
          <div className="mt-1">{(total / 1000).toFixed(1)} s total</div>
        </CardAction>
      </CardHeader>
      <CardContent className="grid gap-4 md:grid-cols-2">
        <div>
          <h4 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">Why</h4>
          <ul className="space-y-1 text-sm">
            {c.reasons.map((reason, i) => <li key={i} className="flex gap-2"><span className="text-muted-foreground">•</span>{reason}</li>)}
          </ul>
          {c.duplicate_of && (
            <p className="mt-3 flex items-center gap-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
              <CopyIcon className="size-4 shrink-0" />
              Possible duplicate of open ticket <TicketLink id={c.duplicate_of} />. Consider linking.
            </p>
          )}
        </div>
        <div>
          {c.clarifying_questions.length > 0 ? (
            <>
              <h4 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">Ask the user</h4>
              <ul className="space-y-1 text-sm">
                {c.clarifying_questions.map((q, i) => <li key={i} className="flex gap-2"><span className="text-muted-foreground">?</span>{q}</li>)}
              </ul>
            </>
          ) : (
            <>
              <h4 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">Timings</h4>
              <dl className="grid w-fit grid-cols-[auto_auto] gap-x-8 gap-y-1 text-sm">
                {Object.entries(t).map(([k, v]) => (
                  <div key={k} className="contents"><dt className="text-muted-foreground">{humanize(k)}</dt><dd className="text-right tabular-nums">{v} ms</dd></div>
                ))}
              </dl>
            </>
          )}
        </div>
      </CardContent>
    </Card>
  )
}

// ----------------------------------------------------------- recommendation
function RecommendationCard({ r, canFeedback }: { r: AnalysisResult; canFeedback: boolean }) {
  const rec = r.recommendation
  const leadsOnly = rec.status === "escalate" && rec.steps.length > 0
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">Recommended resolution <DraftBadge status={rec.status} /></CardTitle>
        <CardDescription>
          {rec.source === "llm" ? "Drafted by the LLM from the evidence below; every step cites its source."
            : rec.source === "extractive" ? "LLM unavailable: past resolutions are quoted as-is."
            : "No usable evidence was found."}
        </CardDescription>
        {canFeedback && rec.steps.length > 0 && (
          <CardAction>
            <Feedback analysisId={r.analysis_id} targetType="recommendation" targetId="all" verdicts={["useful", "incorrect", "unresolved"]} />
          </CardAction>
        )}
      </CardHeader>
      <CardContent className="space-y-4">
        {rec.summary && <p className="text-sm">{rec.summary}</p>}
        {leadsOnly && (
          <p className="flex items-center gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
            <AlertTriangleIcon className="size-4 shrink-0" /> Evidence is weak. Treat these steps as leads, not a fix.
          </p>
        )}
        {rec.steps.length > 0 ? (
          <ol className="space-y-3">
            {rec.steps.map((s, i) => (
              <li key={i} className="flex gap-3">
                <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-medium">{i + 1}</span>
                <div className="min-w-0 flex-1">
                  <p className="text-sm leading-6">{s.text}</p>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5">
                    {s.evidence_ids.map((id) => <CitationChip key={id} id={id} />)}
                    <span className="text-xs text-muted-foreground">support {pct(s.support)}</span>
                  </div>
                </div>
                {canFeedback && <Feedback analysisId={r.analysis_id} targetType="recommendation" targetId={String(i + 1)} />}
              </li>
            ))}
          </ol>
        ) : (
          <p className="text-sm text-muted-foreground">No steps to recommend.</p>
        )}
        {rec.reasons.length > 0 && (
          <p className="text-xs text-muted-foreground">{rec.reasons.join(" · ")}</p>
        )}
        {rec.dropped_steps.length > 0 && (
          <details className="rounded-md border bg-muted/40 px-3 py-2 text-sm">
            <summary className="cursor-pointer text-muted-foreground">
              {rec.dropped_steps.length} step{rec.dropped_steps.length > 1 ? "s" : ""} dropped by the citation check
            </summary>
            <ul className="mt-2 space-y-2">
              {rec.dropped_steps.map((d, i) => (
                <li key={i}>
                  <p className="text-muted-foreground line-through decoration-muted-foreground/40">{d.text}</p>
                  <p className="text-xs text-muted-foreground">{d.reason}</p>
                </li>
              ))}
            </ul>
          </details>
        )}
      </CardContent>
    </Card>
  )
}

// ------------------------------------------------------------------ evidence
function EvidenceRow({ e }: { e: EvidenceItem }) {
  const Icon = e.source_type === "ticket" ? TicketIcon : BookOpenIcon
  return (
    <li id={anchor(e.evidence_id)} className="scroll-mt-20 py-3 first:pt-0 last:pb-0 target:bg-muted/60">
      <div className="flex flex-wrap items-center gap-2">
        <Icon className="size-4 text-muted-foreground" />
        {e.source_type === "ticket" ? <TicketLink id={e.evidence_id} /> : <span className="font-mono text-xs font-medium">{e.evidence_id}</span>}
        <span className="min-w-0 flex-1 truncate text-sm font-medium">{e.title}</span>
        {e.cited && <Badge variant="secondary">cited</Badge>}
        <span className="text-xs tabular-nums text-muted-foreground">sim {e.similarity?.toFixed(2) ?? "—"}</span>
      </div>
      <p className="mt-1.5 whitespace-pre-line text-sm text-muted-foreground">{e.excerpt}</p>
      {e.match_reasons.length > 0 && (
        <p className="mt-1 text-xs text-muted-foreground/80">Matched on: {e.match_reasons.join(" · ")}</p>
      )}
    </li>
  )
}

function EvidenceCard({ r }: { r: AnalysisResult }) {
  const items = [...r.evidence].sort((a, b) => Number(b.cited) - Number(a.cited))
  return (
    <Card>
      <CardHeader>
        <CardTitle>Evidence</CardTitle>
        <CardDescription>Resolved tickets and approved KB sections given to the LLM, with what matched.</CardDescription>
      </CardHeader>
      <CardContent>
        {items.length ? <ul className="divide-y">{items.map((e) => <EvidenceRow key={e.evidence_id} e={e} />)}</ul>
          : <p className="text-sm text-muted-foreground">No evidence above the similarity threshold.</p>}
      </CardContent>
    </Card>
  )
}

// ------------------------------------------------------------ classification
function ClassificationCard({ r, canFeedback }: { r: AnalysisResult; canFeedback: boolean }) {
  const c = r.classification
  return (
    <Card>
      <CardHeader>
        <CardTitle>Classification</CardTitle>
        <CardDescription className="flex flex-wrap items-center gap-2">
          {SOURCE_TEXT[c.source]}
          {c.needs_review && <Badge variant="outline" className="border-amber-200 bg-amber-50 text-amber-800">needs review</Badge>}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <dl className="divide-y">
          {LABEL_FIELDS.map((f) => (
            <div key={f} className="flex items-center gap-3 py-2 first:pt-0">
              <dt className="w-28 shrink-0 text-xs text-muted-foreground">{humanize(f)}</dt>
              <dd className="min-w-0 flex-1 text-sm font-medium">{c[f].label ?? <span className="text-muted-foreground">—</span>}</dd>
              <span className="w-10 text-right text-xs tabular-nums text-muted-foreground">{c[f].confidence != null ? pct(c[f].confidence) : ""}</span>
              {canFeedback && c[f].label && <Feedback analysisId={r.analysis_id} targetType="classification" targetId={f} />}
            </div>
          ))}
        </dl>
        {c.reason && <p className="mt-3 text-xs text-muted-foreground">{c.reason}</p>}
        {c.source === "llm" && <p className="mt-2 text-xs text-muted-foreground">LLM labels carry no confidence score.</p>}
        {c.neighbours.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-1.5">
            <span className="text-xs text-muted-foreground">Voted by</span>
            {c.neighbours.map((id) => <TicketLink key={id} id={id} className="text-muted-foreground" />)}
          </div>
        )}
      </CardContent>
    </Card>
  )
}

// ----------------------------------------------------------------- similar
function SimilarCard({ r, canFeedback }: { r: AnalysisResult; canFeedback: boolean }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Similar tickets</CardTitle>
        <CardDescription>Any status, so open incidents show up as duplicates.</CardDescription>
      </CardHeader>
      <CardContent>
        {r.similar_tickets.length === 0 ? <p className="text-sm text-muted-foreground">None found.</p> : (
          <ul className="divide-y">
            {r.similar_tickets.map((t) => (
              <li key={t.ticket_id} className="py-2.5 first:pt-0 last:pb-0">
                <div className="flex items-start gap-2">
                  <div className="min-w-0 flex-1">
                    <Link to={`/tickets/${t.ticket_id}`} className="group flex items-start gap-1 text-sm font-medium hover:underline underline-offset-4">
                      <span className="line-clamp-2">{t.title}</span>
                      <ArrowUpRightIcon className="mt-0.5 size-3.5 shrink-0 text-muted-foreground opacity-0 group-hover:opacity-100" />
                    </Link>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                      <span className="font-mono">{t.ticket_id}</span>
                      <StatusBadge status={t.status} />
                      {t.is_duplicate && <DuplicateBadge />}
                      <span className="tabular-nums">sim {t.similarity?.toFixed(2) ?? "—"}</span>
                    </div>
                  </div>
                  {canFeedback && <Feedback analysisId={r.analysis_id} targetType="similar_ticket" targetId={t.ticket_id} />}
                </div>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}

export function AnalysisView({ result }: { result: AnalysisResult }) {
  const canFeedback = result.ticket.id !== null   // dry runs are not stored
  return (
    <div className="space-y-6">
      <DecisionCard r={result} />
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <RecommendationCard r={result} canFeedback={canFeedback} />
          <EvidenceCard r={result} />
        </div>
        <div className="space-y-6">
          <ClassificationCard r={result} canFeedback={canFeedback} />
          <SimilarCard r={result} canFeedback={canFeedback} />
        </div>
      </div>
      <Separator />
      <p className="text-xs text-muted-foreground">
        Analysis {result.analysis_id}. The assistant only recommends; it does not change tickets or systems.
      </p>
    </div>
  )
}
