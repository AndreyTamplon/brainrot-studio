import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowRight,
  Clapperboard,
  AudioLines,
  Subtitles,
  ImagePlus,
  CheckCheck,
  Images,
  ChevronDown,
  ArrowLeft,
  LogOut,
  Check,
  CheckCircle2,
  Circle,
  Download,
  ExternalLink,
  Film,
  Loader2,
  MessageSquare,
  Plus,
  RefreshCw,
  SlidersHorizontal,
  Square,
  Users,
  WandSparkles,
  X,
} from "lucide-react";
import type {
  Background,
  Catalog,
  Job,
  JobSummary,
  JobEvent,
  Settings,
  Speaker,
} from "./types";
import { Session } from "./Session";
import {
  Workspace,
  History,
  Gallery,
  Statistics,
  type Page,
} from "./Workspace";
import type { Author, Draft, Brief } from "./types";
import "./style.css";
import "./studio.css";
import { api, isTransientError, post } from "./api";
const money = (n = 0) => "$" + n.toFixed(3);
const available = ({ usage }: Settings) =>
  Math.max(0, usage.limit - usage.spent - usage.held);
const labels: Record<string, string> = {
  queued: "В очереди",
  running: "В работе",
  ready: "Готово",
  failed: "Ошибка",
  cancelled: "Остановлен",
  interrupted: "Прерван",
  needs_review: "Нужна проверка",
};
const agents: Record<string, string> = {
  producer: "Продюсер",
  researcher: "Исследователь",
  research_search: "Поиск",
  writer: "Сценарист",
  visual_producer: "Визуализатор",
  speech: "Озвучка",
  editor: "Монтажёр",
  editor_review: "Проверка",
  specialist: "Подагенты",
  vision: "Проверка кадров",
  tts: "Синтез речи",
  script_review: "Проверка сценария",
  script_adjudication: "Перепроверка замечаний",
  audio_review: "Проверка звучания",
  visual_inspection: "Проверка картинок",
};
const stages: Record<string, string> = {
  planning: "Планирование",
  retrying: "Восстановление после сбоя",
  recovering: "Продолжение после перезапуска",
  interrupted: "Прерван",
  research: "Исследование",
  script: "Сценарий",
  visuals: "Визуал и озвучка",
  render: "Монтаж",
  review: "Проверка",
  complete: "Завершено",
  queued: "В очереди",
  cancelled: "Остановлен",
};
const media = (path: string) => "/media/" + path;
const playbackMetrics = (event: React.SyntheticEvent<HTMLVideoElement>) => {
  const video = event.currentTarget;
  const quality = video.getVideoPlaybackQuality?.();
  if (quality)
    video.dataset.playbackQuality = JSON.stringify({
      total: quality.totalVideoFrames,
      dropped: quality.droppedVideoFrames,
      corrupted: quality.corruptedVideoFrames,
      time: video.currentTime,
    });
};

function App({ user, logout }: { user: Author; logout: () => void }) {
  const [page, setPage] = useState<Page>(() => {
    if (new URLSearchParams(location.search).has("job")) return "job";
    const p = location.hash.slice(1);
    return ["jobs", "media", "stats", "account"].includes(p)
      ? (p as Page)
      : "new";
  });
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [draftId, setDraftId] = useState("");
  const [more, setMore] = useState(false);
  const [catalog, setCatalog] = useState<Catalog>({
    backgrounds: [],
    speakers: [],
  });
  const [settings, setSettings] = useState<Settings | null>(null);
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [selected, setSelected] = useState<string | null>(() =>
    new URLSearchParams(location.search).get("job"),
  );
  const [job, setJob] = useState<Job | null>(null);
  const [topic, setTopic] = useState("");
  const [background, setBackground] = useState("");
  const [speakers, setSpeakers] = useState<string[]>([]);
  const [subtitles, setSubtitles] = useState(true);
  const [instructions, setInstructions] = useState("");
  const [language, setLanguage] = useState("ru");
  const [duration, setDuration] = useState(30);
  useEffect(() => {
    setSpeakers((old) =>
      old.filter((id) => {
        const speaker = catalog.speakers.find((s) => s.id === id);
        return !speaker?.languages || speaker.languages.includes(language);
      }),
    );
  }, [language, catalog.speakers]);
  const [tab, setTab] = useState("video");
  const [modal, setModal] = useState<"speaker" | null>(null);
  const [error, setError] = useState("");
  const [connectionError, setConnectionError] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState("");
  const uploadRef = useRef<HTMLInputElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const refresh = async () => {
    try {
      const [c, s, j, d] = await Promise.all([
        api<Catalog>("/catalog"),
        api<Settings>("/settings"),
        api<JobSummary[]>("/jobs?summary=true"),
        api<Draft[]>("/drafts"),
      ]);
      setCatalog(c);
      setDrafts(d);
      setSettings(s);
      setJobs(j);
      setConnectionError(false);
      return c;
    } catch (e) {
      setConnectionError(true);
      throw e;
    }
  };
  useEffect(() => {
    refresh()
      .then((c) => {
        if (!selected) {
          setBackground(
            c.backgrounds.find((b: Background) => !b.retired)?.id || "",
          );
          setSpeakers(
            c.speakers
              .filter((s) => !s.languages || s.languages.includes("ru"))
              .slice(0, 2)
              .map((s) => s.id),
          );
        }
      })
      .catch(() => {})
      .finally(() => setLoaded(true));
  }, []);
  useEffect(() => {
    const onFocus = () => refresh().catch(() => {});
    window.addEventListener("focus", onFocus);
    const timer = setInterval(onFocus, 7000);
    return () => {
      window.removeEventListener("focus", onFocus);
      clearInterval(timer);
    };
  }, []);
  useEffect(() => {
    const url = new URL(location.href);
    if (selected) url.searchParams.set("job", selected);
    else url.searchParams.delete("job");
    history.replaceState(null, "", url);
    if (!selected) {
      setJob(null);
      return;
    }
    let disposed = false;
    let initialized = false;
    const load = () =>
      api<Job>("/jobs/" + encodeURIComponent(selected))
        .then((j) => {
          if (!disposed) {
            setJob(j);
            if (!initialized) {
              setBackground(j.request.background_id);
              setSubtitles(j.request.subtitles);
              initialized = true;
            }
          }
        })
        .catch((e) => {
          if (!disposed) {
            if (isTransientError(e)) setConnectionError(true);
            else setError(e.message);
          }
        });
    load();
    const stream = new EventSource(
      "/api/jobs/" + encodeURIComponent(selected) + "/events",
    );
    stream.onmessage = () => {
      load();
    };
    stream.addEventListener("done", () => {
      load();
      refresh().catch(() => {});
      stream.close();
    });
    stream.onerror = () => {
      stream.close();
      load();
    };
    const timer = setInterval(() => {
      load();
    }, 7000);
    return () => {
      disposed = true;
      stream.close();
      clearInterval(timer);
    };
  }, [selected]);
  const run = async (fn: () => Promise<void>) => {
    setError("");
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const create = () =>
    run(async () => {
      const j = await post<Job>("/jobs", {
        topic,
        background_id: background,
        speaker_ids: speakers,
        subtitles,
        instructions,
        language,
        duration,
        budget: settings?.max_run_budget || 1.5,
      });
      setPage("job");
      setSelected(j.id);
      setJob(j);
      setTab("agents");
      await refresh();
    });
  const revise = () =>
    run(async () => {
      if (!job) return;
      const j = await post<Job>(`/jobs/${job.id}/revisions`, {
        instructions: revision,
        subtitles,
        background_id: background || undefined,
      });
      setPage("job");
      setSelected(j.id);
      setRevision("");
      setTab("agents");
      await refresh();
    });
  const backgroundObj = catalog.backgrounds.find(
    (b) => b.id === (job?.request.background_id || background),
  );
  const activeSpeakers = catalog.speakers.filter((s) =>
    (job?.request.speaker_ids || speakers).includes(s.id),
  );
  const running = job && ["queued", "running"].includes(job.status);
  const toggleSpeaker = (id: string) =>
    setSpeakers((old) =>
      old.includes(id)
        ? old.filter((x) => x !== id)
        : old.length < 3
          ? [...old, id]
          : old,
    );
  const chooseJob = (j: JobSummary) => {
    window.scrollTo(0, 0);
    setError("");
    setPage("job");
    setSelected(j.id);
    setJob(null);
    setBackground(j.request.background_id);
    setSubtitles(j.request.subtitles);
    setRevision("");
    setTab("video");
  };
  const newProject = () => {
    if (!loaded) return;
    window.scrollTo(0, 0);
    setSelected(null);
    setJob(null);
    setDraftId("");
    setMore(false);
    setTopic("");
    setInstructions("");
    setRevision("");
    setLanguage("ru");
    setDuration(30);
    setSubtitles(true);
    setBackground(catalog.backgrounds.find((b) => !b.retired)?.id || "");
    const narrator = catalog.speakers.find(
      (s) => !s.languages || s.languages.includes("ru"),
    );
    setSpeakers(narrator ? [narrator.id] : []);
    setError("");
    setTab("video");
  };
  const uploadBackground = (file: File) =>
    run(async () => {
      const form = new FormData();
      form.append("file", file);
      form.append("kind", "background");
      form.append("name", file.name.replace(/\.[^.]+$/, ""));
      const result = await api<{ id: string }>("/uploads", {
        method: "POST",
        body: form,
      });
      await refresh();
      setBackground(result.id);
      go("new");
    });

  const go = (next: Page) => {
    if (next !== "job") {
      if (selected) newProject();
      setSelected(null);
      setJob(null);
    }
    setError("");
    setPage(next);
    window.scrollTo(0, 0);
  };
  useEffect(() => {
    const url = new URL(location.href);
    url.hash = page === "new" || page === "job" ? "" : page;
    history.replaceState(null, "", url);
  }, [page]);
  useEffect(() => {
    if (!modal) return;
    const close = (e: KeyboardEvent) => {
      if (e.key === "Escape") setModal(null);
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [modal]);
  function pick(id: string) {
    const target = catalog.backgrounds.find((b) => b.id === id);
    setBackground(id);
    if (target?.duration && target.duration < duration)
      setDuration(
        [90, 60, 45, 30, 15].find((d) => d <= target.duration!) || 15,
      );
    go("new");
  }
  function editDraft(d: Draft) {
    go("new");
    setDraftId(d.id);
    setTopic(d.topic);
    setInstructions(d.instructions);
    setBackground(d.background_id);
    setSpeakers(d.speaker_ids);
    setDuration(d.duration);
    setSubtitles(d.subtitles);
    setLanguage(d.language);
    setMore(!!d.instructions);
  }
  const saveDraft = () =>
    run(async () => {
      const draft: Brief = {
        topic: topic.trim(),
        instructions,
        background_id: background,
        speaker_ids: speakers,
        language,
        duration,
        subtitles,
      };
      const result = draftId
        ? await api<Draft>("/drafts/" + draftId, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(draft),
          })
        : await post<Draft>("/drafts", draft);
      setDraftId(result.id);
      setDrafts((old) => [result, ...old.filter((d) => d.id !== result.id)]);
      go("jobs");
    });
  const removeDraft = (d: Draft) =>
    run(async () => {
      await api("/drafts/" + d.id, { method: "DELETE" });
      if (d.id === draftId) newProject();
      setDrafts((old) => old.filter((x) => x.id !== d.id));
    });
  const ready =
    !!settings?.has_key &&
    available(settings) > 0 &&
    !busy &&
    topic.trim().length >= 3 &&
    !!backgroundObj &&
    !backgroundObj.retired &&
    !!speakers.length &&
    activeSpeakers.length === speakers.length;
  const showUpload = () => uploadRef.current?.click();
  return (
    <Workspace
      page={page}
      go={go}
      connected={!!settings?.has_key}
      user={user}
      logout={logout}
    >
      <input
        hidden
        ref={uploadRef}
        type="file"
        accept=".mp4,.mov,.webm"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) void uploadBackground(file);
        }}
      />
      {(error || connectionError) && (
        <div className="error-banner" role="alert">
          {error || "Нет связи со студией. Повторяем подключение…"}
          {error && (
            <button aria-label="Закрыть" onClick={() => setError("")}>
              <X size={15} />
            </button>
          )}
        </div>
      )}
      {!loaded ? (
        <div className="center">
          <Loader2 className="spin" />
          Загрузка студии
        </div>
      ) : page === "jobs" ? (
        <History
          drafts={drafts}
          jobs={jobs}
          labels={labels}
          edit={editDraft}
          remove={removeDraft}
          choose={chooseJob}
          busy={busy}
          start={() => {
            newProject();
            go("new");
          }}
        />
      ) : page === "stats" ? (
        <Statistics jobs={jobs} choose={chooseJob} />
      ) : page === "media" ? (
        <>
          <Gallery
            catalog={catalog}
            background={background}
            select={pick}
            language={language}
            speakers={speakers}
            toggle={toggleSpeaker}
            add={() => setModal("speaker")}
            upload={showUpload}
            busy={busy}
          />
          <div className="formfoot between">
            <small>Выбрано рассказчиков · {speakers.length} из 3</small>
            <button className="primary" onClick={() => go("new")}>
              В студию <ArrowRight size={17} />
            </button>
          </div>
        </>
      ) : page === "account" ? (
        <>
          <h1>Настройки</h1>
          <div className="card between profile">
            <div>
              <h2>{user.name || "Мой аккаунт"}</h2>
              <p className="muted">{user.email} · Keycloak</p>
            </div>
            <button className="ctl" onClick={logout}>
              <LogOut size={15} />
              Выйти из аккаунта
            </button>
          </div>
          <section className="card preferences">
            <h2>Личный ключ OpenRouter</h2>
            <p className="muted">
              Ключ нужен для генерации. Черновики и медиатека доступны без него.
              Подойдёт ключ с лимитом до $10 без периодического сброса.
            </p>
            <SettingsForm
              settings={settings}
              done={async () => {
                await refresh();
              }}
            />
          </section>
          {settings && (
            <BudgetForm
              settings={settings}
              done={async () => {
                await refresh();
              }}
            />
          )}
          <button className="line back" onClick={() => go("new")}>
            <ArrowLeft size={16} />
            Вернуться в студию
          </button>
        </>
      ) : page === "new" ? (
        <div className="cols">
          <section className="form">
            <div className="between title-row">
              <h1>{draftId ? "Черновик" : "Новый ролик"}</h1>
              {draftId && (
                <button className="line" onClick={newProject}>
                  <Plus size={16} />
                  Новый ролик
                </button>
              )}
            </div>
            <label className="label" htmlFor="topic">
              Тема
            </label>
            <textarea
              className="field"
              rows={2}
              placeholder="Как космонавты спасли станцию «Салют-7»?"
              id="topic"
              maxLength={800}
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
            />
            <div className="row controls">
              <select
                className="ctl"
                aria-label="Длительность"
                value={duration}
                onChange={(e) => setDuration(Number(e.target.value))}
              >
                {[15, 30, 45, 60, 90].map((t) => (
                  <option
                    key={t}
                    value={t}
                    disabled={
                      !!backgroundObj?.duration && backgroundObj.duration < t
                    }
                  >
                    {t} секунд
                  </option>
                ))}
              </select>
              <select
                className="ctl"
                aria-label="Язык"
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
              >
                <option value="ru">Русский</option>
                <option value="en">English</option>
              </select>
              <div className="spacer" />
              <button
                role="switch"
                aria-checked={subtitles}
                onClick={() => setSubtitles(!subtitles)}
              >
                Субтитры
                <span className={"switch" + (subtitles ? "" : " off")} />
              </button>
            </div>
            <div className="between label">
              Фон
              <button className="line" onClick={() => go("media")}>
                <Images size={15} />
                Медиатека
              </button>
            </div>
            {backgroundObj ? (
              <button className="story" onClick={() => go("media")}>
                <img src={backgroundObj.thumbnail} alt="" />
                <span className="spacer">
                  <b>{backgroundObj.name}</b>
                  <small>
                    {backgroundObj.duration
                      ? Math.floor(backgroundObj.duration / 60) +
                        " мин " +
                        Math.floor(backgroundObj.duration % 60) +
                        " с"
                      : "Выбрать другой фон"}
                  </small>
                </span>
                <ChevronDown size={18} />
              </button>
            ) : (
              <button
                className="field"
                onClick={
                  catalog.backgrounds.length ? () => go("media") : showUpload
                }
              >
                {catalog.backgrounds.length ? "Выбрать фон" : "Загрузить фон"}
              </button>
            )}
            <div className="between label">
              Рассказчики
              <div className="row">
                <small>{speakers.length} из 3</small>
                <button
                  className="line"
                  onClick={() => setModal("speaker")}
                  aria-label="Добавить рассказчика"
                >
                  <Plus size={17} />
                </button>
              </div>
            </div>
            <div className="faces">
              {catalog.speakers.map((s) => (
                <button
                  key={s.id}
                  aria-pressed={speakers.includes(s.id)}
                  title={s.personality}
                  disabled={
                    (!!s.languages && !s.languages.includes(language)) ||
                    (speakers.length >= 3 && !speakers.includes(s.id))
                  }
                  className={
                    "face" + (speakers.includes(s.id) ? " selected" : "")
                  }
                  onClick={() => toggleSpeaker(s.id)}
                >
                  {s.portrait ? (
                    <img src={media(s.portrait)} alt="" />
                  ) : (
                    <Users size={24} />
                  )}
                  <span>
                    {s.name}
                    {s.languages?.length === 1
                      ? " · " + s.languages[0].toUpperCase()
                      : ""}
                  </span>
                  {speakers.includes(s.id) && <Check size={14} />}
                </button>
              ))}
              {!catalog.speakers.length && (
                <button className="field" onClick={() => setModal("speaker")}>
                  <Plus size={16} />
                  Добавить рассказчика
                </button>
              )}
            </div>
            {activeSpeakers
              .filter((s) => s.voice_previews?.[language])
              .map((s) => (
                <div key={s.id} className="row voice">
                  <small>{s.name}</small>
                  <audio
                    controls
                    preload="none"
                    src={media(s.voice_previews![language])}
                    aria-label={"Голос " + s.name}
                  />
                </div>
              ))}
            <button
              className="more"
              aria-expanded={more}
              onClick={() => setMore(!more)}
            >
              <SlidersHorizontal size={16} />
              Пожелания к сценарию
              <ChevronDown size={15} />
            </button>
            {more && (
              <textarea
                className="field"
                aria-label="Пожелания к сценарию"
                rows={3}
                value={instructions}
                maxLength={2500}
                onChange={(e) => setInstructions(e.target.value)}
                placeholder="Тон, сюжет, обязательные факты…"
              />
            )}
            <div className="between formfoot">
              <button
                disabled={busy || !topic.trim()}
                onClick={saveDraft}
                title={
                  topic.trim()
                    ? "Сохранить без генерации"
                    : "Сначала укажите тему"
                }
              >
                <CheckCheck size={17} />
                {draftId ? "Сохранить" : "В черновики"}
              </button>
              {settings?.has_key && available(settings) <= 0 ? (
                <button className="primary" onClick={() => go("account")}>
                  Настроить бюджет <ArrowRight size={17} />
                </button>
              ) : settings?.has_key ? (
                <button className="primary" disabled={!ready} onClick={create}>
                  {busy ? (
                    <Loader2 size={16} className="spin" />
                  ) : (
                    <WandSparkles size={16} />
                  )}
                  Создать ролик
                </button>
              ) : (
                <button className="primary" onClick={() => go("account")}>
                  Подключить ключ
                  <ArrowRight size={17} />
                </button>
              )}
            </div>
            <small className="hint">
              {settings?.has_key
                ? available(settings) <= 0
                  ? "Бюджет исчерпан или в резерве"
                  : "Лимит на ролик " +
                    money(
                      Math.min(available(settings), settings.max_run_budget),
                    )
                : "OpenRouter не подключён"}
            </small>
          </section>
          <section className="preview">
            <div className="between">
              <b>Предпросмотр</b>
              <small>9:16 · {duration} с</small>
            </div>
            <Preview
              background={backgroundObj}
              speakers={activeSpeakers}
              subtitles={subtitles}
              topic={topic}
              duration={duration}
            />
            <small>Пример компоновки кадра</small>
          </section>
        </div>
      ) : !job ? (
        <div className="center">
          {!error && <Loader2 className="spin" />}
          <button onClick={() => go("jobs")}>К списку роликов</button>
        </div>
      ) : (
        <>
          <div className="between title-row">
            <h1>{job.artifacts.script?.title || job.request.topic}</h1>
            <span className={"status-badge " + job.status}>
              {labels[job.status] || job.status}
            </span>
          </div>
          <div className="project-view">
            <div className="project-toolbar">
              <div className="tabs" role="tablist">
                {[
                  ["video", "Видео"],
                  ["script", "Сценарий"],
                  ["agents", "Агенты"],
                  ["sources", "Источники"],
                ].map(([id, label]) => (
                  <button
                    role="tab"
                    aria-selected={tab === id}
                    key={id}
                    className={tab === id ? "active" : ""}
                    onClick={() => setTab(id)}
                  >
                    {label}
                    {id === "agents" && running && <i />}
                  </button>
                ))}
              </div>
              <div className="project-actions">
                {running ? (
                  <button
                    className="text-button"
                    onClick={() =>
                      run(async () => {
                        await post(`/jobs/${job.id}/cancel`);
                        await refresh();
                      })
                    }
                  >
                    <Square size={14} /> Остановить
                  </button>
                ) : (
                  [
                    "failed",
                    "cancelled",
                    "interrupted",
                    "needs_review",
                  ].includes(job.status) && (
                    <button
                      className="text-button"
                      disabled={busy}
                      onClick={() =>
                        run(async () => {
                          await post(`/jobs/${job.id}/resume`);
                          setJob({ ...job, status: "queued" });
                          await refresh();
                        })
                      }
                    >
                      <RefreshCw size={14} /> Продолжить
                    </button>
                  )
                )}
                {job.artifacts.video && (
                  <a
                    className="icon-button"
                    title="Скачать субтитры SRT"
                    aria-label="Скачать субтитры SRT"
                    download
                    href={media(
                      job.artifacts.video.replace(
                        /video\.mp4$/,
                        "captions.srt",
                      ),
                    )}
                  >
                    <Subtitles size={18} />
                  </a>
                )}
                {job.artifacts.quality && (
                  <a
                    className="icon-button"
                    title="Скачать отчёт проверки"
                    aria-label="Скачать отчёт проверки"
                    href={`/api/jobs/${job.id}/quality`}
                  >
                    <CheckCircle2 size={18} />
                  </a>
                )}
                {job.artifacts.video && (
                  <a
                    className="primary compact"
                    href={`/api/jobs/${job.id}/download`}
                  >
                    <Download size={16} /> MP4
                  </a>
                )}
              </div>
            </div>
            {job.error && <div className="error-banner">{job.error}</div>}
            <div className="job-stats">
              <span>
                <Circle size={12} />
                {stages[job.stage] || job.stage}
              </span>
              <span>{job.usage?.calls || 0} запросов</span>
              <span>
                {money(job.usage?.spent)}
                {(job.usage?.held || 0) > 0 &&
                  ` + ${money(job.usage?.held)} резерв`}
              </span>
              <span>
                {job.artifacts.technical?.duration?.toFixed(1) ||
                  job.request.duration}{" "}
                сек
              </span>
            </div>
            {tab === "video" && (
              <div className="result-grid">
                <div className="result-player">
                  {job.artifacts.video ? (
                    <video
                      controls
                      playsInline
                      preload="metadata"
                      onTimeUpdate={playbackMetrics}
                      onEnded={playbackMetrics}
                      onError={() =>
                        setError(
                          "Браузер не смог воспроизвести видео. Скачайте MP4 и проверьте файл.",
                        )
                      }
                      src={media(job.artifacts.video)}
                      poster={
                        job.artifacts.frames?.[0] &&
                        media(job.artifacts.frames[0].path)
                      }
                    />
                  ) : (
                    <Preview
                      background={backgroundObj}
                      speakers={activeSpeakers}
                      subtitles={job.request.subtitles}
                      topic={job.request.topic}
                      duration={job.request.duration}
                      pending={!!running}
                    />
                  )}
                </div>
                <section className="result-details">
                  <h2>{running ? "Производство" : "Результат"}</h2>
                  <p>{job.artifacts.script?.hook || job.request.topic}</p>
                  {job.artifacts.review && (
                    <div
                      className={
                        "review " +
                        (job.artifacts.review.passed ? "passed" : "")
                      }
                    >
                      <h3>
                        {job.artifacts.review.passed ? (
                          <CheckCircle2 size={18} />
                        ) : (
                          <MessageSquare size={18} />
                        )}{" "}
                        Проверка монтажа
                      </h3>
                      <p>{job.artifacts.review.summary}</p>
                      {job.artifacts.review.issues.map((s, i) => (
                        <p key={i} className="review-issue">
                          {s}
                        </p>
                      ))}
                    </div>
                  )}
                  {job.artifacts.frames && (
                    <div className="frame-strip">
                      {job.artifacts.frames.map((f) => (
                        <img
                          key={f.path}
                          src={media(f.path)}
                          title={`${f.time} сек`}
                          alt={`Контрольный кадр ${f.time} сек`}
                        />
                      ))}
                    </div>
                  )}
                  {job.artifacts.quality && (
                    <div className="review">
                      <h3>
                        <AudioLines size={18} /> Аудио и видео
                      </h3>
                      <p>
                        {job.artifacts.quality.video.frames} кадров ·{" "}
                        {job.artifacts.quality.video.fps} fps ·{" "}
                        {job.artifacts.quality.video.black_frames} чёрных кадров
                      </p>
                      <p>
                        Повторы фона: {job.artifacts.quality.background_loops} ·
                        Максимум без движения:{" "}
                        {job.artifacts.quality.video.longest_freeze.toFixed(2)}{" "}
                        с
                      </p>
                      <p>
                        Синхронизация слов, p95:{" "}
                        {Math.round(
                          job.artifacts.quality.speech.word_offset_p95 * 1000,
                        )}{" "}
                        мс · Пик: {job.artifacts.quality.speech.peak_dbfs} dBFS
                      </p>
                      <p>
                        Проверено титров:{" "}
                        {job.artifacts.quality.video.caption_checks}
                      </p>
                      {job.artifacts.quality.issues.map((issue) => (
                        <p className="review-issue" key={issue}>
                          {issue}
                        </p>
                      ))}
                    </div>
                  )}
                  {job.artifacts.audio_review && (
                    <div
                      className={`review ${job.artifacts.audio_review.passed ? "passed" : ""}`}
                    >
                      <b>Проверка звучания</b>
                      <p>{job.artifacts.audio_review.summary}</p>
                      {job.artifacts.audio_review.issues.map((issue, i) => (
                        <p className="review-issue" key={i}>
                          {issue.time.toFixed(1)} с: {issue.description}
                        </p>
                      ))}
                    </div>
                  )}
                  {!running && job.artifacts.video && (
                    <div className="revision">
                      <h3>Правки</h3>
                      <textarea
                        value={revision}
                        onChange={(e) => setRevision(e.target.value)}
                        placeholder="Например: сделай титры белыми"
                        rows={3}
                      />
                      <div className="revision-options">
                        <select
                          aria-label="Фон для новой версии"
                          value={background}
                          onChange={(e) => setBackground(e.target.value)}
                        >
                          {catalog.backgrounds
                            .filter((b) => !b.retired)
                            .map((b) => (
                              <option value={b.id} key={b.id}>
                                {b.name}
                              </option>
                            ))}
                        </select>
                        <label>
                          <input
                            type="checkbox"
                            checked={subtitles}
                            onChange={(e) => setSubtitles(e.target.checked)}
                          />{" "}
                          Субтитры
                        </label>
                      </div>
                      <button
                        className="secondary"
                        disabled={busy || revision.trim().length < 3}
                        onClick={revise}
                      >
                        <RefreshCw size={15} /> Новая версия
                      </button>
                    </div>
                  )}
                </section>
              </div>
            )}
            {tab === "script" && (
              <div className="script-view">
                {job.artifacts.script ? (
                  <>
                    <div className="script-summary">
                      <h2>{job.artifacts.script.title}</h2>
                      <span>{job.artifacts.script.scenes.length} сцен</span>
                    </div>
                    {job.artifacts.script.scenes.map((s, i) => {
                      const speaker = catalog.speakers.find(
                        (x) => x.id === s.speaker_id,
                      );
                      return (
                        <div className="script-scene" key={s.id}>
                          <span className="scene-index">
                            {String(i + 1).padStart(2, "0")}
                          </span>
                          <div className="scene-speaker">
                            {speaker?.portrait && (
                              <img src={media(speaker.portrait)} alt="" />
                            )}
                            <b>{speaker?.name || s.speaker_id}</b>
                          </div>
                          <div>
                            <p>{s.text}</p>
                            {s.visual_caption && (
                              <small>
                                <ImagePlus size={13} />
                                {s.visual_caption}
                              </small>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </>
                ) : (
                  <Empty text="Сценарий ещё не готов" />
                )}
              </div>
            )}
            {tab === "agents" && (
              <div className="agents-view">
                <div className="agent-roster">
                  {[
                    ["producer", "MiMo Pro"],
                    ["researcher", "MiMo Flash"],
                    ["writer", "MiMo Pro"],
                    ["visual_producer", "MiMo Flash"],
                    ["editor", "MiMo Pro"],
                  ].map(([id, model]) => {
                    const last = job.events
                      ?.filter((e) => e.agent === id)
                      .at(-1);
                    return (
                      <div
                        key={id}
                        className={"agent-item " + (last ? "engaged" : "")}
                      >
                        <div className="agent-symbol">
                          {id === "producer" ? (
                            <Clapperboard size={19} />
                          ) : id === "writer" ? (
                            <MessageSquare size={19} />
                          ) : (
                            <Circle size={19} />
                          )}
                        </div>
                        <b>{agents[id]}</b>
                        <small>{model}</small>
                        <span>{last ? "Вызван" : "Ожидает"}</span>
                      </div>
                    );
                  })}
                </div>
                <div className="event-log">
                  <div className="log-heading">
                    <h2>Журнал выполнения</h2>
                    {running && (
                      <span>
                        <i className="live-dot" /> LIVE
                      </span>
                    )}
                  </div>
                  {job.events
                    ?.filter(
                      (e) => !["model_start", "model_end"].includes(e.kind),
                    )
                    .map((e) => (
                      <EventRow key={e.id} event={e} />
                    ))}
                  {!job.events?.length && <Empty text="Ожидание запуска" />}
                  <div ref={bottomRef} />
                </div>
              </div>
            )}
            {tab === "sources" && (
              <div className="sources-view">
                <h2>Материалы исследования</h2>
                {job.artifacts.research?.summary && (
                  <p>{job.artifacts.research.summary}</p>
                )}
                {job.artifacts.research?.sources.map((s, i) => (
                  <a
                    key={s.url}
                    className="source-row"
                    href={s.url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    <span>{i + 1}</span>
                    <div>
                      <b>{s.title}</b>
                      <small>{s.url}</small>
                    </div>
                    <ExternalLink size={16} />
                  </a>
                ))}
                <h2>Визуальные материалы</h2>
                {Object.entries(job.artifacts.visuals || {})
                  .filter(([, v]) => v)
                  .map(([id, v]) => (
                    <a
                      className="source-row"
                      key={id}
                      href={v!.source}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <img src={media(v!.path)} alt="" />
                      <div>
                        <b>{v!.title}</b>
                        <small>
                          {[v!.artist, v!.license].filter(Boolean).join(" · ")}
                        </small>
                      </div>
                      <ExternalLink size={16} />
                    </a>
                  ))}
                {backgroundObj && (
                  <div className="asset-credit">
                    {backgroundObj.source.startsWith("https://") ? (
                      <a
                        href={backgroundObj.source}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {backgroundObj.name} <ExternalLink size={14} />
                      </a>
                    ) : (
                      <b>{backgroundObj.name}</b>
                    )}
                    <p>{backgroundObj.credit || backgroundObj.source}</p>
                    <small>{backgroundObj.license}</small>
                  </div>
                )}
                <h2>Персонажи</h2>
                {catalog.speakers
                  .filter((s) => job.request.speaker_ids.includes(s.id))
                  .map((s) => (
                    <div className="asset-credit" key={s.id}>
                      {s.source?.startsWith("https://") ? (
                        <a href={s.source} target="_blank" rel="noreferrer">
                          {s.name} <ExternalLink size={14} />
                        </a>
                      ) : (
                        <b>{s.name}</b>
                      )}
                      <small>{s.voice_label || s.voice}</small>
                    </div>
                  ))}
              </div>
            )}
          </div>
        </>
      )}
      {modal && (
        <div className="modal-backdrop" onClick={() => setModal(null)}>
          <section
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-label="Новый рассказчик"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="modal-header">
              <h2>Новый рассказчик</h2>
              <button
                className="icon-button"
                aria-label="Закрыть"
                onClick={() => setModal(null)}
              >
                <X size={20} />
              </button>
            </div>
            <SpeakerForm
              done={async () => {
                await refresh();
                setModal(null);
              }}
            />
          </section>
        </div>
      )}
    </Workspace>
  );
}

function Preview({
  background,
  speakers,
  subtitles,
  topic,
  duration,
  pending = false,
}: {
  background?: Background;
  speakers: Speaker[];
  subtitles: boolean;
  topic: string;
  duration: number;
  pending?: boolean;
}) {
  return (
    <div className="phone-preview">
      {background ? (
        <video
          key={background.path}
          src={media(background.path)}
          autoPlay
          loop
          muted
          playsInline
          poster={background.thumbnail}
        />
      ) : (
        <div className="preview-placeholder">
          <Film size={38} />
        </div>
      )}
      <div className="preview-shade" />
      <span className="preview-tag">{pending ? "В работе" : "Эскиз"}</span>
      {subtitles && (
        <div className="sample-caption">
          {topic.trim()
            ? topic.trim().split(/\s+/).slice(0, 3).join(" ")
            : "Как спасли"}
          <em>
            {topic.trim()
              ? topic.trim().split(/\s+/).slice(3, 5).join(" ")
              : "«Салют-7»?"}
          </em>
        </div>
      )}
      <div
        className={
          "preview-characters " + (speakers.length > 1 ? "dialogue" : "")
        }
      >
        {speakers.map((s) =>
          s.portrait ? (
            <img key={s.id} src={media(s.portrait)} alt={s.name} />
          ) : null,
        )}
      </div>
      {pending && (
        <div className="pending-overlay">
          <Loader2 className="spin" size={25} />
        </div>
      )}
      <div className="preview-bottom">
        <span>
          {speakers.map((s) => s.name).join(" × ") || "Без персонажа"}
        </span>
        <span>
          {pending
            ? "--:--"
            : `${String(Math.floor(duration / 60)).padStart(2, "0")}:${String(duration % 60).padStart(2, "0")}`}
        </span>
      </div>
    </div>
  );
}
function Empty({ text }: { text: string }) {
  return (
    <div className="empty-state">
      <Clapperboard size={25} />
      <p>{text}</p>
    </div>
  );
}
function EventRow({ event: e }: { event: JobEvent }) {
  const d = e.detail;
  const text =
    typeof d.text === "string"
      ? d.text
      : typeof d.summary === "string"
        ? d.summary
        : typeof d.query === "string"
          ? `Поиск: ${d.query}`
          : typeof d.tool === "string"
            ? d.tool
            : typeof d.reason === "string"
              ? d.reason
              : typeof d.name === "string"
                ? `Сохранено: ${d.name}`
                : e.kind === "scene_ready"
                  ? `Готово: ${d.scene_id}, ${Number(d.duration).toFixed(1)} сек`
                  : e.kind === "cache_hit"
                    ? `Повторное использование ${d.scene_id}`
                    : e.kind === "render"
                      ? `Рендер, попытка ${d.attempt}`
                      : e.kind === "started"
                        ? "Начало работы"
                        : e.kind;
  return (
    <div className="event-row">
      <time>
        {new Date(e.time * 1000).toLocaleTimeString("ru", {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        })}
      </time>
      <span className="event-agent">{agents[e.agent] || e.agent}</span>
      <p>{text}</p>
    </div>
  );
}
function SettingsForm({
  settings,
  done,
}: {
  settings: Settings | null;
  done: () => Promise<void>;
}) {
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        try {
          setError("");
          if (key.trim()) await post("/settings/key", { key: key.trim() });
          setKey("");
          await done();
        } catch (e) {
          setError((e as Error).message);
        } finally {
          setBusy(false);
        }
      }}
    >
      <label>
        OpenRouter API key
        <input
          type="password"
          name="key"
          required
          autoComplete="off"
          value={key}
          onChange={(e) => setKey(e.target.value)}
          placeholder={settings?.has_key ? "Ключ подключён" : "sk-or-v1-…"}
        />
      </label>
      <div className="row">
        <button className="primary" disabled={busy || !key.trim()}>
          {busy ? <Loader2 size={16} className="spin" /> : <Check size={16} />}{" "}
          {settings?.has_key ? "Заменить ключ" : "Сохранить ключ"}
        </button>
        {settings?.has_key && (
          <button
            type="button"
            className="danger"
            disabled={busy}
            onClick={async () => {
              if (
                !confirm(
                  "Отключить ключ? Новые платные вызовы станут недоступны.",
                )
              )
                return;
              setBusy(true);
              setError("");
              try {
                await api("/settings/key", { method: "DELETE" });
                setKey("");
                await done();
              } catch (e) {
                setError((e as Error).message);
              } finally {
                setBusy(false);
              }
            }}
          >
            Отключить ключ
          </button>
        )}
      </div>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <details>
        <summary>Модели и их роли</summary>
        <div className="settings-models">
          {Object.entries(settings?.models || {}).map(([role, model]) => (
            <div key={role}>
              <span>{agents[role] || role}</span>
              <code>{model}</code>
            </div>
          ))}
        </div>
      </details>
    </form>
  );
}

function BudgetForm({
  settings,
  done,
}: {
  settings: Settings;
  done: () => Promise<void>;
}) {
  const [value, setValue] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const { usage, personal_budget, max_total_budget } = settings;
  return (
    <section className="card preferences">
      <h2>Личный бюджет</h2>
      <p className="muted">
        Суммарный лимит на все ваши ролики. Укажите 0, чтобы остановить новые
        платные вызовы.
      </p>
      <form
        onSubmit={async (event) => {
          event.preventDefault();
          if (value === null || !value || busy) return;
          setBusy(true);
          setMessage("");
          try {
            await post("/settings/budget", { limit: Number(value) });
            await done();
            setValue(null);
            setMessage("Лимит сохранён");
          } catch (e) {
            setMessage((e as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="row budget-editor">
          <label>
            Лимит в долларах, до {money(max_total_budget)}
            <input
              type="number"
              step="0.01"
              min="0"
              max={max_total_budget}
              required
              value={value ?? personal_budget}
              disabled={busy}
              onChange={(event) => {
                setMessage("");
                setValue(event.target.value);
              }}
            />
          </label>
          <button
            type="submit"
            className="ctl"
            disabled={busy || !value || Number(value) === personal_budget}
          >
            {busy ? (
              <Loader2 className="spin" size={16} />
            ) : (
              <Check size={16} />
            )}{" "}
            Сохранить лимит
          </button>
        </div>
        {message && <small role="status">{message}</small>}
      </form>
      <div className="settings-budget">
        <span>Подтверждено</span>
        <b>{money(usage.spent)}</b>
        <span>В резерве</span>
        <b>{money(usage.held)}</b>
        <span>Остаток бюджета в студии</span>
        <b>{money(available(settings))}</b>
      </div>
      {settings.has_key && (
        <small>
          Учтён остаток ключа на момент подключения. Расходы вне студии после
          подключения здесь не видны.
        </small>
      )}
    </section>
  );
}
function SpeakerForm({ done }: { done: () => Promise<void> }) {
  const [name, setName] = useState("");
  const [personality, setPersonality] = useState("");
  const [voice, setVoice] = useState("Puck");
  const [portrait, setPortrait] = useState<File | null>(null);
  const [sample, setSample] = useState<File | null>(null);
  const [referenceText, setReferenceText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const upload = async (file: File | null, kind: string) => {
    if (!file) return "";
    const f = new FormData();
    f.append("file", file);
    f.append("kind", kind);
    return (
      await api<{ path: string }>("/uploads", { method: "POST", body: f })
    ).path;
  };
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        try {
          const portraitPath = await upload(portrait, "portrait");
          const voicePath = await upload(sample, "voice");
          await post("/speakers", {
            name,
            personality,
            portrait: portraitPath,
            voice_reference: voicePath,
            reference_text: referenceText,
            voice,
          });
          await done();
        } catch (e) {
          setError((e as Error).message);
        } finally {
          setBusy(false);
        }
      }}
    >
      <label>
        Имя
        <input
          required
          maxLength={60}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      </label>
      <label>
        Характер
        <textarea
          rows={2}
          value={personality}
          onChange={(e) => setPersonality(e.target.value)}
        />
      </label>
      <label>
        Персонаж · PNG / JPG
        <input
          type="file"
          accept="image/png,image/jpeg,image/webp"
          onChange={(e) => setPortrait(e.target.files?.[0] || null)}
        />
      </label>
      <label>
        Голос
        <select value={voice} onChange={(e) => setVoice(e.target.value)}>
          {["Puck", "Charon", "Kore", "Fenrir", "Leda", "Aoede"].map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
      </label>
      <label>
        Образец голоса · 3–45 секунд
        <input
          type="file"
          accept="audio/*"
          onChange={(e) => setSample(e.target.files?.[0] || null)}
        />
      </label>
      {sample && (
        <label>
          Текст образца
          <textarea
            rows={2}
            value={referenceText}
            onChange={(e) => setReferenceText(e.target.value)}
          />
        </label>
      )}
      {error && <p className="form-error">{error}</p>}
      <button className="primary" disabled={busy}>
        {busy ? <Loader2 size={16} className="spin" /> : <Plus size={16} />}{" "}
        Добавить
      </button>
    </form>
  );
}

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <Session>{(user, logout) => <App user={user} logout={logout} />}</Session>
  </React.StrictMode>,
);
