import { questionSetPath, questionSetViewPath, type MeasurementView } from "../router";

interface Props {
  questionSetId: string;
  current: MeasurementView;
}

const TABS: { view: MeasurementView; label: string }[] = [
  { view: "overview", label: "概览" },
  { view: "run", label: "运行测量" },
  { view: "report", label: "结果矩阵" },
  { view: "answers", label: "回答详情" },
  { view: "manual", label: "人工粘贴" },
  { view: "compare", label: "快照对比" },
  { view: "trend", label: "趋势" },
  { view: "competitors", label: "竞品对比" },
];

export function MeasurementTabs({ questionSetId, current }: Props) {
  return (
    <nav className="tabs" aria-label="问题集功能">
      {TABS.map((tab) => {
        const href =
          tab.view === "overview"
            ? questionSetPath(questionSetId)
            : questionSetViewPath(questionSetId, tab.view);
        const active = current === tab.view;
        return (
          <a
            key={tab.view}
            className={`tab ${active ? "tab-active" : ""}`}
            href={href}
            aria-current={active ? "page" : undefined}
          >
            {tab.label}
          </a>
        );
      })}
    </nav>
  );
}
