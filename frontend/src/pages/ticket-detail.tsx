import { useState } from "react"
import { Link, useParams } from "react-router-dom"
import { ArrowLeftIcon, CheckCircle2Icon, Loader2Icon } from "lucide-react"
import { toast } from "sonner"
import { AnalysisView } from "@/components/analysis-view"
import { LevelBadge, PriorityBadge, SensitivityBadge, StatusBadge, SyntheticBadge } from "@/components/badges"
import { Empty, ErrorState, Loading } from "@/components/states"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { useApi } from "@/hooks/use-api"
import { api, ApiError, type ResolveInput } from "@/lib/api"
import { dateTime, hours, humanize } from "@/lib/format"
import { useRole } from "@/lib/role"
import type { Taxonomy, Ticket } from "@/lib/types"

function LabelSelect({ label, value, options, onChange }: {
  label: string; value: string; options: string[]; onChange: (v: string) => void
}) {
  return (
    <div className="grid gap-1.5">
      <Label className="text-xs text-muted-foreground">{label}</Label>
      <Select value={value} onValueChange={(v) => onChange(v as string)} disabled={!options.length}>
        <SelectTrigger className="w-full"><SelectValue>{(v: string | null) => v || "—"}</SelectValue></SelectTrigger>
        <SelectContent>{options.map((o) => <SelectItem key={o} value={o}>{o}</SelectItem>)}</SelectContent>
      </Select>
    </div>
  )
}

// Analyst closes the ticket and may correct the predicted labels. The backend decides
// whether the notes are good enough to become evidence (quality gate).
function ResolveDialog({ ticket, taxonomy, onDone }: { ticket: Ticket; taxonomy: Taxonomy | null; onDone: () => void }) {
  const { role } = useRole()
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [form, setForm] = useState({
    status: "resolved" as ResolveInput["status"],
    resolution_notes: "",
    category: ticket.category ?? "",
    subcategory: ticket.subcategory ?? "",
    intent: ticket.intent ?? "",
    priority: ticket.priority ?? "",
    assignment_group: ticket.assignment_group ?? "",
  })
  const cat = taxonomy?.categories[form.category]
  const set = (k: keyof typeof form) => (v: string) =>
    setForm((f) => ({ ...f, [k]: v, ...(k === "category" && v !== f.category && { subcategory: "", assignment_group: "" }) }))

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    const changed = (k: "category" | "subcategory" | "intent" | "priority" | "assignment_group") =>
      form[k] && form[k] !== (ticket[k] ?? "") ? form[k] : undefined
    try {
      const r = await api.resolve(role, ticket.id, {
        status: form.status,
        resolution_notes: form.resolution_notes.trim(),
        category: changed("category"),
        subcategory: changed("subcategory"),
        intent: changed("intent"),
        priority: changed("priority"),
        assignment_group: changed("assignment_group"),
      })
      toast.success(`${ticket.id} ${r.status} in ${hours(r.time_to_resolve_hours)}`, {
        description: r.is_reference ? "Notes passed the quality gate: now used as evidence." : "Not used as evidence (notes too short or ticket closed).",
      })
      setOpen(false)
      onDone()
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Could not resolve")
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button />}><CheckCircle2Icon /> Resolve</DialogTrigger>
      <DialogContent className="sm:max-w-lg">
        <form onSubmit={submit} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>Resolve {ticket.id}</DialogTitle>
            <DialogDescription>Record what fixed it. Correct the labels if the prediction was wrong.</DialogDescription>
          </DialogHeader>
          <div className="grid gap-1.5">
            <Label htmlFor="notes">Resolution notes</Label>
            <Textarea id="notes" required rows={4} maxLength={5000} value={form.resolution_notes}
              onChange={(e) => set("resolution_notes")(e.target.value)} placeholder="Root cause and the steps that fixed it" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <LabelSelect label="Status" value={form.status} options={["resolved", "closed"]} onChange={set("status")} />
            <LabelSelect label="Category" value={form.category} options={Object.keys(taxonomy?.categories ?? {})} onChange={set("category")} />
            <LabelSelect label="Subcategory" value={form.subcategory} options={cat?.subcategories ?? []} onChange={set("subcategory")} />
            <LabelSelect label="Assignment group" value={form.assignment_group} options={cat?.assignment_groups ?? []} onChange={set("assignment_group")} />
            <LabelSelect label="Intent" value={form.intent} options={taxonomy?.intents ?? []} onChange={set("intent")} />
            <LabelSelect label="Priority" value={form.priority} options={taxonomy?.priorities ?? []} onChange={set("priority")} />
          </div>
          <DialogFooter>
            <DialogClose render={<Button type="button" variant="outline" />}>Cancel</DialogClose>
            <Button type="submit" disabled={busy || !form.resolution_notes.trim()}>
              {busy && <Loader2Icon className="animate-spin" />} Save
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 text-sm">{children ?? "—"}</dd>
    </div>
  )
}

export function TicketDetailPage() {
  const { id = "" } = useParams()
  const detail = useApi((role) => api.ticket(role, id), [id])
  const taxonomy = useApi(api.taxonomy)

  if (detail.loading && !detail.data) return <Loading />
  if (detail.error) {
    return (
      <div className="space-y-4">
        <BackLink />
        {detail.error instanceof ApiError && detail.error.status === 404
          ? <Empty>Ticket {id} was not found, or your role can't see it.</Empty>
          : <ErrorState error={detail.error} onRetry={detail.reload} />}
      </div>
    )
  }
  if (!detail.data) return null
  const { ticket: t, events, analyses, latest_analysis } = detail.data
  const isOpen = t.status === "open" || t.status === "in_progress"

  return (
    <div className="space-y-6">
      <BackLink />
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            <span className="font-mono">{t.id}</span>
            <StatusBadge status={t.status} />
            <PriorityBadge value={t.priority} />
            <SensitivityBadge value={t.sensitivity} />
            {t.is_synthetic && <SyntheticBadge />}
            {t.is_reference && <Badge variant="secondary">used as evidence</Badge>}
          </div>
          <h1 className="mt-2 text-xl font-semibold tracking-tight">{t.title}</h1>
        </div>
        {isOpen && <ResolveDialog key={t.id} ticket={t} taxonomy={taxonomy.data} onDone={detail.reload} />}
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader><CardTitle>Details</CardTitle></CardHeader>
          <CardContent className="space-y-5">
            <p className="whitespace-pre-line text-sm">{t.description || <span className="text-muted-foreground">No description.</span>}</p>
            {t.symptoms && <Field label="Symptoms">{t.symptoms}</Field>}
            <dl className="grid gap-4 sm:grid-cols-3">
              <Field label="Category">{t.category}</Field>
              <Field label="Subcategory">{t.subcategory}</Field>
              <Field label="Intent">{t.intent}</Field>
              <Field label="Assignment group">{t.assignment_group}</Field>
              <Field label="Service">{t.affected_services.length ? t.affected_services.join(", ") : t.service}</Field>
              <Field label="Environment">{t.environment}</Field>
              <Field label="Created">{dateTime(t.created_at)}</Field>
              <Field label="Resolved">{dateTime(t.resolved_at)}</Field>
            </dl>
            {t.resolution_notes && (
              <div className="rounded-md border bg-muted/40 p-3">
                <div className="mb-1 text-xs font-medium text-muted-foreground">Resolution notes</div>
                <p className="whitespace-pre-line text-sm">{t.resolution_notes}</p>
              </div>
            )}
          </CardContent>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader><CardTitle>Timeline</CardTitle><CardDescription>Events used for MTTR.</CardDescription></CardHeader>
            <CardContent>
              {events.length ? (
                <ol className="relative space-y-4 border-l pl-4">
                  {events.map((e, i) => (
                    <li key={i} className="relative">
                      <span className="absolute top-1.5 -left-[21px] size-2 rounded-full bg-foreground/60 ring-4 ring-card" />
                      <div className="text-sm font-medium">{humanize(e.event)} {e.assisted && <span className="font-normal text-muted-foreground">· assisted</span>}</div>
                      <div className="text-xs text-muted-foreground">{dateTime(e.at)}</div>
                    </li>
                  ))}
                </ol>
              ) : <p className="text-sm text-muted-foreground">No events. Seed tickets carry only their timestamps.</p>}
            </CardContent>
          </Card>
          {analyses.length > 0 && (
            <Card>
              <CardHeader><CardTitle>Analyses</CardTitle></CardHeader>
              <CardContent>
                <ul className="space-y-2">
                  {analyses.map((a) => (
                    <li key={a.analysis_id} className="flex items-center justify-between gap-2 text-sm">
                      <span className="text-muted-foreground">{dateTime(a.created_at)}</span>
                      <span className="flex items-center gap-2">{humanize(a.decision)} <LevelBadge level={a.confidence_level} /></span>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          )}
        </div>
      </div>

      {latest_analysis && (
        <section>
          <h2 className="mb-4 text-lg font-semibold tracking-tight">Latest analysis</h2>
          <AnalysisView result={latest_analysis} />
        </section>
      )}
    </div>
  )
}

function BackLink() {
  return (
    <Link to="/tickets" className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
      <ArrowLeftIcon className="size-4" /> Tickets
    </Link>
  )
}
