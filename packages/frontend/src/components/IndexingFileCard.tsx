import { useState } from "react";
import { Check, Copy } from "lucide-react";

import type { IndexingFile } from "../api/indexing";
import { copyText } from "../utils";

interface Props {
  file: IndexingFile;
}

const STATUS_LABEL: Record<IndexingFile["status"], string> = {
  deployed: "已部署",
  missing: "缺失",
  outdated: "建议更新",
};

export function IndexingFileCard({ file }: Props) {
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);

  async function handleCopy() {
    try {
      await copyText(file.content);
      setCopyError(false);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopyError(true);
    }
  }

  return (
    <div>
      <div className="file-summary">
        <span className={`badge file-status-${file.status}`}>{STATUS_LABEL[file.status]}</span>
        <span className="file-path">{file.path}</span>
        <span>{file.summary}</span>
      </div>
      <div className="code-toolbar">
        <span className="muted small">{file.status === "deployed" ? "线上内容" : "建议内容"}</span>
        <button type="button" className="ghost-button" onClick={handleCopy}>
          {copied ? (
            <Check className="icon icon-ok" aria-hidden="true" />
          ) : (
            <Copy className="icon" aria-hidden="true" />
          )}
          {copied ? "已复制" : "复制内容"}
        </button>
      </div>
      <pre className="code-block">
        <code>{file.content}</code>
      </pre>
      {copyError ? <p className="inline-error">复制失败，请手动选择文本复制。</p> : null}
    </div>
  );
}
