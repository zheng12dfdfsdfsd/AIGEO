import { useEffect, useState } from "react";

export type PageKey =
  | "console"
  | "report"
  | "trend"
  | "indexing"
  | "batch"
  | "measurement-platforms"
  | "measurement-questions"
  | "measurement-question-new"
  | "measurement-question";

export type MeasurementView = "overview" | "run" | "report" | "answers" | "manual" | "compare";

export interface Route {
  page: PageKey;
  auditId: string | null;
  questionSetId: string | null;
  measurementView: MeasurementView | null;
}

const DEFAULT_HASH = "#/console";

const MEASUREMENT_VIEWS: MeasurementView[] = [
  "overview",
  "run",
  "report",
  "answers",
  "manual",
  "compare",
];

function parseMeasurement(parts: string[]): Route {
  const empty: Route = {
    page: "measurement-questions",
    auditId: null,
    questionSetId: null,
    measurementView: null,
  };
  if (parts[1] === "platforms") {
    return { ...empty, page: "measurement-platforms" };
  }
  if (parts[1] !== "questions" || parts.length < 3) {
    return empty;
  }
  if (parts[2] === "new") {
    return { ...empty, page: "measurement-question-new" };
  }
  const view = MEASUREMENT_VIEWS.find((item) => item === parts[3]) ?? "overview";
  return { page: "measurement-question", auditId: null, questionSetId: parts[2], measurementView: view };
}

function parseHash(hash: string): Route {
  const raw = hash.replace(/^#\/?/, "");
  const parts = raw.split("/").filter(Boolean);
  switch (parts[0]) {
    case "report":
      return { page: "report", auditId: parts[1] || null, questionSetId: null, measurementView: null };
    case "trend":
      return { page: "trend", auditId: null, questionSetId: null, measurementView: null };
    case "indexing":
      return { page: "indexing", auditId: null, questionSetId: null, measurementView: null };
    case "batch":
      return { page: "batch", auditId: null, questionSetId: null, measurementView: null };
    case "measurement":
      return parseMeasurement(parts);
    default:
      return { page: "console", auditId: null, questionSetId: null, measurementView: null };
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
