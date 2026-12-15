import {
  Bell,
  CalendarClock,
  ClipboardList,
  FileSearch,
  Globe,
  KeyRound,
  LayoutDashboard,
  ListChecks,
  PencilLine,
  Search,
  Send,
  Server,
  TrendingUp,
  Webhook,
  type LucideIcon,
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
  unreadAlerts: number | null;
  onToggleTheme: () => void;
}

interface NavItem {
  page: PageKey;
  href: string;
  label: string;
  icon: LucideIcon;
}

const NAV_GROUPS: { title: string; items: NavItem[] }[] = [
  {
    title: "概览",
    items: [{ page: "console", href: "#/console", label: "控制台", icon: LayoutDashboard }],
  },
  {
    title: "站点",
    items: [{ page: "sites", href: "#/sites", label: "站点管理", icon: Globe }],
  },
  {
    title: "诊断",
    items: [
      { page: "report", href: "#/report", label: "诊断报告", icon: FileSearch },
      { page: "trend", href: "#/trend", label: "趋势分析", icon: TrendingUp },
      { page: "batch", href: "#/batch", label: "批量诊断", icon: ListChecks },
    ],
  },
  {
    title: "优化",
    items: [{ page: "rewrites", href: "#/rewrites", label: "改写审核", icon: PencilLine }],
  },
  {
    title: "测量",
    items: [
      {
        page: "measurement-platforms",
        href: "#/measurement/platforms",
        label: "平台状态",
        icon: Server,
      },
      {
        page: "measurement-questions",
        href: "#/measurement/questions",
        label: "问题集",
        icon: ClipboardList,
      },
    ],
  },
  {
    title: "收录",
    items: [
      { page: "indexing", href: "#/indexing", label: "收录管理", icon: Search },
      { page: "indexing-submit", href: "#/indexing/submit", label: "索引提交", icon: Send },
    ],
  },
  {
    title: "监测",
    items: [
      { page: "schedules", href: "#/schedules", label: "定时任务", icon: CalendarClock },
      { page: "alerts", href: "#/alerts", label: "告警", icon: Bell },
      {
        page: "alert-channels",
        href: "#/alerts/channels",
        label: "告警渠道",
        icon: Webhook,
      },
    ],
  },
  {
    title: "运维",
    items: [{ page: "ops", href: "#/ops", label: "密钥轮换", icon: KeyRound }],
  },
];

function isActive(current: PageKey, page: PageKey): boolean {
  if (page === "measurement-questions") {
    return (
      current === "measurement-questions" ||
      current === "measurement-question-new" ||
      current === "measurement-question"
    );
  }
  if (page === "indexing") {
    return current === "indexing" || current === "indexing-check";
  }
  if (page === "sites") {
    return current === "sites" || current === "site-detail";
  }
  if (page === "rewrites") {
    return current === "rewrites" || current === "rewrite-detail";
  }
  if (page === "schedules") {
    return current === "schedules" || current === "schedule-detail";
  }
  return current === page;
}

export function AppSidebar({
  current,
  capabilities,
  capabilitiesError,
  theme,
  unreadAlerts,
  onToggleTheme,
}: Props) {
  return (
    <aside className="sidebar">
      <a className="brand" href="#/console" aria-label="返回控制台">
        <span className="brand-mark" aria-hidden="true">
          G
        </span>
        <span className="brand-text">
          <strong>AIGEO 优化平台</strong>
          <span>生成式引擎优化</span>
        </span>
      </a>

      <nav className="nav" aria-label="主导航">
        {NAV_GROUPS.map((group) => (
          <div key={group.title} className="nav-group">
            <span className="nav-group-title">{group.title}</span>
            {group.items.map((item) => {
              const Icon = item.icon;
              const active = isActive(current, item.page);
              return (
                <a
                  key={item.page}
                  href={item.href}
                  className={`nav-item ${active ? "nav-item-active" : ""}`}
                  aria-current={active ? "page" : undefined}
                >
                  <Icon className="icon" aria-hidden="true" />
                  {item.label}
                  {item.page === "alerts" && unreadAlerts ? (
                    <span className="nav-badge" aria-label={`${unreadAlerts} 条未读`}>
                      {unreadAlerts > 99 ? "99+" : unreadAlerts}
                    </span>
                  ) : null}
                </a>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="sidebar-foot">
        <div className="side-meta">
          <div className="side-meta-row">
            <span>规则版本</span>
            <strong>{capabilities ? capabilities.rules_version : capabilitiesError ? "未知" : "读取中"}</strong>
          </div>
          <div className="side-meta-row">
            <span>评分模式</span>
            <strong>
              {capabilities
                ? capabilities.ai.configured
                  ? "AI 融合"
                  : "本地规则"
                : capabilitiesError
                  ? "服务未连接"
                  : "读取中"}
            </strong>
          </div>
        </div>
        <ThemeToggle theme={theme} onToggle={onToggleTheme} />
      </div>
    </aside>
  );
}
