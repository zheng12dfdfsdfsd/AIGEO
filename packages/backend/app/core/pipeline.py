"""诊断流水线：抓取 → 解析 → 特征 → 规则评分（可叠加 AI 适配器）。"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta

from app.alerts.policy import thresholds_from_settings
from app.alerts.rules import evaluate_audit_score_change
from app.config import Settings
from app.core.audit_service import add_event
from app.core.redaction import redact_text, redact_url
from app.core.url_seal import UrlSealError, is_redacted_url, open_sealed_url
from app.crawler.errors import CrawlError
from app.crawler.fetcher import PageFetcher
from app.crawler.parser import parse_html
from app.db.models import Audit
from app.db.session import session_scope
from app.geo.features import ContentFeatures, extract_features
from app.geo.scoring import ScoreBundle, evaluate_features
from app.platforms.base import ChatPlatform
from app.platforms.registry import platform_from_env
from app.platforms.scoring import PlatformAssessment, assess
from app.schemas.audit import (
    AiInfo,
    AuditResult,
    FetchInfo,
    HeadingItem,
    KeywordItem,
    MethodsInfo,
    PageFeatures,
    RobotsInfo,
    ScoringInfo,
    ScoringWeights,
    TimingInfo,
)

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


class _UrlUnavailable(Exception):
    """任务地址不可执行：密文缺失、解密失败或只剩脱敏地址。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class AuditPipeline:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._fetcher = PageFetcher(settings)
        self._platform: ChatPlatform = platform_from_env()

    def _executable_url(self, audit: Audit) -> str:
        """解密可执行地址；任何失败都按不可执行处理，不回退到脱敏地址。"""
        sealed = audit.fetch_url_sealed
        seal_key = (self._settings.geo_url_seal_key or "").strip()
        if sealed:
            if not seal_key:
                raise _UrlUnavailable(
                    "URL_SEAL_KEY_MISSING", "未配置 GEO_URL_SEAL_KEY，无法解密可执行地址"
                )
            try:
                return open_sealed_url(sealed, seal_key)
            except UrlSealError as exc:
                raise _UrlUnavailable(
                    "URL_SEAL_DECRYPT_FAILED",
                    "可执行地址解密失败（密钥不匹配或密文被篡改），任务不可执行",
                ) from exc
        if is_redacted_url(audit.url):
            raise _UrlUnavailable("URL_SEAL_MISSING", "可执行地址缺失，任务不可执行")
        # 兼容历史数据与未配置密钥时的无凭据 URL：落库地址本身就是可执行地址。
        return audit.url

    async def execute(self, audit_id: str) -> None:
        started = time.monotonic()
        try:
            with session_scope() as session:
                audit = session.get(Audit, audit_id)
                if audit is None:
                    logger.error("任务不存在：%s", audit_id)
                    return
                url = self._executable_url(audit)
                self._stage(session, audit, "crawl", "开始抓取页面")
        except _UrlUnavailable as exc:
            logger.warning("任务 %s 地址不可执行：%s", audit_id, exc.code)
            self._fail(audit_id, exc.code, exc.message, False)
            return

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
            assessment = await assess(page.text, features, self._platform)
            bundle = evaluate_features(features, page.text, ai=assessment.to_ai_score())
            score_ms = int((time.monotonic() - score_started) * 1000)
            total_ms = int((time.monotonic() - started) * 1000)

            result = self._build_result(
                url=url,
                fetched=fetched,
                features=features,
                bundle=bundle,
                assessment=assessment,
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
        bundle: ScoreBundle,
        assessment: PlatformAssessment,
        timings: TimingInfo,
    ) -> AuditResult:
        robots = fetched.robots
        ai_info = AiInfo(
            provider=assessment.platform,
            mode=assessment.mode,
            model=assessment.model,
            degraded=assessment.degraded,
            reason=redact_text(assessment.reason) if assessment.reason else None,
            summary=assessment.summary,
            dimensions=assessment.dimensions,
        )
        return AuditResult(
            # 结果里的地址一律脱敏：数据库与接口都不能回显签名参数原值。
            url=redact_url(url),
            final_url=redact_url(fetched.final_url),
            fetched_at=_now(),
            fetch=FetchInfo(
                http_status=fetched.status_code,
                elapsed_ms=fetched.elapsed_ms,
                attempts=fetched.attempts,
                bytes=fetched.bytes_read,
                content_type=fetched.content_type,
                redirect_chain=[redact_url(item) for item in fetched.redirect_chain],
                robots=RobotsInfo(
                    allowed=robots.allowed,
                    status=robots.status,
                    robots_url=redact_url(robots.robots_url),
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
                final_score=bundle.final_score,
                programmatic_score=bundle.programmatic_score,
                ai_score=bundle.ai.score,
                max_programmatic_score=bundle.max_programmatic_score,
                grade=bundle.grade,
                grade_label=bundle.grade_label,
                rules_version=bundle.rules_version,
                scoring_version=bundle.scoring_version,
                weights=ScoringWeights(
                    programmatic=bundle.programmatic_weight, ai=bundle.ai_weight
                ),
                breakdown=[item.to_dict() for item in bundle.breakdown],
                issues=[item.to_dict() for item in bundle.issues],
                methods=MethodsInfo.model_validate(bundle.methods.to_dict()),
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
            audit.lease_expires_at = None
            add_event(
                session,
                audit,
                stage="done",
                status="succeeded",
                message=f"诊断完成，得分 {result.scoring.final_score}（{result.scoring.grade}）",
            )
            try:
                evaluate_audit_score_change(
                    session,
                    audit=audit,
                    thresholds=thresholds_from_settings(self._settings),
                )
            except Exception:
                # 告警失败不能影响诊断结果落库。
                logger.exception("诊断分数变化告警写入失败：%s", audit_id)

    def _fail(self, audit_id: str, code: str, message: str, retryable: bool) -> None:
        message = redact_text(message)
        with session_scope() as session:
            audit = session.get(Audit, audit_id)
            if audit is None:
                return
            audit.error_code = code
            audit.error_message = message
            audit.locked_by = None
            audit.locked_at = None
            audit.lease_expires_at = None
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
