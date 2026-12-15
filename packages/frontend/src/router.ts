import { useEffect, useState } from "react";

export type PageKey =
  | "console"
  | "report"
  | "trend"
  | "indexing"
  | "indexing-check"
  | "indexing-submit"
  | "batch"
  | "sites"
  | "site-detail"
  | "rewrites"
  | "rewrite-detail"
  | "schedules"
  | "schedule-detail"
  | "alerts"
  | "alert-channels"
  | "ops"
  | "measurement-platforms"
  | "measurement-questions"
  | "measurement-question-new"
  | "measurement-question";

export type MeasurementView =
  | "overview"
  | "run"
  | "report"
  | "answers"
  | "manual"
  | "compare"
  | "trend"
  | "competitors";

export interface Route {
  page: PageKey;
  auditId: string | null;
  questionSetId: string | null;
  measurementView: MeasurementView | null;
  checkId: string | null;
  scheduleId: string | null;
  siteId: string | null;
  rewriteId: string | null;
}

const DEFAULT_HASH = "#/console";

const MEASUREMENT_VIEWS: MeasurementView[] = [
  "overview",
  "run",
  "report",
  "answers",
  "manual",
  "compare",
  "trend",
  "competitors",
];

const EMPTY_ROUTE: Route = {
  page: "console",
  auditId: null,
  questionSetId: null,
  measurementView: null,
  checkId: null,
  scheduleId: null,
  siteId: null,
  rewriteId: null,
};

function parseMeasurement(parts: string[]): Route {
  if (parts[1] === "platforms") {
    return { ...EMPTY_ROUTE, page: "measurement-platforms" };
  }
  if (parts[1] !== "questions" || parts.length < 3) {
    return { ...EMPTY_ROUTE, page: "measurement-questions" };
  }
  if (parts[2] === "new") {
    return { ...EMPTY_ROUTE, page: "measurement-question-new" };
  }
  const view = MEASUREMENT_VIEWS.find((item) => item === parts[3]) ?? "overview";
  return {
    ...EMPTY_ROUTE,
    page: "measurement-question",
    questionSetId: parts[2],
    measurementView: view,
  };
}

function parseHash(hash: string): Route {
  const raw = hash.replace(/^#\/?/, "");
  const parts = raw.split("/").filter(Boolean);
  switch (parts[0]) {
    case "report":
      return { ...EMPTY_ROUTE, page: "report", auditId: parts[1] || null };
    case "trend":
      return { ...EMPTY_ROUTE, page: "trend" };
    case "indexing":
      if (parts[1] === "submit") {
        return { ...EMPTY_ROUTE, page: "indexing-submit" };
      }
      if (parts[1] === "checks" && parts[2]) {
        return { ...EMPTY_ROUTE, page: "indexing-check", checkId: parts[2] };
      }
      return { ...EMPTY_ROUTE, page: "indexing" };
    case "batch":
      return { ...EMPTY_ROUTE, page: "batch" };
    case "sites":
      if (parts[1]) {
        return { ...EMPTY_ROUTE, page: "site-detail", siteId: parts[1] };
      }
      return { ...EMPTY_ROUTE, page: "sites" };
    case "rewrites":
      if (parts[1]) {
        return { ...EMPTY_ROUTE, page: "rewrite-detail", rewriteId: parts[1] };
      }
      return { ...EMPTY_ROUTE, page: "rewrites" };
    case "ops":
      return { ...EMPTY_ROUTE, page: "ops" };
    case "schedules":
      if (parts[1]) {
        return { ...EMPTY_ROUTE, page: "schedule-detail", scheduleId: parts[1] };
      }
      return { ...EMPTY_ROUTE, page: "schedules" };
    case "alerts":
      if (parts[1] === "channels") {
        return { ...EMPTY_ROUTE, page: "alert-channels" };
      }
      return { ...EMPTY_ROUTE, page: "alerts" };
    case "measurement":
      return parseMeasurement(parts);
    default:
      return { ...EMPTY_ROUTE };
  }
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash));

  useEffect(() => {
    if (!window.location.hash) {
      window.location.replace(DEFAULT_HASH);
      return;
    }
    const onHashChange = () => setRoute(parseHash(window.location.hash));
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  return route;
}

export function navigate(path: string): void {
  window.location.hash = path.startsWith("#") ? path : `#${path}`;
}

export function reportPath(auditId: string): string {
  return `#/report/${auditId}`;
}

export function indexingCheckPath(checkId: string): string {
  return `#/indexing/checks/${checkId}`;
}

export function schedulePath(scheduleId: string): string {
  return `#/schedules/${scheduleId}`;
}

export function sitePath(siteId: string): string {
  return `#/sites/${siteId}`;
}

export function rewritePath(rewriteId: string): string {
  return `#/rewrites/${rewriteId}`;
}

export function alertChannelsPath(): string {
  return "#/alerts/channels";
}

export function questionSetsPath(): string {
  return "#/measurement/questions";
}

export function questionSetPath(questionSetId: string): string {
  return `#/measurement/questions/${questionSetId}`;
}

export function questionSetViewPath(
  questionSetId: string,
  view: Exclude<MeasurementView, "overview">,
): string {
  return `#/measurement/questions/${questionSetId}/${view}`;
}
