"""收录复检：三类收录文件 + 关键页面，落库为可比对的历史。"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.alerts.policy import AlertThresholds
from app.alerts.rules import evaluate_indexing_change
from app.config import Settings
from app.core.redaction import redact_url
from app.crawler.errors import CrawlError
from app.crawler.fetcher import PageFetcher
from app.indexing.models import IndexingCheck
from app.indexing.validator import IndexingValidator
from app.schemas.indexing import (
    ALL_INDEXING_FILES,
    IndexingFileCheck,
    IndexingFileKind,
    IndexingPageCheck,
)

SOURCE_MANUAL = "manual"
SOURCE_SCHEDULED = "scheduled"


@dataclass(frozen=True)
class CheckOutcome:
    files: tuple[IndexingFileCheck, ...]
    pages: tuple[IndexingPageCheck, ...]
    status: str


def overall_status(
    files: tuple[IndexingFileCheck, ...] | list[IndexingFileCheck],
    pages: tuple[IndexingPageCheck, ...] | list[IndexingPageCheck],
) -> str:
    states = [item.accessible and item.valid for item in files]
    states.extend(item.accessible for item in pages)
    if not states:
        return "failed"
    if all(states):
        return "ok"
    if any(states):
        return "partial"
    return "failed"


async def check_pages(
    settings: Settings, urls: list[str], *, fetcher: PageFetcher | None = None
) -> list[IndexingPageCheck]:
    page_fetcher = fetcher or PageFetcher(settings)
    results: list[IndexingPageCheck] = []
    for url in urls:
        checked_at = datetime.now(UTC)
        try:
            response = await page_fetcher.fetch(url)
        except CrawlError as exc:
            results.append(
                IndexingPageCheck(
                    url=url,
                    accessible=False,
                    status_code=exc.status_code,
                    error_code=exc.code,
                    checked_at=checked_at,
                )
            )
            continue
        results.append(
            IndexingPageCheck(
                url=response.final_url,
                accessible=True,
                status_code=response.status_code,
                error_code=None,
                checked_at=checked_at,
            )
        )
    return results


async def run_checks(
    settings: Settings,
    site_url: str,
    *,
    key_pages: list[str] | None = None,
    files: list[IndexingFileKind] | None = None,
) -> CheckOutcome:
    kinds = files or list(ALL_INDEXING_FILES)
    file_checks = await IndexingValidator(settings).validate(site_url, kinds)
    page_checks = await check_pages(settings, list(key_pages or []))
    return CheckOutcome(
        files=tuple(file_checks),
        pages=tuple(page_checks),
        status=overall_status(file_checks, page_checks),
    )


def previous_check(session: Session, site_url: str, current_id: str) -> IndexingCheck | None:
    return session.scalars(
        select(IndexingCheck)
        .where(IndexingCheck.site_url == site_url, IndexingCheck.id != current_id)
        .order_by(IndexingCheck.created_at.desc())
        .limit(1)
    ).first()


def store_check(
    session: Session,
    *,
    site_url: str,
    outcome: CheckOutcome,
    source: str,
    schedule_id: str | None,
    thresholds: AlertThresholds,
) -> IndexingCheck:
    # 抓取可以用带凭据的原始 URL（仅在调用栈内存中），落库前统一剔除敏感查询参数。
    stored_site_url = redact_url(site_url)
    record = IndexingCheck(
        id=str(uuid.uuid4()),
        site_url=stored_site_url,
        status=outcome.status,
        source=source,
        schedule_id=schedule_id,
        files=[
            {**item.model_dump(mode="json"), "url": redact_url(item.url)}
            for item in outcome.files
        ],
        pages=[
            {**item.model_dump(mode="json"), "url": redact_url(item.url)}
            for item in outcome.pages
        ],
    )
    session.add(record)
    session.flush()
    evaluate_indexing_change(
        session,
        previous=previous_check(session, stored_site_url, record.id),
        current=record,
        thresholds=thresholds,
    )
    return record


def list_checks(
    session: Session, *, site_url: str | None, limit: int
) -> tuple[list[IndexingCheck], int]:
    statement = select(IndexingCheck)
    count_statement = select(func.count()).select_from(IndexingCheck)
    if site_url:
        statement = statement.where(IndexingCheck.site_url == site_url)
        count_statement = count_statement.where(IndexingCheck.site_url == site_url)
    items = list(
        session.scalars(
            statement.order_by(IndexingCheck.created_at.desc()).limit(limit)
        ).all()
    )
    total = int(session.scalar(count_statement) or 0)
    return items, total


def get_check(session: Session, check_id: str) -> IndexingCheck | None:
    return session.get(IndexingCheck, check_id)
