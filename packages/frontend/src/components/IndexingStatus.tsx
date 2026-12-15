import {
  INDEXING_CHECK_STATUS_LABELS,
  INDEXING_FILE_LABELS,
  type IndexingCheckFileResult,
  type IndexingCheckStatus,
} from "../api/indexing";

export type IndexingFileState = "ok" | "invalid" | "missing";

const FILE_STATE_LABELS: Record<IndexingFileState, string> = {
  ok: "正常",
  invalid: "需修正",
  missing: "不可访问",
};

export function indexingFileState(file: IndexingCheckFileResult): IndexingFileState {
  if (!file.accessible) return "missing";
  return file.valid ? "ok" : "invalid";
}

export function IndexingCheckStatusBadge({ status }: { status: IndexingCheckStatus }) {
  const className =
    status === "ok"
      ? "badge badge-ok"
      : status === "partial"
        ? "badge status-partial"
        : "badge status-failed";
  return <span className={className}>{INDEXING_CHECK_STATUS_LABELS[status]}</span>;
}

export function IndexingFileResultBadge({ file }: { file: IndexingCheckFileResult }) {
  const state = indexingFileState(file);
  return (
    <span className={`file-result file-result-${state}`}>
      {INDEXING_FILE_LABELS[file.kind]} {FILE_STATE_LABELS[state]}
    </span>
  );
}
