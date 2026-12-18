import time

import pytest

from brainrot import store, workspaces

ALICE = "a" * 64
BOB = "b" * 64


def test_draft_lifecycle_and_ownership(session_client):
    alice = session_client(ALICE)
    bob = session_client(BOB)
    response = alice.post("/api/drafts", json={"topic": "Я"})
    assert response.status_code == 201
    draft = response.json()
    assert draft["topic"] == "Я" and draft["updated"] > 0
    assert draft["speaker_ids"] == [] and draft["background_id"] == ""
    assert draft["duration"] == 45 and draft["language"] == "ru"
    assert draft["subtitles"] and draft["instructions"] == ""
    path = "/api/drafts/" + draft["id"]
    assert bob.get("/api/drafts").json() == []
    assert bob.put(path, json={"topic": "Свой текст"}).status_code == 404
    assert bob.delete(path).status_code == 404
    assert alice.get("/api/drafts").json() == [draft]

    other = alice.post("/api/drafts", json={"topic": "Следующая идея"}).json()
    form = {
        "topic": "A first flight",
        "speaker_ids": ["one", "two"],
        "background_id": "unavailable",
        "instructions": "Tell a story",
        "subtitles": False,
        "language": "en",
        "duration": 30,
    }
    updated = alice.put(path, json=form).json()
    assert updated == {**form, "id": draft["id"], "updated": updated["updated"]}
    assert updated["updated"] >= draft["updated"]
    assert alice.get("/api/drafts").json() == [updated, other]
    assert alice.delete(path).json() == {"ok": True}
    assert alice.delete(path).status_code == 404
    assert alice.get("/api/drafts").json() == [other]
    with workspaces.scope(ALICE):
        assert store.list_jobs() == []
        assert store.usage()["calls"] == 0


@pytest.mark.parametrize(
    "fields",
    [
        {"topic": ""},
        {"topic": "  "},
        {"topic": "x" * 801},
        {"id": "client-supplied"},
        {"budget": 1},
        {"speaker_ids": ["1", "2", "3", "4"]},
        {"speaker_ids": ["1", "1"]},
        {"language": "fr"},
        {"duration": 91},
        {"instructions": "x" * 2501},
    ],
)
def test_invalid_draft(session_client, fields):
    client = session_client(ALICE)
    response = client.post("/api/drafts", json={"topic": "Test", **fields})
    assert response.status_code == 422
    assert client.get("/api/drafts").json() == []


def seed_job(status, seconds, *, age_days=1):
    job = store.create_job({"topic": "Test"})
    created = time.time() - age_days * 86400
    with store.connection() as db:
        db.execute(
            "UPDATE jobs SET status=?, created=?, updated=? WHERE id=?",
            (status, created, created + seconds, job),
        )
    return job


def test_stats_are_scoped_and_do_not_multiply_costs_by_events(session_client):
    alice = session_client(ALICE)
    bob = session_client(BOB)
    workspaces.ensure(ALICE)
    with workspaces.scope(ALICE):
        ready = seed_job("ready", 10)
        failed = seed_job("failed", 20)
        seed_job("needs_review", 60)
        seed_job("running", 80)
        pending = seed_job("queued", 0)
        cancelled = seed_job("cancelled", 90)
        old = seed_job("ready", 45, age_days=31)
        for job, amount, tokens in [
            (ready, 0.1, 100),
            (ready, 0.2, 200),
            (failed, 0.3, 60),
            (cancelled, 0.4, 40),
            (old, 0.1, 99),
        ]:
            charge = store.reserve(job, "example", "chat", amount, 2)
            store.settle(charge, amount, tokens=tokens)
        store.reserve(pending, "example", "chat", 0.15, 2)
        for kind in ("retry_scheduled", "retry_scheduled", "review_retry", "render"):
            store.event(ready, "producer", kind, {})
        store.event(old, "producer", "retry_scheduled", {})
    assert alice.get("/api/stats").json() == pytest.approx(
        {
            "days": 30,
            "total": 6,
            "completed": 3,
            "ready": 1,
            "failed": 1,
            "needs_review": 1,
            "active": 2,
            "cancelled": 1,
            "spent": 1,
            "held": 0.15,
            "calls": 5,
            "tokens": 400,
            "retries": 2,
            "success_rate": 1 / 3,
            "cost_per_ready": 0.6,
            "avg_seconds": 30,
            "p95_seconds": 60,
            "avg_tokens": 120,
        }
    )
    assert alice.get("/api/stats?days=365").json()["total"] == 7
    empty = bob.get("/api/stats?days=1").json()
    for key in ("total", "spent", "held", "tokens", "retries", "calls"):
        assert empty[key] == 0
    for key in ("avg_seconds", "p95_seconds", "cost_per_ready", "avg_tokens", "success_rate"):
        assert empty[key] is None


def test_stats_cover_more_than_one_history_page(session_client):
    alice = session_client(ALICE)
    workspaces.ensure(ALICE)
    with workspaces.scope(ALICE), store.connection() as db:
        start = time.time() - 300
        db.executemany(
            """INSERT INTO jobs(id, created, updated, status, stage, request)
               VALUES (?, ?, ?, 'failed', 'test', '{}')""",
            [(str(i), start, start + i) for i in range(1, 121)],
        )
    stats = alice.get("/api/stats?days=1").json()
    assert stats["completed"] == stats["total"] == 120
    assert stats["p95_seconds"] == 114
    assert stats["cost_per_ready"] is None
    assert stats["success_rate"] == 0
    for days in (0, 366):
        assert alice.get(f"/api/stats?days={days}").status_code == 422
