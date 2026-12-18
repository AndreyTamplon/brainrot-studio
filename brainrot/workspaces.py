"""Owner identities come from verified sessions or durable queue entries, never request fields."""

import re
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from threading import Lock

_owner: ContextVar[str | None] = ContextVar("workspace_owner", default=None)
_owner_id = re.compile(r"[0-9a-f]{64}")
_init_lock = Lock()


def user_id() -> str | None:
    return _owner.get()


def require_user() -> str:
    owner = user_id()
    if owner is None:
        raise RuntimeError("Нужно выбрать пользователя студии")
    return owner


@contextmanager
def scope(user_id: str):
    if not _owner_id.fullmatch(user_id):
        raise ValueError("Invalid workspace ID")
    token = _owner.set(user_id)
    try:
        yield
    finally:
        _owner.reset(token)


def ensure(user_id: str) -> None:
    from . import config

    with scope(user_id), _init_lock:
        _initialize(config.data_dir())


@lru_cache(maxsize=1024)
def _initialize(directory: Path):
    from . import store

    if directory.parent.is_symlink() or directory.is_symlink():
        raise ValueError("Invalid workspace directory")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in ("jobs", "media", "cache"):
        (directory / name).mkdir(mode=0o700, exist_ok=True)
    # Only the queue owner may recover "running" jobs during startup.
    store.init(recover=False)


def owners():
    """Enumerate initialized workspaces only. Legacy single-user files stay private."""
    from . import config

    base = config.DATA / "users"
    if not base.is_dir() or base.is_symlink():
        return
    for directory in base.iterdir():
        if (
            _owner_id.fullmatch(directory.name)
            and not directory.is_symlink()
            and (directory / "studio.sqlite").is_file()
        ):
            yield directory.name
