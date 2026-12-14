import { useEffect, useState } from "react";

export type PageKey = "console" | "report" | "trend" | "indexing" | "batch";

export interface Route {
  page: PageKey;
  auditId: string | null;
}

const DEFAULT_HASH = "#/console";

function parseHash(hash: string): Route {
  const raw = hash.replace(/^#\/?/, "");
  const [segment, param] = raw.split("/");
  switch (segment) {
    case "report":
      return { page: "report", auditId: param || null };
    case "trend":
      return { page: "trend", auditId: null };
    case "indexing":
      return { page: "indexing", auditId: null };
    case "batch":
      return { page: "batch", auditId: null };
    default:
      return { page: "console", auditId: null };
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
