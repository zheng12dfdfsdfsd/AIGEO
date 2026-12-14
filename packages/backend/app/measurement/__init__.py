"""GEO 测量模块：真实调用 AI 平台，测量品牌可见性。

能力边界（与 ARCHITECTURE §2/§6.2 对齐）：

- ``question_sets``：问题 + 目标品牌/域名/别名 + 可选竞品；
- ``PlatformCaller``：按环境变量选择平台，真实 HTTP 调用，带并发上限、限流、超时、重试；
- ``analysis``：提及率、引用率、首次出现位置、PWC、多品牌出现次序（README §1）；
- ``report``：问题集 × 平台 × 时间矩阵，两次快照对比；
- 无 Key 时不产生任何伪造结果：调用入口返回 ``PLATFORM_NOT_CONFIGURED``；
- 人工粘贴回答（``manual-answers``）走完全相同的分析口径。

建表见 ``packages/backend/alembic/versions/20261214_0002_measurement.py``。
"""

from __future__ import annotations
