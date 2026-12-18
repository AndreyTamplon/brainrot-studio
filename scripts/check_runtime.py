"""Offline UI/API and real renderer smoke test. Requires an empty DATA_DIR."""

import asyncio
import json
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from PIL import Image

from brainrot import auth, config, media, quality, store, workspaces
from brainrot.app import app
from brainrot.schemas import RenderPlan


async def main():
    # Starting the application recovers jobs for every account. Reject all existing
    # state before entering the lifespan, even when the legacy root database is absent.
    if any(
        path.name not in {"jobs", "media", "cache"}
        or path.is_symlink()
        or not path.is_dir()
        or any(path.iterdir())
        for path in config.DATA.iterdir()
    ):
        raise RuntimeError("Use a fresh isolated DATA_DIR, never the user's workspace")
    if not (config.ROOT / "frontend/dist/index.html").is_file():
        raise RuntimeError("Build the UI with npm --prefix frontend run build before the check")

    with TestClient(app) as client:
        assert client.get("/api/health").json()["ok"]
        assert 'id="root"' in client.get("/").text
        assert client.get("/api/jobs").status_code == 401
        assert client.get("/media/studio.sqlite").status_code == 401
        try:
            with store.worker_lease():
                raise AssertionError("Second worker was not rejected")
        except RuntimeError:
            pass

        # Do not contact Keycloak, inherit an operator key or open a real browser session.
        owner = secrets.token_hex(32)
        user = {"id": owner, "name": "Runtime check", "email": "check@example.invalid"}
        client.cookies.set(auth.SESSION_COOKIE, auth.issue_session(user))
        assert client.get("/api/me").json() == user
        assert client.get("/api/settings").json()["has_key"] is False
        assert client.get("/media/studio.sqlite").status_code == 404
        with workspaces.scope(owner):
            result, check = await render_check()
        url = "/media/" + result["video"]
        assert client.get(url).status_code == 200
        assert client.post("/auth/logout").status_code == 200
        assert client.get(url).status_code == 401
    print(
        json.dumps({"uid": os.getuid(), "technical": result["technical"], "video": check}, indent=2)
    )


async def render_check():
    data = config.data_dir()
    bg, speech = data / "media/bg.mp4", data / "media/speech.wav"
    Image.new("RGBA", (200, 300), (235, 40, 70, 220)).save(data / "media/portrait.png")
    await media.command(
        "ffmpeg",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=640x360:rate=30",
        "-t",
        3,
        "-c:v",
        "libx264",
        bg,
    )
    await media.command(
        "ffmpeg",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=48000",
        "-t",
        1.5,
        speech,
    )
    script = {
        "scenes": [{"id": sid, "speaker_id": "a", "text": "Caption test"} for sid in ("s1", "s2")]
    }
    audio = {
        sid: {
            "path": "media/speech.wav",
            "duration": 1.5,
            "words": [
                {"word": "Caption", "start": 0.1, "end": 0.6},
                {"word": "test", "start": 0.6, "end": 1.4},
            ],
        }
        for sid in ("s1", "s2")
    }
    target = data / "jobs/render"
    target.mkdir()
    result = await media.render(
        script,
        {"a": {"name": "Test", "portrait": "media/portrait.png"}},
        {},
        audio,
        bg,
        RenderPlan(playback_speed=1.2),
        target,
        True,
    )
    check = quality.frame_audit(target / "video.mp4", result["timeline"], True)
    assert not check["issues"] and check["frames"] == 76
    assert result["technical"]["background_loops"] == 0
    assert store.usage()["calls"] == 0
    return result, check


if __name__ == "__main__":
    asyncio.run(main())
