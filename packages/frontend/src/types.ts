// 与 contracts/openapi.yaml 一一对应的前端类型（v1 契约）。
export type AuditStatus = "queued" | "running" | "succeeded" | "failed";
export type AuditStage = "queued" | "crawl" | "parse" | "score" | "done";
export type Grade = "S" | "A" | "B" | "C" | "D";
export type Severity = "critical" | "high" | "medium" | "low" | "info";
export type Dimension = "authority" | "structure" | "data" | "richness" | "readability";
export type AiMode = "local_heuristic" | "external";

export interface ErrorInfo {
  code: string;
  message: string;
}

export interface AuditSummary {
  id: string;
  url: string;
  status: AuditStatus;
  stage: AuditStage;
  score: number | null;
  grade: Grade | null;
  ai_mode: AiMode;
  error: ErrorInfo | null;
  attempts: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface RobotsInfo {
  allowed: boolean;
  status: "allowed" | "disallowed" | "unavailable" | "disabled";
  robots_url: string;
  reason: string;
  crawl_delay: number | null;
}

export interface FetchInfo {
  http_status: number;
  elapsed_ms: number;
  attempts: number;
  bytes: number;
  content_type: string;
  redirect_chain: string[];
  robots: RobotsInfo;
}

export interface HeadingItem {
  level: number;
  text: string;
}

export interface KeywordItem {
  term: string;
  count: number;
  density: number;
}

export interface PageFeatures {
  title: string;
  description: string;
  canonical: string | null;
  lang: string | null;
  word_count: number;
  chinese_chars: number;
  english_words: number;
  paragraph_count: number;
  effective_paragraph_count: number;
  avg_sentence_len: number;
  heading_count: number;
  h1_count: number;
  h2_count: number;
  h3_count: number;
  list_count: number;
  link_count: number;
  external_link_count: number;
  internal_link_count: number;
  image_count: number;
  image_with_alt_count: number;
  table_count: number;
  faq_count: number;
  has_daf: boolean;
  daf_length: number;
  has_statistics: boolean;
  has_citation: boolean;
  stats_markers: string[];
  citation_markers: string[];
  json_ld_types: string[];
  json_ld_block_count: number;
  json_ld_invalid_count: number;
  semantic_coverage: string[];
  keyword_density: KeywordItem[];
  headings: HeadingItem[];
  long_paragraph_ratio: number;
  image_alt_ratio: number;
  percent_mentions: number;
}

export interface RuleBreakdownItem {
  rule_id: string;
  label: string;
  dimension: Dimension;
  dimension_label: string;
  max_points: number;
  earned_points: number;
  passed: boolean;
  evidence: string;
  suggestion: string;
  method_ref: string;
}

export interface IssueItem {
  rule_id: string;
  severity: Severity;
  dimension: Dimension;
  dimension_label: string;
  title: string;
  detail: string;
  suggestion: string;
  method_ref: string;
  points_lost: number;
}

export type MethodStatus = "present" | "partial" | "missing" | "risk" | "neutral";

export interface MethodEvidence {
  rule_id: string;
  kind: string;
  start: number;
  end: number;
  snippet: string;
  note: string;
}

export interface MethodItem {
  method_id: string;
  label: string;
  method_ref: string;
  reported_gain: number[] | null;
  score: number;
  deduction: number;
  status: MethodStatus;
  counts_toward_coverage: boolean;
  suggestion: string;
  evidence: MethodEvidence[];
}

export interface MethodsInfo {
  version: string;
  coverage: number;
  risk_flags: string[];
  methods: MethodItem[];
}

export interface ScoringInfo {
  final_score: number;
  programmatic_score: number;
  ai_score: number | null;
  max_programmatic_score: number;
  grade: Grade;
  grade_label: string;
  rules_version: string;
  scoring_version: string;
  weights: { programmatic: number; ai: number };
  breakdown: RuleBreakdownItem[];
  issues: IssueItem[];
  methods: MethodsInfo;
}

export interface AiInfo {
  provider: string;
  mode: AiMode;
  model: string | null;
  degraded: boolean;
  reason: string | null;
  summary: string | null;
  dimensions: Record<string, number>;
}

export interface TimingInfo {
  crawl: number;
  parse: number;
  score: number;
  total: number;
}

export interface AuditResult {
  url: string;
  final_url: string;
  fetched_at: string;
  fetch: FetchInfo;
  page: PageFeatures;
  scoring: ScoringInfo;
  ai: AiInfo;
  timings_ms: TimingInfo;
}

export interface AuditEventItem {
  stage: string;
  status: AuditStatus;
  message: string | null;
  created_at: string;
}

export interface AuditDetail extends AuditSummary {
  result: AuditResult | null;
  events: AuditEventItem[];
}

export interface AuditListResponse {
  items: AuditSummary[];
  total: number;
}

export interface AiCapability {
  provider: string;
  mode: AiMode;
  configured: boolean;
}

export interface CapabilitiesResponse {
  version: string;
  api_version: string;
  rules_version: string;
  ai: AiCapability;
  crawler: Record<string, string | number | boolean>;
}

// 批量诊断（contracts/openapi.yaml：batches）
export type BatchStatus = "queued" | "running" | "succeeded" | "failed" | "partial";

export interface BatchCreateRequest {
  urls: string[];
  max_concurrency?: number;
}

export interface BatchSummary {
  id: string;
  status: BatchStatus;
  total: number;
  queued: number;
  running: number;
  succeeded: number;
  failed: number;
  completed: number;
  max_concurrency: number;
  created_at: string;
  finished_at: string | null;
}

export interface BatchRejectedItem {
  url: string;
  code: string;
  message: string;
}

export interface BatchCreateResponse extends BatchSummary {
  rejected: BatchRejectedItem[];
}

export interface BatchDetail extends BatchSummary {
  items: AuditSummary[];
}
