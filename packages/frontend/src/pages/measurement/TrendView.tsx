import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw } from "lucide-react";

import { getQuestionSetTrend } from "../../api/measurement";
import { ApiError, toApiError } from "../../api/client";
import { EmptyState, ErrorState, LoadingState } from "../../components/StateViews";
import { TrendChart } from "../../components/TrendChart";
import type {
  MeasurementPlatform,
  QuestionSetDetail,
  VisibilityTrendResponse,
} from "../../types";
import {
  formatDateTime,
  formatDecimal,
  formatMonthDay,
  formatRatio,
  platformLabel,
} from "../../utils";

const WINDOW_OPTIONS = [10, 20, 50];

interface Props {
  questionSet: QuestionSetDetail;
}

export function TrendView({ questionSet }: Props) {
  const [platforms, setPlatforms] = useState<MeasurementPlatform[]>([]);
  const [selected, setSelected] = useState<MeasurementPlatform[]>([]);
  const [windowSize, setWindowSize] = useState(20);
  const [data, setData] = useState<VisibilityTrendResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const reload = useCallback(() => setReloadKey((value) => value + 1), []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    getQuestionSetTrend(questionSet.id, selected, windowSize)
      .then((response) => {
        if (cancelled) return;
        setData(response);
        setPlatforms((previous) => {
          const merged = new Set<MeasurementPlatform>(previous);
          for (const item of response.items) {
            for (const platform of item.platforms) merged.add(platform);
          }
          return [...merged];
        });
        setLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setError(toApiError(err, "读取可见度趋势失败"));
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [questionSet.id, selected, windowSize, reloadKey]);

  const items = data?.items ?? [];

  const points = useMemo(
    () =>
      items.map((item) => ({
        label: formatMonthDay(item.captured_at),
        value: item,
      })),
    [items],
  );

  const rankPoints = useMemo(
    () =>
      points
        .filter((point) => point.value.avg_rank !== null)
        .map((point) => ({
          label: point.label,
          value: point.value.avg_rank as number,
        })),
    [points],
  );

  function togglePlatform(platform: MeasurementPlatform) {
    setSelected((previous) =>
      previous.includes(platform)
        ? previous.filter((item) => item !== platform)
        : [...previous, platform],
    );
  }

  return (
    <>
      <section className="card" aria-label="趋势筛选">
        <header className="card-header">
          <h2>可见度趋势</h2>
          <div className="button-row">
            <span className="muted small">
              共 {data?.total ?? 0} 个快照
              {selected.length > 0 ? ` · 已选 ${selected.length} 个平台` : " · 全部平台"}
            </span>
            <button type="button" className="ghost-button" onClick={reload} disabled={loading}>
              <RefreshCw className="icon" aria-hidden="true" />
              刷新
            </button>
          </div>
        </header>

        <div className="trend-filters">
          <div className="trend-filter-group">
            <span className="trend-toolbar-label">统计窗口</span>
            <div className="segmented" role="group" aria-label="趋势窗口">
              {WINDOW_OPTIONS.map((size) => (
                <button
                  key={size}
                  type="button"
                  className={`segmented-item ${windowSize === size ? "segmented-item-active" : ""}`}
                  aria-pressed={windowSize === size}
                  onClick={() => setWindowSize(size)}
                >
                  最近 {size} 次
                </button>
              ))}
            </div>
          </div>

          <div className="trend-filter-group">
            <span className="trend-toolbar-label">平台</span>
            <div className="segmented-wrap" role="group" aria-label="平台筛选">
              <button
                type="button"
                className={`segmented-item ${selected.length === 0 ? "segmented-item-active" : ""}`}
                aria-pressed={selected.length === 0}
                onClick={() => setSelected([])}
              >
                全部平台
              </button>
              {platforms.map((platform) => (
                <button
                  key={platform}
                  type="button"
                  className={`segmented-item ${
                    selected.includes(platform) ? "segmented-item-active" : ""
                  }`}
                  aria-pressed={selected.includes(platform)}
                  onClick={() => togglePlatform(platform)}
                >
                  {platformLabel(platform)}
                </button>
              ))}
            </div>
          </div>
        </div>
      </section>

      {loading ? (
        <section className="card">
          <LoadingState label="正在读取快照趋势…" />
        </section>
      ) : error ? (
        <section className="card">
          <ErrorState
            title="可见度趋势加载失败"
            code={error.code}
            message={error.message}
            onRetry={reload}
          />
        </section>
      ) : items.length === 0 ? (
        <section className="card">
          <EmptyState
            title="还没有可用的快照"
            description={
              selected.length > 0
                ? "所选平台下还没有产生回答的快照，换个平台或查看全部平台。"
                : "运行一次测量或提交人工粘贴的回答后，快照会在这里形成时间序列。"
            }
            action={
              selected.length > 0 ? (
                <button type="button" className="secondary-button" onClick={() => setSelected([])}>
                  查看全部平台
                </button>
              ) : undefined
            }
          />
        </section>
      ) : (
        <>
          <section className="card" aria-label="趋势曲线">
            <header className="card-header">
              <h2>指标变化</h2>
              <span className="muted small">按快照时间正序，请结合下方明细一起看</span>
            </header>
            <div className="chart-grid-wrap">
              <TrendChart
                title="提及率"
                unit="%"
                tone="score"
                maxValue={100}
                points={points.map((point) => ({
                  label: point.label,
                  value: Math.round(point.value.mention_rate * 1000) / 10,
                }))}
              />
              <TrendChart
                title="引用率"
                unit="%"
                tone="score"
                maxValue={100}
                points={points.map((point) => ({
                  label: point.label,
                  value: Math.round(point.value.citation_rate * 1000) / 10,
                }))}
              />
              <TrendChart
                title="可见度"
                unit="分"
                tone="issues"
                maxValue={100}
                points={points.map((point) => ({
                  label: point.label,
                  value: point.value.visibility,
                }))}
              />
              {rankPoints.length > 0 ? (
                <TrendChart
                  title="平均排名"
                  unit="名"
                  tone="issues"
                  maxValue={Math.max(2, ...rankPoints.map((point) => Math.ceil(point.value)))}
                  points={rankPoints}
                />
              ) : (
                <div className="trend-chart">
                  <div className="trend-chart-head">
                    <h3>平均排名</h3>
                    <span className="trend-chart-unit">单位：名</span>
                  </div>
                  <p className="inline-empty">所选快照里目标品牌都未被提及，暂无平均排名。</p>
                </div>
              )}
            </div>
          </section>

          <section className="card" aria-label="快照明细">
            <header className="card-header">
              <h2>快照明细</h2>
              <span className="muted small">每个快照一行，平台为参与统计的平台</span>
            </header>
            <div className="table-wrap">
              <table className="data-table trend-table">
                <thead>
                  <tr>
                    <th scope="col">快照时间</th>
                    <th scope="col">参与平台</th>
                    <th scope="col" className="num">
                      问题数
                    </th>
                    <th scope="col" className="num">
                      提及率
                    </th>
                    <th scope="col" className="num">
                      引用率
                    </th>
                    <th scope="col" className="num">
                      可见度
                    </th>
                    <th scope="col" className="num">
                      平均排名
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((item) => (
                    <tr key={item.snapshot_id}>
                      <td>{formatDateTime(item.captured_at)}</td>
                      <td>{item.platforms.map(platformLabel).join("、") || "—"}</td>
                      <td className="num">{item.questions_count}</td>
                      <td className="num">{formatRatio(item.mention_rate, 1)}</td>
                      <td className="num">{formatRatio(item.citation_rate, 1)}</td>
                      <td className="num">{formatDecimal(item.visibility)}</td>
                      <td className="num">
                        {item.avg_rank === null ? (
                          <span className="muted">—</span>
                        ) : (
                          formatDecimal(item.avg_rank)
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </>
  );
}
