import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from cryptography.fernet import Fernet, InvalidToken
from dotenv import load_dotenv

from . import workspaces

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
DATA = Path(os.getenv("DATA_DIR", str(ROOT / "data"))).resolve()
PRESETS_DIR = Path(os.environ["PRESETS_DIR"]).resolve() if os.getenv("PRESETS_DIR") else None
DATA.mkdir(parents=True, exist_ok=True)
for directory in ("jobs", "media", "cache"):
    (DATA / directory).mkdir(exist_ok=True)

ORCHESTRATOR_MODEL = os.getenv("ORCHESTRATOR_MODEL", "xiaomi/mimo-v2.6-pro")
WRITER_MODEL = os.getenv("WRITER_MODEL", ORCHESTRATOR_MODEL)
SPECIALIST_MODEL = os.getenv("SPECIALIST_MODEL", "xiaomi/mimo-v2.6-flash")
AUDIO_REVIEW_MODEL = os.getenv("AUDIO_REVIEW_MODEL", "google/gemini-3.8-flash")
VISION_MODEL = os.getenv("VISION_MODEL", AUDIO_REVIEW_MODEL)
SCRIPT_REVIEW_MODEL = os.getenv("SCRIPT_REVIEW_MODEL", VISION_MODEL)
TTS_MODEL = os.getenv("TTS_MODEL", "fish-audio/s2.1-pro")
TOTAL_BUDGET = min(float(os.getenv("TOTAL_BUDGET_USD", "10")), 10.0)
RUN_BUDGET = min(float(os.getenv("MAX_RUN_COST_USD", "1.5")), TOTAL_BUDGET)


def data_dir() -> Path:
    """Standalone CLI tools keep DATA_DIR. Requests and workers always bind a verified owner."""
    owner = workspaces.user_id()
    return DATA / "users" / owner if owner is not None else DATA


def _cipher() -> Fernet:
    configured = os.getenv("STUDIO_MASTER_KEY_FILE")
    path = Path(configured or "/run/secrets/studio_master_key")
    if configured or path.exists():
        # A missing configured secret must not silently replace a deployment key.
        return Fernet(path.read_bytes().strip())
    # Local-only fallback. Atomic exclusive publication handles concurrent first writes.
    directory = DATA / ".secrets"
    directory.mkdir(mode=0o700, exist_ok=True)
    path = directory / "studio_master_key"
    if not path.exists():
        with NamedTemporaryFile(dir=directory) as tmp:
            tmp.write(Fernet.generate_key())
            tmp.flush()
            try:
                os.link(tmp.name, path)
            except FileExistsError:
                pass
    return Fernet(path.read_bytes().strip())


def _personal_key() -> tuple[str, float | None]:
    owner = workspaces.user_id()
    if owner is None:
        return "", None
    try:
        token = (data_dir() / "openrouter.enc").read_bytes()
        record = json.loads(_cipher().decrypt(token))
        if record["owner"] == owner:
            # Records written before personal budgets have no verified ceiling.
            return record["key"], record.get("ceiling")
    except (InvalidToken, OSError, ValueError, KeyError, TypeError):
        pass
    return "", None


def api_key() -> str:
    if workspaces.user_id() is None:
        # Legacy offline tools may read an operator-provided key. Never inherit it in HTTP.
        return os.getenv("OPENROUTER_API_KEY", "")
    return _personal_key()[0]


def key_ceiling() -> float | None:
    return _personal_key()[1]


def valid_key(key: str) -> bool:
    return (
        25 <= len(key) <= 512
        and key.isascii()
        and key.isprintable()
        and key.startswith("sk-or-")
        and " " not in key
    )


def save_key(key: str, *, ceiling: float | None = None) -> None:
    owner = workspaces.require_user()
    if not valid_key(key):
        raise ValueError("Некорректный ключ OpenRouter")
    record = json.dumps({"owner": owner, "key": key, "ceiling": ceiling}, allow_nan=False).encode()
    encrypted = _cipher().encrypt(record)
    directory = data_dir()
    with NamedTemporaryFile(dir=directory, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(encrypted)
            handle.flush()
            temporary.replace(directory / "openrouter.enc")
        finally:
            temporary.unlink(missing_ok=True)


def clear_key() -> None:
    workspaces.require_user()
    (data_dir() / "openrouter.enc").unlink(missing_ok=True)
