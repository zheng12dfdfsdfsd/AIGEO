import { useEffect, useState } from "react";
import { FlaskConical } from "lucide-react";

import { getCapabilities } from "./api/audits";
import { listAlerts } from "./api/alerts";
import { DEV_MOCK_ENABLED } from "./api/client";
import { AppSidebar } from "./components/AppSidebar";
import { AlertChannelsPage } from "./pages/AlertChannelsPage";
import { AlertsPage } from "./pages/AlertsPage";
import { BatchPage } from "./pages/BatchPage";
import { ConsolePage } from "./pages/ConsolePage";
import { IndexingCheckPage } from "./pages/IndexingCheckPage";
import { IndexingPage } from "./pages/IndexingPage";
import { IndexingSubmitPage } from "./pages/IndexingSubmitPage";
import { MeasurementPlatformsPage } from "./pages/MeasurementPlatformsPage";
import { OpsPage } from "./pages/OpsPage";
import { QuestionSetNewPage } from "./pages/QuestionSetNewPage";
import { QuestionSetPage } from "./pages/QuestionSetPage";
import { QuestionSetsPage } from "./pages/QuestionSetsPage";
import { ReportPage } from "./pages/ReportPage";
import { RewriteDetailPage } from "./pages/RewriteDetailPage";
import { RewritesPage } from "./pages/RewritesPage";
import { ScheduleDetailPage } from "./pages/ScheduleDetailPage";
import { SchedulesPage } from "./pages/SchedulesPage";
import { SiteDetailPage } from "./pages/SiteDetailPage";
import { SitesPage } from "./pages/SitesPage";
import { TrendPage } from "./pages/TrendPage";
import { useRoute } from "./router";
import { applyTheme, resolveInitialTheme, type Theme } from "./theme";
import type { CapabilitiesResponse } from "./types";

export default function App() {
  const route = useRoute();
  const [theme, setTheme] = useState<Theme>(resolveInitialTheme);
  const [capabilities, setCapabilities] = useState<CapabilitiesResponse | null>(null);
  const [capabilitiesError, setCapabilitiesError] = useState(false);
  const [unreadAlerts, setUnreadAlerts] = useState<number | null>(null);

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

  useEffect(() => {
    let cancelled = false;
    const load = () => {
      listAlerts({ limit: 1, unreadOnly: true })
        .then((data) => {
          if (!cancelled) setUnreadAlerts(data.unread);
        })
        .catch(() => {
          if (!cancelled) setUnreadAlerts(null);
        });
    };
    load();
    const timer = window.setInterval(load, 60000);
    window.addEventListener("alerts-updated", load);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      window.removeEventListener("alerts-updated", load);
    };
  }, []);

  return (
    <div className="app-shell">
      <AppSidebar
        current={route.page}
        capabilities={capabilities}
        capabilitiesError={capabilitiesError}
        theme={theme}
        unreadAlerts={unreadAlerts}
        onToggleTheme={() => setTheme((value) => (value === "dark" ? "light" : "dark"))}
      />

      <div className="app-main">
        {DEV_MOCK_ENABLED ? (
          <div className="dev-banner" role="status">
            <FlaskConical className="icon" aria-hidden="true" />
            <span>
              示例数据已开启：站点、静态产物、改写、索引提交、测量趋势、告警渠道、竞品对比与队列指标使用本地示例数据。
            </span>
          </div>
        ) : null}
        <main className="page">
          {route.page === "console" ? <ConsolePage /> : null}
          {route.page === "report" ? <ReportPage auditId={route.auditId} /> : null}
          {route.page === "trend" ? <TrendPage /> : null}
          {route.page === "sites" ? <SitesPage /> : null}
          {route.page === "site-detail" && route.siteId ? (
            <SiteDetailPage siteId={route.siteId} />
          ) : null}
          {route.page === "rewrites" ? <RewritesPage /> : null}
          {route.page === "rewrite-detail" && route.rewriteId ? (
            <RewriteDetailPage rewriteId={route.rewriteId} />
          ) : null}
          {route.page === "indexing" ? <IndexingPage /> : null}
          {route.page === "indexing-submit" ? <IndexingSubmitPage /> : null}
          {route.page === "indexing-check" && route.checkId ? (
            <IndexingCheckPage checkId={route.checkId} />
          ) : null}
          {route.page === "batch" ? <BatchPage /> : null}
          {route.page === "schedules" ? <SchedulesPage /> : null}
          {route.page === "schedule-detail" && route.scheduleId ? (
            <ScheduleDetailPage scheduleId={route.scheduleId} />
          ) : null}
          {route.page === "alerts" ? <AlertsPage /> : null}
          {route.page === "alert-channels" ? <AlertChannelsPage /> : null}
          {route.page === "ops" ? <OpsPage /> : null}
          {route.page === "measurement-platforms" ? <MeasurementPlatformsPage /> : null}
          {route.page === "measurement-questions" ? <QuestionSetsPage /> : null}
          {route.page === "measurement-question-new" ? <QuestionSetNewPage /> : null}
          {route.page === "measurement-question" && route.questionSetId ? (
            <QuestionSetPage
              questionSetId={route.questionSetId}
              view={route.measurementView ?? "overview"}
            />
          ) : null}
        </main>

        <footer className="footer">
          评分口径来自《GEO 生成式引擎优化：从论文到工程的完整算法体系》
        </footer>
      </div>
    </div>
  );
}
