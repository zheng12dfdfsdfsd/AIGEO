"""竞品对比：从人工回答快照派生目标与竞品指标。"""

from __future__ import annotations

QUESTION = "推荐几家 GEO 优化平台"


def _create_question_set(client):
    response = client.post(
        "/api/v1/measurement/question-sets",
        json={
            "name": "GEO 平台对比",
            "target_brand": "正飞",
            "target_domain": "zhengfei.example",
            "aliases": ["正飞信息"],
            "competitors": [
                {"brand": "竞品A", "aliases": ["A 公司"], "domains": ["a.example"]}
            ],
            "questions": [{"text": QUESTION}],
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def test_competitors_from_manual_snapshot(client) -> None:
    question_set_id = _create_question_set(client)
    manual = client.post(
        f"/api/v1/measurement/question-sets/{question_set_id}/manual-answers",
        json={
            "platform": "manual",
            "answers": [
                {
                    "question": QUESTION,
                    "answer": "正飞提供 GEO 平台，竞品A 也提供类似能力。",
                    "citations": [
                        "https://zhengfei.example/geo",
                        "https://a.example/product",
                    ],
                }
            ],
        },
    )
    assert manual.status_code == 201
    snapshot_id = manual.json()["id"]

    response = client.get(
        f"/api/v1/measurement/question-sets/{question_set_id}/competitors"
    )
    assert response.status_code == 200
    body = response.json()
    assert body["snapshot_id"] == snapshot_id
    assert body["target_brand"] == "正飞"
    assert body["competitors"] == ["竞品A"]
    row = body["rows"][0]
    assert row["question"] == QUESTION
    assert row["target"]["mentioned"] is True
    assert row["target"]["mention_count"] >= 1
    assert row["target"]["citation_count"] == 1
    assert row["target"]["rank"] == 1
    assert 0 <= row["target"]["visibility"] <= 1
    competitor = row["competitors"][0]
    assert competitor["name"] == "竞品A"
    assert competitor["domain"] == "a.example"
    assert competitor["mentioned"] is True
    assert competitor["citation_count"] == 1
    assert competitor["rank"] == 2


def test_competitors_overlapping_alias_not_double_counted(client) -> None:
    created = client.post(
        "/api/v1/measurement/question-sets",
        json={
            "name": "重叠别名",
            "target_brand": "竞品科技",
            "target_domain": "jingpin.example",
            "aliases": ["竞品"],
            "competitors": [{"brand": "别家", "domains": ["other.example"]}],
            "questions": [{"text": QUESTION}],
        },
    )
    assert created.status_code == 201
    question_set_id = created.json()["id"]
    manual = client.post(
        f"/api/v1/measurement/question-sets/{question_set_id}/manual-answers",
        json={
            "platform": "manual",
            "answers": [
                {
                    "question": QUESTION,
                    "answer": "竞品科技提供 GEO 平台。",
                    "citations": ["https://jingpin.example/geo"],
                }
            ],
        },
    )
    assert manual.status_code == 201

    body = client.get(
        f"/api/v1/measurement/question-sets/{question_set_id}/competitors"
    ).json()
    target = body["rows"][0]["target"]
    assert target["mention_count"] == 1
    assert target["citation_count"] == 1
    assert target["rank"] == 1
    assert body["rows"][0]["competitors"][0]["mentioned"] is False


def test_competitors_not_found(client) -> None:
    missing = client.get(
        "/api/v1/measurement/question-sets/missing/competitors"
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "QUESTION_SET_NOT_FOUND"

    question_set_id = _create_question_set(client)
    unknown_snapshot = client.get(
        f"/api/v1/measurement/question-sets/{question_set_id}/competitors",
        params={"snapshot_id": "missing"},
    )
    assert unknown_snapshot.status_code == 404
    assert unknown_snapshot.json()["error"]["code"] == "SNAPSHOT_NOT_FOUND"
