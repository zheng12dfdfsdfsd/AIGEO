import type { PageFeatures } from "../types";
import { formatPercent } from "../utils";

interface Props {
  page: PageFeatures;
}

export function FeatureGrid({ page }: Props) {
  const metrics = [
    {
      label: "正文字数",
      value: page.word_count.toLocaleString("zh-CN"),
      hint: `中文 ${page.chinese_chars} 字 / 英文 ${page.english_words} 词`,
      ok: page.word_count >= 800,
    },
    {
      label: "标题结构",
      value: `${page.heading_count} 个`,
      hint: `H1 ${page.h1_count} · H2 ${page.h2_count} · H3 ${page.h3_count}`,
      ok: page.heading_count >= 3 && page.h1_count === 1,
    },
    {
      label: "列表项",
      value: `${page.list_count} 项`,
      hint: page.list_count >= 3 ? "并列信息已结构化" : "建议用列表承载并列信息",
      ok: page.list_count >= 3,
    },
    {
      label: "外部链接",
      value: `${page.external_link_count} 个`,
      hint: `站内链接 ${page.internal_link_count} 个`,
      ok: page.external_link_count >= 2,
    },
    {
      label: "DAF 首段",
      value: page.has_daf ? `${page.daf_length} 字` : "未命中",
      hint: "20-300 字为 AI 引用黄金区间",
      ok: page.has_daf,
    },
    {
      label: "统计数据",
      value: page.has_statistics ? `${page.percent_mentions} 处百分比` : "未命中",
      hint: page.stats_markers.length ? page.stats_markers.join("、") : "建议补充定量数据",
      ok: page.has_statistics,
    },
    {
      label: "引用来源",
      value: page.has_citation ? "已标注" : "未命中",
      hint: page.citation_markers.length ? page.citation_markers.join("、") : "建议补充权威来源",
      ok: page.has_citation,
    },
    {
      label: "FAQ 问答",
      value: `${page.faq_count} 处`,
      hint: "文末 3-5 个问答效果最佳",
      ok: page.faq_count >= 1,
    },
    {
      label: "JSON-LD",
      value: page.json_ld_types.length ? page.json_ld_types.join(" / ") : "未部署",
      hint: page.json_ld_invalid_count
        ? `${page.json_ld_invalid_count} 个块解析失败`
        : `${page.json_ld_block_count} 个结构化数据块`,
      ok: page.json_ld_types.length > 0 && page.json_ld_invalid_count === 0,
    },
    {
      label: "平均句长",
      value: `${page.avg_sentence_len} 字`,
      hint: `有效段落 ${page.effective_paragraph_count} 个`,
      ok: page.avg_sentence_len > 0 && page.avg_sentence_len <= 60,
    },
    {
      label: "长段落占比",
      value: formatPercent(page.long_paragraph_ratio),
      hint: "超过 150 字的段落占比",
      ok: page.long_paragraph_ratio < 0.5,
    },
    {
      label: "图片 alt",
      value: page.image_count ? `${page.image_with_alt_count} / ${page.image_count}` : "无图片",
      hint: `覆盖率 ${formatPercent(page.image_alt_ratio)}`,
      ok: page.image_count === 0 || page.image_alt_ratio >= 0.8,
    },
  ];

  return (
    <section className="card" aria-label="内容特征">
      <header className="card-header">
        <h2>内容特征</h2>
        <span className="muted small">解析层提取的内容信号</span>
      </header>
      <div className="table-wrap">
        <table className="data-table feature-table">
          <thead>
            <tr>
              <th scope="col">指标</th>
              <th scope="col">数值</th>
              <th scope="col">说明</th>
            </tr>
          </thead>
          <tbody>
            {metrics.map((metric) => (
              <tr key={metric.label}>
                <td className="feature-label">{metric.label}</td>
                <td className={`feature-value ${metric.ok ? "feature-value-ok" : "feature-value-warn"}`}>
                  {metric.value}
                </td>
                <td className="feature-hint">{metric.hint}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="feature-extra">
        <div>
          <h3>语义覆盖</h3>
          <div className="chips">
            {page.semantic_coverage.length ? (
              page.semantic_coverage.map((item) => (
                <span key={item} className="chip">
                  {item}
                </span>
              ))
            ) : (
              <span className="muted small">未命中“定义 / 原因 / 方法 / 案例 / 趋势”信号</span>
            )}
          </div>
        </div>
        <div>
          <h3>高频词（启发式）</h3>
          <div className="chips">
            {page.keyword_density.length ? (
              page.keyword_density.map((item) => (
                <span key={item.term} className="chip chip-muted">
                  {item.term} × {item.count}
                </span>
              ))
            ) : (
              <span className="muted small">样本不足，未提取到高频词</span>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
