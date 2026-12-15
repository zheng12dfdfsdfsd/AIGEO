import { useCallback, useEffect, useMemo, useState } from "react";
import { GitCompare, RefreshCw } from "lucide-react";

import {
  getMeasurementReport,
  getMeasurementSnapshot,
  listMeasurementAnswers,
} from "../../api/measurement";
import { ApiError, toApiError } from "../../api/client";
import { EmptyState, ErrorState, LoadingState } from "../../components/StateViews";
import { questionSetViewPath } from "../../router";
import type {
  MeasurementReportResponse,
  MetricDelta,
  QuestionDelta,
  QuestionSetDetail,
  SnapshotSummary,
} from "../../types";
import {
  MEASUREMENT_STATUS_LABELS,
  formatDateTime,
  formatDecimal,
  formatRatio,
  platformLabel,
} from "../../utils";

const MAX_DERIVED_SNAPSHOTS = 20;

interface Props {
  questionSet: QuestionSetDetail;
}

function snapshotOptionLabel(snapshot: SnapshotSummary): string {
  const name = snapshot.label?.trim() || snapshot.id.slice(0, 8);
  return `${name} · ${formatDateTime(snapshot.created_at)} · ${MEASUREMENT_STATUS_LABELS[snapshot.status]}`;
}

function mergeSnapshot(
  map: Map<string, SnapshotSummary>,
  snapshot: SnapshotSummary | null | undefined,
) {
  if (snapshot && !map.has(snapshot.id)) map.set(snapshot.id, snapshot);
}

export function CompareSnapshotsView({ questionSet }: Props) {
  const [options, setOptions] = useState<SnapshotSummary[]>([]);
  const [report, setReport] = useState<MeasurementReportResponse | null>(null);
  const [currentId, setCurrentId] = useState("");
  const [baselineId, setBaselineId] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [comparing, setComparing] = useState(false);
  const [compareError, setCompareError] = useState<string | null>(null);
  const [truncatedSnapshots, setTruncatedSnapshots] = useState<Set<string>>(new Set());

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setCompareError(null);
    setTruncatedSnapshots(new Set());

    Promise.all([
      getMeasurementReport(questionSet.id),
      listMeasurementAnswers({ questionSetId: questionSet.id, limit: 200 }).catch(() => null),
    ])
      .then(async ([reportData, answersData]) => {
        const map = new Map<string, SnapshotSummary>();
        mergeSnapshot(map, reportData.current);
        mergeSnapshot(map, reportData.baseline);
        if (answersData) {
          const known = new Set(map.keys());
          const ids = [...new Set(answersData.items.map((item) => item.snapshot_id))]
            .filter((id) => !known.has(id))
            .slice(0, MAX_DERIVED_SNAPSHOTS);
          const details = await Promise.all(
            ids.map((id) => getMeasurementSnapshot(id).catch(() => null)),
          );
          for (const detail of details) mergeSnapshot(map, detail);
        }
        if (cancelled) return;
        if (answersData) {
          setTruncatedSnapshots(
            new Set(
              answersData.items
                .filter((item) => item.request?.truncated === true)
                .map((item) => item.snapshot_id),
            ),
          );
        }
        const list = [...map.values()].sort(
          (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
        );
        setOptions(list);
        setReport(reportData);
        setCurrentId(reportData.current.id);
        setBaselineId(
          reportData.baseline?.id ?? list.find((item) => item.id !== reportData.current.id)?.id ?? "",
        );
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取快照失败"));
        setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [questionSet.id, reloadKey]);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  const comparison = report?.comparison ?? null;
  const baselineOption = options.find((item) => item.id === baselineId) ?? null;
  const currentOption = options.find((item) => item.id === currentId) ?? null;
  const hasPartialSnapshot =
    baselineOption?.status === "partial" || currentOption?.status === "partial";
  const hasInterruptedSnapshot =
    (baselineOption ? truncatedSnapshots.has(baselineOption.id) : false) ||
    (currentOption ? truncatedSnapshots.has(currentOption.id) : false);
  const platformDeltas = useMemo(
    () => Object.entries(comparison?.platforms ?? {}),
    [comparison],
  );

  async function handleCompare() {
    if (comparing) return;
    if (!currentId || !baselineId) {
      setCompareError("请选择当前快照与基线快照");
      return;
    }
    if (currentId === baselineId) {
      setCompareError("当前快照与基线快照不能相同");
      return;
    }
    setComparing(true);
    setCompareError(null);
    try {
      const data = await getMeasurementReport(questionSet.id, {
        currentSnapshotId: currentId,
        baselineSnapshotId: baselineId,
      });
      setReport(data);
      setCurrentId(data.current.id);
      setBaselineId(data.baseline?.id ?? baselineId);
      setOptions((list) => {
        const map = new Map(list.map((item) => [item.id, item]));
        mergeSnapshot(map, data.current);
        mergeSnapshot(map, data.baseline);
        return [...map.values()].sort(
          (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
        );
      });
    } catch (err) {
      setCompareError(toApiError(err, "快照对比失败").message);
    } finally {
      setComparing(false);
    }
  }

  if (loading) {
    return (
      <section className="card">
        <LoadingState label="正在读取快照…" />
      </section>
    );
  }

  if (error) {
    if (error.code === "SNAPSHOT_NOT_FOUND") {
      return (
        <section className="card">
          <EmptyState
            title="还没有可对比的快照"
            description="至少需要两次测量快照才能对比。先发起一次测量，过一段时间再测一次。"
            action={
              <a className="primary-button" href={questionSetViewPath(questionSet.id, "run")}>
                运行测量
              </a>
            }
          />
        </section>
      );
    }
    return (
      <section className="card">
        <ErrorState
          title="快照读取失败"
          code={error.code}
          message={error.message}
          onRetry={reload}
        />
      </section>
    );
  }

  if (!report || options.length < 2) {
    return (
      <section className="card">
        <EmptyState
          title="至少需要两次快照"
          description="快照对比需要一份基线快照和一份当前快照。请先完成两次测量，或在两次人工粘贴后回到这里。"
          action={
            <div className="button-row">
              <a className="primary-button" href={questionSetViewPath(questionSet.id, "run")}>
                运行测量
              </a>
              {report ? (
                <a
                  className="secondary-button"
                  href={questionSetViewPath(questionSet.id, "report")}
                >
                  查看当前矩阵
                </a>
              ) : null}
            </div>
          }
        />
      </section>
    );
  }

  return (
    <>
      <section className="card" aria-label="选择快照">
        <header className="card-header">
          <h2>选择快照</h2>
          <button type="button" className="ghost-button" onClick={reload} disabled={comparing}>
            <RefreshCw className="icon" aria-hidden="true" />
            重新读取
          </button>
        </header>
        <div className="compare-picker">
          <label className="field">
            <span className="field-label">基线快照</span>
            <select value={baselineId} onChange={(event) => setBaselineId(event.target.value)}>
              {options.map((item) => (
                <option key={item.id} value={item.id}>
                  {snapshotOptionLabel(item)}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field-label">当前快照</span>
            <select value={currentId} onChange={(event) => setCurrentId(event.target.value)}>
              {options.map((item) => (
                <option key={item.id} value={item.id}>
                  {snapshotOptionLabel(item)}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className="primary-button"
            onClick={handleCompare}
            disabled={comparing}
          >
            <GitCompare className="icon" aria-hidden="true" />
            {comparing ? "对比中…" : "开始对比"}
          </button>
        </div>
        <div className="snapshot-status-row">
          {baselineOption ? (
            <span>
              基线状态{" "}
              <span className={`badge status-${baselineOption.status}`}>
                {MEASUREMENT_STATUS_LABELS[baselineOption.status]}
              </span>
              {truncatedSnapshots.has(baselineOption.id) ? (
                <span className="badge status-partial snapshot-interrupt-badge">含中断回答</span>
              ) : null}
            </span>
          ) : null}
          {currentOption ? (
            <span>
              当前状态{" "}
              <span className={`badge status-${currentOption.status}`}>
                {MEASUREMENT_STATUS_LABELS[currentOption.status]}
              </span>
              {truncatedSnapshots.has(currentOption.id) ? (
                <span className="badge status-partial snapshot-interrupt-badge">含中断回答</span>
              ) : null}
            </span>
          ) : null}
        </div>
        {hasPartialSnapshot || hasInterruptedSnapshot ? (
          <div className="alert alert-warn" role="status">
            <span>
              所选快照存在调用失败或流式中断的回答，对比只基于已保存内容，请结合回答详情查看。
            </span>
          </div>
        ) : null}
        {compareError ? (
          <div className="alert alert-error" role="alert">
            <span>{compareError}</span>
          </div>
        ) : null}
        <p className="field-hint">对比只按相同指标做差，不引入新的指标口径。</p>
      </section>

      {!comparison ? (
        <section className="card">
          <EmptyState
            title="没有可对比的数据"
            description="服务端未返回对比结果。请确认两次快照属于当前问题集，并重新选择后对比。"
            action={
              <button type="button" className="secondary-button" onClick={handleCompare}>
                重新对比
              </button>
            }
          />
        </section>
      ) : (
        <>
          <section className="card" aria-label="平台指标变化">
            <header className="card-header">
              <h2>平台指标变化</h2>
              <span className="muted small">
                基线 {report.baseline ? snapshotOptionLabel(report.baseline) : "—"}
              </span>
            </header>
            {platformDeltas.length === 0 ? (
              <p className="inline-empty">两次快照没有共同的平台指标。</p>
            ) : (
              <div className="table-wrap">
                <table className="data-table compare-table">
                  <thead>
                    <tr>
                      <th scope="col">平台</th>
                      <th scope="col">提及率</th>
                      <th scope="col">引用率</th>
                      <th scope="col">可见度分</th>
                      <th scope="col">平均首次提及位置</th>
                      <th scope="col">平均品牌排名</th>
                    </tr>
                  </thead>
                  <tbody>
                    {platformDeltas.map(([platform, delta]) => (
                      <tr key={platform}>
                        <td>{platformLabel(platform)}</td>
                        <MetricCell delta={delta.mention_rate} kind="rate" />
                        <MetricCell delta={delta.citation_rate} kind="rate" />
                        <MetricCell delta={delta.visibility_score} kind="score" />
                        <MetricCell delta={delta.avg_first_mention_ratio} kind="ratio" />
                        <MetricCell delta={delta.avg_brand_rank} kind="rank" />
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="card" aria-label="问题指标变化">
            <header className="card-header">
              <h2>问题指标变化</h2>
              <span className="muted small">
                当前 {snapshotOptionLabel(report.current)}
              </span>
            </header>
            {comparison.questions.length === 0 ? (
              <p className="inline-empty">两次快照没有可对比的问题记录。</p>
            ) : (
              <div className="table-wrap">
                <table className="data-table compare-questions-table">
                  <thead>
                    <tr>
                      <th scope="col">问题</th>
                      <th scope="col">平台</th>
                      <th scope="col" className="num">
                        PWC 基线
                      </th>
                      <th scope="col" className="num">
                        PWC 当前
                      </th>
                      <th scope="col" className="num">
                        PWC 变化
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {comparison.questions.map((item) => (
                      <QuestionDeltaRow key={`${item.question_id}-${item.platform}`} item={item} />
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </>
  );
}

function deltaClass(delta: number | null, lowerIsBetter = false): string {
  if (delta === null || Math.abs(delta) < 1e-9) return "delta-flat";
  const good = lowerIsBetter ? delta < 0 : delta > 0;
  return good ? "delta-ok" : "delta-bad";
}

function deltaText(delta: number | null, suffix: string): string {
  if (delta === null) return "—";
  if (Math.abs(delta) < 1e-9) return "持平";
  return `${delta > 0 ? "+" : ""}${formatDecimal(delta, 2)}${suffix}`;
}

function MetricCell({ delta, kind }: { delta: MetricDelta; kind: "rate" | "ratio" | "score" | "rank" }) {
  const lowerIsBetter = kind === "rank";
  const current =
    kind === "rate"
      ? formatRatio(delta.current, 1)
      : kind === "ratio"
        ? formatRatio(delta.current, 1)
        : formatDecimal(delta.current, 2);
  const rawDelta =
    delta.delta === null
      ? null
      : kind === "rate" || kind === "ratio"
        ? delta.delta * 100
        : delta.delta;
  const suffix = kind === "rate" || kind === "ratio" ? " 个百分点" : kind === "score" ? " 分" : "";
  return (
    <td>
      <div className="metric-cell">
        <span className="metric-cell-value">{current}</span>
        <span className={`metric-cell-delta ${deltaClass(rawDelta, lowerIsBetter)}`}>
          {deltaText(rawDelta, suffix)}
        </span>
      </div>
    </td>
  );
}

function QuestionDeltaRow({ item }: { item: QuestionDelta }) {
  return (
    <tr>
      <td className="cell-note" title={item.question}>
        {item.question}
      </td>
      <td>{platformLabel(item.platform)}</td>
      <td className="num">{formatDecimal(item.pwc_baseline, 2)}</td>
      <td className="num">{formatDecimal(item.pwc_current, 2)}</td>
      <td className={`num ${deltaClass(item.delta_pwc)}`}>
        {deltaText(item.delta_pwc, "")}
      </td>
    </tr>
  );
}
