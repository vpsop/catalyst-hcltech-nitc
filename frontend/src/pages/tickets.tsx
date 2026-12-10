import { useEffect, useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import { SearchIcon, XIcon } from "lucide-react"
import { PriorityBadge, StatusBadge } from "@/components/badges"
import { Empty, ErrorState, Loading, PageHeader } from "@/components/states"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useApi } from "@/hooks/use-api"
import { api, type SearchParams } from "@/lib/api"
import { date, humanize } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { Status } from "@/lib/types"

const STATUSES: Status[] = ["open", "in_progress", "resolved", "closed"]
const ANY = "__any"
const FIELDS = ["q", "category", "subcategory", "assignment_group", "service", "environment", "created_from", "created_to", "limit"] as const

function FilterSelect({ label, value, options, onChange, disabled, any = true }: {
  label: string; value: string; options: string[]; onChange: (v: string) => void; disabled?: boolean; any?: boolean
}) {
  return (
    <div className="grid gap-1.5">
      <Label className="text-xs text-muted-foreground">{label}</Label>
      <Select value={value || ANY} items={{ [ANY]: "Any", ...Object.fromEntries(options.map((o) => [o, o])) }} onValueChange={(v) => onChange(v === ANY ? "" : (v as string))} disabled={disabled}>
        <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
        <SelectContent>
          {any && <SelectItem value={ANY}>Any</SelectItem>}
          {options.map((o) => <SelectItem key={o} value={o}>{o}</SelectItem>)}
        </SelectContent>
      </Select>
    </div>
  )
}

export function TicketsPage() {
  const [params, setParams] = useSearchParams()
  const taxonomy = useApi(api.taxonomy)

  // Draft filters live in state; the URL holds the applied ones, so back/forward keeps them.
  const fromUrl = () => Object.fromEntries(FIELDS.map((f) => [f, params.get(f) ?? ""])) as Record<(typeof FIELDS)[number], string>
  const [draft, setDraft] = useState(fromUrl)
  const [statuses, setStatuses] = useState<Status[]>(params.getAll("status") as Status[])
  useEffect(() => {
    setDraft(fromUrl())
    setStatuses(params.getAll("status") as Status[])
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params])

  const applied: SearchParams = {
    ...Object.fromEntries(FIELDS.filter((f) => f !== "limit").map((f) => [f, params.get(f) || undefined])),
    status: params.getAll("status") as Status[],
    created_from: params.get("created_from") ? `${params.get("created_from")}T00:00:00` : undefined,
    created_to: params.get("created_to") ? `${params.get("created_to")}T23:59:59` : undefined,
    limit: Number(params.get("limit") || 50),
  }
  const { data, error, loading, reload } = useApi((role) => api.search(role, applied), [params.toString()])

  const set = (k: keyof typeof draft) => (v: string) =>
    setDraft((d) => ({ ...d, [k]: v, ...(k === "category" && { subcategory: "", assignment_group: "" }) }))

  function apply(e?: React.FormEvent) {
    e?.preventDefault()
    const next = new URLSearchParams()
    for (const f of FIELDS) if (draft[f]) next.set(f, draft[f])
    statuses.forEach((s) => next.append("status", s))
    setParams(next)
  }

  function reset() {
    setParams(new URLSearchParams())
  }

  const cats = taxonomy.data?.categories ?? {}
  const catInfo = draft.category ? cats[draft.category] : undefined
  const allGroups = [...new Set(Object.values(cats).flatMap((c) => c.assignment_groups))].sort()
  const searching = data?.mode === "search"
  const hasFilters = [...params.keys()].length > 0

  return (
    <>
      <PageHeader title="Tickets" description="Search by meaning and keywords, or browse with filters. Restricted tickets are hidden unless your role allows them." />
      <form onSubmit={apply}>
        <Card>
          <CardContent className="space-y-4">
            <div className="flex gap-2">
              <div className="relative flex-1">
                <SearchIcon className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input className="pl-8" placeholder="Search tickets, e.g. outlook keeps asking for password" value={draft.q}
                  onChange={(e) => set("q")(e.target.value)} />
              </div>
              <Button type="submit">Search</Button>
              {hasFilters && <Button type="button" variant="ghost" onClick={reset}><XIcon /> Reset</Button>}
            </div>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <FilterSelect label="Category" value={draft.category} options={Object.keys(cats)} onChange={set("category")} />
              <FilterSelect label="Subcategory" value={draft.subcategory} options={catInfo?.subcategories ?? []}
                onChange={set("subcategory")} disabled={!catInfo} />
              <FilterSelect label="Assignment group" value={draft.assignment_group}
                options={catInfo?.assignment_groups ?? allGroups} onChange={set("assignment_group")} />
              <FilterSelect label="Environment" value={draft.environment} options={["prod", "staging", "dev"]} onChange={set("environment")} />
              <div className="grid gap-1.5">
                <Label className="text-xs text-muted-foreground">Service</Label>
                <Input value={draft.service} onChange={(e) => set("service")(e.target.value)} placeholder="Exact name" />
              </div>
              <div className="grid gap-1.5">
                <Label className="text-xs text-muted-foreground">Created from</Label>
                <Input type="date" value={draft.created_from} onChange={(e) => set("created_from")(e.target.value)} />
              </div>
              <div className="grid gap-1.5">
                <Label className="text-xs text-muted-foreground">Created to</Label>
                <Input type="date" value={draft.created_to} onChange={(e) => set("created_to")(e.target.value)} />
              </div>
              <FilterSelect label="Show" value={draft.limit || "50"} options={["20", "50", "100", "200"]} onChange={set("limit")} any={false} />
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-xs text-muted-foreground">Status</span>
              {STATUSES.map((s) => {
                const on = statuses.includes(s)
                return (
                  <button key={s} type="button"
                    onClick={() => setStatuses((cur) => (on ? cur.filter((x) => x !== s) : [...cur, s]))}
                    className={cn("rounded-full border px-2.5 py-0.5 text-xs transition-colors",
                      on ? "border-foreground bg-foreground text-background" : "text-muted-foreground hover:text-foreground")}>
                    {humanize(s)}
                  </button>
                )
              })}
            </div>
          </CardContent>
        </Card>
      </form>

      <Card className="mt-6 py-0">
        {loading ? <Loading /> : error ? <div className="p-4"><ErrorState error={error} onRetry={reload} /></div> : !data?.results.length ? (
          <Empty>No tickets match.</Empty>
        ) : (
          <>
            <div className="border-b px-4 py-2.5 text-xs text-muted-foreground">
              {data.results.length} ticket{data.results.length === 1 ? "" : "s"} · {searching ? "ranked by relevance" : "newest first"}
            </div>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="pl-4">ID</TableHead>
                  <TableHead>Title</TableHead>
                  <TableHead>Category</TableHead>
                  <TableHead>Priority</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Group</TableHead>
                  <TableHead>Created</TableHead>
                  {searching && <TableHead className="pr-4 text-right">Similarity</TableHead>}
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.results.map((t) => (
                  <TableRow key={t.ticket_id}>
                    <TableCell className="pl-4 font-mono text-xs">
                      <Link to={`/tickets/${t.ticket_id}`} className="hover:underline underline-offset-4">{t.ticket_id}</Link>
                    </TableCell>
                    <TableCell className="max-w-md">
                      <Link to={`/tickets/${t.ticket_id}`} className="block truncate font-medium hover:underline underline-offset-4">{t.title}</Link>
                      {searching && t.match_reasons?.length ? (
                        <span className="block truncate text-xs text-muted-foreground">{t.match_reasons.join(" · ")}</span>
                      ) : null}
                    </TableCell>
                    <TableCell className="text-muted-foreground">
                      <div>{t.category ?? "—"}</div>
                      <div className="text-xs">{t.subcategory}</div>
                    </TableCell>
                    <TableCell><PriorityBadge value={t.priority} /></TableCell>
                    <TableCell><StatusBadge status={t.status} /></TableCell>
                    <TableCell className="text-muted-foreground">{t.assignment_group ?? "—"}</TableCell>
                    <TableCell className="text-muted-foreground whitespace-nowrap">{date(t.created_at)}</TableCell>
                    {searching && <TableCell className="pr-4 text-right tabular-nums">{t.similarity?.toFixed(2) ?? "—"}</TableCell>}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </>
        )}
      </Card>
    </>
  )
}
