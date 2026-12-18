import pytest
from fastapi.testclient import TestClient

from brainrot import config, store, workspaces


@pytest.fixture(autouse=True)
def isolated_data(tmp_path, monkeypatch):
    for directory in ("jobs", "media", "cache"):
        (tmp_path / directory).mkdir()
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(config, "PRESETS_DIR", None)
    monkeypatch.delenv("STUDIO_MASTER_KEY_FILE", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    store.init()
    return tmp_path


@pytest.fixture
def owned_workspace(isolated_data):
    owner = "a" * 64
    workspaces.ensure(owner)
    with workspaces.scope(owner):
        yield config.data_dir()


@pytest.fixture
def session_client(isolated_data):
    """Real session cookies without starting any background worker or making OIDC requests."""
    from brainrot import auth
    from brainrot.app import app

    clients = []

    def make_client(uid):
        token = auth.issue_session({"id": uid, "name": "Test", "email": "test@example.com"})
        client = TestClient(app)
        client.cookies.set(auth.SESSION_COOKIE, token)
        clients.append(client)
        return client

    yield make_client
    for client in clients:
        client.close()
