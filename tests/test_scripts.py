"""Offline checks for CLI session handling. No acceptance job is submitted."""

import json
from types import SimpleNamespace

import httpx
import pytest

from brainrot import config
from scripts import acceptance, check_runtime

TOKEN = "S" * 43
OWNER = "a" * 64


@pytest.fixture
def options(tmp_path):
    return SimpleNamespace(
        url="http://localhost:8000",
        report=tmp_path / "report.json",
        timeout=1,
        cases="ru-solo-15",
        max_cost=1.5,
    )


@pytest.fixture
def mock_local_api(monkeypatch):
    client = httpx.AsyncClient
    monkeypatch.setenv("STUDIO_SESSION", TOKEN)

    def install(respond):
        def receive(request):
            assert request.method == "GET"
            assert request.url.host == "localhost" and TOKEN not in str(request.url)
            assert request.headers["Cookie"] == f"brainrot_session={TOKEN}"
            return respond(request)

        def make_client(**kw):
            assert kw["trust_env"] is False
            assert kw["follow_redirects"] is False
            return client(transport=httpx.MockTransport(receive), **kw)

        monkeypatch.setattr(httpx, "AsyncClient", make_client)

    return install


def test_only_local_origins_can_receive_session():
    for url in ("http://127.0.0.1:8000", "http://localhost", "https://[::1]:4000"):
        assert acceptance.local_origin(url + "/") == url
    for url in (
        "http://example.org",
        "https://localhost.example.org",
        "http://localhost@example.org",
        "http://localhost:0",
        "http://127.0.0.1:65536",
        "http://[::1]/path",
        "http://localhost?to=remote",
    ):
        with pytest.raises(ValueError, match="origin"):
            acceptance.local_origin(url)


async def test_missing_session_makes_no_request(options, monkeypatch):
    monkeypatch.delenv("STUDIO_SESSION", raising=False)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: pytest.fail("No network"))
    with pytest.raises(ValueError, match="STUDIO_SESSION"):
        await acceptance.main(options)


@pytest.mark.parametrize("failure", ["redirect", "expired", "echo", "transport"])
async def test_session_never_logged_on_failure(failure, options, mock_local_api, capsys):
    def respond(request):
        if failure == "redirect":
            return httpx.Response(302, headers={"Location": "https://example.org/" + TOKEN})
        if failure == "expired":
            return httpx.Response(401, text=TOKEN)
        if failure == "echo":
            return httpx.Response(200, json={"id": OWNER, "error": TOKEN})
        raise httpx.ReadTimeout(TOKEN)

    mock_local_api(respond)
    with pytest.raises((RuntimeError, ConnectionError)) as exc:
        await acceptance.main(options)
    out, err = capsys.readouterr()
    assert TOKEN not in str(exc.value) + out + err
    assert not options.report.exists()


async def test_resume_only_for_report_owner(options, mock_local_api, capsys):
    def respond(request):
        if request.url.path == "/api/me":
            return httpx.Response(200, json={"id": OWNER})
        assert request.headers["X-Studio-User"] == OWNER
        if request.url.path == "/api/settings":
            return httpx.Response(200, json={"usage": {"spent": 0.1, "held": 0, "limit": 1}})
        assert request.url.path == "/api/jobs/previous"
        return httpx.Response(
            200,
            json={
                "status": "ready",
                "stage": "complete",
                "usage": {"spent": 0.1},
                "artifacts": {},
                "updated": 42,
                "error": None,
            },
        )

    mock_local_api(respond)
    report = {"cases": {options.cases: {"id": "previous"}}, "owner": "b" * 64}
    options.report.write_text(json.dumps(report))
    with pytest.raises(RuntimeError, match="separate"):
        await acceptance.main(options)
    report["owner"] = OWNER
    options.report.write_text(json.dumps(report))
    assert await acceptance.main(options) == 0
    assert json.loads(options.report.read_text())["passed"]
    out, err = capsys.readouterr()
    assert TOKEN not in options.report.read_text() + out + err


async def test_runtime_refuses_existing_accounts_before_recovery(monkeypatch, tmp_path):
    root = tmp_path / "real-studio"
    account = root / "users" / OWNER
    account.mkdir(parents=True)
    (account / "studio.sqlite").touch()
    monkeypatch.setattr(config, "DATA", root)
    monkeypatch.setattr(check_runtime, "TestClient", lambda *a: pytest.fail("No startup"))
    with pytest.raises(RuntimeError, match="isolated DATA_DIR"):
        await check_runtime.main()
    assert not (root / "worker.lock").exists()
