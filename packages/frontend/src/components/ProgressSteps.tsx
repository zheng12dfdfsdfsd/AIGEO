import type { AuditDetail } from "../types";

const STEPS = [
  { key: "queued", label: "排队" },
  { key: "crawl", label: "抓取" },
  { key: "parse", label: "解析" },
  { key: "score", label: "评分" },
  { key: "done", label: "完成" },
] as const;

interface Props {
  audit: AuditDetail;
}

export function ProgressSteps({ audit }: Props) {
  const activeIndex = STEPS.findIndex((step) => step.key === audit.stage);
  const isFailed = audit.status === "failed";

  return (
    <ol className="steps" aria-label="诊断进度">
      {STEPS.map((step, index) => {
        let state = "pending";
        if (audit.status === "succeeded") {
          state = "done";
        } else if (isFailed && index === Math.max(activeIndex, 0)) {
          state = "error";
        } else if (index < activeIndex) {
          state = "done";
        } else if (index === activeIndex) {
          state = "active";
        }
        return (
          <li key={step.key} className={`step step-${state}`}>
            <span className="step-dot" aria-hidden="true" />
            <span className="step-label">{step.label}</span>
          </li>
        );
      })}
    </ol>
  );
}
