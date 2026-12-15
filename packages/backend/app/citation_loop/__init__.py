"""引用闭环（feat/citation-loop）。

1.7.0 只冻结契约与数据模型：答案页、AI 爬虫可达性检查、索引状态查询三张表，
以及引用归因与前后对照所需的派生口径（不新建引用表）。路由由
``app/api/routes/contract_placeholders.py`` 统一返回 501，业务实现按契约补齐。
"""
