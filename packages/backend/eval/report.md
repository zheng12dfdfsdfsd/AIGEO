# GEO 算法评测报告

- 规则版本：`1.0.0`；算法版本：`1.1.0`
- 样例数：21（good 7 / medium 7 / bad 7）
- 指标口径：`programmatic_score` = README §5.3（上限 87）；`method_coverage` = README §2 九种方法按增益加权（仅诊断，不进最终分）。

## 分组基线

| 分组 | 数量 | 基线均值 | 基线区间 | 优化后均值 | 方法覆盖度(前→后) | 提升样例数 |
| --- | --- | --- | --- | --- | --- | --- |
| good | 7 | 79.9 | 77-87 | 79.9 | 65.4 → 65.4 | 0/7 |
| medium | 7 | 59.3 | 57-65 | 69.3 | 28.1 → 28.1 | 7/7 |
| bad | 7 | 44.3 | 40-45 | 44.3 | 17.4 → 17.4 | 0/7 |

## 关键词堆砌阈值校准

判定阈值：2-gram 密度 ≥ 10.0%（见 `constants.py`）。

| 分组 | 组内最大密度(%) | 触发堆砌样例数 |
| --- | --- | --- |
| good | 3.78 | 0/7 |
| medium | 7.67 | 0/7 |
| bad | 45.57 | 1/7 |

## 逐样例结果

| 样例 | 分组 | 基线 | 优化后 | Δ | 等级 | 方法覆盖度 | 命中规则 | 产物 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bad_01_product_intro | bad | 40 | 40 | +0 | C→C | 18→18 | - | json_ld |
| bad_02_company_intro | bad | 45 | 45 | +0 | C→C | 18→18 | - | json_ld |
| bad_03_service | bad | 45 | 45 | +0 | C→C | 18→18 | - | json_ld |
| bad_04_campaign | bad | 45 | 45 | +0 | C→C | 18→18 | - | json_ld |
| bad_05_contact | bad | 45 | 45 | +0 | C→C | 18→18 | - | json_ld |
| bad_06_opinion | bad | 45 | 45 | +0 | C→C | 13→13 | - | json_ld |
| bad_07_stuffing | bad | 45 | 45 | +0 | C→C | 19→19 | - | json_ld |
| good_01_geo_evidence | good | 87 | 87 | +0 | S→S | 73→73 | - | json_ld |
| good_02_data_pipeline | good | 77 | 77 | +0 | A→A | 72→72 | - | json_ld |
| good_03_ecommerce_conversion | good | 77 | 77 | +0 | A→A | 60→60 | - | json_ld |
| good_04_education_assessment | good | 82 | 82 | +0 | A→A | 78→78 | - | json_ld |
| good_05_finance_risk | good | 77 | 77 | +0 | A→A | 66→66 | - | json_ld |
| good_06_manufacturing_oee | good | 77 | 77 | +0 | A→A | 61→61 | - | json_ld |
| good_07_saas_onboarding | good | 82 | 82 | +0 | A→A | 48→48 | - | json_ld |
| medium_01_geo_intro | medium | 60 | 70 | +10 | B→A | 30→30 | word_count、headings、faq | faq_block、json_ld |
| medium_02_dashboard | medium | 65 | 75 | +10 | B→A | 42→42 | word_count、headings、faq | faq_block、json_ld |
| medium_03_customer_service | medium | 62 | 72 | +10 | B→A | 27→27 | word_count、headings、faq | faq_block、json_ld |
| medium_04_homework | medium | 57 | 67 | +10 | B→B | 19→19 | word_count、headings、faq | faq_block、json_ld |
| medium_05_household_finance | medium | 57 | 67 | +10 | B→B | 21→21 | word_count、headings、faq | faq_block、json_ld |
| medium_06_inspection | medium | 57 | 67 | +10 | B→B | 28→28 | word_count、headings、faq | faq_block、json_ld |
| medium_07_saas_pricing | medium | 57 | 67 | +10 | B→B | 30→30 | word_count、headings、faq | faq_block、json_ld |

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
2. 优化器只做抽取式改写（首段拆分、分句转列表、FAQ 取原文首句、JSON-LD/llms.txt 草稿），不生成未出现的数据或来源；字数、统计、引用、外链类缺口只给建议。
3. 差页面基线最低 40 分，因为 README §5.3 的基准分是 40，D 级（<40）在现有口径下不可达。
4. 方法覆盖度按 README §2 报道增益（中值）加权，仅用于诊断与改写排序，不进入最终分。
