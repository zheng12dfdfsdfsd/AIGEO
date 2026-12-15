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

// AI 平台可见性测量（contracts/openapi.yaml：measurement，1.1.0 新增）
export type MeasurementMode = "local_heuristic" | "external" | "manual";
export type MeasurementStatus = "queued" | "running" | "succeeded" | "partial" | "failed";
export type MeasurementSource = "platform" | "manual";
export type MeasurementCellStatus = "answered" | "partial" | "failed";

export interface PlatformCapability {
  platform: string;
  mode: MeasurementMode;
  configured: boolean;
  model: string | null;
  base_url: string;
  reason: string | null;
}

export interface PlatformCapabilityList {
  items: PlatformCapability[];
}

export interface QuestionInput {
  text: string;
}

export interface CompetitorInput {
  brand: string;
  aliases: string[];
  domains: string[];
}

export interface QuestionSetCreateRequest {
  name: string;
  description?: string;
  target_brand: string;
  target_domain: string;
  aliases?: string[];
  competitors?: CompetitorInput[];
  questions: QuestionInput[];
}

export interface QuestionItem {
  id: string;
  position: number;
  text: string;
}

export interface QuestionSetSummary {
  id: string;
  name: string;
  target_brand: string;
  target_domain: string;
  aliases: string[];
  question_count: number;
  created_at: string;
}

export interface QuestionSetDetail extends QuestionSetSummary {
  description: string | null;
  competitors: CompetitorInput[];
  questions: QuestionItem[];
}

export interface QuestionSetListResponse {
  items: QuestionSetSummary[];
  total: number;
}

export interface MeasurementRunRequest {
  platforms: string[];
  label?: string | null;
}

export interface MeasurementError {
  code: string;
  message: string;
  retryable: boolean;
  http_status: number | null;
}

export interface BrandPosition {
  brand: string;
  first_start: number | null;
  mention_count: number;
  cited: boolean;
  rank: number | null;
}

export interface AnswerAnalysis {
  mentioned: boolean;
  mention_count: number;
  domain_mentioned: boolean;
  cited: boolean;
  citation_rank: number | null;
  citations_to_target: number;
  first_mention_start: number | null;
  first_mention_ratio: number | null;
  answer_word_count: number;
  pwc: number;
  visibility_share: number;
  brand_rank: number | null;
  brands_mentioned: number;
  brand_positions: BrandPosition[];
}

export interface RequestMessage {
  role: string;
  content: string;
}

export interface RequestRecord {
  endpoint: string;
  model: string | null;
  temperature: number;
  max_tokens: number;
  prompt_version: string;
  messages: RequestMessage[];
  conversation_id: string | null;
  citation_source: string | null;
  truncated: boolean | null;
}

export interface MeasurementAnswerItem {
  id: string;
  question_set_id: string;
  snapshot_id: string;
  run_id: string;
  question_id: string | null;
  question: string;
  platform: string;
  source: MeasurementSource;
  model: string | null;
  model_version: string | null;
  answer: string;
  citations: string[];
  http_status: number | null;
  latency_ms: number;
  attempts: number;
  truncated: boolean;
  request: RequestRecord | null;
  raw_response: string | null;
  analysis: AnswerAnalysis | null;
  error: MeasurementError | null;
  captured_at: string;
}

export interface MeasurementAnswerListResponse {
  items: MeasurementAnswerItem[];
  total: number;
}

export interface RunMetrics {
  platform: string;
  answered: number;
  failed: number;
  truncated: number;
  mention_rate: number;
  domain_mention_rate: number;
  citation_rate: number;
  avg_first_mention_ratio: number | null;
  pwc_total: number;
  answer_word_total: number;
  visibility_score: number;
  avg_brand_rank: number | null;
  top1_rate: number;
}

export interface MeasurementRunItem {
  id: string;
  platform: string;
  mode: MeasurementMode;
  model: string | null;
  model_version: string | null;
  status: MeasurementStatus;
  answered: number;
  failed: number;
  truncated: number;
  metrics: RunMetrics | null;
  error: MeasurementError | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface SnapshotSummary {
  id: string;
  question_set_id: string;
  label: string | null;
  source: MeasurementSource;
  status: MeasurementStatus;
  platforms: string[];
  created_at: string;
  finished_at: string | null;
}

export interface SnapshotDetail extends SnapshotSummary {
  runs: MeasurementRunItem[];
}

export interface ManualAnswerInput {
  question_id: string | null;
  question: string | null;
  answer: string;
  citations: string[];
  model: string | null;
  captured_at: string | null;
}

export interface ManualAnswersRequest {
  platform: string;
  label: string | null;
  model: string | null;
  answers: ManualAnswerInput[];
}

export interface ReportCell {
  platform: string;
  status: MeasurementCellStatus;
  mentioned: boolean | null;
  domain_mentioned: boolean | null;
  cited: boolean | null;
  citation_rank: number | null;
  first_mention_ratio: number | null;
  pwc: number | null;
  visibility_share: number | null;
  brand_rank: number | null;
  error_code: string | null;
  truncated: boolean;
}

export interface ReportRow {
  question_id: string;
  question: string;
  cells: Record<string, ReportCell>;
}

export interface MetricDelta {
  baseline: number | null;
  current: number | null;
  delta: number | null;
}

export interface PlatformDelta {
  mention_rate: MetricDelta;
  citation_rate: MetricDelta;
  visibility_score: MetricDelta;
  avg_first_mention_ratio: MetricDelta;
  avg_brand_rank: MetricDelta;
}

export interface QuestionDelta {
  question_id: string;
  question: string;
  platform: string;
  pwc_baseline: number | null;
  pwc_current: number | null;
  delta_pwc: number | null;
  rank_baseline: number | null;
  rank_current: number | null;
}

export interface SnapshotComparison {
  baseline_snapshot_id: string;
  current_snapshot_id: string;
  platforms: Record<string, PlatformDelta>;
  questions: QuestionDelta[];
}

export interface MeasurementReportResponse {
  question_set_id: string;
  current: SnapshotSummary;
  baseline: SnapshotSummary | null;
  platforms: string[];
  rows: ReportRow[];
  aggregates: RunMetrics[];
  comparison: SnapshotComparison | null;
}

// 队列指标（契约 1.6.0：metrics）
export interface QueueMetricsResponse {
  queued: number;
  running: number;
  succeeded: number;
  failed: number;
  total: number;
  retry_count: number;
  batches_active: number;
  oldest_queued_at: string | null;
  generated_at: string;
}

// 定时任务（契约 1.6.0）
export type ScheduleKind = "indexing_recheck" | "measurement_monitor" | "static_generation";
export type ScheduleStatus = "succeeded" | "partial" | "skipped" | "failed";

export interface ScheduleSummary {
  id: string;
  kind: ScheduleKind;
  site_id: string | null;
  site_url: string | null;
  key_pages: string[];
  question_set_id: string | null;
  platforms: string[];
  label: string | null;
  interval_seconds: number;
  enabled: boolean;
  next_run_at: string;
  last_run_at: string | null;
  last_status: ScheduleStatus | null;
  last_error_code: string | null;
  last_error_message: string | null;
  run_count: number;
  failure_count: number;
  created_at: string;
  updated_at: string;
}

export interface ScheduleListResponse {
  items: ScheduleSummary[];
  total: number;
}

export interface ScheduleRunItem {
  id: string;
  schedule_id: string;
  kind: ScheduleKind;
  status: ScheduleStatus;
  snapshot_id: string | null;
  detail: Record<string, unknown>;
  error_code: string | null;
  error_message: string | null;
  started_at: string;
  finished_at: string;
  created_at: string;
}

export interface ScheduleRunListResponse {
  items: ScheduleRunItem[];
  total: number;
}

export interface ScheduleCreateRequest {
  kind: ScheduleKind;
  interval_seconds?: number;
  site_id?: string | null;
  site_url?: string | null;
  key_pages?: string[];
  question_set_id?: string | null;
  platforms?: string[];
  label?: string | null;
  start_immediately?: boolean;
}

export interface ScheduleUpdateRequest {
  interval_seconds?: number;
  enabled?: boolean;
  key_pages?: string[];
  platforms?: string[];
  label?: string | null;
}

// 变化告警（契约 1.4.0）
export type AlertKind =
  | "indexing_status_changed"
  | "audit_score_changed"
  | "visibility_changed";
export type AlertSeverity = "info" | "warning" | "critical";

export interface AlertItem {
  id: string;
  kind: AlertKind;
  severity: AlertSeverity;
  title: string;
  message: string;
  entity_type: string;
  entity_id: string;
  data: Record<string, unknown>;
  created_at: string;
  read_at: string | null;
}

export interface AlertListResponse {
  items: AlertItem[];
  total: number;
  unread: number;
}

export interface AlertReadAllResponse {
  updated: number;
}

// 告警外发渠道（契约 1.6.0：alert-channels / deliveries）
export type AlertChannelKind = "email" | "webhook";
export type AlertEmailTlsMode = "none" | "starttls" | "ssl";
export type AlertTestStatus = "succeeded" | "failed";
export type AlertDeliveryStatus = "pending" | "succeeded" | "failed" | "skipped";

export interface EmailChannelConfig {
  smtp_host: string;
  smtp_port?: number;
  tls_mode?: AlertEmailTlsMode;
  username?: string | null;
  password?: string | null;
  from_address: string;
  to: string[];
}

export interface WebhookChannelConfig {
  url: string;
  headers?: Record<string, string>;
  secret?: string | null;
}

export interface AlertChannelCreateRequest {
  name: string;
  kind: AlertChannelKind;
  enabled?: boolean;
  email?: EmailChannelConfig | null;
  webhook?: WebhookChannelConfig | null;
}

export interface AlertChannelUpdateRequest {
  name?: string;
  enabled?: boolean;
  email?: EmailChannelConfig | null;
  webhook?: WebhookChannelConfig | null;
}

export interface AlertChannelSummary {
  id: string;
  name: string;
  kind: AlertChannelKind;
  enabled: boolean;
  config: Record<string, unknown>;
  secret_configured: boolean;
  secret_fingerprint: string | null;
  last_tested_at: string | null;
  last_test_status: AlertTestStatus | null;
  last_test_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface AlertChannelListResponse {
  items: AlertChannelSummary[];
  total: number;
}

export interface AlertChannelTestResponse {
  channel_id: string;
  status: AlertTestStatus;
  http_status: number | null;
  error_code: string | null;
  error_message: string | null;
  latency_ms: number;
  attempted_at: string;
}

export interface AlertDeliveryItem {
  id: string;
  alert_id: string;
  channel_id: string;
  channel_name: string;
  status: AlertDeliveryStatus;
  attempts: number;
  max_attempts: number;
  http_status: number | null;
  smtp_error: string | null;
  error_code: string | null;
  error_message: string | null;
  next_retry_at: string | null;
  last_attempt_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AlertDeliveryListResponse {
  items: AlertDeliveryItem[];
  total: number;
}

// 站点（契约 1.6.0：sites）
export type SitePageStatus = "pending" | "crawling" | "ok" | "issue" | "failed";
export type SiteCrawlStatus = "queued" | "running" | "succeeded" | "failed";
export type SiteCrawlMode = "shallow" | "full";

export interface SiteSummary {
  id: string;
  name: string;
  domain: string;
  tags: string[];
  default_question_set_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface SitePageItem {
  id: string;
  site_id: string;
  url: string;
  title: string;
  status: SitePageStatus;
  last_score: number | null;
  last_grade: Grade | null;
  last_crawled_at: string | null;
  updated_at: string;
}

export interface SiteDetail extends SiteSummary {
  pages: SitePageItem[];
  page_total: number;
}

export interface SiteListResponse {
  items: SiteSummary[];
  total: number;
}

export interface SiteCreateRequest {
  name: string;
  domain: string;
  tags?: string[];
  default_question_set_id?: string | null;
}

export interface SiteUpdateRequest {
  name?: string | null;
  domain?: string | null;
  tags?: string[] | null;
  default_question_set_id?: string | null;
}


export interface SiteCrawlRequest {
  mode?: SiteCrawlMode;
  max_depth?: number;
  max_urls?: number;
  respect_sitemap?: boolean;
  include_patterns?: string[];
  exclude_patterns?: string[];
  rate_limit_per_host?: number;
}

export interface SiteCrawlSummary {
  id: string;
  site_id: string;
  status: SiteCrawlStatus;
  mode: SiteCrawlMode;
  max_depth: number;
  max_urls: number;
  discovered: number;
  crawled: number;
  skipped: number;
  unchanged: number;
  sitemap_urls: string[];
  skipped_reasons: Record<string, number>;
  rate_limited_until: string | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface SiteOverview {
  site_id: string;
  name: string;
  domain: string;
  page_count: number;
  issue_page_count: number;
  average_score: number | null;
  grade: Grade | null;
  last_crawled_at: string | null;
  updated_at: string;
}

// 静态预生成产物（契约 1.6.0：artifact）
export type ArtifactStatus = "queued" | "generating" | "ready" | "failed";
export type ArtifactFileKind =
  | "llms_txt"
  | "robots_txt"
  | "sitemap_xml"
  | "jsonld"
  | "markdown"
  | "manifest";

export interface StaticArtifactFile {
  path: string;
  kind: ArtifactFileKind;
  sha256: string;
  size: number;
  source_url: string | null;
}

export interface StaticArtifactDiffSummary {
  added: number;
  removed: number;
  changed: number;
  unchanged: number;
}

export interface StaticArtifactSummary {
  id: string;
  site_id: string;
  status: ArtifactStatus;
  version: number;
  file_count: number;
  total_bytes: number;
  source_page_count: number;
  previous_artifact_id: string | null;
  diff_summary: StaticArtifactDiffSummary | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  ready_at: string | null;
  updated_at: string;
}

export interface StaticArtifactDetail extends StaticArtifactSummary {
  manifest: Record<string, unknown>;
  files: StaticArtifactFile[];
}

export interface StaticArtifactListResponse {
  items: StaticArtifactSummary[];
  total: number;
}

export interface StaticGenerateResponse {
  artifact_id: string;
  site_id: string;
  status: ArtifactStatus;
  created_at: string;
}

// 改写与发布（契约 1.6.0：rewrites）
export type RewriteMethod =
  | "cite_sources"
  | "quotation_addition"
  | "statistics_addition"
  | "fluency_optimization"
  | "authoritative_tone"
  | "technical_terms"
  | "easy_to_understand"
  | "unique_words"
  | "keyword_stuffing";

export type RewriteStatus = "draft" | "adopted" | "rejected" | "published";
export type RewriteEngine = "extraction" | "llm";
export type RewriteSourceType = "audit" | "page";
export type RewriteExportFormat = "markdown" | "html" | "patch";
export type RewritePublishMethod = "webhook" | "file_export";
export type RewritePublishStatus = "succeeded" | "failed";

export interface RewriteRuleDelta {
  rule_id: string;
  rule_name: string;
  before: number;
  after: number;
  delta: number;
}

export interface RewriteRescore {
  before_score: number;
  after_score: number;
  delta: number;
  before_grade: Grade;
  after_grade: Grade;
  rules_version: string;
}

export interface RewriteSummary {
  id: string;
  source_type: RewriteSourceType;
  audit_id: string | null;
  page_url: string | null;
  site_id: string | null;
  status: RewriteStatus;
  methods: RewriteMethod[];
  engine: RewriteEngine;
  created_at: string;
  updated_at: string;
}

export interface RewriteDetail extends RewriteSummary {
  original_text: string;
  rewritten_text: string;
  diff: string;
  rule_deltas: RewriteRuleDelta[];
  rescore: RewriteRescore | null;
  note: string | null;
  reviewed_at: string | null;
  published_at: string | null;
  /** engine=llm 时的实际模型名；抽取式为 null。 */
  llm_model: string | null;
  /** engine=llm 时的生成耗时（毫秒）；抽取式为 null。 */
  llm_elapsed_ms: number | null;
}

export interface RewriteListResponse {
  items: RewriteSummary[];
  total: number;
}

export interface RewriteCreateRequest {
  source_type: RewriteSourceType;
  audit_id?: string | null;
  page_url?: string | null;
  site_id?: string | null;
  methods?: RewriteMethod[] | null;
}

export interface RewriteUpdateRequest {
  status: "adopted" | "rejected";
  note?: string;
}

export interface RewriteExportResponse {
  rewrite_id: string;
  format: RewriteExportFormat;
  filename: string;
  content_type: string;
  content: string;
}

export interface RewritePublishRequest {
  method: RewritePublishMethod;
  webhook_url?: string | null;
  file_path?: string | null;
}

export interface RewritePublishResult {
  rewrite_id: string;
  method: RewritePublishMethod;
  status: RewritePublishStatus;
  target: string;
  http_status: number | null;
  artifact_path: string | null;
  error_code: string | null;
  error_message: string | null;
  published_at: string;
}

// 索引提交（契约 1.6.0：indexing submit / submissions）
export type IndexingEngine = "indexnow" | "baidu" | "google";
export type IndexingSubmissionStatus = "queued" | "running" | "succeeded" | "partial" | "failed";
export type IndexingSubmitItemStatus = "submitted" | "skipped" | "failed";

export interface IndexingSubmitRequest {
  urls: string[];
  engine: IndexingEngine;
  site_url?: string | null;
}

export interface IndexingSubmitItem {
  url: string;
  status: IndexingSubmitItemStatus;
  http_status: number | null;
  error_code: string | null;
  error_message: string | null;
}

export interface IndexingSubmitResponse {
  submission_id: string;
  engine: IndexingEngine;
  status: IndexingSubmissionStatus;
  total: number;
  submitted: number;
  failed: number;
  skipped: number;
  items: IndexingSubmitItem[];
  created_at: string;
}

export interface IndexingSubmissionSummary {
  id: string;
  engine: IndexingEngine;
  site_url: string | null;
  status: IndexingSubmissionStatus;
  total: number;
  submitted: number;
  failed: number;
  skipped: number;
  created_at: string;
  finished_at: string | null;
}

export interface IndexingSubmissionListResponse {
  items: IndexingSubmissionSummary[];
  total: number;
}

// 竞品对比（契约 1.6.0：measurement competitors）
export interface CompetitorMetric {
  name: string;
  domain: string;
  mentioned: boolean;
  mention_count: number;
  citation_count: number;
  rank: number | null;
  visibility: number;
}

export interface QuestionCompetitorRow {
  question_id: string;
  question: string;
  target: CompetitorMetric;
  competitors: CompetitorMetric[];
}

export interface CompetitorsResponse {
  question_set_id: string;
  snapshot_id: string | null;
  target_brand: string;
  target_domain: string;
  competitors: string[];
  rows: QuestionCompetitorRow[];
  generated_at: string;
}

// 可见度趋势（契约 1.6.0：measurement trend）
export type MeasurementPlatform =
  | "local"
  | "perplexity"
  | "doubao"
  | "kimi"
  | "openai_compatible"
  | "gemini"
  | "chatgpt";

export interface VisibilityTrendPoint {
  snapshot_id: string;
  captured_at: string;
  platforms: MeasurementPlatform[];
  questions_count: number;
  mention_rate: number;
  citation_rate: number;
  visibility: number;
  avg_rank: number | null;
}

export interface VisibilityTrendResponse {
  question_set_id: string;
  platform_filter: MeasurementPlatform[];
  items: VisibilityTrendPoint[];
  total: number;
}

// 运维：URL 密封密钥轮换（契约 1.6.0：admin）
export interface UrlSealRotateRequest {
  new_key: string;
  dry_run?: boolean;
}

export interface UrlSealRotateError {
  entity_type: "audit" | "scheduled_task";
  entity_id: string;
  error_code: string;
  message: string;
}

export interface UrlSealRotateResponse {
  id: string;
  status: "succeeded" | "failed";
  dry_run: boolean;
  rotated: number;
  failed: number;
  skipped: number;
  errors: UrlSealRotateError[];
  started_at: string;
  finished_at: string | null;
}
