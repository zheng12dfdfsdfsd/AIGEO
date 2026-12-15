# GEO 算法评测报告

- 规则版本：`1.0.0`；算法版本：`1.1.0`
- 样例数：45（good 15 / medium 15 / bad 15）
- 指标口径：`programmatic_score` = README §5.3（上限 87）；`method_coverage` = README §2 九种方法按增益加权（仅诊断，不进最终分）。

## 分组基线

| 分组 | 数量 | 基线均值 | 基线区间 | 优化后均值 | 优化Δ均值 | 方法覆盖度(前→后) | 覆盖度Δ | 提升条数占比 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| good | 15 | 78.3 | 77-87 | 78.3 | +0.0 | 62.1 → 68.5 | +6.4 | 0/15 (0.0%) |
| medium | 15 | 56.5 | 52-65 | 66.5 | +10.0 | 25.4 → 29.1 | +3.7 | 15/15 (100.0%) |
| bad | 15 | 44.2 | 40-48 | 47.4 | +3.2 | 18.1 → 19.1 | +1.0 | 12/15 (80.0%) |

## 关键词堆砌阈值校准

判定阈值：2-gram 密度 ≥ 10.0%（见 `constants.py`）。

| 分组 | 组内最大密度(%) | 触发堆砌样例数 |
| --- | --- | --- |
| good | 4.9 | 0/15 |
| medium | 7.67 | 0/15 |
| bad | 45.57 | 1/15 |

## 逐样例结果

| 样例 | 分组 | 基线 | 优化后 | Δ | 等级 | 方法覆盖度 | 命中规则 | 产物 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bad_01_product_intro | bad | 40 | 40 | +0 | C→C | 18→18 | - | json_ld |
| bad_02_company_intro | bad | 45 | 49 | +4 | C→C | 18→19 | lists | structure_block、json_ld |
| bad_03_service | bad | 45 | 49 | +4 | C→C | 18→19 | lists | structure_block、json_ld |
| bad_04_campaign | bad | 45 | 49 | +4 | C→C | 18→19 | lists | structure_block、json_ld |
| bad_05_contact | bad | 45 | 49 | +4 | C→C | 18→19 | lists | structure_block、json_ld |
| bad_06_opinion | bad | 45 | 49 | +4 | C→C | 13→15 | lists | structure_block、json_ld |
| bad_07_stuffing | bad | 45 | 49 | +4 | C→C | 19→21 | lists | structure_block、json_ld |
| bad_08_hiring | bad | 48 | 52 | +4 | C→C | 24→26 | lists | structure_block、json_ld |
| bad_09_release_note | bad | 45 | 49 | +4 | C→C | 18→19 | lists | structure_block、json_ld |
| bad_10_meeting | bad | 45 | 49 | +4 | C→C | 18→19 | lists | structure_block、json_ld |
| bad_11_store_opening | bad | 45 | 49 | +4 | C→C | 18→19 | lists | structure_block、json_ld |
| bad_12_training | bad | 45 | 49 | +4 | C→C | 18→19 | lists | structure_block、json_ld |
| bad_13_slogan | bad | 40 | 40 | +0 | C→C | 18→18 | - | json_ld |
| bad_14_after_sales | bad | 45 | 49 | +4 | C→C | 18→19 | lists | structure_block、json_ld |
| bad_15_festival | bad | 40 | 40 | +0 | C→C | 18→18 | - | json_ld |
| good_01_geo_evidence | good | 87 | 87 | +0 | S→S | 73→86 | - | quotation_attribution、json_ld |
| good_02_data_pipeline | good | 77 | 77 | +0 | A→A | 72→79 | - | cite_sources、quotation_attribution、json_ld |
| good_03_ecommerce_conversion | good | 77 | 77 | +0 | A→A | 60→73 | - | quotation_attribution、json_ld |
| good_04_education_assessment | good | 82 | 82 | +0 | A→A | 78→92 | - | quotation_attribution、json_ld |
| good_05_finance_risk | good | 77 | 77 | +0 | A→A | 66→66 | - | cite_sources、json_ld |
| good_06_manufacturing_oee | good | 77 | 77 | +0 | A→A | 61→61 | - | cite_sources、json_ld |
| good_07_saas_onboarding | good | 82 | 82 | +0 | A→A | 48→48 | - | cite_sources、json_ld |
| good_08_saas_onboarding | good | 77 | 77 | +0 | A→A | 57→64 | - | cite_sources、quotation_attribution、json_ld |
| good_09_supplier_quality | good | 77 | 77 | +0 | A→A | 48→48 | - | cite_sources、json_ld |
| good_10_health_writing | good | 77 | 77 | +0 | A→A | 73→87 | - | cite_sources、quotation_attribution、json_ld |
| good_11_travel_expense | good | 77 | 77 | +0 | A→A | 42→42 | - | cite_sources、statistics_block、json_ld |
| good_12_data_compliance | good | 77 | 77 | +0 | A→A | 65→79 | - | cite_sources、quotation_attribution、statistics_block、json_ld |
| good_13_structured_interview | good | 77 | 77 | +0 | A→A | 60→67 | - | cite_sources、quotation_attribution、json_ld |
| good_14_family_budget | good | 77 | 77 | +0 | A→A | 60→60 | - | cite_sources、json_ld |
| good_15_learning_plan | good | 77 | 77 | +0 | A→A | 69→76 | - | cite_sources、quotation_attribution、json_ld |
| medium_01_geo_intro | medium | 60 | 70 | +10 | B→A | 30→30 | word_count、headings、faq | faq_block、json_ld |
| medium_02_dashboard | medium | 65 | 75 | +10 | B→A | 42→56 | word_count、headings、faq | faq_block、quotation_attribution、json_ld |
| medium_03_customer_service | medium | 62 | 72 | +10 | B→A | 27→27 | word_count、headings、faq | faq_block、json_ld |
| medium_04_homework | medium | 57 | 67 | +10 | B→B | 19→19 | word_count、headings、faq | faq_block、json_ld |
| medium_05_household_finance | medium | 57 | 67 | +10 | B→B | 21→21 | word_count、headings、faq | faq_block、json_ld |
| medium_06_inspection | medium | 57 | 67 | +10 | B→B | 28→42 | word_count、headings、faq | faq_block、quotation_attribution、json_ld |
| medium_07_saas_pricing | medium | 57 | 67 | +10 | B→B | 30→44 | word_count、headings、faq | faq_block、quotation_attribution、json_ld |
| medium_08_community_operation | medium | 57 | 67 | +10 | B→B | 19→19 | word_count、headings、faq | faq_block、json_ld |
| medium_09_store_display | medium | 55 | 65 | +10 | B→B | 26→26 | word_count、headings、faq | faq_block、json_ld |
| medium_10_project_retro | medium | 52 | 62 | +10 | C→B | 19→19 | word_count、headings、faq | faq_block、json_ld |
| medium_11_content_calendar | medium | 60 | 70 | +10 | B→A | 33→33 | word_count、headings、faq | faq_block、json_ld |
| medium_12_remote_weekly | medium | 52 | 62 | +10 | C→B | 19→19 | word_count、headings、faq | faq_block、json_ld |
| medium_13_procurement_negotiation | medium | 52 | 62 | +10 | C→B | 19→19 | word_count、headings、faq | faq_block、json_ld |
| medium_14_user_interview | medium | 52 | 62 | +10 | C→B | 30→44 | word_count、headings、faq | faq_block、quotation_attribution、json_ld |
| medium_15_time_management | medium | 52 | 62 | +10 | C→B | 19→19 | word_count、headings、faq | faq_block、json_ld |

## PWC 黄金用例

| 用例 | 提及 | 引用 | 引用排名 | 首次提及位置 | PWC | 可见度份额 | 通过 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| mention_at_start_cited | True | True | 1 | 0.0 | 41.32 | 0.8609 | PASS |
| mention_at_end_not_cited | True | False | - | 0.951 | 15.74 | 0.2969 | PASS |
| citation_only_via_marker | False | True | 1 | - | 29.0 | 0.7632 | PASS |
| absent_both | False | False | - | - | 0.0 | 0.0 | PASS |
| competitor_only | False | False | - | - | 0.0 | 0.0 | PASS |
| alias_mention | True | True | 1 | 0.0 | 32.0 | 1.0 | PASS |

## 说明

1. 基线只统计程序化分（README §5.3）；无 AI Key 时最终分等于程序化分，权重 1.0/0.0。
2. 优化器只做抽取式改写：首段拆分、分句转列表、FAQ 取原文首句、已有外链重组为参考来源、已有数字摘录为关键数据、已有引语补「原文写道」归属，并生成 JSON-LD/llms.txt 草稿；不新增来源、不改数值、不虚构说话人。
3. 差页面（<50）先补「内容要点」结构与 FAQ，再做方法增强；好页面（≥80）只做不损分的补强，且整页复评分不得下降（下降则整体回滚）。
4. 差页面基线最低 40 分，因为 README §5.3 的基准分是 40，D 级（<40）在现有口径下不可达。
5. 方法覆盖度按 README §2 报道增益（中值）加权，仅用于诊断与改写排序，不进入最终分。
