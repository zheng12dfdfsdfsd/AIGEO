import { useEffect, useMemo, useState } from "react";
import { LoaderCircle, Play, RefreshCw } from "lucide-react";

import {
  createMeasurementRun,
  getMeasurementSnapshot,
  listMeasurementPlatforms,
} from "../../api/measurement";
import { ApiError, toApiError } from "../../api/client";
import { EmptyState, ErrorState, LoadingState } from "../../components/StateViews";
import { questionSetViewPath } from "../../router";
import type {
  MeasurementRunItem,
  MeasurementStatus,
  PlatformCapability,
  QuestionSetDetail,
  SnapshotDetail,
  SnapshotSummary,
} from "../../types";
import {
  MEASUREMENT_STATUS_LABELS,
  formatDateTime,
  formatDecimal,
  formatRatio,
  measurementErrorLabel,
  missingPlatformEnvVars,
  platformLabel,
} from "../../utils";

const POLL_INTERVAL_MS = 1500;

function isTerminal(status: MeasurementStatus): boolean {
  return status === "succeeded" || status === "partial" || status === "failed";
}

interface Props {
  questionSet: QuestionSetDetail;
}

export function RunMeasurementView({ questionSet }: Props) {
  const [platforms, setPlatforms] = useState<PlatformCapability[]>([]);
  const [platformsLoading, setPlatformsLoading] = useState(true);
  const [platformsError, setPlatformsError] = useState<ApiError | null>(null);
  const [platformsKey, setPlatformsKey] = useState(0);
  const [selected, setSelected] = useState<string[]>([]);
  const [label, setLabel] = useState("");

  const [launching, setLaunching] = useState(false);
  const [launchError, setLaunchError] = useState<ApiError | null>(null);
  const [launchSummary, setLaunchSummary] = useState<SnapshotSummary | null>(null);

  const [snapshot, setSnapshot] = useState<SnapshotDetail | null>(null);
  const [snapshotId, setSnapshotId] = useState<string | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const [pollKey, setPollKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setPlatformsLoading(true);
    setPlatformsError(null);
    listMeasurementPlatforms()
      .then((data) => {
        if (cancelled) return;
        setPlatforms(data.items);
        setSelected(data.items.filter((item) => item.configured).map((item) => item.platform));
        setPlatformsLoading(false);
      })
      .catch((err) => {
        if (cancelled) return;
        setPlatformsError(toApiError(err, "读取平台配置失败"));
        setPlatformsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [platformsKey]);

  useEffect(() => {
    if (!snapshotId) return;
    let cancelled = false;
    let timer = 0;

    const tick = async () => {
      try {
        const data = await getMeasurementSnapshot(snapshotId);
        if (cancelled) return;
        setSnapshot(data);
        setPollError(null);
        if (!isTerminal(data.status)) {
          timer = window.setTimeout(tick, POLL_INTERVAL_MS);
        }
      } catch (err) {
        if (cancelled) return;
        setPollError(toApiError(err, "读取测量进度失败").message);
        timer = window.setTimeout(tick, POLL_INTERVAL_MS * 2);
      }
    };

    void tick();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [snapshotId, pollKey]);

  const configured = useMemo(
    () => platforms.filter((item) => item.configured),
    [platforms],
  );

  function togglePlatform(name: string) {
    setSelected((current) =>
      current.includes(name) ? current.filter((item) => item !== name) : [...current, name],
    );
  }

  async function handleLaunch() {
    if (launching || selected.length === 0) return;
    setLaunching(true);
    setLaunchError(null);
    setPollError(null);
    setSnapshot(null);
    setLaunchSummary(null);
    try {
      const created = await createMeasurementRun(questionSet.id, {
        platforms: selected,
        label: label.trim() || null,
      });
      setLaunchSummary(created);
      setSnapshotId(created.id);
    } catch (err) {
      setLaunchError(toApiError(err, "发起测量失败"));
    } finally {
      setLaunching(false);
    }
  }

  const current = snapshot ?? launchSummary;
  const status = current?.status ?? null;

  return (
    <>
      <section className="card" aria-label="发起测量">
        <header className="card-header">
          <h2>选择平台</h2>
          <span className="muted small">
            每个问题会逐条提交，共 {questionSet.question_count} 个问题
          </span>
        </header>

        {platformsLoading ? (
          <LoadingState label="正在读取平台配置…" />
        ) : platformsError ? (
          <ErrorState
            title="平台配置加载失败"
            code={platformsError.code}
            message={platformsError.message}
            onRetry={() => setPlatformsKey((value) => value + 1)}
          />
        ) : platforms.length === 0 ? (
          <p className="inline-empty">
            服务端没有返回任何测量平台。请设置 GEO_MEASUREMENT_PLATFORMS 后重新读取配置。
          </p>
        ) : (
          <>
            {configured.length === 0 ? (
              <div className="alert alert-warn" role="status">
                <span>
                  当前没有已配置的平台，无法发起真实调用。请先在服务端补齐下表中的环境变量；未配置时不会产生任何伪造结果。
                </span>
              </div>
            ) : null}
            <ul className="platform-picker">
              {platforms.map((item) => {
                const missing = item.configured
                  ? []
                  : missingPlatformEnvVars(item.platform, item.reason);
                const checked = selected.includes(item.platform);
                return (
                  <li
                    key={item.platform}
                    className={`platform-option ${item.configured ? "" : "platform-option-disabled"}`}
                  >
                    <label className="platform-option-main">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => togglePlatform(item.platform)}
                        disabled={!item.configured || launching}
                      />
                      <span className="platform-option-text">
                        <strong>{platformLabel(item.platform)}</strong>
                        <span className="muted small">
                          {item.configured
                            ? `模型 ${item.model ?? "未标注"} · ${item.base_url}`
                            : "未配置"}
                        </span>
                      </span>
                      <span className={`badge ${item.configured ? "badge-ok" : "badge-neutral"}`}>
                        {item.configured ? "可用" : "未配置"}
                      </span>
                    </label>
                    {missing.length > 0 ? (
                      <div className="platform-option-missing">
                        <span className="muted small">缺少</span>
                        <span className="chips">
                          {missing.map((key) => (
                            <span key={key} className="chip chip-code">
                              {key}
                            </span>
                          ))}
                        </span>
                      </div>
                    ) : null}
                    {!item.configured && item.reason ? (
                      <p className="field-hint">{item.reason}</p>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          </>
        )}

        <div className="run-form-foot">
          <label className="field run-label-field">
            <span className="field-label">快照备注</span>
            <input
              value={label}
              onChange={(event) => setLabel(event.target.value)}
              placeholder="可选，例如：十二月首轮"
              maxLength={200}
              disabled={launching}
            />
          </label>
          <button
            type="button"
            className="primary-button"
            onClick={handleLaunch}
            disabled={
              launching ||
              platformsLoading ||
              platformsError !== null ||
              selected.length === 0 ||
              questionSet.question_count === 0
            }
          >
            <Play className="icon" aria-hidden="true" />
            {launching ? "正在创建快照…" : "开始测量"}
          </button>
        </div>
        <p className="field-hint">
          选中的平台会真实调用并计入计费；未配置的平台不可勾选，也不会被请求。
        </p>

        {launchError ? (
          <div className={`alert ${launchError.code === "PLATFORM_NOT_CONFIGURED" ? "alert-warn" : "alert-error"}`} role="alert">
            <strong>{launchError.code}</strong>
            <span>{launchError.message}</span>
            {launchError.code === "PLATFORM_NOT_CONFIGURED" ? (
              <a className="inline-link" href="#/measurement/platforms">
                查看平台状态
              </a>
            ) : null}
          </div>
        ) : null}
      </section>

      <section className="card" aria-label="测量进度">
        <header className="card-header">
          <h2>测量进度</h2>
          {status ? (
            <div className="button-row">
              <span className={`badge status-${status}`}>{MEASUREMENT_STATUS_LABELS[status]}</span>
              {current ? (
                <span className="muted small">
                  {formatDateTime(current.created_at)} · {current.platforms.length} 个平台
                </span>
              ) : null}
            </div>
          ) : null}
        </header>

        {!current ? (
          <EmptyState
            title="还没有发起测量"
            description="选择上方已配置的平台并开始测量，进度与各平台结果会显示在这里。"
          />
        ) : (
          <>
            {status && !isTerminal(status) ? (
              <div className="inline-loading" role="status" aria-live="polite">
                <LoaderCircle className="icon state-icon-spin" aria-hidden="true" />
                正在调用平台，完成后自动刷新。请保持页面打开。
              </div>
            ) : null}

            {status === "partial" ? (
              <div className="alert alert-warn" role="status">
                <span>部分问题调用失败，成功回答已计入报告，失败原因见下表。</span>
              </div>
            ) : null}
            {status === "failed" ? (
              <div className="alert alert-error" role="alert">
                <span>本次测量全部失败，没有产生可用回答。请检查平台配置与网络后重试。</span>
              </div>
            ) : null}

            {pollError ? (
              <div className="alert alert-warn" role="status">
                <span>{pollError}</span>
                <button
                  type="button"
                  className="link-button"
                  onClick={() => setPollKey((value) => value + 1)}
                >
                  重试
                </button>
              </div>
            ) : null}

            {!snapshot ? (
              <p className="inline-empty">快照已创建，正在读取各平台运行状态…</p>
            ) : snapshot.runs.length === 0 ? (
              <p className="inline-empty">该快照没有运行记录。</p>
            ) : (
              <div className="table-wrap">
                <table className="data-table run-table">
                  <thead>
                    <tr>
                      <th scope="col">平台</th>
                      <th scope="col">状态</th>
                      <th scope="col" className="num">
                        成功 / 失败
                      </th>
                      <th scope="col" className="num">
                        提及率
                      </th>
                      <th scope="col" className="num">
                        引用率
                      </th>
                      <th scope="col" className="num">
                        可见度分
                      </th>
                      <th scope="col">错误</th>
                    </tr>
                  </thead>
                  <tbody>
                    {snapshot.runs.map((run) => (
                      <RunRow key={run.id} run={run} questionSetId={questionSet.id} />
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {snapshot && isTerminal(snapshot.status) ? (
              <div className="button-row progress-actions">
                <a
                  className="secondary-button"
                  href={questionSetViewPath(questionSet.id, "report")}
                >
                  查看结果矩阵
                </a>
                <a
                  className="secondary-button"
                  href={questionSetViewPath(questionSet.id, "answers")}
                >
                  查看回答详情
                </a>
                <button
                  type="button"
                  className="ghost-button"
                  onClick={() => setPollKey((value) => value + 1)}
                >
                  <RefreshCw className="icon" aria-hidden="true" />
                  刷新
                </button>
              </div>
            ) : null}
          </>
        )}
      </section>
    </>
  );
}

function RunRow({ run, questionSetId }: { run: MeasurementRunItem; questionSetId: string }) {
  return (
    <tr>
      <td>
        <div className="cell-stack">
          <strong>{platformLabel(run.platform)}</strong>
          <span className="muted small">
            {run.mode === "manual" ? "人工粘贴" : "平台调用"}
            {run.model ? ` · ${run.model}` : ""}
          </span>
        </div>
      </td>
      <td>
        <span className={`badge status-${run.status}`}>{MEASUREMENT_STATUS_LABELS[run.status]}</span>
      </td>
      <td className="num">
        {run.answered} / {run.failed}
      </td>
      <td className="num">{run.metrics ? formatRatio(run.metrics.mention_rate) : "—"}</td>
      <td className="num">{run.metrics ? formatRatio(run.metrics.citation_rate) : "—"}</td>
      <td className="num">
        {run.metrics ? formatDecimal(run.metrics.visibility_score) : "—"}
      </td>
      <td className="cell-note">
        {run.error ? (
          <span className="cell-error" title={run.error.message}>
            {measurementErrorLabel(run.error.code)}
          </span>
        ) : (
          <a className="table-link" href={questionSetViewPath(questionSetId, "answers")}>
            查看回答
          </a>
        )}
      </td>
    </tr>
  );
}
