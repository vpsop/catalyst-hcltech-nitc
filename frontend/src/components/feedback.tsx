import { useState } from "react"
import { CheckIcon, CircleHelpIcon, ThumbsDownIcon, ThumbsUpIcon } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { api } from "@/lib/api"
import { useRole } from "@/lib/role"
import type { FeedbackTarget, Verdict } from "@/lib/types"

const OPTIONS: { verdict: Verdict; label: string; icon: typeof ThumbsUpIcon }[] = [
  { verdict: "useful", label: "Useful", icon: ThumbsUpIcon },
  { verdict: "incorrect", label: "Incorrect", icon: ThumbsDownIcon },
  { verdict: "unresolved", label: "Did not resolve", icon: CircleHelpIcon },
]

// FR-06: analyst verdict on one part of an analysis. Only stored analyses accept feedback.
export function Feedback({ analysisId, targetType, targetId, verdicts = ["useful", "incorrect"], disabled }: {
  analysisId: string
  targetType: FeedbackTarget
  targetId: string
  verdicts?: Verdict[]
  disabled?: boolean
}) {
  const { role } = useRole()
  const [sent, setSent] = useState<Verdict | null>(null)
  const [busy, setBusy] = useState(false)

  async function send(verdict: Verdict) {
    setBusy(true)
    try {
      await api.feedback(role, { analysis_id: analysisId, target_type: targetType, target_id: targetId, verdict })
      setSent(verdict)
      toast.success("Feedback recorded")
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  if (sent) {
    return (
      <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
        <CheckIcon className="size-3.5" /> {OPTIONS.find((o) => o.verdict === sent)?.label}
      </span>
    )
  }
  return (
    <span className="inline-flex items-center">
      {OPTIONS.filter((o) => verdicts.includes(o.verdict)).map(({ verdict, label, icon: Icon }) => (
        <Tooltip key={verdict}>
          <TooltipTrigger
            render={
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={label}
                disabled={disabled || busy}
                onClick={() => send(verdict)}
                className="text-muted-foreground"
              />
            }
          >
            <Icon />
          </TooltipTrigger>
          <TooltipContent>{label}</TooltipContent>
        </Tooltip>
      ))}
    </span>
  )
}
