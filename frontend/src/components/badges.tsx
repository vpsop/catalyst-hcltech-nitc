import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"
import { humanize } from "@/lib/format"
import type { Level, Sensitivity, Status } from "@/lib/types"

// Flat tinted badges; colour is used only for state (confidence, status, sensitivity).
const tone = {
  green: "border-emerald-200 bg-emerald-50 text-emerald-700",
  amber: "border-amber-200 bg-amber-50 text-amber-800",
  red: "border-red-200 bg-red-50 text-red-700",
  blue: "border-sky-200 bg-sky-50 text-sky-700",
  gray: "border-border bg-muted text-muted-foreground",
}

function Tinted({ t, className, children }: { t: keyof typeof tone; className?: string; children: React.ReactNode }) {
  return <Badge variant="outline" className={cn(tone[t], className)}>{children}</Badge>
}

const levelTone: Record<Level, keyof typeof tone> = { HIGH: "green", MEDIUM: "amber", LOW: "red" }
export const LevelBadge = ({ level }: { level: Level }) => <Tinted t={levelTone[level]}>{level}</Tinted>

const statusTone: Record<Status, keyof typeof tone> = { open: "blue", in_progress: "amber", resolved: "green", closed: "gray" }
export const StatusBadge = ({ status }: { status: Status }) => <Tinted t={statusTone[status]}>{humanize(status)}</Tinted>

export function SensitivityBadge({ value }: { value: Sensitivity }) {
  return <Tinted t={value === "restricted" ? "red" : "gray"}>{value}</Tinted>
}

export function DraftBadge({ status }: { status: "draft" | "needs_review" | "escalate" }) {
  const t = status === "draft" ? "green" : status === "needs_review" ? "amber" : "red"
  return <Tinted t={t}>{humanize(status)}</Tinted>
}

export function PriorityBadge({ value }: { value: string | null }) {
  if (!value) return <span className="text-muted-foreground">—</span>
  return <Tinted t={value === "P1" ? "red" : value === "P2" ? "amber" : "gray"}>{value}</Tinted>
}

export const SyntheticBadge = () => <Tinted t="gray">synthetic</Tinted>
export const DuplicateBadge = () => <Tinted t="amber">possible duplicate</Tinted>
