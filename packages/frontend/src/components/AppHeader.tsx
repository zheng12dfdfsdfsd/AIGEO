import {
  FileSearch,
  LayoutDashboard,
  ListChecks,
  Search,
  TrendingUp,
} from "lucide-react";

import type { PageKey } from "../router";
import type { Theme } from "../theme";
import type { CapabilitiesResponse } from "../types";
import { ThemeToggle } from "./ThemeToggle";

interface Props {
  current: PageKey;
  capabilities: CapabilitiesResponse | null;
  capabilitiesError: boolean;
  theme: Theme;
  onToggleTheme: () => void;
}

const NAV_ITEMS: { page: PageKey; href: string; label: string; icon: typeof LayoutDashboard }[] = [
  { page: "console", href: "#/console", label: "控制台", icon: LayoutDashboard },
  { page: "report", href: "#/report", label: "诊断报告", icon: FileSearch },
  { page: "trend", href: "#/trend", label: "趋势分析", icon: TrendingUp },
  { page: "indexing", href: "#/indexing", label: "收录管理", icon: Search },
  { page: "batch", href: "#/batch", label: "批量诊断", icon: ListChecks },
];

export function AppHeader({
  current,
  capabilities,
  capabilitiesError,
  theme,
  onToggleTheme,
}: Props) {
  return (
    <header className="topbar">
      <a className="brand" href="#/console" aria-label="返回控制台">
        <span className="logo" aria-hidden="true">
          GEO
        </span>
        <span className="brand-text">
          <strong>AIGEO 优化平台</strong>
          <span>让内容更容易被生成式引擎引用</span>
        </span>
      </a>

      <nav className="main-nav" aria-label="主导航">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = current === item.page;
          return (
            <a
              key={item.page}
              href={item.href}
              className={`nav-link ${active ? "nav-link-active" : ""}`}
              aria-current={active ? "page" : undefined}
            >
              <Icon className="icon" aria-hidden="true" />
              {item.label}
            </a>
          );
        })}
      </nav>

      <div className="topbar-actions">
        {capabilities ? (
          <>
            <span className="badge badge-neutral">规则 {capabilities.rules_version}</span>
            <span className={`badge ${capabilities.ai.configured ? "badge-ai" : "badge-neutral"}`}>
              {capabilities.ai.configured ? "AI 评分已启用" : "本地规则模式"}
            </span>
          </>
        ) : capabilitiesError ? (
          <span className="badge badge-warn">服务状态未知</span>
        ) : (
          <span className="badge badge-neutral">连接中</span>
        )}
        <ThemeToggle theme={theme} onToggle={onToggleTheme} />
      </div>
    </header>
  );
}
