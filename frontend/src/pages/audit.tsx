import { useState } from "react"
import { Link } from "react-router-dom"
import { DownloadIcon } from "lucide-react"
import { LevelBadge } from "@/components/badges"
import { Empty, ErrorState, Loading, PageHeader } from "@/components/states"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useApi } from "@/hooks/use-api"
import { api } from "@/lib/api"
import { dateTime, humanize } from "@/lib/format"
import type { AuditRecord } from "@/lib/types"

function download(text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "application/x-ndjson" }))
  const a = Object.assign(document.createElement("a"), { href: url, download: "audit.jsonl" })
  a.click()
  URL.revokeObjectURL(url)
}

function RecordDialog({ rec, onClose }: { rec: AuditRecord | null; onClose: () => void }) {
  return (
    <Dialog open={!!rec} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-2xl">
        {rec && (
          <>
            <DialogHeader>
              <DialogTitle>Analysis of {rec.ticket_id}</DialogTitle>
              <DialogDescription className="font-mono text-xs">{rec.analysis_id}</DialogDescription>
            </DialogHeader>
            <dl className="grid grid-cols-2 gap-3 text-sm">
              <div><dt className="text-xs text-muted-foreground">When</dt><dd>{dateTime(rec.created_at)}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Role</dt><dd>{rec.role ?? "—"}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Decision</dt><dd className="flex items-center gap-2">{humanize(rec.decision)} <LevelBadge level={rec.confidence_level} /></dd></div>
              <div><dt className="text-xs text-muted-foreground">Models</dt><dd className="text-xs">{Object.values(rec.model_versions ?? {}).join(", ")}</dd></div>
            </dl>
            <div>
              <h4 className="mb-1 text-xs font-medium text-muted-foreground">Input</h4>
              <p className="text-sm font-medium">{rec.input.title}</p>
              {rec.input.description && <p className="text-sm text-muted-foreground">{rec.input.description}</p>}
            </div>
            <div>
              <h4 className="mb-1 text-xs font-medium text-muted-foreground">Feedback</h4>
              {rec.feedback.length ? (
                <ul className="space-y-1 text-sm">
                  {rec.feedback.map((f, i) => (
                    <li key={i} className="flex items-center gap-2">
                      <Badge variant="outline">{f.verdict}</Badge>
                      <span>{humanize(f.target_type)} <span className="font-mono text-xs">{f.target_id}</span></span>
                      <span className="ml-auto text-xs text-muted-foreground">{dateTime(f.at)}</span>
                    </li>
                  ))}
                </ul>
              ) : <p className="text-sm text-muted-foreground">None yet.</p>}
            </div>
            <details className="rounded-md border bg-muted/40 p-3">
              <summary className="cursor-pointer text-xs text-muted-foreground">Raw record (JSON)</summary>
              <pre className="mt-2 overflow-x-auto text-[11px] leading-4">{JSON.stringify(rec, null, 2)}</pre>
            </details>
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}

export function AuditPage() {
  const { data, error, loading, reload } = useApi((role) => api.audit(role, 500))
  const [open, setOpen] = useState<AuditRecord | null>(null)

  return (
    <>
      <PageHeader
        title="Audit trail"
        description="Every analysis with its input, result, decision, model versions and analyst feedback."
        actions={<Button variant="outline" disabled={!data?.text} onClick={() => data && download(data.text)}><DownloadIcon /> Export JSONL</Button>}
      />
      <Card className="py-0">
        {loading ? <Loading /> : error ? <div className="p-4"><ErrorState error={error} onRetry={reload} /></div> : !data?.records.length ? (
          <Empty>No analyses yet. Analyze a ticket to start the trail.</Empty>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">When</TableHead>
                <TableHead>Ticket</TableHead>
                <TableHead>Title</TableHead>
                <TableHead>Confidence</TableHead>
                <TableHead>Decision</TableHead>
                <TableHead>Role</TableHead>
                <TableHead className="pr-4 text-right">Feedback</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.records.map((r) => (
                <TableRow key={r.analysis_id} className="cursor-pointer" onClick={() => setOpen(r)}>
                  <TableCell className="pl-4 whitespace-nowrap text-muted-foreground">{dateTime(r.created_at)}</TableCell>
                  <TableCell className="font-mono text-xs">
                    <Link to={`/tickets/${r.ticket_id}`} onClick={(e) => e.stopPropagation()} className="hover:underline underline-offset-4">{r.ticket_id}</Link>
                  </TableCell>
                  <TableCell className="max-w-sm truncate">{r.input.title}</TableCell>
                  <TableCell><LevelBadge level={r.confidence_level} /></TableCell>
                  <TableCell>{humanize(r.decision)}</TableCell>
                  <TableCell className="text-muted-foreground">{r.role ?? "—"}</TableCell>
                  <TableCell className="pr-4 text-right tabular-nums">{r.feedback.length}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>
      <RecordDialog rec={open} onClose={() => setOpen(null)} />
    </>
  )
}
