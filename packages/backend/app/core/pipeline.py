"""诊断流水线：抓取 → 解析 → 特征 → 规则评分（可叠加 AI 适配器）。"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta

from app.ai.base import AiAssessment, AiProvider
from app.ai.registry import build_provider
from app.config import Settings
from app.core.audit_service import add_event
from app.crawler.errors import CrawlError
from app.crawler.fetcher import PageFetcher
from app.crawler.parser import parse_html
from app.db.models import Audit
from app.db.session import session_scope
from app.geo.features import ContentFeatures, extract_features
from app.geo.rules import RULES_VERSION, ScoreReport, combine_scores, grade_for, score_content
from app.schemas.audit import (
    AiInfo,
    AuditResult,
    FetchInfo,
    HeadingItem,
    KeywordItem,
    PageFeatures,
    RobotsInfo,
    ScoringInfo,
    ScoringWeights,
    TimingInfo,
)

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


class AuditPipeline:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._fetcher = PageFetcher(settings)
        self._provider: AiProvider = build_provider(settings)

    async def execute(self, audit_id: str) -> None:
        started = time.monotonic()
        with session_scope() as session:
            audit = session.get(Audit, audit_id)
            if audit is None:
                logger.error("任务不存在：%s", audit_id)
                return
            url = audit.url
            self._stage(session, audit, "crawl", "开始抓取页面")

        try:
            crawl_started = time.monotonic()
            fetched = await self._fetcher.fetch(url)
            crawl_ms = int((time.monotonic() - crawl_started) * 1000)

            with session_scope() as session:
                audit = session.get(Audit, audit_id)
                self._stage(session, audit, "parse", "抓取成功，开始解析")

            parse_started = time.monotonic()
            page = parse_html(fetched.html, fetched.final_url)
            features = extract_features(page)
            parse_ms = int((time.monotonic() - parse_started) * 1000)

            with session_scope() as session:
                audit = session.get(Audit, audit_id)
                self._stage(session, audit, "score", "解析完成，开始评分")

            score_started = time.monotonic()
            assessment = await self._assess(features, page.text)
            report = score_content(features)
            final_score, programmatic_weight, ai_weight = combine_scores(
                report.programmatic_score, assessment.score
            )
            grade, grade_label = grade_for(final_score)
            score_ms = int((time.monotonic() - score_started) * 1000)
            total_ms = int((time.monotonic() - started) * 1000)

            result = self._build_result(
                url=url,
                fetched=fetched,
                features=features,
                report=report,
                assessment=assessment,
                final_score=final_score,
                grade=grade,
                grade_label=grade_label,
                weights=(programmatic_weight, ai_weight),
                timings=TimingInfo(
                    crawl=crawl_ms, parse=parse_ms, score=score_ms, total=total_ms
                ),
            )
            self._finish(audit_id, result)
        except CrawlError as exc:
            logger.info("任务 %s 抓取失败：%s %s", audit_id, exc.code, exc.message)
            self._fail(audit_id, exc.code, exc.message, exc.retryable)
        except Exception:
            logger.exception("任务 %s 执行异常", audit_id)
            self._fail(audit_id, "INTERNAL_ERROR", "诊断执行失败，请稍后重试", False)

    async def _assess(self, features: ContentFeatures, text: str) -> AiAssessment:
        try:
            return await self._provider.assess(features, text)
        except Exception as exc:  # AI 不可用不能阻塞主流程，降级为本地规则
            logger.warning("AI 评分失败，已降级本地规则：%s", exc)
            return AiAssessment(
                provider=self._provider.name,
                mode="local_heuristic",
                model=self._provider.model,
                score=None,
                degraded=True,
                reason=f"AI 评分不可用，已回退本地规则（{exc.__class__.__name__}）",
            )

    def _stage(self, session, audit: Audit, stage: str, message: str) -> None:
        audit.stage = stage
        audit.updated_at = _now()
        add_event(session, audit, stage=stage, status="running", message=message)

    def _build_result(
        self,
        *,
        url: str,
        fetched,
        features: ContentFeatures,
        report: ScoreReport,
        assessment: AiAssessment,
        final_score: int,
        grade: str,
        grade_label: str,
        weights: tuple[float, float],
        timings: TimingInfo,
    ) -> AuditResult:
        robots = fetched.robots
        ai_info = AiInfo(
            provider=assessment.provider,
            mode="external" if assessment.score is not None else "local_heuristic",
            model=assessment.model,
            degraded=assessment.degraded,
            reason=assessment.reason,
            summary=assessment.summary,
            dimensions=assessment.dimensions,
        )
        return AuditResult(
            url=url,
            final_url=fetched.final_url,
            fetched_at=_now(),
            fetch=FetchInfo(
                http_status=fetched.status_code,
                elapsed_ms=fetched.elapsed_ms,
                attempts=fetched.attempts,
                bytes=fetched.bytes_read,
                content_type=fetched.content_type,
                redirect_chain=fetched.redirect_chain,
                robots=RobotsInfo(
                    allowed=robots.allowed,
                    status=robots.status,
                    robots_url=robots.robots_url,
                    reason=robots.reason,
                    crawl_delay=robots.crawl_delay,
                )
                if robots
                else RobotsInfo(
                    allowed=True,
                    status="disabled",
                    robots_url="",
                    reason="未执行 robots 检查",
                ),
            ),
            page=PageFeatures(
                title=features.title,
                description=features.description,
                canonical=features.canonical,
                lang=features.lang,
                word_count=features.word_count,
                chinese_chars=features.chinese_chars,
                english_words=features.english_words,
                paragraph_count=features.paragraph_count,
                effective_paragraph_count=features.effective_paragraph_count,
                avg_sentence_len=features.avg_sentence_len,
                heading_count=features.heading_count,
                h1_count=features.h1_count,
                h2_count=features.h2_count,
                h3_count=features.h3_count,
                list_count=features.list_count,
                link_count=features.link_count,
                external_link_count=features.external_link_count,
                internal_link_count=features.internal_link_count,
                image_count=features.image_count,
                image_with_alt_count=features.image_with_alt_count,
                table_count=features.table_count,
                faq_count=features.faq_count,
                has_daf=features.has_daf,
                daf_length=features.daf_length,
                has_statistics=features.has_stats,
                has_citation=features.has_citation,
                stats_markers=features.stats_markers,
                citation_markers=features.citation_markers,
                json_ld_types=features.json_ld_types,
                json_ld_block_count=features.json_ld_block_count,
                json_ld_invalid_count=features.json_ld_invalid_count,
                semantic_coverage=features.semantic_coverage,
                keyword_density=[
                    KeywordItem(term=term, count=count, density=density)
                    for term, count, density in features.keyword_density
                ],
                headings=[
                    HeadingItem(level=item.level, text=item.text)
                    for item in features.headings[:100]
                ],
                long_paragraph_ratio=features.long_paragraph_ratio,
                image_alt_ratio=features.image_alt_ratio,
                percent_mentions=features.percent_mentions,
            ),
            scoring=ScoringInfo(
                final_score=final_score,
                programmatic_score=report.programmatic_score,
                ai_score=assessment.score,
                max_programmatic_score=report.max_score,
                grade=grade,
                grade_label=grade_label,
                rules_version=RULES_VERSION,
                weights=ScoringWeights(
                    programmatic=weights[0], ai=weights[1]
                ),
                breakdown=[item.to_dict() for item in report.breakdown],
                issues=[item.to_dict() for item in report.issues],
            ),
            ai=ai_info,
            timings_ms=timings,
        )

    def _finish(self, audit_id: str, result: AuditResult) -> None:
        with session_scope() as session:
            audit = session.get(Audit, audit_id)
            if audit is None:
                return
            audit.status = "succeeded"
            audit.stage = "done"
            audit.score = result.scoring.final_score
            audit.grade = result.scoring.grade
            audit.ai_mode = result.ai.mode
            audit.rules_version = result.scoring.rules_version
            audit.result = result.model_dump(mode="json")
            audit.error_code = None
            audit.error_message = None
            audit.finished_at = _now()
            audit.locked_by = None
            audit.locked_at = None
            add_event(
                session,
                audit,
                stage="done",
                status="succeeded",
                message=f"诊断完成，得分 {result.scoring.final_score}（{result.scoring.grade}）",
            )

    def _fail(self, audit_id: str, code: str, message: str, retryable: bool) -> None:
        with session_scope() as session:
            audit = session.get(Audit, audit_id)
            if audit is None:
                return
            audit.error_code = code
            audit.error_message = message
            audit.locked_by = None
            audit.locked_at = None
            if retryable and audit.attempts < self._settings.worker_max_attempts:
                delay = min(60, 5 * 2 ** (audit.attempts - 1))
                audit.status = "queued"
                audit.stage = "queued"
                audit.next_attempt_at = _now() + timedelta(seconds=delay)
                audit.retry_count += 1
                add_event(
                    session,
                    audit,
                    stage="queued",
                    status="queued",
                    message=f"{message}；{delay} 秒后自动重试",
                )
            else:
                audit.status = "failed"
                audit.finished_at = _now()
                add_event(
                    session, audit, stage=audit.stage, status="failed", message=message
                )
