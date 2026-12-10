import { BrowserRouter, Route, Routes } from "react-router-dom"
import { Layout } from "@/components/layout"
import { Empty } from "@/components/states"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { RoleProvider } from "@/lib/role"
import { AnalyzePage } from "@/pages/analyze"
import { AuditPage } from "@/pages/audit"
import { MetricsPage } from "@/pages/metrics"
import { TicketDetailPage } from "@/pages/ticket-detail"
import { TicketsPage } from "@/pages/tickets"

export default function App() {
  return (
    <RoleProvider>
      <TooltipProvider>
        <BrowserRouter>
          <Routes>
            <Route element={<Layout />}>
              <Route index element={<AnalyzePage />} />
              <Route path="tickets" element={<TicketsPage />} />
              <Route path="tickets/:id" element={<TicketDetailPage />} />
              <Route path="metrics" element={<MetricsPage />} />
              <Route path="audit" element={<AuditPage />} />
              <Route path="*" element={<Empty>Page not found.</Empty>} />
            </Route>
          </Routes>
        </BrowserRouter>
        <Toaster position="bottom-right" />
      </TooltipProvider>
    </RoleProvider>
  )
}
