"""多进程并发保护：数据库级唯一活跃轮换记录与发布条件更新。"""

from __future__ import annotations

import asyncio
import multiprocessing
import time
from datetime import UTC, datetime

from cryptography.fernet import Fernet
from sqlalchemy import func, select

from app.admin.models import UrlSealRotation
from app.config import get_settings
from app.core.url_seal import seal_url
from app.db.models import Audit
from app.db.session import session_scope
from app.rewrites.models import Rewrite, RewritePublication

CTX = multiprocessing.get_context("spawn")
OLD_KEY = "W-0AVBqgY9zVUd18DMlb701H5MVKbiHZ0fk2tTMtkoY="


def _seed_audits(count: int) -> None:
    now = datetime.now(UTC)
    with session_scope() as session:
        for index in range(count):
            session.add(
                Audit(
                    id=f"audit-{index}",
                    url=f"https://example.com/{index}",
                    normalized_url=f"https://example.com/{index}",
                    fetch_url_sealed=seal_url(
                        f"https://example.com/{index}?token=SECRET", OLD_KEY
                    ),
                    status="succeeded",
                    stage="done",
                    ai_mode="local_heuristic",
                    rules_version="1.0.0",
                    created_at=now,
                    updated_at=now,
                )
            )


def _slow_reencrypt():
    import app.admin.service as service

    original = service._reencrypt

    def wrapped(*args, **kwargs):
        # 让抢占成功的一方在释放写事务前停留，确保另一方在活跃窗口内发起抢占。
        time.sleep(0.8)
        return original(*args, **kwargs)

    service._reencrypt = wrapped


def _rotate_worker(barrier, new_key: str, queue) -> None:
    from app.admin.service import RotateInProgress, rotate_key
    from app.config import get_settings

    _slow_reencrypt()
    barrier.wait()
    try:
        result = rotate_key(get_settings(), new_key=new_key, dry_run=False)
        queue.put(("ok", result.rotated))
    except RotateInProgress:
        queue.put(("conflict", 0))
    except Exception as exc:  # pragma: no cover - 失败时把异常类型带回主进程
        queue.put(("error", repr(exc)))


def _publish_worker(barrier, rewrite_id: str, queue) -> None:
    from app.config import get_settings
    from app.rewrites.service import (
        PublishInProgress,
        RewriteNotReviewable,
        publish_rewrite,
    )
    from app.schemas.rewrite import RewritePublishRequest

    async def run():
        return await publish_rewrite(
            get_settings(),
            rewrite_id=rewrite_id,
            payload=RewritePublishRequest(method="file_export", file_path="race/result.md"),
        )

    barrier.wait()
    try:
        result = asyncio.run(run())
        queue.put(("ok", result.status))
    except (PublishInProgress, RewriteNotReviewable):
        queue.put(("conflict", ""))
    except Exception as exc:  # pragma: no cover
        queue.put(("error", repr(exc)))


def _collect(processes, queue) -> list[tuple]:
    for process in processes:
        process.join(timeout=30)
        assert process.exitcode == 0
    return [queue.get(timeout=10) for _ in processes]


def test_concurrent_rotation_only_one_wins(client) -> None:
    _seed_audits(60)
    new_key = Fernet.generate_key().decode()
    barrier = CTX.Barrier(2)
    queue = CTX.Queue()
    processes = [
        CTX.Process(target=_rotate_worker, args=(barrier, new_key, queue))
        for _ in range(2)
    ]
    for process in processes:
        process.start()
    results = _collect(processes, queue)

    kinds = sorted(item[0] for item in results)
    assert kinds == ["conflict", "ok"], results

    with session_scope() as session:
        running = session.scalar(
            select(func.count())
            .select_from(UrlSealRotation)
            .where(UrlSealRotation.status == "running")
        )
        assert running == 0
        finalized = session.scalars(select(UrlSealRotation)).all()
        assert len(finalized) == 1
        assert finalized[0].status == "succeeded"
        assert finalized[0].rotated == 60


def test_concurrent_publish_only_one_wins(
    client, monkeypatch, tmp_path, sample_site: str
) -> None:
    monkeypatch.setenv("PUBLISH_ALLOWED_DIR", str(tmp_path / "published"))
    get_settings.cache_clear()

    created = client.post(
        "/api/v1/rewrites",
        json={"source_type": "page", "page_url": f"{sample_site}/article"},
    )
    assert created.status_code == 201
    rewrite_id = created.json()["id"]
    adopted = client.patch(
        f"/api/v1/rewrites/{rewrite_id}", json={"status": "adopted"}
    )
    assert adopted.status_code == 200

    barrier = CTX.Barrier(2)
    queue = CTX.Queue()
    processes = [
        CTX.Process(target=_publish_worker, args=(barrier, rewrite_id, queue))
        for _ in range(2)
    ]
    for process in processes:
        process.start()
    results = _collect(processes, queue)

    kinds = sorted(item[0] for item in results)
    assert kinds == ["conflict", "ok"], results

    with session_scope() as session:
        rewrite = session.get(Rewrite, rewrite_id)
        assert rewrite is not None
        assert rewrite.status == "published"
        assert rewrite.publish_claimed_at is None
        publications = session.scalar(
            select(func.count())
            .select_from(RewritePublication)
            .where(RewritePublication.rewrite_id == rewrite_id)
        )
        assert publications == 1
    assert (tmp_path / "published" / "race" / "result.md").exists()
    get_settings.cache_clear()
