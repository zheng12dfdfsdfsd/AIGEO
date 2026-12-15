"""可见度趋势：从既有快照派生时间序列、平台过滤与 limit。"""

from __future__ import annotations


def _question_set(client, domain: str = "example.com") -> tuple[str, str]:
    response = client.post(
        "/api/v1/measurement/question-sets",
        json={
            "name": "趋势问题集",
            "target_brand": "正飞",
            "target_domain": domain,
            "questions": [{"text": "GEO 优化服务哪家好？"}],
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    return body["id"], body["questions"][0]["id"]


def _manual(client, question_set_id: str, question_id: str, platform: str, answer: str):
    response = client.post(
        f"/api/v1/measurement/question-sets/{question_set_id}/manual-answers",
        json={
            "platform": platform,
            "answers": [
                {
                    "question_id": question_id,
                    "answer": answer,
                    "citations": ["https://example.com/case"],
                }
            ],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_trend_series_and_platform_filter(client) -> None:
    question_set_id, question_id = _question_set(client)
    _manual(
        client,
        question_set_id,
        question_id,
        "doubao",
        "正飞提供完整的 GEO 优化服务，案例见 https://example.com/case。",
    )
    _manual(
        client,
        question_set_id,
        question_id,
        "kimi",
        "这是一段没有提及目标品牌的通用回答。",
    )

    response = client.get(
        f"/api/v1/measurement/question-sets/{question_set_id}/trend"
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["question_set_id"] == question_set_id
    assert body["platform_filter"] == ["doubao", "kimi"]
    assert body["total"] == 2
    assert len(body["items"]) == 2
    first, second = body["items"]
    assert first["captured_at"] <= second["captured_at"]
    assert first["mention_rate"] == 1.0
    assert first["citation_rate"] == 1.0
    assert first["questions_count"] == 1
    assert first["visibility"] > 0
    assert first["avg_rank"] is not None
    assert second["mention_rate"] == 0.0
    assert second["avg_rank"] is None
    assert set(first["platforms"]) == {"doubao", "kimi"}

    filtered = client.get(
        f"/api/v1/measurement/question-sets/{question_set_id}/trend",
        params={"platforms": "doubao"},
    ).json()
    assert filtered["platform_filter"] == ["doubao"]
    assert filtered["total"] == 2
    assert filtered["items"][1]["mention_rate"] == 0.0

    latest = client.get(
        f"/api/v1/measurement/question-sets/{question_set_id}/trend",
        params={"limit": 1},
    ).json()
    assert latest["total"] == 1
    assert latest["items"][0]["snapshot_id"] == second["snapshot_id"]


def test_trend_empty_validation_and_not_found(client) -> None:
    question_set_id, _ = _question_set(client)
    empty = client.get(
        f"/api/v1/measurement/question-sets/{question_set_id}/trend"
    )
    assert empty.status_code == 200
    assert empty.json()["items"] == []
    assert empty.json()["total"] == 0
    assert empty.json()["platform_filter"] == []

    invalid = client.get(
        f"/api/v1/measurement/question-sets/{question_set_id}/trend",
        params={"platforms": "unknown"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"

    missing = client.get(
        "/api/v1/measurement/question-sets/missing/trend"
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "QUESTION_SET_NOT_FOUND"
