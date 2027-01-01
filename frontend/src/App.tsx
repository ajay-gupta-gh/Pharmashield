import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "@/lib/theme";
import { AppShell } from "@/components/layout/AppShell";
import { OverviewPage } from "@/pages/OverviewPage";
import { ForecastingPage } from "@/pages/ForecastingPage";
import { DiseaseDemandPage } from "@/pages/DiseaseDemandPage";
import { ShortagesPage } from "@/pages/ShortagesPage";
import { InventoryPage } from "@/pages/InventoryPage";
import { TransfersPage } from "@/pages/TransfersPage";
import { ExpiryPage } from "@/pages/ExpiryPage";
import { SuppliersPage } from "@/pages/SuppliersPage";
import { DataOpsPage } from "@/pages/DataOpsPage";
import { MLOpsPage } from "@/pages/MLOpsPage";
import { ArchitecturePage } from "@/pages/ArchitecturePage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

export default function App() {
  return (
    <ThemeProvider>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <AppShell>
            <Routes>
              <Route path="/" element={<OverviewPage />} />
              <Route path="/forecasting" element={<ForecastingPage />} />
              <Route path="/disease-demand" element={<DiseaseDemandPage />} />
              <Route path="/shortages" element={<ShortagesPage />} />
              <Route path="/inventory" element={<InventoryPage />} />
              <Route path="/transfers" element={<TransfersPage />} />
              <Route path="/expiry" element={<ExpiryPage />} />
              <Route path="/suppliers" element={<SuppliersPage />} />
              <Route path="/dataops" element={<DataOpsPage />} />
              <Route path="/mlops" element={<MLOpsPage />} />
              <Route path="/architecture" element={<ArchitecturePage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </AppShell>
        </BrowserRouter>
      </QueryClientProvider>
    </ThemeProvider>
  );
}
