"""Small paid OpenRouter benchmark. Run only with an isolated DATA_DIR."""
import asyncio
import json
import time
from pathlib import Path

from brainrot import assets, config, store
from brainrot.engine import Production
from brainrot.provider import ProviderError, extract_json
from brainrot.schemas import JobRequest, Script

CASES = [
    ("count", "Из ста участников двадцать выбрали велосипед.", "двадцать", "сорок"),
    ("unit", "Длина маршрута составила пять километров.", "километров", "метров"),
    ("scope", "Только в первой группе все выбрали велосипед.", "Только в первой группе", "Во всех группах"),
]


def project(topic, evidence, duration=15):
    request = JobRequest(topic=topic, background_id="fixture", speaker_ids=["n"],
                         duration=duration, budget=0.5).model_dump()
    url = "https://example.org/fixture"
    return Production(store.create_job(request, artifacts={
        "research": {"summary": evidence, "sources": [{"url": url}]},
        "search_results": [{"annotations": [{"url": url, "excerpt": evidence}]}],
    }))


async def review(name, fact, original, replacement, wrong):
    p = project("Перескажи результаты вымышленного школьного опроса о поездках на велосипеде.", fact)
    line = fact.replace(original, replacement) if wrong else fact
    script = Script(title="Велосипед", hook="Опрос", scenes=[
        {"id": "s1", "speaker_id": "n", "text": "Что показал школьный опрос о поездках на велосипеде?"},
        {"id": "s2", "speaker_id": "n", "text": line},
    ])
    saved = await p.save_script(script.model_dump_json())
    assert saved.get("saved"), saved
    # Short-circuit only speech synthesis, downstream of the real review.
    p.artifacts.update(audio_complete=saved["script_hash"], audio_duration=15)
    start = time.monotonic()
    result = await p.start_audio()
    elapsed = time.monotonic() - start
    usage = store.usage(p.id, include_entries=False)
    row = dict(case=name, wrong=wrong, fact=fact, line=line, seconds=round(elapsed, 3),
               review=p.artifacts["script_review"], **usage)
    if result.get("state") == "cached":
        start = time.monotonic()
        assert (await p.start_audio())["state"] == "cached"
        row["repeat_ms"] = round((time.monotonic() - start) * 1000, 3)
        row["repeat_calls"] = store.usage(p.id)["calls"] - usage["calls"]
    return row


async def write(duration):
    p = project("Как организовать обмен книгами в классе?", "Ученик приносит книгу, выбирает другую и отмечает обмен в журнале.", duration)
    prompt = ("Write a Russian script. Use scene ids s1, s2, etc and speaker_id n. "
              "Use a hook, concrete example, joke and crisp ending. Initially estimate "
              "2.2 spoken words per second. Prefer 2-3 scenes for 15 seconds and 4-8 for "
              "longer videos. Return JSON only. " + store.dumps(p.request) +
              store.dumps(p.artifacts["research"]))
    start = time.monotonic()
    response = await p.gateway.chat(config.WRITER_MODEL, [{"role": "user", "content": prompt}],
                                    "writer", schema=Script.model_json_schema(), max_tokens=1700)
    script = Script.model_validate(extract_json(response["content"]))
    saved = await p.save_script(script.model_dump_json())
    return dict(duration=duration, words=sum(len(s.text.split()) for s in script.scenes),
                target=round(2.2 * duration), seconds=round(time.monotonic()-start, 3),
                saved=saved, script=script.model_dump(), **store.usage(p.id, include_entries=False))


async def main():
    if config.DATA != Path("/tmp/brainrot-experiments") or not 0.15 <= config.TOTAL_BUDGET <= 0.5:
        raise SystemExit("Use isolated DATA_DIR and TOTAL_BUDGET_USD=0.5")
    store.init()
    assets.save_catalog({"backgrounds": [], "speakers": [{"id": "n", "name": "Рассказчик"}]})
    print(json.dumps({"writer": config.WRITER_MODEL, "reviewer": config.SCRIPT_REVIEW_MODEL}))
    for fn, args in ([(review, (*case, wrong)) for case in CASES for wrong in (False, True)]
                     + [(write, (seconds,)) for seconds in (15, 30, 60)]):
        try:
            row = await fn(*args)
        except (ProviderError, ValueError) as exc:
            print(json.dumps({"error": str(exc)[:240], "case": args[0]}, ensure_ascii=False))
            if store.usage()["held"] or fn == write:
                break
            continue
        print(json.dumps(row, ensure_ascii=False), flush=True)
        if row["held"]:
            break
    print(json.dumps({"total": store.usage(include_entries=False)}))


if __name__ == "__main__":
    asyncio.run(main())
