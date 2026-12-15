interface Props {
  original: string;
  rewritten: string;
  diff: string;
}

function diffLineClass(line: string): string {
  if (line.startsWith("@@")) return "diff-line diff-line-hunk";
  if (line.startsWith("+++") || line.startsWith("---")) return "diff-line diff-line-meta";
  if (line.startsWith("+")) return "diff-line diff-line-add";
  if (line.startsWith("-")) return "diff-line diff-line-del";
  return "diff-line";
}

export function RewriteDiffPanes({ original, rewritten, diff }: Props) {
  return (
    <>
      <div className="diff-columns">
        <div className="diff-pane-wrap">
          <h3 className="diff-pane-title">原文</h3>
          <pre className="diff-pane">{original}</pre>
        </div>
        <div className="diff-pane-wrap">
          <h3 className="diff-pane-title">改写后</h3>
          <pre className="diff-pane">{rewritten}</pre>
        </div>
      </div>

      <div className="diff-unified">
        <div className="diff-pane-title">逐行变化</div>
        <pre className="diff-code">
          {diff.split("\n").map((line, index) => (
            <span key={index} className={diffLineClass(line)}>
              {line}
              {"\n"}
            </span>
          ))}
        </pre>
      </div>
    </>
  );
}
