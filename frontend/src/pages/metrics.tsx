import { InfoIcon } from "lucide-react"
import { ErrorState, Loading, PageHeader } from "@/components/states"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useApi } from "@/hooks/use-api"
import { api } from "@/lib/api"
import { hours } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { MttrPair } from "@/lib/types"

function change(p: MttrPair) {
  if (!p.baseline || !p.assisted) return null
  return (p.assisted.mean_hours - p.baseline.mean_hours) / p.baseline.mean_hours
}

function Change({ p }: { p: MttrPair }) {
  const c = change(p)
  if (c == null) return <span className="text-muted-foreground">—</span>
  return <span className={cn("tabular-nums", c < 0 ? "text-emerald-700" : "text-red-700")}>{c > 0 ? "+" : ""}{Math.round(c * 100)}%</span>
}

function Stat({ label, value, sub }: { label: string; value: React.ReactNode; sub?: React.ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardDescription>{label}</CardDescription>
        <CardTitle className="text-2xl tabular-nums">{value}</CardTitle>
        {sub && <p className="text-xs text-muted-foreground">{sub}</p>}
      </CardHeader>
    </Card>
  )
}

function Breakdown({ title, rows }: { title: string; rows: Record<string, MttrPair> }) {
  return (
    <Card className="pb-0">
      <CardHeader><CardTitle>{title}</CardTitle></CardHeader>
      <CardContent className="px-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="pl-4">Group</TableHead>
              <TableHead className="text-right">Baseline mean</TableHead>
              <TableHead className="text-right">Baseline n</TableHead>
              <TableHead className="text-right">Assisted mean</TableHead>
              <TableHead className="text-right">Assisted n</TableHead>
              <TableHead className="pr-4 text-right">Change</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {Object.entries(rows).map(([k, p]) => (
              <TableRow key={k}>
                <TableCell className="pl-4 font-medium">{k}</TableCell>
                <TableCell className="text-right tabular-nums">{hours(p.baseline?.mean_hours)}</TableCell>
                <TableCell className="text-right tabular-nums text-muted-foreground">{p.baseline?.n ?? 0}</TableCell>
                <TableCell className="text-right tabular-nums">{hours(p.assisted?.mean_hours)}</TableCell>
                <TableCell className="text-right tabular-nums text-muted-foreground">{p.assisted?.n ?? 0}</TableCell>
                <TableCell className="pr-4 text-right"><Change p={p} /></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  )
}

export function MetricsPage() {
  const { data, error, loading, reload } = useApi(api.mttr)
  return (
    <>
      <PageHeader title="MTTR" description="Time to resolve: tickets handled with the assistant vs. the historical baseline." />
      {loading ? <Loading /> : error ? <ErrorState error={error} onRetry={reload} /> : data && (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Baseline mean" value={hours(data.overall.baseline?.mean_hours)}
              sub={`median ${hours(data.overall.baseline?.median_hours)} · n=${data.overall.baseline?.n ?? 0}`} />
            <Stat label="Assisted mean" value={hours(data.overall.assisted?.mean_hours)}
              sub={`median ${hours(data.overall.assisted?.median_hours)} · n=${data.overall.assisted?.n ?? 0}`} />
            <Stat label="Change in mean" value={<Change p={data.overall} />} sub="negative is faster" />
            <Stat label="Time to recommendation"
              value={data.time_to_recommendation.mean_seconds != null ? `${data.time_to_recommendation.mean_seconds} s` : "—"}
              sub={`created → analysed · n=${data.time_to_recommendation.n}`} />
          </div>
          <p className="flex items-start gap-2 text-xs text-muted-foreground">
            <InfoIcon className="mt-0.5 size-3.5 shrink-0" />
            {data.note}. Only tickets with status resolved are counted.
          </p>
          <Breakdown title="By priority" rows={data.by_priority} />
          <Breakdown title="By category" rows={data.by_category} />
        </div>
      )}
    </>
  )
}
