import {
  INDEXING_CHECK_SOURCE_LABELS,
  INDEXING_FILE_LABELS,
  INDEXING_FILE_ORDER,
  type IndexingCheckRecord,
} from "../api/indexing";
import { indexingCheckPath } from "../router";
import { formatDateTime } from "../utils";
import { IndexingCheckStatusBadge, IndexingFileResultBadge } from "./IndexingStatus";

export function IndexingCheckTable({ items }: { items: IndexingCheckRecord[] }) {
  return (
    <div className="table-wrap">
      <table className="data-table indexing-check-table">
        <thead>
          <tr>
            <th scope="col">检查时间</th>
            <th scope="col">结论</th>
            <th scope="col">来源</th>
            <th scope="col">三类文件</th>
            <th scope="col">关键页面</th>
            <th scope="col">详情</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => {
            const files = new Map(item.files.map((file) => [file.kind, file]));
            const pagesAccessible = item.pages.filter((page) => page.accessible).length;
            return (
              <tr key={item.id}>
                <td>{formatDateTime(item.created_at)}</td>
                <td>
                  <IndexingCheckStatusBadge status={item.status} />
                </td>
                <td>{INDEXING_CHECK_SOURCE_LABELS[item.source]}</td>
                <td>
                  <div className="file-result-row">
                    {INDEXING_FILE_ORDER.map((kind) => {
                      const file = files.get(kind);
                      return file ? (
                        <IndexingFileResultBadge key={kind} file={file} />
                      ) : (
                        <span key={kind} className="file-result file-result-missing">
                          {INDEXING_FILE_LABELS[kind]} 未检查
                        </span>
                      );
                    })}
                  </div>
                </td>
                <td>
                  {item.pages.length === 0 ? (
                    <span className="muted">—</span>
                  ) : (
                    `${pagesAccessible} / ${item.pages.length} 可访问`
                  )}
                </td>
                <td>
                  <a className="table-link" href={indexingCheckPath(item.id)}>
                    查看详情
                  </a>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
