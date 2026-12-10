import { useState } from "react"
import { Loader2Icon, SparklesIcon } from "lucide-react"
import { toast } from "sonner"
import { AnalysisView } from "@/components/analysis-view"
import { ErrorState, PageHeader } from "@/components/states"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardFooter } from "@/components/ui/card"
import { Checkbox } from "@/components/ui/checkbox"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { Textarea } from "@/components/ui/textarea"
import { api, type AnalyzeInput } from "@/lib/api"
import { useRole } from "@/lib/role"
import type { AnalysisResult } from "@/lib/types"

const EMPTY: AnalyzeInput = { title: "", description: "", symptoms: "", service: "", environment: "" }
const NONE = "__none"

// Quick-fill examples for demos (written for the UI, not taken from the seed data).
const EXAMPLES: { label: string; ticket: AnalyzeInput }[] = [
  {
    label: "Account locked",
    ticket: {
      title: "Account locked after password change",
      description: "Changed my password this morning and now my account keeps locking every few minutes. Outlook on my phone keeps asking for the password.",
      symptoms: "Repeated lockouts", service: "Active Directory", environment: "prod",
    },
  },
  {
    label: "Vague report",
    ticket: { title: "Computer not working properly", description: "Something is wrong, please help.", symptoms: "", service: "", environment: "" },
  },
  {
    label: "Stolen laptop",
    ticket: {
      title: "Laptop stolen from car",
      description: "My work laptop was stolen from my car last night. It has BitLocker. I reported it to the police.",
      symptoms: "Device lost", service: "", environment: "",
    },
  },
]

function ResultSkeleton() {
  return (
    <div className="space-y-6">
      <Skeleton className="h-36 w-full" />
      <div className="grid gap-6 lg:grid-cols-3">
        <Skeleton className="h-80 lg:col-span-2" />
        <Skeleton className="h-80" />
      </div>
    </div>
  )
}

export function AnalyzePage() {
  const { role } = useRole()
  const [form, setForm] = useState<AnalyzeInput>(EMPTY)
  const [dryRun, setDryRun] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<Error | null>(null)
  const [result, setResult] = useState<AnalysisResult | null>(null)

  const set = (k: keyof AnalyzeInput) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.value }))

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    setResult(null)
    const body: AnalyzeInput = {
      title: form.title.trim(),
      description: form.description.trim(),
      ...(form.symptoms?.trim() && { symptoms: form.symptoms.trim() }),
      ...(form.service?.trim() && { service: form.service.trim() }),
      ...(form.environment && { environment: form.environment }),
    }
    try {
      const r = await api.analyze(role, body, dryRun)
      setResult(r)
      if (r.ticket.id) toast.success(`Stored as ${r.ticket.id}`)
    } catch (err) {
      setError(err as Error)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PageHeader
        title="Analyze a ticket"
        description="Classifies the ticket, finds similar and duplicate tickets, and drafts a resolution backed by evidence for you to review."
      />
      <form onSubmit={submit}>
        <Card>
          <CardContent className="grid gap-4 md:grid-cols-6">
            <div className="grid gap-1.5 md:col-span-6">
              <Label htmlFor="title">Title</Label>
              <Input id="title" required minLength={3} maxLength={300} value={form.title} onChange={set("title")}
                placeholder="e.g. VPN disconnects every 10 minutes" />
            </div>
            <div className="grid gap-1.5 md:col-span-6">
              <Label htmlFor="description">Description</Label>
              <Textarea id="description" rows={4} maxLength={5000} value={form.description} onChange={set("description")}
                placeholder="What happened, error messages, what was tried…" />
            </div>
            <div className="grid gap-1.5 md:col-span-2">
              <Label htmlFor="symptoms">Symptoms <span className="font-normal text-muted-foreground">(optional)</span></Label>
              <Input id="symptoms" maxLength={2000} value={form.symptoms} onChange={set("symptoms")} />
            </div>
            <div className="grid gap-1.5 md:col-span-2">
              <Label htmlFor="service">Service <span className="font-normal text-muted-foreground">(optional)</span></Label>
              <Input id="service" value={form.service} onChange={set("service")} placeholder="e.g. SAP Fiori" />
            </div>
            <div className="grid gap-1.5 md:col-span-2">
              <Label>Environment <span className="font-normal text-muted-foreground">(optional)</span></Label>
              <Select value={form.environment || NONE} items={{ [NONE]: "Not specified", prod: "prod", staging: "staging", dev: "dev" }} onValueChange={(v) => setForm((f) => ({ ...f, environment: v === NONE ? "" : (v as string) }))}>
                <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value={NONE}>Not specified</SelectItem>
                  <SelectItem value="prod">prod</SelectItem>
                  <SelectItem value="staging">staging</SelectItem>
                  <SelectItem value="dev">dev</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </CardContent>
          <CardFooter className="flex flex-wrap items-center gap-3">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-muted-foreground">Examples:</span>
              {EXAMPLES.map((ex) => (
                <Button key={ex.label} type="button" variant="outline" size="xs" onClick={() => setForm(ex.ticket)}>
                  {ex.label}
                </Button>
              ))}
            </div>
            <div className="ml-auto flex items-center gap-4">
              <Label className="flex items-center gap-2 font-normal text-muted-foreground">
                <Checkbox checked={dryRun} onCheckedChange={(v) => setDryRun(v === true)} />
                Dry run (don't store)
              </Label>
              <Button type="button" variant="ghost" onClick={() => { setForm(EMPTY); setResult(null); setError(null) }}>Clear</Button>
              <Button type="submit" disabled={busy || form.title.trim().length < 3}>
                {busy ? <Loader2Icon className="animate-spin" /> : <SparklesIcon />}
                {busy ? "Analyzing…" : "Analyze"}
              </Button>
            </div>
          </CardFooter>
        </Card>
      </form>

      <div className="mt-8">
        {busy && <ResultSkeleton />}
        {error && <ErrorState error={error} />}
        {result && <AnalysisView result={result} />}
      </div>
    </>
  )
}
