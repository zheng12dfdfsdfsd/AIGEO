# AIGEO 平台架构设计

> 状态：v2.0.1 全栈可用（v2.0.0 三块新能力 + 验收修复 D1–D6）+ 1.7.0 契约冻结（引用闭环，只做契约/模型/迁移/占位）
> 契约版本：API `v1` / OpenAPI `1.7.0`（向后兼容扩展）/ 规则 `1.0.0` / 算法 `1.1.0`
> 方法论唯一来源：仓库根目录 `README.md`
> 本文档由架构师维护；接口契约以 `contracts/openapi.yaml` 为准，二者冲突时以契约为准。

---

## 1. 目标与范围

### 1.1 平台最终能力

按 README 的方法论，平台最终要完成四件事：

1. **诊断**：检测站点在各 AI 平台（ChatGPT、Perplexity、Gemini、豆包等）上的可见性与引用情况；
2. **优化**：基于诊断结果生成优化方案，并能应用改写（对应 README §2 的 9 种方法与 §5.6 的 5 步 Pipeline）；
3. **收录**：管理 `robots.txt`、`sitemap.xml`、`llms.txt`，校验 JSON-LD 与索引状态（README §4 Layer 1）；
4. **监测**：按问题集持续监测排名与引用趋势（README §1 PWC 指标、§5.7 竞品态势）。

### 1.2 本阶段（v1 骨架）范围

- 单仓多包骨架：后端 API、异步 Worker、数据库初始化、前端入口、Docker Compose、健康检查、CI；
- **一条最小垂直链路**：输入 URL → 抓取 → 解析 → README §5.3 程序化规则评分 → 返回可展示诊断结果；
- AI 调用做成可插拔适配器；**没有 API Key 时降级为本地规则，全链路仍可跑通**；
- 冻结 v1 接口契约，前后端与算法可并行开发。

### 1.3 集成阶段已补范围（v1.1）

- 批量诊断（`/batches`，逐条校验并返回 rejected）、失败重试、任务租约、队列指标、可选鉴权与入站限流；
- Alembic 迁移；
- 品牌可见性测量：问题集、平台运行、快照、报告矩阵、人工粘贴回答，以及前端问题集/矩阵/对比页面；
- 网页版会话适配器 `doubao_web` / `qwen_web`（SSE、串行限速、熔断、签名环境变量注入，标记 experimental）；
- 收录文件生成与校验（llms.txt / sitemap.xml / robots.txt）；
- 九种方法覆盖度诊断、PWC 引用加权、规则式改写管线与评测集；
- 多平台适配器（Perplexity / 豆包 / Kimi / OpenAI 兼容）与无 Key 降级；
- 定时任务闭环：收录定时复检、问题集定时监测（无 Key 记为 skipped）、变化告警与已读；
- 收录复检历史、JSON-LD 生成、sitemap 同源抓取；
- 前端报告、趋势、收录（含复检历史与详情）、批量、定时任务、告警、控制台监测卡，以及测量页面。

### 1.4 仍未做

- 真实平台调用需要 Key，默认只跑本地规则；
- 账号体系（单租户、可选 API Token 鉴权）；
- 静态产物的托管与 CDN 回源（产物生成与下载已可用，托管层未做）；
- 多 Worker 下的分布式限速与分布式调度。

### 1.5 v1.6 → v1.8 已落范围（契约 + 数据模型 + 业务实现 + 联调收口）

按「契约先行、再补实现、最后联调收口」三阶段推进平台完整化：

- v1.6（契约 1.5.0 / 迁移 0008）：只写契约、Pydantic 模型、表结构与迁移，不写业务路由；
- v1.7（契约 1.5.1 / 迁移 0009）：后端补全全部路由与后台任务，前端接入全部页面，E2E 与 CI 覆盖，`main` 成为完整可运行系统；
- v1.8（契约 1.5.2 / 迁移仍为 0009）：前后端联调收口——爬取任务可查询、CORS 放行写方法与自定义头、脱敏标记在展示出口还原、竞品提及去重、站点与改写补创建入口，E2E 补齐真实断言且不再允许 skip。

| 能力 | 端点 | 表 | 实现要点 |
|---|---|---|---|
| 站点 | `/sites` 全套（含 `DELETE`）、`/sites/{id}/crawl`、`/sites/{id}/crawls/{crawlId}`、`/sites/{id}/overview` | `sites` / `site_pages` / `site_crawls` | 域名唯一；多页爬取同源、限深限量、遵守 robots，后台任务 + 唯一活跃索引防并发；`202 Location` 指向可轮询的爬取任务；概览给聚合分、问题页面数与真实最近更新时间 |
| 改写与发布 | `/rewrites`、`/rewrites/{id}`、`/export`、`/publish` | `rewrites` / `rewrite_publications` | 九种方法可选；返回 diff、逐规则 Δ 与复评分；有 Key 走 LLM 生成（`engine=llm`），无 Key / 超时 / 上游失败 / 输出越界一律回落抽取式（`engine=extraction`）；发布支持 webhook 与文件导出，逐次落发布记录 |
| 索引提交 | `/indexing/submit`、`/indexing/submissions` | `indexing_submissions` | IndexNow / 百度 / Google 三种引擎；逐条结果与错误；未配置凭据返回 `INDEXING_ENGINE_NOT_CONFIGURED`，不产生提交记录 |
| 竞品对比 | `/measurement/question-sets/{id}/competitors` | 复用 `question_sets` / `measurement_*` | 目标与竞品在同一问题上的提及、引用、排名对比，取自已有快照，不额外调用平台；提及按长串优先、不重叠计数（§9.4） |
| 密钥轮换 | `/admin/url-seal/rotate` | `url_seal_rotations` | 新旧密钥指纹、影响/失败/跳过条数、逐条错误；不存密钥与明文；唯一活跃索引保证同一时刻只有一次轮换；轮换级异常只标整条失败，不伪造不存在的错误实体 |

端点、字段与错误码以 `contracts/openapi.yaml` 1.6.0 为准（54 个路径 / 176 个 schema）。

### 1.6 v2.0 落地范围（契约 1.6.0 / 迁移 0010）

1.6.0 契约先于 v1.9 冻结，v2.0 把对应能力全部落地：路由、Worker/后台任务、前端入口与 E2E 断言一起交付。
`app/api/routes/contract_placeholders.py` 已删除，应用内不再有任何 501 占位——任何一个 1.6.0 operation 被调用都必须给出真实业务结果或结构化错误。

| 能力 | 端点 | 实现落点 | 数据模型 | 失败与降级 |
|---|---|---|---|---|
| 整站递归爬取 | `POST /sites/{id}/crawl`、`GET /sites/{id}/crawls/{crawlId}` | `app/sites/crawler.py`（发现 + 抓取循环）、`app/sites/service.py`（任务与游标）、Worker `site_crawl` handler | `site_crawls` 增加 `mode`/规则参数/`cursor`/`sitemap_urls`/`skipped_reasons`/`unchanged`/`rate_limited_until`；`site_pages` 增加 `depth`/`lastmod`/`etag`/`http_last_modified`/`content_sha256`/`http_status` | 单页失败只记 `skipped_reasons.http_error` 或页面 `failed`，不中断整站；robots 禁止不入队；超上限/跨域/重复分别计入 `limit`/`offsite`/`duplicate`；Worker 崩溃后按 `site_crawl_stale_seconds` 回收任务 |
| 告警外发 | `/alert-channels`（创建/列表/更新/删除）、`/alert-channels/{id}/test`、`/alerts/{id}/deliveries` | `app/alerts/delivery.py`（邮件/Webhook 投递）、`delivery_service.py`（渠道、投递记录、去重与重试）、`app/alerts/router.py` | `alert_channels`（JSON 配置 + Fernet 密封凭据 + 指纹）、`alert_deliveries`（尝试次数、HTTP/SMTP 错误、`next_retry_at`、`dedup_key`） | 无凭据时不发送、只提示；目标命中私网/回环且不在白名单返回 422 `DELIVERY_TARGET_BLOCKED`；失败指数退避（默认 3 次）；同一告警同一渠道 5 分钟去重记 `skipped`，不静默丢弃 |
| 静态预生成 | `POST /sites/{id}/static-generate`（202）、`GET /sites/{id}/artifacts`、`GET /artifacts/{id}`、`GET /artifacts/{id}/download`（zip） | `app/artifacts/service.py`（渲染、落盘、版本、差异摘要）、`archive.py`（zip 与 sha256 校验）、定时任务 `static_generation` handler | `static_artifacts`（版本、manifest、文件清单、差异摘要、上一版本指针，`uq_static_artifacts_site_version`） | 无已抓取页面或已有生成中任务返回 409 `STATIC_GENERATION_FAILED`；未就绪下载返回 409 `ARTIFACT_NOT_READY`；单页实时抓取失败回退到抓取元数据生成 Markdown/JSON-LD，产物仍可出包 |

派生能力（无新表）：

- 可见度趋势 `GET /measurement/question-sets/{id}/trend`：由既有快照派生时间序列，返回 `mention_rate`/`citation_rate`/`visibility`/`avg_rank`/`questions_count`，口径与 §9 一致，不额外调用平台；
- 收录打包 `GET /indexing/artifacts/download`：一次返回 llms.txt / sitemap.xml / robots.txt 的 zip 与 manifest（含 sha256）；
- 平台与改写补充：`MeasurementPlatform` 增加 `gemini`/`chatgpt` 专用适配器（无 Key 时仍按未配置处理），`RewriteDetail` 补 `llm_model`/`llm_elapsed_ms` 便于观测 LLM 改写。

#### 1.6.1 部署前置

1. **必须配置 `GEO_URL_SEAL_KEY`**：`docker-compose.yml` 用 `${GEO_URL_SEAL_KEY:?...}` 强制注入，缺失时 `docker compose up` 直接失败；非 `local`/`test`/`development` 环境下 `Settings` 校验同样直接启动失败（见 §12）。API 与 Worker 必须使用同一密钥，否则已落库的可执行地址无法解密。
2. **持久化目录**：`published_data`（改写发布导出）与 `artifacts_data`（静态产物包）必须挂载持久卷；容器重建后产物 zip 仍可从 `/artifacts/{id}/download` 取回。
3. **数据库**：PostgreSQL 由 `db` 服务提供，`migrate` 一次性任务先升到 `0010`，`api` 健康检查通过后 `web` 才启动；SQLite 仅用于本地与 E2E。
4. **无外部依赖**：不依赖任何付费 SaaS；不配置任何 AI/平台 Key 时，诊断、改写、测量、告警全部走本地规则或明确降级，链路仍可跑通并出报告。

#### 1.6.2 环境变量（v2.0 新增或调整）

| 变量 | 默认值 | 作用 |
|---|---|---|
| `GEO_URL_SEAL_KEY` | 空（非本地环境必填） | 可执行地址与渠道凭据的加密密钥，API/Worker 必须一致 |
| `ARTIFACTS_DIR` | `./data/artifacts` | 静态产物包落盘根目录（按 `站点/版本` 分目录），取代已删除的 `STATIC_ARTIFACTS_DIR` |
| `PUBLISH_ALLOWED_DIR` | `./data/published` | 改写发布文件导出的唯一允许目录 |
| `SITE_CRAWL_CURSOR_PERSIST_EVERY` | `20` | 递归爬取每处理多少个 URL 落一次断点游标（1–1000） |
| `ALERT_DELIVERY_TARGET_ALLOWLIST` | 空 | 外发目标白名单（逗号分隔主机名/IP），默认拦截私网与回环 |
| `ALERT_DELIVERY_TIMEOUT_SECONDS` / `_MAX_ATTEMPTS` / `_RETRY_BASE_SECONDS` / `_RETRY_MAX_SECONDS` | `10` / `3` / `2` / `60` | 单次投递超时与指数退避重试 |
| `ALERT_DELIVERY_DEDUP_SECONDS` / `_CLAIM_SECONDS` | `300` / `60` | 同告警同渠道去重窗口、投递认领租约 |
| `ALERT_SIGNATURE_TOLERANCE_SECONDS` | `300` | Webhook 签名时间窗（防重放） |
| `GEO_GEMINI_API_KEY` / `GEO_GEMINI_BASE_URL` / `GEO_GEMINI_MODEL` | 空 / 官方地址 / `gemini-2.5-flash` | Gemini 测量适配器；模型仅为示例默认值，可按账号可用型号覆盖；缺 Key 时标记未配置 |
| `GEO_CHATGPT_API_KEY` / `GEO_CHATGPT_BASE_URL` / `GEO_CHATGPT_MODEL` | 空 / 官方地址 / `gpt-4.1-mini` | ChatGPT 测量适配器；模型仅为示例默认值，可按账号可用型号覆盖；缺 Key 时标记未配置 |

#### 1.6.3 迁移 0010

`20261215_0010_platform_v2`：新建 `alert_channels`（`uq_alert_channels_name`）、`alert_deliveries`（`uq_alert_deliveries_dedup`）、`static_artifacts`（`uq_static_artifacts_site_version`），并扩展 `site_crawls`（10 列）与 `site_pages`（6 列）。迁移链：`0001 → 0002 → 0003 → 0004 → 0005 → 0006 → 0007 → 0008 → 0009 → 0010`。

已实测的证据：

| 场景 | 结果 |
|---|---|
| 空库 `upgrade_to_head` | 版本 `20261215_0010`，3 张新表、16 个新列、3 个唯一约束与爬取状态索引全部就位 |
| 连续执行 3 次 `upgrade_to_head` | 版本不变、无重复建表，幂等 |
| `0009` 旧库升级 | 增量落地同一批表/列/约束，既有数据不动 |
| 回滚 `0010 → 0009` | 3 张新表与 16 个新列全部撤销 |
| 回滚后再次升级 | 回到 `0010`，往返可重复 |

#### 1.6.4 能力矩阵现状（v2.0.0）

| 能力 | 后端 | 前端 | E2E | 说明 |
|---|---|---|---|---|
| 单 URL 诊断（含 AI 降级） | 已实现 | 已实现 | 已覆盖 | 无 Key 走本地规则，`ai.degraded` 可见 |
| 批量诊断与失败重试 | 已实现 | 已实现 | 已覆盖 | 逐条 rejected，任务租约防并发 |
| 趋势分析（诊断聚合） | 已实现 | 已实现 | 已覆盖 | 同站点两次诊断的分数/问题数变化 |
| 收录生成 / 校验 / 复检历史 | 已实现 | 已实现 | 已覆盖 | 三类文件 + JSON-LD |
| 收录打包下载 | 已实现 | 已实现 | 已覆盖 | zip + manifest sha256 |
| 索引提交（IndexNow/百度/Google） | 已实现 | 已实现 | 已覆盖 | 无凭据 409，不落空记录 |
| 改写（抽取式 / LLM 回落）与发布 | 已实现 | 已实现 | 已覆盖 | 无 Key `engine=extraction` |
| 问题集 / 快照 / 矩阵 / 人工粘贴 / 竞品 | 已实现 | 已实现 | 已覆盖 | 六视图 + 竞品对比 |
| 可见度趋势（快照派生） | 已实现 | 已实现 | 已覆盖 | 指标与快照逐点对齐接口 |
| 站点管理 / 浅层抓取 / 概览 | 已实现 | 已实现 | 已覆盖 | 重复抓取 409 |
| 整站递归爬取（sitemap/增量/断点） | 已实现 | 已实现 | 已覆盖 | 配置项、跳过原因、未变更数可断言 |
| 静态预生成与 zip 下载 | 已实现 | 已实现 | 已覆盖 | 版本、差异摘要、sha256 校验 |
| 告警规则与已读 | 已实现 | 已实现 | 已覆盖 | 分数/收录/可见性变化 |
| 告警外发（邮件 / Webhook） | 已实现 | 已实现 | 已覆盖 | 真实投递 + 签名校验 |
| 定时任务（复检 / 监测 / 静态再生成） | 已实现 | 已实现 | 已覆盖 | 三项 kind 全可用 |
| 运维队列指标与密钥轮换 | 已实现 | 已实现 | 已覆盖 | 指标与 `/metrics/queue` 对齐 |
| 501 占位 | 已删除 | — | — | 扫描结果 0 处残留 |

### 1.7 1.7.0 契约冻结：引用闭环（feat/citation-loop）

背景：v2.0.1 之前的优化是「排版级优化 + 只验证收录文件可访问」，没有任何一处能证明页面会被 AI 平台
**收录**与**引用**。1.7.0 先把判定口径与数据结构冻结成契约，再按契约实现，避免又做出「看起来很完整、
但没有一条硬链路」的版本。

本版本**只做**：契约（`contracts/openapi.yaml` 1.7.0）、Pydantic 模型、ORM 模型、迁移 `0011`、
501 占位路由、契约守卫与本文档。**不做**任何业务实现、不改前端、不改既有 54 个路径的字段与语义。

| 链路 | 端点 | 状态 |
|---|---|---|
| 答案页（核心） | `POST/GET /sites/{siteId}/answer-pages`、`GET/PATCH /answer-pages/{answerPageId}`、`POST /answer-pages/{answerPageId}/publish` | 契约冻结，501 占位 |
| AI 爬虫可达性 | `POST/GET /sites/{siteId}/crawler-accessibility` | 契约冻结，501 占位 |
| 索引状态（不是提交回执） | `POST/GET /indexing/status-queries`、`GET /indexing/status-engines` | 契约冻结，501 占位 |
| 引用归因与前后对照 | `GET /measurement/snapshots/{snapshotId}/citations`、`GET /measurement/question-sets/{questionSetId}/citation-sources`、`GET /measurement/question-sets/{questionSetId}/answer-page-impact` | 契约冻结，501 占位 |

判定口径（被收录、被引用、归因规则、`not_significant` 门槛）见 §20；占位路由在
`packages/backend/app/api/routes/contract_placeholders.py`，operation 集合守卫要求
`app.openapi()` 与契约完全相等，任何一个漏注册都会让 `test_contract.py` 失败。

---

## 2. 方法论映射：README → 模块

所有实现口径都从这里来，禁止另起一套评分体系。

| README 位置 | 方法 / 规则 | 落地模块 | 本阶段 |
|---|---|---|---|
| §1 | Visibility / PWC（位置加权词数） | `app/geo/pwc.py`（答案引用抽取与位置加权） | 已实现（指标） |
| §2 | 9 种方法及增益（Cite/Quotation/Statistics…） | `app/geo/methods.py` 覆盖度诊断 + `app/geo/rules.py` 建议文案 | 已实现 |
| §3 | AutoGEO 六步 Pipeline | `app/geo/optimize.py` 规则式改写管线 + `app/rewrites`（LLM 生成与回落） | 已实现 |
| §4 Layer 1 | robots.txt / llms.txt / JSON-LD | 抓取 robots 检查；JSON-LD 诊断；`app/indexing` 生成、校验与索引提交 | 已实现 |
| §4 Layer 2 | 内容评分维度、DAF、FAQ、结构化 Prompt | `crawler/parser.py` + `geo/features.py` + `geo/rules.py` | 已实现 |
| §4 Layer 3 | 静态预生成 + Cache | 后续交付层 | 未做 |
| §5.2 | `ContentFeatures` 15+ 维度特征 | `app/geo/features.py` | 已实现 |
| §5.3 | `calcContentScore`：基准 40 + 加分，上限 100 | `app/geo/rules.py`（逐条 1:1） | 已实现 |
| §5.4 | AI 四维评分（权威/结构/语义/引用） | `app/platforms/openai_compatible.py` 等适配器 Prompt | 已实现（可选） |
| §5.5 | `Final = Prog×40% + AI×60%`，等级 S-D | `combine_scores` + `grade_for` | 已实现 |
| §5.6 | 热点→品牌→生成→质检→发布 | `app/geo/optimize.py` + `app/rewrites` + `eval/` 评测集 | 已实现（LLM 可选） |
| §5.7 | 竞品可见度、指数衰减 | `app/measurement/competitors.py` + `app/geo/pwc.py`（长串优先、不重叠计数）；指数衰减未做 | 部分 |
| §6 | 开源工具能力对照 | 不引入其代码，仅作能力清单参考 | — |

**评分口径的硬约束**：`programmatic_score` 完全按 §5.3 计算；JSON-LD、canonical、H1 数量、alt 覆盖率等只作为诊断问题（不加减分），避免出现第二套总分。

---

## 3. 系统分层

```
┌─────────────────────────────────────────────────────────────┐
│ 展示层  React 19 + Vite + TypeScript（packages/frontend）     │
│  URL 输入 / 进度轮询 / 评分卡 / 规则明细 / 问题清单 / 历史     │
└───────────────────────────┬─────────────────────────────────┘
                            │ HTTP JSON（contracts/openapi.yaml v1）
┌───────────────────────────▼─────────────────────────────────┐
│ 接入层  FastAPI（app/api）                                   │
│  CORS / 统一错误信封 / 参数校验 / 健康检查 / 能力发现          │
└───────────────────────────┬─────────────────────────────────┘
                            │ 创建任务、读取结果（SQLAlchemy）
┌───────────────────────────▼─────────────────────────────────┐
│ 编排层  app/core + app/worker                                │
│  AuditPipeline：抓取→解析→评分→落库；DB 队列抢占；失败重排     │
└───────────────┬──────────────────────────┬──────────────────┘
                │                          │
┌───────────────▼──────────────┐  ┌────────▼──────────────────┐
│ 能力层（可替换）              │  │ 平台适配层（可插拔）        │
│ crawler：取页/robots/限速     │  │ local（默认，无外部请求）   │
│ parser：HTML→PageContent      │  │ perplexity/doubao/kimi/    │
│ geo：特征→规则→评分/方法诊断  │  │ openai_compatible（可选）   │
│ indexing：收录文件生成/校验   │  │ 失败自动降级 local           │
└───────────────┬──────────────┘  └────────┬──────────────────┘
                │                          │
┌───────────────▼──────────────────────────▼──────────────────┐
│ 基础设施  PostgreSQL 16（生产）/ SQLite（本地）、httpx、日志   │
└─────────────────────────────────────────────────────────────┘
```

层间规则：

- 展示层只依赖 HTTP 契约，不感知数据库与抓取细节；
- 接入层只做校验、序列化、错误映射，不写业务分支；
- 编排层是唯一允许同时接触「抓取 + 评分 + 数据库」的地方；
- `geo` 是纯函数包：不访问网络、不访问数据库、不读环境变量，方便算法同学单测；
- `platforms` 只实现聊天/评分能力，不允许直接改数据库或抓取；配置来自 `GEO_PLATFORM` 与对应 Key/Model 环境变量。

---

## 4. 技术选型与理由

| 维度 | 选择 | 理由 | 否决的备选 |
|---|---|---|---|
| 后端语言/框架 | Python 3.11+ / FastAPI | 后续 LLM、文本分析、统计生态最完整；Pydantic 天然产出契约模型；异步适合抓取 | Go（README 示例语言）：算法/LLM 生态弱，迭代慢；Node：文本与数据处理不如 Python |
| 数据库 | PostgreSQL 16；本地 SQLite | 生产可靠、JSON 字段友好；SQLite 让本地零依赖启动 | MySQL（JSON 与索引不如 PG）；MongoDB（结构化查询与事务弱） |
| ORM | SQLAlchemy 2.0（同步） | 成熟、可移植 SQLite/PG；骨架阶段避免 async ORM 复杂度 | 原生 SQL（可维护性差）；Prisma（Python 生态弱） |
| 异步任务 | 数据库队列 + 独立 Worker 进程 | 少一个 Redis/Celery 组件，少一个故障点；当前量级足够，状态可查 | Celery/RQ：引入 Redis，运维成本高；FastAPI BackgroundTasks：进程重启丢任务 |
| HTTP 抓取 | httpx（异步）+ BeautifulSoup | 超时/重试/流式读取可控；html.parser 无需编译扩展 | Scrapy：框架重、与单页诊断不匹配；requests：同步阻塞 |
| robots 解析 | protego | 正确实现 RFC 9309 最长匹配；Python 标准库 `robotparser` 对 `Allow: /` + `Disallow: /blocked` 会误判为允许 | 标准库（有正确性缺陷）；自研（易错） |
| 前端 | React 19 + Vite + TypeScript，原生 CSS | 启动快、类型可手写镜像契约、无 UI 框架锁定 | Next.js：本阶段无 SSR 需求；Vue：团队无存量优势 |
| 容器 | Docker Compose | 一条命令起全栈，贴合交付要求 | K8s：当前阶段过重 |
| CI | GitHub Actions | 与仓库托管一致，零额外成本 | 自建 Jenkins：无必要 |
| 付费 SaaS | 无 | 硬性约束；AI 为可选增强，不是必要组件 | — |

---

## 5. 单仓多包结构与边界

```
AIGEO/
├── README.md                     # 方法论来源，禁止修改
├── ARCHITECTURE.md               # 本文档（架构师）
├── contracts/openapi.yaml        # 冻结的 v1 接口契约（架构师）
├── docker-compose.yml            # 一键起全栈（架构师）
├── Makefile / .env.example       # 本地命令与配置模板
├── scripts/dev.sh                # 本地三进程启动
├── scripts/validate_contract.py  # 契约校验（CI 共用）
├── .github/workflows/ci.yml      # 后端 / 前端 / 契约 / E2E 四 job
├── e2e/                          # Playwright 端到端（测试同学）
│   ├── support/stack.mjs         # 一条命令起临时 SQLite + API + Worker + Vite + 样本站 + 告警接收端
│   ├── fixtures/site/            # 静态样本站（robots/sitemap/llms.txt/页面）
│   └── tests/                    # 十七个 spec：控制台/批量/趋势/收录/调度/告警/测量/响应式/站点/改写/索引提交/竞品/产物/告警渠道/可见度趋势/失败重试/运维
├── packages/backend/             # 后端包（后端同学）
│   ├── app/api/                  # HTTP 路由、错误映射、健康检查
│   ├── app/schemas/              # Pydantic 契约模型
│   ├── app/core/                 # 用例编排：pipeline / queue / 序列化 / URL
│   ├── app/crawler/              # 抓取、robots、限速、解析
│   ├── app/geo/                  # 算法包：text / features / rules / methods / pwc / optimize（算法同学）
│   ├── app/platforms/            # 多平台适配器（含 gemini/chatgpt）与评分降级（算法/后端共管）
│   ├── app/indexing/             # 收录文件生成/校验、JSON-LD、索引提交引擎、打包下载
│   ├── app/sites/                # 站点模型、浅层与整站递归爬取、聚合
│   ├── app/rewrites/             # 改写生成（抽取式/LLM 回落）、导出与发布
│   ├── app/artifacts/            # 静态产物包：生成、版本、差异、sha256 校验与 zip
│   ├── app/alerts/               # 变化告警规则、渠道管理、投递（邮件/Webhook）与重试
│   ├── app/measurement/          # 问题集、快照、趋势、报告矩阵与竞品
│   ├── app/admin/                # URL 密封密钥轮换
│   ├── app/worker/               # 队列消费进程（诊断/爬取/发布/告警投递/调度）
│   ├── app/db/ + alembic/        # 模型与迁移
│   ├── eval/                     # 21 条改写评测集与报告
│   └── tests/                    # 单测 + 集成 + 契约一致性（测试同学）
├── packages/frontend/            # 前端包（前端同学）
│   ├── src/api/ / types.ts       # 契约客户端与类型
│   ├── src/pages/                # 控制台/报告/趋势/收录/批量
│   ├── src/components/           # 展示组件
│   └── src/App.tsx / styles.css  # 页面编排与样式
└── infra（当前仅有 nginx 配置于 frontend）
```

命名规范：

- Python 文件/变量 `snake_case`，类 `PascalCase`；TypeScript 组件 `PascalCase`，其余 `camelCase`；
- **HTTP JSON 与数据库字段统一 `snake_case`**，前端类型保持同名字段，避免映射层；
- 表名复数（`audits`、`audit_events`、`worker_heartbeats`、`batch_jobs`）；
- 错误码大写下划线（`ROBOTS_DISALLOWED`），规则 ID 小写下划线（`word_count`）；
- 时间一律 UTC，序列化为 RFC 3339。

所有权：

| 包/目录 | 负责人 | 变更约束 |
|---|---|---|
| `contracts/`、`ARCHITECTURE.md`、compose、CI | 架构师 | 破坏性变更需评审并升版本 |
| `app/api`、`core`、`crawler`、`db`、`worker`、`indexing`、`sites`、`rewrites`、`artifacts`、`alerts`、`measurement`、`admin` | 后端 | 不得改契约字段语义 |
| `app/geo`、`app/platforms` | 算法 | 纯函数/适配器；输出必须满足 `ScoringInfo` 契约 |
| `packages/frontend` | 前端 | 只消费契约，不改后端 |
| `tests/`、`e2e/` | 测试 | 以契约与 README 规则为断言依据 |

---

## 6. 数据流

### 6.1 已实现：单 URL 诊断垂直链路

```
用户               前端                 API                     Worker                 外部站点
 │  输入 URL         │                    │                       │                       │
 ├──────────────────▶│ POST /audits       │                       │                       │
 │                   ├───────────────────▶│ 校验 URL、写入 audits  │                       │
 │                   │◀── 202 queued ─────┤ (stage=queued)        │                       │
 │                   │                    │                       │                       │
 │                   │ GET /audits/{id}   │                       │ 轮询 claim_next       │
 │                   │  (每 1s 轮询)       │◀──────────────────────┤ status: queued→running│
 │                   │                    │                       ├── robots.txt ────────▶│
 │                   │                    │                       │◀── allow/deny ────────┤
 │                   │                    │                       ├── GET 页面 ──────────▶│
 │                   │                    │                       │◀── HTML ──────────────┤
 │                   │                    │                       │ parse → features      │
 │                   │                    │                       │ rules → score/issues  │
 │                   │                    │                       │ AI(可选) → 融合        │
 │                   │                    │◀── 保存 result JSON ───┤ status=succeeded      │
 │                   │◀── 200 完整结果 ────┤                       │                       │
 │◀── 渲染报告 ───────┤                    │                       │                       │
```

阶段与计时：`crawl`（含 robots 与重试）→ `parse` → `score`（含 AI 调用）→ `done`；`timings_ms` 分别记录抓取、解析、评分、总耗时。

### 6.2 已实现：多平台诊断与优化闭环（v1.7）

```
问题集 ──▶ 平台适配器并行提问（ChatGPT / Perplexity / Gemini / 豆包…）
              │  返回答案 + 引用列表
              ▼
        引用抽取与 PWC 计算（README §1）──▶ visibility 快照入库
              │
              ▼
        诊断报告（本站 vs 竞品）──▶ 优化建议（9 种方法）──▶ 改写草稿
              │                                            │
              ▼                                            ▼
        收录检查（robots/sitemap/llms.txt/JSON-LD）      人工审核 ──▶ 发布
              │
              ▼
        排名监测与趋势告警（问题集 × 平台 × 时间）
```

关键设计：平台适配器与 AI 评分适配器共用「可插拔 + 无 Key 降级」原则；每个平台实现 `search(question)`，失败不影响其他平台。
上图中的诊断、引用抽取与 PWC、竞品对比、优化建议、改写草稿、人工审核、发布、收录检查、排名监测与告警均已落地；
站点级多页爬取（`/sites/{id}/crawl`）负责把单页诊断扩展为整站清单，索引提交（`/indexing/submit`）负责把收录文件推给搜索引擎。

### 6.3 已实现：整站递归爬取（v2.0）

```
POST /sites/{id}/crawl {mode: full, respect_sitemap: true, ...}
        │
        ▼
robots.txt ──▶ Sitemap: 列表 ──▶ sitemapindex 递归展开（限深、同源、去重）
        │                                      │
        └──────────────┬───────────────────────┘
                       ▼
              待抓队列（按链接深度优先）
                       │  逐 URL：同源校验 → robots 判定 → 包含/排除规则 → 限速
                       ▼
              条件请求（If-None-Match / If-Modified-Since）
                 │ 304 或内容 sha256 未变 → unchanged++，跳过写入
                 ▼
              抓取 + 解析 → site_pages upsert（depth/lastmod/etag/content_sha256）
                       │
                       ▼
              每处理 N 个 URL 更新 cursor（frontier + 已访问集合游标）
                 │
                 ▼
              Worker 重启 → 读取 cursor 继续，不重爬已完成页面
```

语义要点：

- **顺序**：robots 的 `Sitemap` → sitemapindex 递归（深度上限保护）→ 页面链接 BFS；sitemap 的 `lastmod` 记到 `site_pages.lastmod`，仅作为优先级与展示，不当作内容变更依据；
- **过滤**：同源与协议白名单、URL 规范化去重、逐 URL 判 robots、`include_patterns`/`exclude_patterns` 命中规则优先于入队；
- **跳过分桶**：`skipped_reasons` 固定键 `robots` / `non_html` / `limit` / `duplicate` / `offsite` / `http_error`，与 `skipped` 总数一致；
- **增量**：`ETag` / `Last-Modified` 条件请求与 `content_sha256` 二次比对，未变更页面只更新 `last_crawled_at` 并计入 `unchanged`；
- **断点续爬**：`cursor` 只存游标与剩余 frontier 摘要，不存页面正文；续爬以 `site_pages` 已抓取状态为准，已完成的页面不会重复抓取；
- **限速**：`rate_limit_per_host` 控制单主机并发与间隔，触发上限时写 `rate_limited_until`，前端据此展示“等待限速解除”；
- **增量边界（已知）**：命中条件请求（304 或 sha256 未变）的页面只更新 `last_crawled_at` 并计入 `unchanged`，不会再次解析其外链，因此「只被未变更页面链接到的新页面」要等该页内容变化或下一次全量抓取才会被发现；sitemap 是增量抓取的主要发现来源。

---

## 7. 接口契约（v1，冻结）

### 7.1 契约位置与版本策略

- 唯一权威文件：`contracts/openapi.yaml`（OpenAPI 3.1，当前 `1.6.0`，54 个路径 / 176 个 schema）；
- 运行时模型：`app/schemas/audit.py`（Pydantic）；
- 一致性由 `tests/test_contract.py` 自动校验：**字段名集合不一致即 CI 失败**；
- 只允许向后兼容变更（新增可选字段）；删字段、改语义、改类型必须升级 `/api/v2`；
- 错误信封、状态机、错误码属于契约的一部分，不得私自扩展。

### 7.2 端点

| 方法 | 路径 | 作用 | 成功状态 |
|---|---|---|---|
| GET | `/api/v1/health/live` | 存活探针，不查库 | 200 |
| GET | `/api/v1/health` | 就绪探针：数据库 + Worker 心跳 | 200 / 503 |
| GET | `/api/v1/meta/capabilities` | 版本、规则版本、AI 模式、抓取参数 | 200 |
| POST | `/api/v1/audits` | 创建诊断任务（异步） | 202 + `Location` |
| GET | `/api/v1/audits` | 最近任务列表（`limit` 1-100） | 200 |
| GET | `/api/v1/audits/{auditId}` | 任务详情与结果 | 200 / 404 |
| POST | `/api/v1/audits/{auditId}/retry` | 重新入队失败任务 | 202 / 409 |
| POST | `/api/v1/batches` | 创建批量诊断（逐条校验 URL，合法条目去重入队，非法条目返回原因） | 202 + `Location`；全部非法 422 |
| GET | `/api/v1/batches/{batchId}` | 批量进度与成员任务 | 200 / 404 |
| GET | `/api/v1/metrics/queue` | 队列与 Worker 指标 | 200 |
| POST | `/api/v1/indexing/generate` | 生成三类收录文件内容 | 200 |
| POST | `/api/v1/indexing/validate` | 校验站点收录文件可访问性与格式 | 200 |
| POST | `/api/v1/indexing/json-ld` | 抓取页面生成 JSON-LD 片段 | 200 |
| POST | `/api/v1/indexing/sitemap` | 同源抓取生成 sitemap.xml | 200 |
| POST | `/api/v1/indexing/recheck` | 立即复检并落一条历史 | 200 |
| GET | `/api/v1/indexing/checks` | 收录复检历史（按站点过滤） | 200 |
| GET | `/api/v1/indexing/checks/{checkId}` | 复检详情 | 200 / 404 |
| POST | `/api/v1/schedules` | 创建定时任务（收录复检 / 问题集监测） | 201 |
| GET | `/api/v1/schedules` | 定时任务列表 | 200 |
| GET | `/api/v1/schedules/{id}` | 定时任务详情 | 200 / 404 |
| PATCH | `/api/v1/schedules/{id}` | 调整周期、开关或参数 | 200 / 404 |
| DELETE | `/api/v1/schedules/{id}` | 删除任务与执行历史 | 204 / 404 |
| POST | `/api/v1/schedules/{id}/run` | 立即执行一次 | 200 / 404 |
| GET | `/api/v1/schedules/{id}/runs` | 执行历史 | 200 / 404 |
| GET | `/api/v1/alerts` | 告警列表（未读/类型过滤） | 200 |
| POST | `/api/v1/alerts/{id}/read` | 单条告警已读 | 200 / 404 |
| POST | `/api/v1/alerts/read-all` | 全部告警已读 | 200 |
| GET | `/api/v1/alerts/{id}/deliveries` | 告警外发投递记录（1.6.0） | 200 / 404 |
| GET | `/api/v1/alert-channels` | 外发渠道列表（1.6.0） | 200 |
| POST | `/api/v1/alert-channels` | 创建邮件/webhook 渠道（1.6.0） | 201 / 409 / 422 |
| PATCH | `/api/v1/alert-channels/{id}` | 更新渠道（1.6.0） | 200 / 404 / 422 |
| DELETE | `/api/v1/alert-channels/{id}` | 删除渠道（1.6.0） | 204 / 404 |
| POST | `/api/v1/alert-channels/{id}/test` | 测试投递（1.6.0） | 200 / 404 / 422 |
| GET | `/api/v1/indexing/artifacts/download` | 三类收录文件打包 zip（1.6.0） | 200 / 422 |
| GET | `/api/v1/measurement/platforms` | 测量平台可用性（无 Key 时 configured=false） | 200 |
| POST | `/api/v1/measurement/question-sets` | 创建问题集 | 201 |
| GET | `/api/v1/measurement/question-sets` | 问题集列表 | 200 |
| GET | `/api/v1/measurement/question-sets/{id}` | 问题集详情 | 200 / 404 |
| POST | `/api/v1/measurement/question-sets/{id}/runs` | 真实调用平台测量（无 Key 409） | 202 + `Location` |
| POST | `/api/v1/measurement/question-sets/{id}/manual-answers` | 人工粘贴回答并分析 | 201 |
| GET | `/api/v1/measurement/question-sets/{id}/report` | 问题集 × 平台 × 时间矩阵与对比 | 200 |
| GET | `/api/v1/measurement/snapshots/{id}` | 快照详情与运行指标 | 200 / 404 |
| GET | `/api/v1/measurement/answers` | 回答原文与引用查询 | 200 |
| GET | `/api/v1/measurement/question-sets/{id}/competitors` | 目标与竞品的提及/引用/排名对比（1.5.0） | 200 / 404 |
| GET | `/api/v1/measurement/question-sets/{id}/trend` | 可见度趋势时间序列（1.6.0） | 200 / 404 |
| POST | `/api/v1/sites` | 创建站点（1.5.0） | 201 / 409 |
| GET | `/api/v1/sites` | 站点列表（1.5.0） | 200 |
| GET | `/api/v1/sites/{id}` | 站点详情与页面清单（1.5.0） | 200 / 404 |
| PATCH | `/api/v1/sites/{id}` | 更新站点（1.5.0） | 200 / 404 / 409 |
| DELETE | `/api/v1/sites/{id}` | 删除站点并级联页面/爬取记录（1.5.1） | 204 / 404 / 409 |
| POST | `/api/v1/sites/{id}/crawl` | 站点级多页爬取（1.5.0，异步） | 202 / 409，`Location` 指向爬取任务 |
| GET | `/api/v1/sites/{id}/crawls/{crawlId}` | 爬取任务状态与计数（1.5.2） | 200 / 404 |
| GET | `/api/v1/sites/{id}/overview` | 站点聚合分与问题页面数（1.5.0） | 200 / 404 |
| POST | `/api/v1/sites/{id}/static-generate` | 生成静态产物包（1.6.0，异步） | 202 / 404 / 409 |
| GET | `/api/v1/sites/{id}/artifacts` | 站点产物版本列表（1.6.0） | 200 / 404 |
| GET | `/api/v1/artifacts/{id}` | 产物详情与 manifest（1.6.0） | 200 / 404 |
| GET | `/api/v1/artifacts/{id}/download` | 下载产物 zip（1.6.0） | 200 / 404 / 409 |
| POST | `/api/v1/rewrites` | 生成改写：diff、逐规则 Δ、复评分（1.5.0） | 201 / 404 / 422 |
| GET | `/api/v1/rewrites` | 改写列表（1.5.0） | 200 |
| GET | `/api/v1/rewrites/{id}` | 改写详情（1.5.0） | 200 / 404 |
| PATCH | `/api/v1/rewrites/{id}` | 采纳或拒绝（1.5.0） | 200 / 404 / 409 |
| GET | `/api/v1/rewrites/{id}/export` | 导出 markdown/html/patch（1.5.0） | 200 / 404 / 422 |
| POST | `/api/v1/rewrites/{id}/publish` | webhook 或文件导出发布（1.5.0） | 200 / 404 / 409 / 422 |
| POST | `/api/v1/indexing/submit` | 索引提交，逐条结果（1.5.0） | 200 / 409 |
| GET | `/api/v1/indexing/submissions` | 索引提交历史（1.5.0） | 200 |
| POST | `/api/v1/admin/url-seal/rotate` | URL 密封密钥轮换（1.5.0） | 200 / 409 / 422 |

### 7.3 错误信封与错误码

```json
{"error": {"code": "ROBOTS_DISALLOWED", "message": "robots.txt 禁止抓取该地址"}}
```

| 错误码 | 触发条件 | 可重试 |
|---|---|---|
| `INVALID_URL` | 协议/域名/端口/长度不合法 | 否 |
| `BLOCKED_ADDRESS` | 解析到内网、回环、保留地址（SSRF 防护） | 否 |
| `ROBOTS_DISALLOWED` | robots.txt 禁止或 401/403 | 否 |
| `DNS_ERROR` | 域名解析失败 | 是 |
| `FETCH_TIMEOUT` | 连接/读取超时 | 是 |
| `FETCH_ERROR` | 其他网络错误 | 是 |
| `FETCH_HTTP_ERROR` | 429 或 5xx（4xx 直接终止） | 429/5xx 是 |
| `UNSUPPORTED_CONTENT_TYPE` | 非 HTML 页面 | 否 |
| `RESPONSE_TOO_LARGE` | 超过 2 MB | 否 |
| `TOO_MANY_REDIRECTS` | 超过 5 次跳转 | 否 |
| `PARSE_FAILED` | HTML 解析异常 | 否 |
| `INTERNAL_ERROR` | 未预期异常（日志保留堆栈，响应不泄露） | 否 |
| `WORKER_LOST` | Worker 崩溃且重试耗尽 | 否 |
| `VALIDATION_ERROR` / `AUDIT_NOT_FOUND` | 请求校验失败 / 任务不存在 | 否 |
| `SITE_NOT_FOUND` / `SITE_DOMAIN_CONFLICT` | 站点不存在 / 域名与其他站点冲突 | 否 |
| `CRAWL_ALREADY_RUNNING` | 站点已有 queued/running 的爬取任务 | 否 |
| `CRAWL_NOT_FOUND` | 爬取任务不存在或不属于该站点 | 否 |
| `REWRITE_NOT_FOUND` / `REWRITE_SOURCE_REQUIRED` | 改写不存在 / 来源参数不完整 | 否 |
| `REWRITE_NOT_REVIEWABLE` | 已发布的改写不可变更评审结论或再次发布 | 否 |
| `PUBLISH_TARGET_REQUIRED` | webhook 缺 URL 或文件导出缺路径 | 否 |
| `INDEXING_ENGINE_NOT_CONFIGURED` | 索引引擎缺凭据，未产生提交记录 | 否 |
| `URL_SEAL_KEY_INVALID` / `URL_SEAL_ROTATE_IN_PROGRESS` | 新密钥非法 / 已有轮换在执行 | 否 |
| `ALERT_CHANNEL_NOT_FOUND` | 渠道不存在 | 否 |
| `ALERT_CHANNEL_INVALID` | 渠道配置非法（缺 host/to/url、名字重复） | 否 |
| `ALERT_DELIVERY_FAILED` | 测试投递失败（上游拒绝、超时、签名错误） | 是（可重试） |
| `DELIVERY_TARGET_BLOCKED` | 外发地址命中私网/回环且不在白名单 | 否 |
| `ARTIFACT_NOT_FOUND` | 产物不存在 | 否 |
| `ARTIFACT_NOT_READY` | 产物仍在 queued/generating，暂不能下载 | 是（稍后重试） |
| `STATIC_GENERATION_FAILED` | 站点无可抓取页面、生成失败或已有进行中的生成 | 是（修正后重试） |

### 7.4 关键字段语义（前端与算法必须对齐）

- `status`：`queued | running | succeeded | failed`；
- `stage`：`queued | crawl | parse | score | done`，前端据此渲染进度；
- `score` / `final_score`：最终分（0-100）。无 AI 时等于程序化分；
- `programmatic_score`：README §5.3 分数（当前规则上限 87）；
- `ai_score`：AI 语义分，未启用为 `null`；
- `weights.programmatic` / `weights.ai`：降级时为 `1.0 / 0.0`，启用 AI 时为 `0.4 / 0.6`；
- `ai.mode`：`local_heuristic | external`；调用失败时回退 `local_heuristic` 且 `ai.degraded=true`；
- `scoring.breakdown`：逐条规则得分，`earned_points` 之和等于 `programmatic_score`；
- `scoring.issues`：问题清单，`points_lost` 为 0 的结构性问题只提示不扣分；
- `scoring.scoring_version`：算法版本（方法诊断/PWC/改写），当前 `1.1.0`；
- `scoring.methods`：README §2 九种方法的覆盖度、风险标记与证据，属于诊断指标，不进入最终分；
- `result` 仅在 `succeeded` 时非空；失败时通过 `error.code/message` 展示；
- `batches` 创建响应中的 `rejected`：逐条列出未入队 URL、错误码与原因；合法条目仍按 202 入队，全部非法时返回 422。

### 7.5 三人并行开发约定

- **后端**：只实现契约，不自行新增字段；新增字段先改 `openapi.yaml` + Pydantic 模型 + 前端 `types.ts`，三处同一 PR；
- **前端**：以 `contracts/openapi.yaml` 与 `src/types.ts` 为准，不依赖后端实现细节；所有状态（排队/执行/失败/降级）都要有 UI；
- **算法**：只改 `app/geo` 与 `app/platforms`，输出必须能被 `ScoringInfo` 校验；规则 ID 与 `method_ref` 保持稳定，便于趋势对比；
- **联调**：后端提供 `GET /api/v1/audits/{id}` 即可独立开发；前端可在无后端时用类型定义做静态页面。

---

## 8. 数据模型

### 8.1 表结构（v1）

**audits**：一次 URL 诊断。

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | uuid | 主键 |
| `url` / `normalized_url` | text | 原始地址 / 规范化地址（均为脱敏值） |
| `fetch_url_sealed` | text | 可执行地址密文（Fernet），仅 Worker 解密抓取，不对外暴露 |
| `status` / `stage` | varchar | 状态机；`stage` 用于进度展示 |
| `score` / `grade` | int / varchar | 冗余字段，列表页免解析 JSON |
| `ai_mode` / `rules_version` | varchar | 运行模式与规则版本，便于回溯 |
| `result` | JSON | 完整 `AuditResult`（契约结构） |
| `error_code` / `error_message` | varchar / text | 失败原因 |
| `attempts` / `retry_count` / `next_attempt_at` | int / timestamp | 重试控制 |
| `locked_by` / `locked_at` / `lease_expires_at` | varchar / timestamp | 抢占、租约与崩溃接管 |
| `batch_id` | uuid | 所属批量任务，可空（单任务为 NULL） |
| `created_at` / `started_at` / `finished_at` / `updated_at` | timestamp | 时间线 |

索引：`(status, next_attempt_at)` 供队列扫描；`created_at` 供列表；`normalized_url` 供同站点聚合；`batch_id` 供批量进度统计。

**batch_jobs**：批量诊断批次（`id`、`max_concurrency`、`created_at`、`updated_at`），成员任务通过 `audits.batch_id` 关联。

**measurement 五表**（迁移 `20261214_0003`）：

- `question_sets`：问题集与目标品牌/域名/别名/竞品；
- `measurement_questions`：问题文本与顺序（同问题集内去重）；
- `measurement_snapshots`：一次测量（平台列表、来源 platform/manual、状态与时间）；
- `measurement_runs`：快照 × 平台运行状态、模型、聚合指标与错误；
- `measurement_answers`：回答原文、引用、PWC/提及/排名等分析结果。

**收录与调度表**（迁移 `20261215_0004` / `0005`）：

- `indexing_checks`：每次收录复检的文件/页面快照、状态与来源（manual/scheduled）；
- `scheduled_tasks`：`kind`（indexing_recheck / measurement_monitor）、`target` JSON（脱敏展示值）、`target_sealed`（可执行地址 Fernet 密文，不对外暴露）、`needs_rebuild`（历史明文任务无法还原时禁用并标记重建）、周期、下次执行与租约；
- `scheduled_task_runs`：每次执行的状态、快照/复检 ID、明细与错误；
- `alerts`：变化告警（类型、级别、实体、结构化变化与已读时间）；
- `sites`：站点（名称、域名唯一、标签 JSON、默认目标问题集）；
- `site_pages`：页面清单（`site_id` + `normalized_url` 唯一、标题、状态、最近评分/等级/抓取时间、递归深度、sitemap `lastmod`、`etag`/`http_last_modified`/`content_sha256` 增量缓存、`http_status`）；
- `site_crawls`：站点级爬取任务（`mode`、深度/数量上限、sitemap 开关、包含/排除规则、单主机限速、断点游标 `cursor`、sitemap 来源、跳过原因分桶、发现/抓取/跳过/未变更计数、限速截止时间、错误、起止时间）；
- `alert_channels`：告警外发渠道（类型 email/webhook、启停、非敏感 JSON 配置、Fernet 密封凭据与指纹、最近测试结果）；
- `alert_deliveries`：投递记录（告警、渠道、状态、尝试次数/上限、HTTP 状态或 SMTP 错误、下次重试、去重键唯一索引、时间戳）；
- `rewrites`：改写结果（来源类型与 ID、状态、九种方法、原文/改写文/diff、逐规则 Δ、复评分、评审与发布时间、`engine`/`llm_model`/`llm_elapsed_ms` 生成观测、`publish_claimed_at` 发布条件更新占位）；
- `rewrite_publications`：每次发布尝试（webhook/文件导出、目标、HTTP 状态、产物路径、错误）；
- `indexing_submissions`：索引提交（引擎、站点、状态、总数/成功/失败/跳过、逐条结果 JSON）；
- `url_seal_rotations`：密钥轮换审计（新旧密钥指纹、影响/失败/跳过条数、逐条错误；不存密钥与明文）；
- `static_artifacts`：静态产物包（站点、状态、版本、文件数/字节数/来源页面数、`manifest`、文件清单、差异摘要、上一版本指针、错误、就绪时间；`site_id + version` 唯一）；
- `health_probes`：健康检查写探针。

建表统一走 Alembic（`packages/backend/alembic/versions`），顺序固定为
`0001_initial → 0002_job_lease → 0003_measurement → 0004_security → 0005_indexing_schedule → 0006_url_seal → 0007_redact_history → 0008_platform_complete → 0009_backend_complete → 0010_platform_v2`；
`init_db()` 与 Docker `migrate` 服务都执行 `upgrade head`，空库与已迁移库可重复执行（幂等）。
0009 仅做增量：`rewrites` 增加 `engine` / `llm_model` / `llm_elapsed_ms` / `publish_claimed_at`，
`url_seal_rotations` 增加部分唯一索引 `uq_url_seal_rotations_active`（`status='running'` 至多一条），
由数据库挡住多进程并发轮换；`site_crawls` 的 `uq_site_crawls_active` 同理约束同一站点只允许一个活跃爬取。

0010（v2.0）同样只增：`site_crawls` 增加递归参数、`cursor`、统计桶与 `rate_limited_until`；
`site_pages` 增加深度、`lastmod` 与增量缓存列；新建 `alert_channels` / `alert_deliveries` /
`static_artifacts`（含名字/去重键唯一索引与 `site_id + version` 唯一约束）。
0010 的 downgrade 会完整撤销上述表与列；空库、`0009` 旧库升到 `0010`、重复执行与回滚到 `0009` 均已实测。

**audit_events**：阶段/状态流水（`audit_id` 外键、`stage`、`status`、`message`、`created_at`），用于问题定位和前端进度。

**worker_heartbeats**：`worker_id` 主键、`status`、`last_seen_at`，健康检查据此判断 Worker 是否在线。

### 8.2 状态机

```
queued ──claim──▶ running ──成功──▶ succeeded
   ▲                 │
   │                 ├─ 可重试错误 & attempts < max ──▶ queued（next_attempt_at 退避）
   │                 └─ 不可重试 / 重试耗尽 ──────────▶ failed
   └──────── recover_stale_jobs（租约过期：Worker 崩溃且不再续租）────────┘
```

约束：`attempts` 在每次抢占时 +1；`started_at` 只在首次执行时写入；`finished_at` 只在终态写入；`lease_expires_at` 由存活的 Worker 周期续期，执行时间超过阈值不会被误回收。

### 8.3 为什么结果用 JSON

- 契约 `AuditResult` 层级较深，骨架阶段拆表会过早固化；
- 后续做趋势分析时，再把 `scoring`、`page` 的关键指标投影到 `audit_metrics` 宽表；
- 当前不保存正文原文，只保存特征与命中词，降低隐私与存储风险。

---

## 9. 评分体系落地（与 README 严格对齐）

### 9.1 程序化评分 = README §5.3

基准分 40，逐项加分，最终 `min(100, sum)`：

| 规则 ID | 维度 | 条件 | 加分 | 上限 |
|---|---|---|---|---|
| `base` | 内容充实度 | 固定基准 | 40 | 40 |
| `word_count` | 内容充实度 | ≥1500 / ≥800 / ≥500 / ≥300 字 | +20 / +15 / +10 / +5 | 20 |
| `headings` | 结构化 | 标题总数 ≥5 / ≥3 | +5 / +3 | 5 |
| `lists` | 结构化 | 列表项 ≥3 / ≥1 | +4 / +2 | 4 |
| `daf` | 权威性 | 首段 20-300 字 | +5 | 5 |
| `statistics` | 数据密度 | 命中统计数据信号 | +5 | 5 |
| `citation` | 权威性 | 命中来源/引用标注 | +3 | 3 |
| `faq` | 结构化 | 命中 FAQ 信号 | +3 | 3 |
| `external_links` | 权威性 | 外部链接 ≥2 / ≥1 | +2 / +1 | 2 |

- **当前规则上限 87 分**：README 只规定 `score > 100` 时截断，并未要求可打满；照抄加分表比人为凑到 100 更重要。
- 等级映射严格按 §5.5：`≥85 S`、`70-84 A`、`55-69 B`、`40-54 C`、`<40 D`。
- 字数为「中文字符数 + 英文单词数」；句长按中英文句末标点分句后折算字数；DAF 取首个不少于 20 字的有效段落。
- 不参与评分的诊断项：JSON-LD、canonical、H1 数量、meta description、图片 alt、长段落占比。这些进 `issues`，`points_lost=0`。

### 9.2 混合评分与降级

```
有 AI 评分：Final = round(Programmatic × 0.4 + AI × 0.6)
无 AI 评分：Final = Programmatic（权重 1.0 / 0.0）
```

- AI 评分维度按 §5.4：权威性、数据结构化、语义完整性、引用可行性（各 0-25）；
- 未配置 Key、配置不完整、调用失败、返回格式非法，任一情况都降级本地规则，并在 `ai.degraded/reason` 明示；
- 降级不影响任务成功，保证「无 Key 全链路可跑」。

### 9.3 问题与建议

每条未达标规则生成一条 `IssueItem`：`severity` 由失分决定（≥15 高、≥8 中、≥3 低），`suggestion` 与 `method_ref` 指向 README 的具体方法（如 Cite Sources、Statistics Addition、DAF 首段）。前端按严重度聚合展示。

### 9.4 竞品与提及口径（v1.8 去重）

- 品牌名、域名与别名统一摊平成「术语 → 归属品牌」表，按**长度降序**匹配，长串优先；
- 原文做**一次不重叠扫描**：每个字符区间只归属一个品牌，`「竞品科技」` 命中后不再把其中的别名 `「竞品」` 重复计一次；
- 命中仍需落在同一句子区间内（跨句偶然共现不计），与 `_measure_answer` 的归因粒度一致；
- 目标与竞品用同一套匹配与聚合逻辑，竞品对比矩阵、问题集报告与快照对比共用该口径，避免同一份回答在不同页面算出不同提及数。

---

## 10. 抓取策略

| 项目 | 当前实现 |
|---|---|
| User-Agent | `AIGEOBot/0.1 (+仓库地址; audit-bot)`，可用环境变量覆盖 |
| robots | `protego` 解析；2xx 按规则；401/403 禁止；其他 4xx 视为允许；5xx/超时默认禁止（可配置放行）；缓存规则集 10 分钟，每次请求按完整 URL 判定；读取 `Crawl-delay` 并与全局限速取较大值 |
| 限速 | 进程内按 host 串行，最小间隔默认 1s；单 Worker 部署下有效 |
| 超时 | 默认 15s（robots 最多 5s），连接超时 5s |
| 重试 | 抓取层：429/5xx/超时/网络错误，指数退避 + 抖动，默认最多 2 次；任务层：可重试错误重新入队，默认最多 3 次尝试 |
| SSRF | 每一跳都做 DNS 解析并校验 `is_global`；默认禁止内网/回环/保留地址 |
| 重定向 | 手动跟随，最多 5 次；每跳重新校验地址与 robots |
| 大小/类型 | 上限 2 MB；仅接受 `text/html`、`application/xhtml+xml` |
| 失败隔离 | 抓取失败只影响当前任务，不阻塞队列；错误码结构化返回 |

当前限制（后续阶段解决）：不执行 JS（SPA 可能拿不到正文）、单页诊断、无代理池、进程内限速不适用于多 Worker、暂未消费 `Retry-After`。

---

## 11. 失败与降级策略

| 场景 | 行为 | 用户可见 |
|---|---|---|
| robots 禁止 | 不抓取，任务失败 | `ROBOTS_DISALLOWED` + 原因 |
| 超时 / 5xx / 429 / DNS | 抓取层重试；仍失败则任务退避重排 | 任务回到排队，`attempts` 增加 |
| 4xx / 非 HTML / 超大响应 | 立即失败，不重试 | 对应错误码 |
| AI 未配置 | 直接使用本地规则 | `ai.mode=local_heuristic`，权重 1.0/0.0 |
| AI 调用失败 | 捕获异常，降级本地规则 | `ai.degraded=true` + `reason` |
| Worker 崩溃 | 维护协程每 30s 扫描，超过 300s 的 running 任务重新入队；重试耗尽标记 `WORKER_LOST` | 任务自动恢复或明确失败 |
| 数据库不可用 | 启动不阻塞；`/health` 返回 503 | 健康状态 `degraded`、`database.status=error` |
| Worker 离线 | `/health` 返回 200 但 `degraded` | 前端徽标与健康检查可见 |
| 前端轮询失败 | 保留上一次结果，展示错误条，可重试 | 不丢历史结果 |
| 页面无正文（纯 JS） | 任务成功但低分，并给出 JSON-LD/正文问题 | 低分 + 建议 |

原则：**AI 与外部平台永远不是单点故障；抓取失败可恢复；任何异常都不能让队列卡死。**

---

## 12. 安全与配置

- 无硬编码密钥：平台 Key 仅从环境变量注入（`GEO_<PLATFORM>_API_KEY`）；`.env` 被 `.gitignore` 忽略；`.env.example` 只有空值。
- SSRF 防护：URL 校验 + DNS 结果校验 + 每跳重定向复检；仅本地调试可显式放开内网。
- 错误响应不暴露堆栈；服务端日志记录完整异常。
- CORS 白名单来自 `CORS_ORIGINS`（逗号分隔，Docker 部署由 nginx 同源代理，跨域直连时前端地址需列入）；1.5.2 起显式放行 `GET/POST/PATCH/PUT/DELETE/OPTIONS` 与 `Content-Type`、`Authorization`、`X-API-Token`、`Accept`、`Origin`、`X-Requested-With`，避免浏览器预检把写操作挡在门外；`allow_credentials=false`，鉴权走自定义头而非 Cookie。
- 不持久化正文，只存特征、命中词与结构化诊断结果。
- 已实现可选鉴权与入站限流：`AUTH_ENABLED=true` 时校验 `API_TOKEN`（支持逗号分隔轮换），滑动窗口限流默认开启；健康探针不计数。
- 统一脱敏：上游 4xx/5xx 响应、API 错误信封、数据库 `error_message`、日志与 httpx URL 查询参数共用 `app/core/redaction.py`，敏感值统一替换为 `[REDACTED]`；覆盖 `sig` / `sign` / `x-signature` / `api_sig` 等变体与大小写、百分号编码形式，并覆盖 fragment（`#token=`）、分号分隔参数与 `%3B` 编码分隔符；替换只吃值本身，遇到中文标点、引号、空格、`&` 即停止，不吞后续文案。排除 `design` / `assign` 等正常词，无敏感参数时 URL 原样返回。
- URL 凭据不落库：诊断任务（`audits.url` / `normalized_url` / `result.url` / `result.final_url` / 重定向链）、收录复检、定时任务 `target`、告警标题/实体/数据在写入与返回前统一剔除敏感查询参数。原始 URL 用 `GEO_URL_SEAL_KEY`（Fernet/AES-GCM）加密后单独存 `audits.fetch_url_sealed`；定时任务的 `site_url` / `key_pages` 同样加密存 `scheduled_tasks.target_sealed`，展示仍用 `target` 脱敏值。Worker 解密后抓取，密文列不进契约响应；解密失败按不可执行失败处理（`URL_SEAL_DECRYPT_FAILED`），不回退到脱敏地址；未配置密钥时拒绝带签名参数的诊断与定时任务（`URL_SEAL_KEY_REQUIRED`）。历史数据由迁移 `0007_redact_history` 一次性清洗，无法还原可执行地址的定时任务置 `needs_rebuild=true` 并禁用，避免继续执行必然 403 的任务。
- 脱敏展示：脱敏内部为保持编码层级会写出 `%5BREDACTED%5D`（多层编码为 `%255B…`），序列化出口统一走 `display_url()`，只把这几层编码的 `[REDACTED]` 标记解码回可读形式，**不 unquote 其他参数**，所以 `design`、`limit` 等正常参数与无敏感参数的 URL 保持字节级不变；数据库与日志仍保存编码形式，展示与存储互不影响。
- 平台测量单次调用有总时限（含重试与退避，`GEO_MEASUREMENT_CALL_DEADLINE_SECONDS`），超时返回 `PLATFORM_TIMEOUT` 且不继续重试。
- 密钥轮换：`POST /admin/url-seal/rotate` 只接收新旧密钥并重加密 `audits.fetch_url_sealed` 与 `scheduled_tasks.target_sealed`，记录新旧密钥指纹与影响/失败条数；不落密钥、不落明文。并发轮换由 `url_seal_rotations` 的唯一活跃索引挡住（`URL_SEAL_ROTATE_IN_PROGRESS`），新密钥格式非法返回 `URL_SEAL_KEY_INVALID`；轮换前必须停 Worker，避免半个库用旧密钥解密。
- 索引提交凭据同样只走环境变量；无凭据时返回 `INDEXING_ENGINE_NOT_CONFIGURED`，不落空提交记录，避免"看起来提交成功"。
- 告警外发凭据（1.6.0）：邮箱密码与 webhook secret 以 Fernet 密封存 `alert_channels.secret_sealed`，接口只回显 `secret_configured` 与 `secret_fingerprint`（密文 SHA-256 前 16 位），`config` 里只放主机/端口/发件人/收件人/URL/头名称；日志与错误信封同样走脱敏。
- 外发 SSRF（1.6.0）：webhook 目标解析后做私网/回环/链路本地/元数据地址拦截（与抓取共用地址校验），命中且不在 `ALERT_DELIVERY_TARGET_ALLOWLIST` 时返回 `DELIVERY_TARGET_BLOCKED` 且不发起请求；重定向不跟随，避免跳转到内网。
- 外发签名与去重（1.6.0）：webhook 带 `X-GEO-Signature: t=<unix>,v1=<hmac>`，签名串为 `<t>.<body>`，接收方可校验时间窗防重放；同一告警同一渠道默认 5 分钟去重，`alert_deliveries.dedup_key` 唯一索引兜底，命中记 `skipped` 而不是静默丢弃；失败按指数退避（默认 3 次）并记录 `next_retry_at`。
- 静态产物完整性（1.6.0）：`manifest.json` 记录每个文件的 sha256、大小、生成时间与来源页面，并把 `manifest.json` 自身也列入 `files`（该条目带 `self_reference: true`）；自身条目的 sha256 口径固定为「把该条目的 `sha256` 字段置空后重新序列化再取摘要」，序列化参数为 `ensure_ascii=False, indent=2, sort_keys=True` 且末尾换行，生成后会按同一口径复算一次；下载前其余文件按普通 sha256 逐文件校验、manifest 自身按 self-reference 口径校验，zip 响应另带 `X-Artifact-Sha256`；产物只包含公开页面内容，不写入凭据、Cookie 或签名参数，URL 一律走脱敏/`display_url()`。
- 测量幂等：同一问题集最多一个 `queued/running` 快照，由部分唯一索引 `uq_measurement_snapshots_active` 兜底，重复提交复用快照并返回 `Idempotent-Replay: true`。
- SSE 中断标记：`measurement_runs.truncated` 与 `measurement_answers.truncated` 落库，快照/单元格状态为 `partial`，前端显示“中断/不完整”。
- 健康检查同时做读探针与事务内写探针；数据库只读时返回 503，并区分 `readable` / `writable`。
- 生产建议：关闭 `/docs`、前置反向代理限流、PostgreSQL 独立账号。

---

## 13. 本地运行与验证

### 13.1 Docker Compose（交付要求的一条命令）

```bash
# 非本地环境必须配置可执行地址加密密钥（API 与 Worker 必须一致），否则启动失败
export GEO_URL_SEAL_KEY=$(python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
docker compose up --build -d
# 前端      http://localhost:8080
# 后端 API  http://localhost:8000
# 健康检查  http://localhost:8000/api/v1/health
```

服务：`db`（PostgreSQL）→ `migrate`（建表）→ `api` + `worker` → `web`（nginx 静态 + `/api` 代理）。`api` 健康检查通过后 `web` 才启动。

### 13.2 本地开发（无 Docker）

```bash
make install     # 后端 venv + 前端依赖
make dev         # API:8000 + Worker + 前端:5173
make test        # 后端测试（含契约一致性）
make lint
make contract
make e2e-install # 安装 Playwright 与 Chromium（首次）
make e2e         # 一条命令起 API + Worker + 前端 + 静态样本站跑端到端
```

`make e2e` 由 `playwright.config.ts` 的 `webServer` 拉起 `e2e/support/stack.mjs`：临时 SQLite
（`e2e/.tmp/web-e2e.db`）→ `app.db.init` 迁移 → API（默认 18321）→ Worker → Vite（18322）
→ 静态样本站（18323）；另起**无凭据 API**（18324）验证索引提交/平台未配置的降级分支，
以及**告警 Webhook 接收端**（18325，`ALERT_DELIVERY_TARGET_ALLOWLIST=127.0.0.1,localhost`）。
就绪后把地址写入 `e2e/.tmp/run.json`，用例只读该文件、不硬编码端口，结束后统一回收子进程。
失败保留 trace、截图与运行栈日志（`e2e/.tmp/logs`）。无外网时可用 `E2E_CHROMIUM_PATH` 指向系统 Chrome，
CI 不设置该变量、使用 Playwright 自带 Chromium。

### 13.3 验证清单

- `GET /api/v1/health/live` 返回 200；
- `GET /api/v1/health` 数据库 `ok`、Worker `ok`（刚启动时若 Worker 未心跳会短暂 `stale`）；
- 前端提交 URL 后 1-3 秒内看到进度与结果；
- 提交 `robots.txt` 禁止的路径返回 `ROBOTS_DISALLOWED`；
- 无 AI Key 时 `ai.mode=local_heuristic`、`weights={programmatic:1, ai:0}`；
- 批量诊断可创建并返回批次进度；
- 收录文件生成后可写入站点根目录，`validate` 由 404 转为三项全部通过；
- 站点列表有「新建站点」入口，提交后可跳到详情；改写列表有「新建改写」入口，可选择来源与九种方法；
- 创建站点后 `POST /sites/{id}/crawl` 返回 202 且 `Location` 可轮询，`GET /sites/{id}/crawls/{crawlId}` 返回状态与计数，页面清单与 `/overview` 聚合分随之更新；同一站点重复提交返回 409 `CRAWL_ALREADY_RUNNING`，不存在的 crawlId 返回 404 `CRAWL_NOT_FOUND`；
- 生成改写返回 diff、逐规则 Δ 与复评分；无 Key 时 `engine=extraction`，有 Key 时尝试 `engine=llm` 且失败自动回落；
- 无引擎凭据时 `POST /indexing/submit` 返回 409 `INDEXING_ENGINE_NOT_CONFIGURED`，不产生伪造提交记录；
- 竞品对比中同一品牌的名称与别名重叠时只计一次（如「竞品科技」不再额外计「竞品」）；
- 带签名参数的地址在接口响应里显示 `[REDACTED]`，数据库与日志保持编码形式，无敏感参数的 URL 不变；
- `POST /admin/url-seal/rotate` 返回影响/失败条数，并发第二次轮换被唯一索引挡住返回 409；
- 所有测试通过，契约校验通过，`make e2e` 全部用例通过（skip 门禁为 0）。
- 整站递归爬取：`mode=full` 时发现顺序为 robots sitemap → sitemapindex 递归 → 页面 BFS，深度与 URL 数不超上限，跨域与外链记入 `skipped_reasons`；重复提交同一站点返回 409 `CRAWL_ALREADY_RUNNING`；Worker 重启后从 `cursor` 续爬且不重抓已完成页面；ETag 命中计入 `unchanged`；触发限速时 `rate_limited_until` 非空。E2E 用排除规则制造跳过原因、用二次抓取验证 `unchanged > 0`，并把页面清单与 `/overview` 逐行逐值对比接口。
- 告警外发：创建 email/webhook 渠道后响应不含明文密码/secret，只给 `secret_configured=true` 与指纹；`POST /alert-channels/{id}/test` 对私网地址返回 422 `DELIVERY_TARGET_BLOCKED`（白名单外）；`GET /alerts/{id}/deliveries` 能看到成功与彻底失败两种留痕以及 `next_retry_at`。E2E 用本地接收端验证真实投递、`X-GEO-Signature` 与自定义请求头。
- 静态预生成：`POST /sites/{id}/static-generate` 返回 202，产物就绪后 `/artifacts/{id}/download` 的 zip 与 `manifest.json` 的 sha256 一致；未就绪时下载返回 409 `ARTIFACT_NOT_READY`；`/measurement/question-sets/{id}/trend` 的点数与快照数一致且按时间正序。E2E 校验两版产物、差异摘要、zip 字节与响应头 sha256。
- 契约守卫：`pytest tests/test_contract.py` 中 `test_app_operations_match_contract_exactly` 通过（缺一个或多一个 operation 都会失败）；501 占位扫描为 0。

---

## 14. CI 与质量门禁

| Job | 内容 |
|---|---|
| backend | Python 3.12；`ruff check`；`pytest`（解析、规则、URL、robots/抓取、队列、API 垂直链路、站点/改写/索引提交/竞品/轮换、CORS、脱敏展示、PWC 去重、1.6.0 契约与迁移、契约守卫），以实际运行结果为准 |
| frontend | Node 22；`npm ci`；`tsc --noEmit` + `vite build` |
| contract | `openapi-spec-validator` 校验 `contracts/openapi.yaml`（54 路径 / 176 schema） |
| e2e | `needs: [backend, frontend, contract]`；安装后端与前端依赖 + Chromium；`npm run e2e` 起 API + Worker + 前端 + 静态样本站 + 无凭据 API + 告警接收端跑 Playwright（46 条全过）；`node e2e/support/check-skips.mjs` 读取 JUnit，存在任何 skipped 即失败；失败上传 `e2e/report` 与 `e2e/.tmp/logs` |

quality gate 串联：ruff / pytest、契约校验、前端 typecheck+build 全部通过后才跑 E2E，避免用端到端掩盖静态或单测问题；E2E 之后再用 `check-skips` 堵住「用 skip 冒充通过」。

回归红线：`scoring.breakdown` 之和必须等于 `programmatic_score`；契约字段与 Pydantic 模型必须一致；无 Key 场景必须成功产出报告；空库与已有库都必须能升到最新迁移并重复执行幂等。

---

## 15. 后续阶段计划

| 阶段 | 目标 | 主要工作 | 建议负责人 | 退出标准 |
|---|---|---|---|---|
| P1 收录管理 | 能诊断并生成收录文件 | robots/sitemap/llms.txt 生成与校验、JSON-LD 生成器、索引验证 | 后端 + 算法 | 输入站点输出可下载的收录文件包 |
| P2 多平台诊断 | 真实测量 AI 可见性 | 平台适配器（ChatGPT/Perplexity/Gemini/豆包）、问题集、引用抽取、PWC | 算法 + 后端 | 一个问题集在 2 个平台出可见度报告 |
| P3 优化闭环 | 从诊断到改写 | 9 种方法改写 Prompt、diff、复评分、人工审核、AutoGEO 规则提取 | 算法 + 前端 | 改写前后分数对比可展示，审核可操作 |
| P4 排名监测 | 趋势与告警 | 定时任务、快照表、趋势图、告警 | 后端 + 前端 | 按日/周出趋势，异常可告警 |
| P5 交付与规模化 | 静态化与性能 | 静态预生成、Cache、分布式限速、迁移工具（Alembic） | 架构 + 后端 | 多 Worker 下队列与限速正确 |

依赖关系：P2 依赖 P1 的站点模型；P3 依赖 P2 的可见度指标；P4 依赖 P2/P3 的数据结构。

当前进度（`final` / `main`，v2.0.0）：P1–P5 的平台能力全部实现，含静态预生成与告警外发。

- P1：生成与校验（`/indexing/generate`、`/indexing/validate`）、JSON-LD 生成、sitemap 同源抓取、收录复检与历史、索引提交（`/indexing/submit`、`/indexing/submissions`）、三类收录文件打包下载均可用；
- P2：五种平台适配器 + 本地降级、引用抽取与 PWC（含重叠术语去重）、问题集/快照/报告矩阵/人工粘贴、竞品对比、可见度趋势与前端测量页面均可用；`gemini`/`chatgpt` 已有专用适配器；
- P3：规则式改写管线与 LLM 改写回落、diff / 逐规则 Δ / 复评分、审核、三种导出与 webhook/文件发布全部可用；`RewriteDetail` 回显 `llm_model`/`llm_elapsed_ms`；
- P4：站点级多页与整站递归爬取（sitemap 递归、增量缓存、断点续爬）、聚合概览、定时任务、告警规则与告警外发（邮件/webhook，含签名、去重与重试）已闭环；
- P5：Alembic 迁移至 `0010`，CI 含后端/前端/契约/E2E 四道门禁且 E2E 禁止 skip；静态产物包生成、版本差异与 zip 下载已落地；产物托管与分布式限速未做。

---

## 16. 分工与契约边界

- **后端**：维护全部路由（`/sites` 全套含递归爬取、`/rewrites` 生成/审核/导出/发布、`/indexing/submit` 与打包下载、`/competitors`、`/measurement/.../trend`、`/alert-channels` 与投递记录、`/artifacts`、`/admin/url-seal/rotate`）与后台任务（站点抓取、静态产物、告警投递、发布、轮换）；不得修改 `ScoringInfo` 语义。
- **前端**：维护站点清单/详情/概览（含整站抓取配置、跳过原因、静态产物面板）、改写、索引提交、竞品对比、告警渠道、问题集趋势与运维页；只依赖契约，不直接拼后端内部字段。
- **算法**：扩展 `geo` 方法与 `platforms` 适配器（含 `gemini`/`chatgpt`），保持纯函数/可 mock；新增规则必须带 `method_ref`，并同步契约中允许的枚举（如需新增维度先评审）；LLM 改写提示词与回落策略由算法与后端共同维护；提及/竞品口径改动需同时更新 `test_pwc.py` 与竞品对比用例。
- **测试**：维护单测、契约一致性（含 operation 集合守卫）、并发/迁移回归与 Playwright E2E（`e2e/`，全量通过且不允许 skip）；契约测试作为合并门禁。
- **架构师**：契约变更评审、阶段验收、性能与安全基线；`main` 与 `final` 的合并门禁执行人。

协作规则：改契约 = 改 `openapi.yaml` + Pydantic 模型 + 前端类型 + 契约测试，同一 PR；任何临时方案不得绕过队列或降级原则。

---

## 17. 已知限制

1. 不做 JS 渲染，SPA 正文可能为空；站点爬取按 HTML 链接发现页面，不解析 sitemap 作为唯一来源；
2. 程序化评分上限 87（忠实 README 加分表），S 级需要接近满分；
3. 关键词密度是启发式 2-gram，仅展示不评分；
4. 进程内限速，多 Worker 需外部化（Redis 或 DB 令牌）；
5. Docker Compose 需 Docker 24+；当前开发沙箱未安装 Docker，Compose 文件未在该环境实际拉起（本地无容器链路已完整验证）；
6. 趋势页当前基于 `audits` 列表与详情做同站点聚合；定时任务与告警已独立落地，但趋势聚合尚未改用测量快照；
7. 改写默认抽取式；配置平台 Key 后才尝试 LLM 生成，未在真实模型上做质量评测，仅做格式与时延护栏；
8. 索引提交依赖各引擎凭据（IndexNow / 百度 / Google），无凭据时只做校验与配置提示，不伪造提交结果；
9. 竞品对比取自已有快照，不额外触发平台调用；无快照时返回空矩阵而非伪造数据；
10. E2E 覆盖控制台/报告/趋势/收录/定时任务/告警/测量六视图/站点（含整站抓取与静态产物）/改写/索引提交/竞品/告警渠道/运维等页面；`check-skips.mjs` 已把 skip 设为失败，后续新增页面必须同时补真实断言；
11. 概览 `updated_at` 取站点与页面聚合的最近更新时间，历史爬取任务的计数以 `site_crawls` 为准，不回填到站点表；
12. 密钥轮换期间需停 Worker（同一进程内的密钥缓存不会热更新），轮换级异常只标整条失败、不产生逐条错误实体；
13. 递归爬取的 sitemapindex 递归深度与单站点 URL 上限由实现侧限制（契约上限 20000），超大站点需分批爬取；
14. 告警外发依赖 SMTP/webhook 真实目标；离线环境只验证目标拦截与投递留痕，真实送达需在可达网络上验收（E2E 用本地接收端验证投递、签名与自定义头）；
15. 静态产物包包含页面 Markdown 镜像，正文版权与存储成本由部署方评估，默认不自动发布到公网；
16. 静态产物生成在 API 进程的后台任务中执行（非队列），单站点同时只允许一个生成任务，超时（15 分钟无更新）视为中断可重发；
17. 递归爬取的增量化以页面为单位：未变更页面不再解析外链，新页面若只被未变更页面链接，需等父页面变化或全量抓取才被发现（sitemap 覆盖的地址不受影响）。

---

## 18. v2.0.0：全栈可用与 main 现状

`final` 与 `main` 指向 v2.0.0（tag `v2.0.0`）：v1 骨架以来全部能力，加上 v2.0 落地的整站递归爬取、告警外发与静态预生成，应用内不再有 501 占位。

| 维度 | 状态 |
|---|---|
| 契约 | `contracts/openapi.yaml` 1.6.0，54 个路径 / 176 个 schema；`app.openapi()` 的 operation 集合与契约完全相等（守卫测试）；501 占位扫描 0 处 |
| 数据库 | Alembic `0001 → 0010`；空库、`0009` 旧库升级、重复执行幂等与 `0010 → 0009` 回滚均已实测 |
| 后端 | 全部路由与后台任务落地：递归爬取（sitemap/增量/断点）、告警渠道与投递（签名/去重/重试）、静态产物（版本/差异/zip）、可见度趋势、收录打包 |
| 前端 | 控制台与站点详情改版（抓取按任务轮询、跳过原因、静态产物面板）、告警渠道页、问题集趋势视图、失败报告中一键重试、运维队列指标 |
| E2E | Playwright 全量通过、0 skip；新增整站抓取配置与跳过原因、静态产物与 zip、告警渠道真实投递、可见度趋势、失败诊断重试、队列指标六类断言，全部与接口数值对比 |
| CI | backend / frontend / contract / e2e 四 job；契约 job 额外校验 operation 集合；E2E 后跑 `check-skips.mjs` |
| 无 Key 降级 | 抓取与诊断、改写、测量、索引提交在无任何外部 Key 时均给出明确降级结果，不伪造成功；告警外发在无凭据时不发送、只提示 |

一条命令验证：

```bash
make install && make test && make lint && make contract
make frontend-build && make e2e
```

尚未覆盖的能力集中在 §1.4 与 §17：账号体系、产物托管/Cache、分布式限速与调度、真实平台 Key 下的生成质量评测，以及 SMTP 真实送达验收。

---

## 19. v2.0.1：验收缺陷修复（D1–D6）

v2.0.0 验收提出 6 个缺陷，按「先修高、再补回归、最后统一门禁」处理；本版本**不改契约主体、不新增迁移**，修复全部落到既有模块：

| 编号 | 严重度 | 现象 | 修复 | 回归断言 |
|---|---|---|---|---|
| D1 | 高 | 增量重爬绕过过滤：`_seed_known_pages` 把已知页面直接塞进 frontier，`include/exclude`、`max_urls`、深度与去重全部失效，被排除的页面二次抓取仍会请求 | 已知页面统一走 `_enqueue`，与首次发现共用同源/去重/深度/include/exclude/max_urls 校验；robots 仍由抓取器逐 URL 判定 | `test_full_crawl`：带 exclude 规则的二次抓取，被排除页面的请求数为 0 |
| D2 | 低 | `manifest.json` 未把自身列入 `files`，下载校验清单与实际包内容不一致 | 自身列入 `files` 且条目标 `self_reference: true`；自校验口径见下 | `test_artifacts`：逐文件复算并覆盖 manifest 自身 |
| D3 | 中 | 打开回答详情 / 快照详情返回 500：`RequestRecord.temperature/max_tokens` 为必填整数，Gemini 等非 OpenAI 协议与历史数据缺字段时校验失败 | 契约与 Pydantic 均改为可空；`RequestRecord` 按平台解析——Gemini 取 `generationConfig.temperature` / `generationConfig.maxOutputTokens`，其余取顶层字段 | `test_measurement`：Gemini 本地 mock 落库后列表与快照详情均 200 |
| D4 | 中 | `GEO_GEMINI_*` / `GEO_CHATGPT_*` 未进入统一配置源，写在 `.env` 里对适配器不生效（只有进程环境变量生效） | Key / BaseURL / Model 全部纳入 `Settings` 与 `settings_env()`；默认模型改为 `gemini-2.5-flash` / `gpt-4.1-mini` 并注明可按账号可用型号覆盖 | `test_platform_env_config`：`.env` 生效、无 Key 不发起请求 |
| D5 | 中 | IndexNow 的 `keyLocation` 写死 `https://`，http 站点提交的 key 地址不可达 | 按 `(scheme, netloc)` 分组，`keyLocation` 使用站点真实 scheme | `test_indexing_submit`：http/https 两种载荷各自正确 |
| D6 | 中 | `docker-compose.yml` 的 `x-backend-env` 同一 mapping 内重复了 8 个 `ALERT_*` 键（后者覆盖前者，配置易漂移） | 删除重复块，键只保留一处 | `test_compose_duplicates`：`yaml.compose` 递归校验**任意层级**无重复键；本机有 docker 时再跑 `docker compose config --quiet`（无 docker 环境该用例为 skip，不算通过） |

**manifest 自校验口径（D2）**：`manifest.json` 自身条目的 sha256 = 把该条目的 `sha256` 字段置空后，按 `ensure_ascii=False, indent=2, sort_keys=True` 加末尾换行重新序列化再取摘要；生成后立即按同一口径复算一次，下载时其余文件走普通字节摘要校验、manifest 自身走 self-reference 口径校验，zip 响应仍带 `X-Artifact-Sha256` 覆盖整包。

**平台默认模型（D4）**：Gemini `gemini-2.5-flash`、ChatGPT `gpt-4.1-mini`，两者都只是「示例默认值」，随账号可用型号用 `GEO_GEMINI_MODEL` / `GEO_CHATGPT_MODEL` 覆盖；BaseURL 默认官方地址，可用 `GEO_GEMINI_BASE_URL` / `GEO_CHATGPT_BASE_URL` 指向代理或兼容网关。无 Key 时这两个平台在能力列表里仍是未配置状态，不发起任何请求。

**迁移**：本版本无新增 revision，`alembic heads` 仍为 `20261215_0010`；`test_migrations` 继续覆盖空库、0009 旧库、幂等与回滚。

---

## 20. 1.7.0 引用闭环：判定口径（契约冻结）

本节是 1.7.0 冻结的**判定口径**，前后端、算法与测试都按这里实现，不允许各自解释。
契约现状：`contracts/openapi.yaml` 1.7.0，63 个路径 / 213 个 schema；新增 13 个 operation 全部注册为
501 `NOT_IMPLEMENTED` 占位；迁移 `20261215_0011` 新增 3 张表。业务实现见后续阶段计划（§20.8）。

### 20.1 「被收录」的判定条件

一个页面算「被收录」，必须**同时**满足：

1. 站内可达：该 URL 属于站点已知页面（`site_pages`），最近一次抓取 `http_status` 为 2xx 且正文非空；
2. 引擎明确返回已收录：Google Search Console URL Inspection 的 `verdict=PASS` 且 `coverageState`
   不属于「URL is unknown to Google」「Discovered - currently not indexed」「Crawled - currently not indexed」
   等未收录状态；Bing Webmaster URL 查询返回已索引；百度搜索资源平台返回已收录；
3. 结论带查询时间：每条结果都有 `checked_at`，历史结论不冒充当前状态。

**不算被收录的证据**（1.7.0 明确禁止）：`robots.txt` 放行、`sitemap.xml` 可访问、`llms.txt` 已生成、
索引提交接口返回 200/202（提交回执只说明「收到」，不说明「收录」）、页面自身声明 `index, follow`。
缺凭据时只能是 `not_configured`，上游失败只能是 `unavailable`；两者都不得回填 `not_indexed` 或 `indexed`。

### 20.2 「被引用」的判定条件

一次测量回答算「被引用」，必须满足：

1. 回答有效：与报告口径一致（`status=answered/partial`，失败与截断标记按既有规则处理）；
2. 该回答的 `citations` 里至少有一条 URL 的**注册域**等于问题集目标域（即 `source_type=own_site`）；
3. 若还要算「命中目标页面」（更强的口径），该 URL 归一后必须命中 `site_pages.normalized_url`
   或已发布答案页的 `published_url` / `path`；只有域名命中、页面未知时记为本站引用但**不算**命中目标页面。

由此派生两个比率（分母都是参与统计的回答数）：

- `citation_rate` = 至少一条本站引用的回答数 / 回答数；
- `mention_rate` = 正文命中品牌名或别名（§9.4 去重口径）的回答数 / 回答数。

新增链路不改 PWC 加权（README §1）：`citation_rank` 仍是引用列表中目标域名首次出现的位置，
`pwc` 仍按既有公式计算，引用归因只解释「引了谁」，不重算排名。

### 20.3 引用归因规则

| 步骤 | 规则 |
|---|---|
| URL 归一 | 小写 scheme/host、去默认端口、去 fragment、去末尾斜杠；IDN 转 punycode；query 保留原序（不做语义排序） |
| 域名归一 | 去 `www.` 前缀，取注册域（内置常见二级后缀表，其余取最后两段） |
| `source_type` | 注册域 == 目标站注册域 → `own_site`（含子域，如 `blog.example.com`）；其余一律 `third_party` |
| `target_domain_match` | 归一后的 host **完全等于**目标域（`www.` 归一到 apex，其它子域不算）→ true |
| `matched_target_page` | 归一 URL 命中站点已知页面或已发布答案页 → true；仅域名相同不算 |
| `matched_answer_page_id` | 命中的站点页面由答案页承载时给出答案页 ID，否则 null |
| 去重 | 同一回答内同一 URL 只计一次；不同回答各自计一次（引用条数按「回答 × URL」计） |
| 占比 | `share` = 该域名引用条数 / 总引用条数；`own_site_share + third_party_share = 1`（无引用时都是 0） |

不允许的推断：不按路径相似度猜「应该是我站」、不把品牌名出现在第三方页面算作本站引用、
不把重定向后的最终域判成来源域（以引擎给出的引用 URL 为准）。
归因只读既有数据（`measurement_answers.citations`、`site_pages`、`answer_pages`），
**不额外调用任何平台**，因此同一快照任意次查询结果一致。

### 20.4 `not_significant` 的样本门槛

发布前后对照（`GET /measurement/question-sets/{id}/answer-page-impact`）按答案页 `published_at` 切分：

- `before`：该时间点之前**最近一次完成**的快照；`after`：该时间点之后**最近一次完成**的快照；
- 一个快照内每个平台的每条回答各算一个样本（`answer_count`）；
- 判 `significant` 必须同时满足：
  1. `before.answer_count >= min_sample_per_group`（默认 5）；
  2. `after.answer_count >= min_sample_per_group`；
  3. 两比例 z 检验（`two_proportion_z_test`，合并比例标准误，双侧 α=0.05）`p_value < 0.05`。
- 其余情况一律 `significance=not_significant`，并用 `reason` 说明：
  - `sample_too_small`：任一组样本不足（含单组为 0）；
  - `no_snapshot_after`：发布后还没有完成的快照（此时 `after.*` 比率为 null）。
- 样本为 0 时 `mention_rate` / `citation_rate` 是 `null` 而不是 0，`delta` 同样为 null；
  `p_value` 在检验不可执行时为 null，但 `significance_test` 仍回填方法名，便于前端展示口径。
- 响应必须给出 `not_significant_count`，前端**不得隐藏**，也不得把 `not_significant` 描述成「提升」。

### 20.5 答案页口径

- **单位**：站点 × 问题集单个问题，一问一页；`(site_id, slug)` 唯一，重复生成只更新同一页，不产生重复页。
- **来源**：只用该站点已抓取且 `status=ok` 的页面（可用 `source_page_ids` 收窄），不得引入站外事实；
  每条要点/证据都要能回溯到 `sources[].url + excerpt`。
- **结构**：`answer`（一句话）+ `key_points` + `evidences`（statistic / quote）+ `sources`（URL + 原文片段）
  + `faq` + `json_ld`（至少 Article 与 FAQPage）+ 明确的 `published_at` / `updated_at`；
  JSON-LD 的 `datePublished` / `dateModified` 分别取这两个时间，写死在页面里，不用渲染时刻。
- **引擎**：`extraction` 为默认；`llm` 需要配置平台 Key，护栏与改写链路一致——输出出现站外事实、
  要点无法回溯到来源片段、或结构不合法时，整体回落 `extraction` 并记录 `llm_model`，
  不允许保留「一半 LLM 一半抽取」的混合结果。
- **状态**：`draft`（默认，仅站内可见）→ `published`。`PATCH` 只切状态，不重建产物；
  只有 `POST /answer-pages/{id}/publish` 才重建静态产物并写入 `sitemap.xml` 与 `llms.txt`，
  响应用 `artifact_id` / `sitemap_updated` / `llms_txt_updated` 给出证据。
- **失败**：没有可用页面或抽取不到任何事实 → 422 `ANSWER_PAGE_SOURCE_REQUIRED`，不生成空页面；
  正文为空或没有站内出处时发布 → 409 `ANSWER_PAGE_NOT_PUBLISHABLE`。

### 20.6 AI 爬虫可达性判定

两段判定，先 robots 后抓取，任一段不通过都要给出可读原因：

| 结论 `verdict` | 条件 |
|---|---|
| `robots_blocked` | robots 拒绝该 UA 访问该 URL；不发起抓取，`http_status` / `content_bytes` 为 null / 0 |
| `http_error` | robots 放行但抓取非 2xx、超时或网络错误 |
| `empty_content` | 2xx 但去标签后正文有效字符 < 200 |
| `js_only` | 正文有效字符 < 200 且 HTML 含脚本骨架特征（空 `#app` / `#root` 容器、`__NEXT_DATA__`、`<noscript>` 提示开启 JS 等） |
| `allowed` | 2xx 且正文有效字符 ≥ 200 |

- `allowed` 字段表示「robots 放行且 HTTP 层拿到正文」，`js_only` 仍为 true，但 `verdict=js_only`
  提醒 AI 爬虫可能读到空正文；这与 §10「不执行 JS」的限制一致。
- robots 判定与诊断链路同源：Allow/Disallow 最长匹配、同级 Allow 优先；robots 拉取失败按 §10 默认禁止，
  `robots_status=unavailable` 并在 `robots_reason` 写明，不擅自放行。
- 检查只请求站点自身 host（允许 `localhost` / 内网，便于上线前离线自测），最多 10 个 URL、
  每个 UA 每个 URL 只抓一次，不递归、不跟随跨站重定向。

### 20.7 索引状态的凭据要求

| 引擎 | 查询接口 | 凭据（环境变量） | 站点前置 |
|---|---|---|---|
| `google` | Search Console URL Inspection API（`urlInspection.index.inspect`） | `GOOGLE_SEARCH_CONSOLE_CREDENTIALS`（服务账号 JSON 或 OAuth 刷新令牌） | 站点已在 Search Console 验证为资源，服务账号需在资源内授权 |
| `bing` | Bing Webmaster API（URL 信息查询） | `BING_WEBMASTER_API_KEY` | 站点已在 Bing Webmaster 验证，Key 由后台生成 |
| `baidu` | 百度搜索资源平台收录查询 | `BAIDU_INDEX_STATUS_TOKEN` + `BAIDU_SITE` | 站点已在百度搜索资源平台验证 |

- 既有 `INDEXNOW_API_KEY` / `GOOGLE_INDEXING_TOKEN` / `BAIDU_INDEX_TOKEN` 是**提交**凭据，
  不能用于查询收录状态；提交成功 ≠ 被收录，这是 1.7.0 要纠正的核心误解。
- 全部请求引擎都缺凭据 → 409 `INDEX_STATUS_ENGINE_NOT_CONFIGURED`；部分缺 → 200 + `not_configured` 条目；
  上游失败 → `unavailable` + `INDEX_STATUS_UNAVAILABLE`，不重试伪造、不缓存旧结论冒充当前状态。
- 凭据只从环境变量读取，不落库、不回显；实现阶段新增 `Settings` 字段时必须同步 `.env.example`（空值）。

### 20.8 迁移、占位与后续计划

- 迁移 `20261215_0011`：新增 `answer_pages`（`(site_id, slug)` 唯一）、`crawler_accessibility_checks`、
  `index_status_queries`；**不新增引用表**——引用归因与前后对照由既有
  `measurement_answers` / `site_pages` / `answer_pages` 派生，避免同一份引用出现两份事实。
- 回滚 `0011 → 0010` 只删除这 3 张表与索引，不动既有表；空库、旧库升级、重复执行与回滚由
  `test_migrations` 覆盖。
- 501 占位在 `packages/backend/app/api/routes/contract_placeholders.py`，由 `contract_placeholders` 路由组注册；
  `test_contract.py` 的 operation 集合守卫要求与契约**完全相等**，因此「契约加了但没注册」和
  「注册了但契约没有」都会失败。
- 后续（1.8）：按契约实现 13 个 operation，删除对应占位函数；前端补答案页、可达性、索引状态、
  引用归因四个入口；E2E 必须断言「无凭据 409」「not_significant 原样展示」「发布后 sitemap/llms.txt 真的变化」，
  不允许只判断元素存在。
