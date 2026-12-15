import { test } from "../support/fixtures";

/**
 * 占位用例：契约与数据模型已冻结（OpenAPI 1.5.0 / 迁移 0008），
 * 但后端路由与前端入口尚未实现。等对应分支合入后删除 skip 并补齐断言。
 * 标题里保留阻塞原因，保证 CI 报告能直接看出为什么没有执行。
 */
test.describe("待接入能力（保持 skip，禁止用空实现冒充通过）", () => {
  test.skip(
    "站点管理：/sites CRUD、站点级爬取与聚合概览（skip 原因：后端路由未实现，前端无站点入口）",
    async () => {
      // 依据 ARCHITECTURE.md §1.4「站点级多页爬取：契约与数据模型已冻结，业务路由未实现」。
      // 合入后需覆盖：创建站点域名冲突 409、CRAWL_ALREADY_RUNNING 409、
      // 爬取发现/抓取/跳过计数、聚合分与问题页面数。
    },
  );

  test.skip(
    "改写与发布：/rewrites 生成、diff、审核、导出、发布（skip 原因：后端路由未实现，前端无审核页）",
    async () => {
      // 依据 ARCHITECTURE.md §1.4 与 §16：LLM 改写、审核路由与前端审核页待实现。
      // 合入后需覆盖：九种方法改写、逐规则 Δ 与复评分、REWRITE_NOT_REVIEWABLE 409、
      // markdown/html/patch 三种导出、webhook/文件发布失败路径。
    },
  );

  test.skip(
    "索引提交：/indexing/submit 与 /indexing/submissions 历史（skip 原因：路由待实现，前端无提交入口）",
    async () => {
      // 依据 ARCHITECTURE.md §15：indexing_submissions 契约与表已就绪，路由待后端实现。
      // 合入后需覆盖：IndexNow/百度/Google 逐条结果、INDEXING_ENGINE_NOT_CONFIGURED 409、
      // 历史分页与失败原因。
    },
  );

  test.skip(
    "竞品对比：/measurement/question-sets/{id}/competitors（skip 原因：路由待实现，页面只展示配置）",
    async () => {
      // 依据 ARCHITECTURE.md §15：竞品对比接口契约已冻结，路由待实现。
      // 合入后需覆盖：目标与竞品的提及/引用/排名对比、无竞品与无快照的边界返回。
    },
  );
});
