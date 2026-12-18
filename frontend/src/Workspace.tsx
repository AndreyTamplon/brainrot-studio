import { useEffect, useState, type ReactNode } from "react";
import {
  ChartNoAxesCombined,
  Check,
  ChevronDown,
  ChevronRight,
  ChevronsUpDown,
  CircleUserRound,
  Film,
  Images,
  LogOut,
  Moon,
  PanelLeft,
  Plus,
  Settings,
  SquarePlay,
  Sun,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { api } from "./api";
import type { Author, Catalog, Draft, JobSummary, Stats } from "./types";
import { Mark } from "./Session";

const pages = {
  new: { icon: SquarePlay, name: "Новый ролик" },
  jobs: { icon: Film, name: "Мои ролики" },
  media: { icon: Images, name: "Медиатека" },
  stats: { icon: ChartNoAxesCombined, name: "Статистика" },
  account: { icon: Settings, name: "Настройки" },
  job: { icon: Film, name: "Проект" },
};
export type Page = keyof typeof pages;
export function Workspace({
  user,
  logout,
  children,
  page,
  go,
  connected,
}: {
  user: Author;
  logout: () => void;
  children: ReactNode;
  page: Page;
  go: (p: Page) => void;
  connected: boolean;
}) {
  const [open, setOpen] = useState(false),
    [dark, setDark] = useState(
      () => localStorage.getItem("studio-theme") === "dark",
    );
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    localStorage.setItem("studio-theme", dark ? "dark" : "light");
    return () => {
      delete document.documentElement.dataset.theme;
    };
  }, [dark]);
  useEffect(() => {
    document.title = pages[page].name + " · Brainrot Studio";
    setOpen(false);
  }, [page]);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, []);
  const nav = (v: Page) => {
    const Icon = pages[v].icon;
    return (
      <button
        className="nav"
        key={v}
        aria-current={
          (page === "job" ? "jobs" : page) === v ? "page" : undefined
        }
        onClick={() => {
          go(v);
          setOpen(false);
        }}
      >
        <Icon size={18} />
        {pages[v].name}
      </button>
    );
  };
  const initials = (user.name || user.email)
    .split(" ")
    .filter(Boolean)
    .map((s) => s[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
  return (
    <div className="shell">
      {open && (
        <button
          className="scrim"
          onClick={() => setOpen(false)}
          aria-label="Закрыть меню"
        />
      )}
      <aside className={"side" + (open ? " open" : "")}>
        <button className="brand" onClick={() => go("new")}>
          <Mark />
          Brainrot Studio
        </button>
        <div className="cap">Студия</div>
        {nav("new")}
        {nav("jobs")}
        {nav("media")}
        <div className="cap management">Управление</div>
        {nav("stats")}
        {nav("account")}
        <div className="spacer" />
        <button className="nav" onClick={() => setDark((d) => !d)}>
          {dark ? <Sun size={18} /> : <Moon size={18} />}
          {dark ? "Светлая" : "Тёмная"} тема
        </button>
        <button className="nav" onClick={logout}>
          <LogOut size={18} />
          Выйти
        </button>
        <button
          className="account"
          onClick={() => go("account")}
          title={user.email}
        >
          <span className="avatar">{initials}</span>
          <span className="identity">
            <b>{user.name || "Мой аккаунт"}</b>
            <small>{user.email}</small>
          </span>
          <ChevronsUpDown size={16} />
        </button>
      </aside>
      <div className="panel">
        <header className="between">
          <div className="row">
            <button
              className="mobile"
              onClick={() => setOpen(true)}
              aria-label="Открыть меню"
            >
              <PanelLeft size={18} />
            </button>
            <b>Студия</b>
            <span className="muted">/</span>
            <span className="muted">{pages[page].name}</span>
          </div>
          <button
            className="pill"
            onClick={() => go("account")}
            title={connected ? "Ключ подключён" : "Подключить личный ключ"}
          >
            <i className={"dot" + (connected ? " connected" : "")} />
            OpenRouter
            <ChevronDown size={14} />
          </button>
        </header>
        <main className="canvas">{children}</main>
      </div>
    </div>
  );
}
const when = (ts: number) =>
  new Date(ts * 1000).toLocaleString("ru", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
export function History({
  drafts,
  jobs,
  edit,
  remove,
  choose,
  labels,
  start,
  busy,
}: {
  drafts: Draft[];
  jobs: JobSummary[];
  edit: (d: Draft) => void;
  remove: (d: Draft) => void;
  choose: (j: JobSummary) => void;
  labels: Record<string, string>;
  start: () => void;
  busy: boolean;
}) {
  const [deleting, setDeleting] = useState("");
  return (
    <>
      <div className="between title-row">
        <h1>Мои ролики</h1>
        <button className="primary" onClick={start}>
          <Plus size={16} />
          Новый ролик
        </button>
      </div>
      {drafts.length > 0 && (
        <>
          <h2 className="label">
            Черновики <small>{drafts.length}</small>
          </h2>
          <div className="list">
            {drafts.map((d) => (
              <div className="entry" key={d.id}>
                <button onClick={() => edit(d)} className="entry-main">
                  <span className="tile">{d.duration} с</span>
                  <span className="identity">
                    <b>{d.topic}</b>
                    <small>
                      {when(d.updated)} · {d.language.toUpperCase()}
                    </small>
                  </span>
                </button>
                {deleting === d.id ? (
                  <div className="row">
                    <button
                      className="danger"
                      disabled={busy}
                      onClick={() => remove(d)}
                    >
                      Удалить
                    </button>
                    <button
                      className="round"
                      aria-label="Отменить удаление"
                      onClick={() => setDeleting("")}
                    >
                      <X size={16} />
                    </button>
                  </div>
                ) : (
                  <button
                    className="round"
                    aria-label="Удалить черновик"
                    onClick={() => setDeleting(d.id)}
                  >
                    <Trash2 size={16} />
                  </button>
                )}
              </div>
            ))}
          </div>
        </>
      )}
      <h2 className="label">
        Запуски <small>{jobs.length}</small>
      </h2>
      {jobs.length === 0 ? (
        <div className="card">
          <Film size={23} />
          <h2>Пока нет запусков</h2>
          <p className="muted">
            После запуска здесь появятся этапы работы агентов, материалы и
            готовые ролики.
          </p>
        </div>
      ) : (
        <div className="list">
          {jobs.map((j) => (
            <button className="entry" onClick={() => choose(j)} key={j.id}>
              <span className="tile">{j.request.duration} с</span>
              <span className="identity">
                <b>{j.title}</b>
                <small>
                  {when(j.created)} · {j.parent_id ? "Версия" : "Новый ролик"}
                </small>
              </span>
              <span className={"status-badge " + j.status}>
                {labels[j.status] || j.status}
              </span>
              <ChevronRight size={17} />
            </button>
          ))}
        </div>
      )}
    </>
  );
}
export function Gallery({
  catalog,
  background,
  select,
  add,
  upload,
  toggle,
  speakers,
  language,
  busy,
}: {
  catalog: Catalog;
  background: string;
  select: (id: string) => void;
  add: () => void;
  upload: () => void;
  toggle: (id: string) => void;
  speakers: string[];
  language: string;
  busy: boolean;
}) {
  return (
    <>
      <h1>Медиатека</h1>
      <div className="between label">
        <h2>Фоны</h2>
        <button className="line" disabled={busy} onClick={upload}>
          <Upload size={15} />
          Загрузить фон
        </button>
      </div>
      <div className="gallery">
        {catalog.backgrounds
          .filter((b) => !b.retired)
          .map((b) => (
            <button
              className="asset"
              key={b.id}
              aria-pressed={b.id === background}
              onClick={() => select(b.id)}
            >
              <img alt="" src={b.thumbnail} />
              <span className="between">
                {b.name}
                {b.id === background && <Check size={17} />}
              </span>
              <small>
                {Math.floor(b.duration ?? 0)} с · Выбрать для ролика
              </small>
            </button>
          ))}
      </div>
      {!catalog.backgrounds.some((b) => !b.retired) && (
        <p className="muted">
          Добавьте видео в формате MP4, MOV или WebM до 250 МБ.
        </p>
      )}
      <div className="between label">
        <h2>Рассказчики</h2>
        <button className="line" onClick={add}>
          <Plus size={16} />
          Добавить рассказчика
        </button>
      </div>
      <div className="gallery">
        {catalog.speakers.map((s) => (
          <article className="asset" key={s.id}>
            <button
              className="who"
              disabled={
                (!!s.languages && !s.languages.includes(language)) ||
                (speakers.length >= 3 && !speakers.includes(s.id))
              }
              onClick={() => toggle(s.id)}
              aria-pressed={speakers.includes(s.id)}
            >
              {s.portrait ? (
                <img alt="" src={"/media/" + s.portrait} />
              ) : (
                <CircleUserRound size={36} />
              )}
              <b>{s.name}</b>
              {speakers.includes(s.id) && <Check size={16} />}
            </button>
            <small>{s.personality || s.voice_label || s.voice}</small>
            {s.voice_previews?.[language] && (
              <audio
                controls
                preload="none"
                aria-label={"Голос " + s.name}
                src={"/media/" + s.voice_previews[language]}
              />
            )}
          </article>
        ))}
      </div>
      {!catalog.speakers.length && (
        <p className="muted">
          Выберите голос и добавьте портрет своего рассказчика.
        </p>
      )}
    </>
  );
}
const fmt = (n: number | null, unit = "") =>
  n === null
    ? "—"
    : n.toLocaleString("ru", { maximumFractionDigits: 1 }) + unit;
const money = (n: number | null) => (n === null ? "—" : "$" + n.toFixed(4));
export function Statistics({
  jobs,
  choose,
}: {
  jobs: JobSummary[];
  choose: (j: JobSummary) => void;
}) {
  const [days, setDays] = useState(30),
    [s, setStats] = useState<Stats>(),
    [error, setError] = useState(false);
  useEffect(() => {
    let active = true;
    setStats(undefined);
    setError(false);
    const load = () =>
      api<Stats>("/stats?days=" + days)
        .then((res) => {
          if (active) {
            setStats(res);
            setError(false);
          }
        })
        .catch(() => {
          if (active) setError(true);
        });
    void load();
    const timer = setInterval(load, 30000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [days]);
  const attention = jobs.filter(
    (j) =>
      ["failed", "needs_review"].includes(j.status) &&
      j.created >= Date.now() / 1000 - days * 86400,
  );
  return (
    <>
      <div className="between title-row">
        <h1>Статистика</h1>
        <select
          aria-label="Период"
          className="ctl"
          value={days}
          onChange={(e) => setDays(Number(e.target.value))}
        >
          {[1, 7, 30, 90].map((d) => (
            <option key={d} value={d}>
              {d === 1 ? "24 часа" : d + " дней"}
            </option>
          ))}
        </select>
      </div>
      {error && <p role="alert">Не удалось загрузить показатели.</p>}
      {s && (
        <>
          <div className="stats">
            {[
              [
                "Готовые ролики",
                fmt(s.success_rate === null ? null : 100 * s.success_rate, "%"),
                s.ready + " из " + s.completed + " завершённых",
              ],
              [
                "Время до результата",
                fmt(s.avg_seconds, " с"),
                "Включая очередь · p95 " + fmt(s.p95_seconds, " с"),
              ],
              [
                "Расход на готовый ролик",
                money(s.cost_per_ready),
                "С учётом неудачных попыток",
              ],
              [
                "Обращения к моделям",
                s.total ? fmt(s.calls) : "—",
                "Записей в журнале расходов",
              ],
              [
                "Токены на запуск",
                fmt(s.avg_tokens),
                "По завершённым заданиям",
              ],
              [
                "Повторные попытки",
                s.total ? fmt(s.retries) : "—",
                "Автоматическое восстановление",
              ],
            ].map(([label, value, note]) => (
              <article key={label} className="card">
                <small>{label}</small>
                <div className="stat">{value}</div>
                <small>{note}</small>
              </article>
            ))}
          </div>
          {s.total === 0 ? (
            <div className="card">
              <h2>Пока нет запусков</h2>
              <p className="muted">
                Здесь появятся показатели ваших роликов за выбранный период.
              </p>
            </div>
          ) : (
            <div className="card">
              <h2>Запуски за период</h2>
              <p>
                Всего {s.total} · В работе {s.active} · На проверке{" "}
                {s.needs_review} · Ошибок {s.failed} · Отменено {s.cancelled}
              </p>
              <p>
                Подтверждено {money(s.spent)} · В резерве {money(s.held)} ·
                Токенов {fmt(s.tokens)}
              </p>
            </div>
          )}
          {attention.length > 0 && (
            <>
              <h2 className="label">Требуют внимания</h2>
              {attention.map((j) => (
                <button className="entry" key={j.id} onClick={() => choose(j)}>
                  <span className="identity">
                    <b>{j.title}</b>
                    <small>{j.error || "Проверьте результат"}</small>
                  </span>
                  <ChevronRight size={17} />
                </button>
              ))}
            </>
          )}
          <details>
            <summary>Как считаются показатели</summary>
            <p>
              Выборка включает ваши задания по дате создания, в том числе новые
              версии. К завершённым относятся готовые ролики, ошибки и ролики на
              проверке. Успех означает статус «Готово» после автоматической
              проверки.
            </p>
            <p>
              Сумму подтверждённых расходов завершённых заданий делим на число
              готовых роликов. Время считаем от создания до последнего
              обновления. Показатель p95 — время, за которое завершилось 95%
              заданий. Отменённые и текущие запуски входят только в общие суммы.
            </p>
          </details>
        </>
      )}
    </>
  );
}
