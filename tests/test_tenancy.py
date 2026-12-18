"""Cross-account checks exercise the same session middleware as the browser."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from cryptography.fernet import Fernet

from brainrot import app, assets, config, engine, media, provider, store, workspaces

ALICE = "a" * 64
BOB = "b" * 64


def dummy_key(owner):
    return "sk-or-" + owner[:32]


def test_account_cannot_inherit_legacy_state(session_client, isolated_data, monkeypatch):
    legacy = store.create_job({"topic": "Old project"})
    (isolated_data / "media/private.mp4").write_bytes(b"legacy")
    assets.save_catalog({"backgrounds": [], "speakers": [{"id": "old"}]})
    monkeypatch.setenv("OPENROUTER_API_KEY", dummy_key(BOB))
    alice = session_client(ALICE)
    assert alice.get("/api/jobs").json() == []
    assert alice.get(f"/api/jobs/{legacy}").status_code == 404
    assert alice.get("/api/catalog").json() == {"backgrounds": [], "speakers": []}
    assert alice.get("/media/media/private.mp4").status_code == 404
    assert alice.get("/api/settings").json()["has_key"] is False
    assert "configured" not in alice.get("/api/health").json()
    assert store.get_job(legacy)["request"] == {"topic": "Old project"}
    assert config.api_key() == dummy_key(BOB)
    assert workspaces.user_id() is None
    with pytest.raises(ValueError):
        workspaces.ensure("../legacy")


def test_private_jobs_assets_and_usage(session_client):
    alice = session_client(ALICE)
    bob = session_client(BOB)
    workspaces.ensure(ALICE)
    with workspaces.scope(ALICE):
        root = config.data_dir()
        assets.append_asset("backgrounds", {"id": "bg", "duration": 30, "path": "media/bg.mp4"})
        assets.append_asset("speakers", {"id": "narrator", "name": "Personal"})
        for path in ("media/bg.mp4", "media/portrait.png", "cache/speech.mp3"):
            (root / path).write_bytes(b"Alice")
        job = store.create_job({"topic": "Only Alice", "background_id": "bg"})
        (root / "jobs" / job).mkdir()
        video = f"jobs/{job}/video.mp4"
        (root / video).write_bytes(b"Alice")
        store.update(job, status="ready", artifacts={"video": video, "quality": {"passed": True}})
        store.event(job, "producer", "done", {"text": "Personal"})
        store.reserve(job, "model", "test", 0.1, 1)
    assert alice.get("/api/settings").json()["usage"]["held"] == 0.1
    assert bob.get("/api/settings").json()["usage"]["held"] == 0
    assert bob.get("/api/catalog").json() == {"backgrounds": [], "speakers": []}
    assert bob.get("/api/jobs?summary=true").json() == []
    for path in ("media/bg.mp4", "cache/speech.mp3", video):
        assert alice.get("/media/" + path).content == b"Alice"
        assert bob.get("/media/" + path).status_code == 404
        assert bob.get(f"/media/users/{ALICE}/{path}").status_code == 404
    assert (
        bob.post(
            "/api/speakers", json={"name": "Bob", "portrait": "media/portrait.png"}
        ).status_code
        == 400
    )
    assert (
        bob.post(
            "/api/speakers", json={"name": "Bob", "voice_reference": "cache/speech.mp3"}
        ).status_code
        == 400
    )
    for suffix in ("", "/events", "/download", "/quality"):
        assert alice.get(f"/api/jobs/{job}{suffix}").status_code == 200
        assert bob.get(f"/api/jobs/{job}{suffix}").status_code == 404
    for action in ("cancel", "resume", "revisions"):
        response = bob.post(f"/api/jobs/{job}/{action}", json={"instructions": "change text"})
        assert response.status_code == 404
    assert alice.get(f"/api/jobs/{job}").json()["status"] == "ready"


def test_personal_keys_are_opaque_and_bound_to_owner(session_client, monkeypatch, tmp_path):
    master = tmp_path / "secret"
    master.write_bytes(Fernet.generate_key() + b"\n")
    monkeypatch.setenv("STUDIO_MASTER_KEY_FILE", str(master))
    monkeypatch.setenv("OPENROUTER_API_KEY", "legacy")
    real_client = httpx.AsyncClient

    def verify_key(request):
        assert str(request.url) == "https://openrouter.ai/api/v1/key"
        assert request.headers["authorization"] == "Bearer " + dummy_key(ALICE)
        return httpx.Response(200, json={"data": {"limit": 5, "limit_remaining": 4}})

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: real_client(transport=httpx.MockTransport(verify_key), **kw),
    )
    alice, bob = session_client(ALICE), session_client(BOB)
    key = dummy_key(ALICE)
    bad = alice.post("/api/settings/key", json={"key": [key]})
    assert bad.status_code == 422 and key not in bad.text
    result = alice.post("/api/settings/key", json={"key": key})
    assert result.json() == {"ok": True, "limit": 5, "remaining": 4}
    settings = alice.get("/api/settings")
    assert settings.json()["has_key"] and key not in settings.text
    assert not bob.get("/api/settings").json()["has_key"]
    with workspaces.scope(ALICE):
        token = config.data_dir() / "openrouter.enc"
        assert key.encode() not in token.read_bytes()
        assert token.stat().st_mode & 0o077 == 0
        assert provider.Gateway("job").headers()["Authorization"] == "Bearer " + key
    with workspaces.scope(BOB):
        (config.data_dir() / "openrouter.enc").write_bytes(token.read_bytes())
        assert not config.api_key()
        with pytest.raises(provider.ProviderError):
            provider.Gateway("job").headers()
        config.save_key(dummy_key(BOB))
    assert alice.delete("/api/settings/key").json() == {"ok": True}
    assert not token.exists()
    assert not alice.get("/api/settings").json()["has_key"]
    with workspaces.scope(BOB):
        assert config.api_key() == dummy_key(BOB)
    assert config.api_key() == "legacy"


def test_shared_presets_are_read_only_and_personal_submissions_are_independent(
    session_client, monkeypatch, tmp_path
):
    presets = tmp_path / "curated"
    for folder in ("media", "cache"):
        (presets / folder).mkdir(parents=True)
    for name in ("media/bg.mp4", "media/cover.jpg", "cache/voice.mp3", "media/unlisted.jpg"):
        (presets / name).write_bytes(b"shared")
    catalog = {
        "backgrounds": [
            {
                "id": "bg",
                "path": "media/bg.mp4",
                "thumbnail": "/media/media/cover.jpg",
                "duration": 120,
            }
        ],
        "speakers": [{"id": "s", "name": "Speaker", "voice_previews": {"ru": "cache/voice.mp3"}}],
    }
    (presets / "catalog.json").write_text(json.dumps(catalog))
    monkeypatch.setattr(config, "PRESETS_DIR", presets)
    monkeypatch.setattr(app, "queue", asyncio.Queue())

    async def probe(path):
        assert path == presets / "media/bg.mp4"
        return {"duration": 120}

    monkeypatch.setattr(media, "probe", probe)
    alice, bob = session_client(ALICE), session_client(BOB)
    assert alice.post("/api/speakers", json={"name": "Personal"}).status_code == 200
    assert len(alice.get("/api/catalog").json()["speakers"]) == 2
    assert bob.get("/api/catalog").json() == catalog
    assert json.loads((presets / "catalog.json").read_text()) == catalog
    assert bob.get("/media/media/unlisted.jpg").status_code == 404
    for file in ("media/bg.mp4", "media/cover.jpg", "cache/voice.mp3"):
        assert bob.get("/media/" + file).content == b"shared"
    ids = []
    for client, owner in ((alice, ALICE), (bob, BOB)):
        with workspaces.scope(owner):
            assert not (config.data_dir() / "media/bg.mp4").exists()
            config.save_key(dummy_key(owner))
        payload = {"topic": "Same subject", "background_id": "bg", "speaker_ids": ["s"]}
        headers = {"Idempotency-Key": "same-submission-key"}
        job = client.post("/api/jobs", json=payload, headers=headers)
        assert job.status_code == 201
        ids.append(job.json()["id"])
        assert app.queue.get_nowait() == (owner, ids[-1])
    assert ids[0] != ids[1]


async def test_worker_recovers_with_the_right_key_and_billing_scope(monkeypatch):
    legacy = store.create_job({"topic": "Legacy"})
    jobs = []
    for owner in (ALICE, BOB):
        workspaces.ensure(owner)
        with workspaces.scope(owner):
            config.save_key(dummy_key(owner))
            job = store.create_job({"topic": "My video"})
            store.update(job, status="running")
            workspaces.ensure(owner)
            assert store.get_job(job)["status"] == "running"
            jobs.append((owner, job))
    observed = []
    billing = []

    async def produce(job_id):
        observed.append((workspaces.user_id(), job_id))
        assert await asyncio.to_thread(config.api_key) == dummy_key(workspaces.require_user())
        store.reserve(job_id, "model", "test", 0.1, 1)
        store.update(job_id, status="ready")

    async def reconcile():
        billing.append((workspaces.user_id(), config.api_key()))

    monkeypatch.setattr(engine, "produce", produce)
    monkeypatch.setattr(provider, "reconcile_charges", reconcile)
    async with app.lifespan(app.app):
        await asyncio.wait_for(app.queue.join(), 5)
    assert observed == jobs
    assert sorted(billing) == [(owner, dummy_key(owner)) for owner in (ALICE, BOB)]
    for owner, job in jobs:
        with workspaces.scope(owner):
            assert store.usage()["calls"] == 1
            assert store.get_job(job)["status"] == "ready"
    assert store.get_job(legacy)["status"] == "queued"
    assert store.usage()["calls"] == 0
    assert workspaces.user_id() is None


def test_parallel_catalog_updates_preserve_all_items():
    def add(number):
        owner = ALICE if number % 2 == 0 else BOB
        workspaces.ensure(owner)
        with workspaces.scope(owner):
            assets.append_asset("speakers", {"id": number})

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(add, range(16)))
    for offset, owner in enumerate((ALICE, BOB)):
        with workspaces.scope(owner):
            assert sorted(s["id"] for s in assets.catalog()["speakers"]) == list(
                range(offset, 16, 2)
            )


def test_gateway_cannot_use_another_account_or_legacy_key(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", dummy_key(BOB))
    for owner in (ALICE, BOB):
        workspaces.ensure(owner)
        with workspaces.scope(owner):
            config.save_key(dummy_key(owner))
    with workspaces.scope(ALICE):
        gateway = provider.Gateway("job")
        assert gateway.headers()["Authorization"] == "Bearer " + dummy_key(ALICE)
    with workspaces.scope(BOB), pytest.raises(provider.ProviderError):
        gateway.headers()
    with pytest.raises(provider.ProviderError):
        gateway.headers()


async def test_same_id_cannot_cancel_another_accounts_running_task(monkeypatch):
    monkeypatch.setattr(app, "active", {})
    monkeypatch.setattr(app, "delayed", {})
    for owner in (ALICE, BOB):
        workspaces.ensure(owner)
        with workspaces.scope(owner):
            job = store.create_job({"topic": "Test"})
            with store.connection() as db:
                db.execute("UPDATE jobs SET id='same-id' WHERE id=?", (job,))
    task = asyncio.create_task(asyncio.sleep(60))
    try:
        app.active[(ALICE, "same-id")] = task
        with workspaces.scope(BOB):
            await app.cancel_job("same-id")
            assert store.get_job("same-id")["status"] == "cancelled"
        with workspaces.scope(ALICE):
            assert not task.cancelling()
            assert store.get_job("same-id")["status"] == "queued"
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def test_revoked_session_stops_event_stream(monkeypatch, owned_workspace):
    class Connected:
        async def is_disconnected(self):
            return False

    job = store.create_job({"topic": "Test"})
    monkeypatch.setattr(app.auth, "session_valid", lambda _request: False)
    stream = await app.events_stream(job, Connected())
    with pytest.raises(StopAsyncIteration):
        await anext(stream.body_iterator)


def test_budget_is_persistent_per_account_and_reserves_atomically(session_client):
    alice, bob = session_client(ALICE), session_client(BOB)
    settings = alice.get("/api/settings").json()
    assert settings["personal_budget"] == settings["max_total_budget"] == config.TOTAL_BUDGET
    assert settings["usage"]["limit"] == config.TOTAL_BUDGET
    result = alice.post("/api/settings/budget", json={"limit": 0.25}).json()
    assert result["ok"] and result["personal_budget"] == result["usage"]["limit"] == 0.25
    assert result["max_total_budget"] == config.TOTAL_BUDGET
    assert bob.get("/api/settings").json()["personal_budget"] == config.TOTAL_BUDGET
    with workspaces.scope(ALICE):
        store.init(recover=False)

    def try_reserve(index):
        with workspaces.scope(ALICE):
            try:
                store.reserve(f"job-{index}", "model", "test", 0.125, 1)
            except store.BudgetExceeded:
                return False
            return True

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(try_reserve, range(8))) == 2
    assert alice.get("/api/settings").json()["usage"]["held"] == 0.25
    assert bob.post("/api/settings/budget", json={"limit": 0}).json()["usage"]["limit"] == 0
    with workspaces.scope(BOB):
        with pytest.raises(store.BudgetExceeded):
            store.reserve("job", "model", "test", 0.001, 1)
        assert store.usage()["calls"] == 0
    assert alice.get("/api/settings").json()["personal_budget"] == 0.25


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"limit": -0.01},
        {"limit": config.TOTAL_BUDGET + 0.01},
        {"limit": True},
        {"limit": "1"},
        {"limit": None},
        {"limit": float("nan")},
        {"limit": float("inf")},
        {"limit": 1, "owner": BOB},
    ],
)
def test_invalid_budget_cannot_change_policy(session_client, body):
    alice = session_client(ALICE)
    response = alice.post(
        "/api/settings/budget",
        content=json.dumps(body),
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    assert alice.get("/api/settings").json()["personal_budget"] == config.TOTAL_BUDGET


def test_key_ceiling_respects_paid_and_pending_charges_on_reconnect(session_client, monkeypatch):
    metadata = {"limit": 2, "limit_remaining": 0.5}
    real_client = httpx.AsyncClient

    def verify_key(request):
        assert str(request.url) == "https://openrouter.ai/api/v1/key"
        return httpx.Response(200, json={"data": metadata})

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: real_client(transport=httpx.MockTransport(verify_key), **kw),
    )
    alice, bob = session_client(ALICE), session_client(BOB)
    workspaces.ensure(ALICE)
    with workspaces.scope(ALICE):
        charge = store.reserve("prior", "model", "test", 0.5, 1)
        store.settle(charge, 0.25)
        store.reserve("pending", "model", "test", 0.125, 1)

    def connect():
        result = alice.post("/api/settings/key", json={"key": dummy_key(ALICE)})
        assert result.json() == {
            "ok": True,
            "limit": metadata["limit"],
            "remaining": metadata.get("limit_remaining"),
        }
        settings = alice.get("/api/settings").json()
        assert settings["usage"]["spent"] == 0.25 and settings["usage"]["held"] == 0.125
        return settings["usage"]["limit"]

    assert connect() == 0.75
    with workspaces.scope(ALICE), pytest.raises(store.BudgetExceeded):
        store.reserve("another", "model", "test", 0.4, 1)
    assert bob.get("/api/settings").json()["usage"]["limit"] == config.TOTAL_BUDGET
    assert alice.post("/api/settings/budget", json={"limit": 0.5}).json()["usage"]["limit"] == 0.5
    assert alice.delete("/api/settings/key").status_code == 200
    assert connect() == 0.5
    assert alice.get("/api/settings").json()["personal_budget"] == 0.5
    raised = alice.post("/api/settings/budget", json={"limit": config.TOTAL_BUDGET}).json()
    assert raised["usage"]["limit"] == 0.75
    metadata = {"limit": 2, "usage": 1.75}
    assert connect() == 0.5
    metadata = {"limit": 2, "limit_remaining": 0, "usage": 0}
    assert connect() == 0.25
    metadata = {"limit": 2, "limit_remaining": 3}
    assert connect() == 2.25
    metadata = {"limit": 10, "limit_remaining": 10}
    assert connect() == config.TOTAL_BUDGET
