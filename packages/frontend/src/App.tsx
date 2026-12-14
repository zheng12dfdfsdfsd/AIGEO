import { useEffect, useState } from "react";

import { getCapabilities } from "./api/audits";
import { AppSidebar } from "./components/AppSidebar";
import { BatchPage } from "./pages/BatchPage";
import { ConsolePage } from "./pages/ConsolePage";
import { IndexingPage } from "./pages/IndexingPage";
import { ReportPage } from "./pages/ReportPage";
import { TrendPage } from "./pages/TrendPage";
import { useRoute } from "./router";
import { applyTheme, resolveInitialTheme, type Theme } from "./theme";
import type { CapabilitiesResponse } from "./types";

export default function App() {
  const route = useRoute();
  const [theme, setTheme] = useState<Theme>(resolveInitialTheme);
  const [capabilities, setCapabilities] = useState<CapabilitiesResponse | null>(null);
  const [capabilitiesError, setCapabilitiesError] = useState(false);

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  useEffect(() => {
    let cancelled = false;
    getCapabilities()
      .then((data) => {
        if (!cancelled) setCapabilities(data);
      })
      .catch(() => {
        if (!cancelled) setCapabilitiesError(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="app-shell">
      <AppSidebar
        current={route.page}
        capabilities={capabilities}
        capabilitiesError={capabilitiesError}
        theme={theme}
        onToggleTheme={() => setTheme((value) => (value === "dark" ? "light" : "dark"))}
      />

      <div className="app-main">
        <main className="page">
          {route.page === "console" ? <ConsolePage /> : null}
          {route.page === "report" ? <ReportPage auditId={route.auditId} /> : null}
          {route.page === "trend" ? <TrendPage /> : null}
          {route.page === "indexing" ? <IndexingPage /> : null}
          {route.page === "batch" ? <BatchPage /> : null}
        </main>

        <footer className="footer">
          评分口径来自《GEO 生成式引擎优化：从论文到工程的完整算法体系》
        </footer>
      </div>
    </div>
  );
}
