import { useEffect, useState, type ReactNode } from "react";
import { ArrowRight, Loader2 } from "lucide-react";
import { api, ApiError, bindAuthor } from "./api";
import type { Author } from "./types";

export function Mark() {
  return (
    <span className="mark" aria-hidden>
      <svg
        viewBox="0 0 30 30"
        fill="none"
        stroke="#111712"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M4 23V7M9 26V4M15 5L27 15L15 25z" fill="#111712" />
      </svg>
    </span>
  );
}

function Login() {
  const error = new URLSearchParams(location.search).has("auth_error");
  return (
    <main className="login">
      <div className="hero">
        <div className="between">
          <Mark />
          <small className="cap">Вертикальное видео</small>
        </div>
        <svg
          className="graphic"
          aria-hidden
          viewBox="0 0 700 800"
          preserveAspectRatio="xMaxYMid slice"
        >
          {Array.from({ length: 15 }, (_, i) => (
            <rect
              key={i}
              x={360 + i * 12}
              y={174 + i * 9}
              width="292"
              height="519"
              rx="26"
              fill="none"
              stroke="#c7ed82"
              strokeOpacity={0.1 + i * 0.047}
              transform={"rotate(" + (-26 + 2.6 * i) + " 595 490)"}
            />
          ))}
          <path fill="#d9f76c" d="M563 440v88l72-44z" />
        </svg>
        <h1>
          Brainrot<span>Studio</span>
        </h1>
        <div className="between">
          <small>Мультиагентная студия</small>
          <small>9 : 16</small>
        </div>
      </div>
      <div className="gate">
        <article>
          <h2>Вход в студию</h2>
          <p>Создавайте вертикальные ролики и следите за работой агентов.</p>
          {error && (
            <p role="alert">Не удалось завершить вход. Начните заново.</p>
          )}
          <a className="primary" href="/auth/login">
            Войти через Keycloak
            <ArrowRight size={19} />
          </a>
          <div>
            <small>Нет аккаунта? </small>
            <a className="link" href="/auth/register">
              Зарегистрироваться
            </a>
          </div>
        </article>
      </div>
    </main>
  );
}

export function Session({
  children,
}: {
  children: (user: Author, logout: () => void) => ReactNode;
}) {
  const [user, setUser] = useState<Author | null>();
  const [error, setError] = useState(false);
  const [leaving, setLeaving] = useState(false);
  useEffect(() => {
    let active = true,
      version = 0;
    const channel =
      typeof BroadcastChannel === "function"
        ? new BroadcastChannel("brainrot-session")
        : null;
    function forget() {
      ++version;
      bindAuthor("");
      setUser(null);
      setError(false);
      if (!location.search.includes("auth_error"))
        history.replaceState(null, "", "/");
    }
    async function load() {
      const task = ++version;
      try {
        const author = await api<Author>("/me");
        if (!active || version !== task) return;
        bindAuthor(author.id);
        setUser(author);
        setError(false);
        channel?.postMessage(author.id);
      } catch (e) {
        if (!active || version !== task) return;
        if (e instanceof ApiError && e.status === 401) forget();
        else setError(true);
      }
    }
    if (channel)
      channel.onmessage = (e) => {
        if (e.data !== user?.id) forget();
      };
    const restore = (event: PageTransitionEvent) => {
      if (event.persisted) location.reload();
    };
    window.addEventListener("pageshow", restore);
    window.addEventListener("studio-expired", forget);
    window.addEventListener("focus", load);
    void load();
    return () => {
      active = false;
      channel?.close();
      window.removeEventListener("focus", load);
      window.removeEventListener("pageshow", restore);
      window.removeEventListener("studio-expired", forget);
    };
  }, [user?.id]);
  async function logout() {
    if (!user || leaving) return;
    setLeaving(true);
    try {
      const response = await fetch("/auth/logout", {
        method: "POST",
        headers: { "X-Studio-User": user.id },
      });
      if (response.status === 401) {
        location.replace("/");
        return;
      }
      if (!response.ok) throw Error();
      const { url } = await response.json();
      if (typeof BroadcastChannel === "function") {
        const other = new BroadcastChannel("brainrot-session");
        other.postMessage(null);
        other.close();
      }
      bindAuthor("");
      history.replaceState(null, "", "/");
      location.replace(url);
    } catch {
      setLeaving(false);
      setError(true);
    }
  }
  if (error)
    return (
      <main className="center">
        <h2>Нет связи со студией</h2>
        <button className="primary" onClick={() => location.reload()}>
          Повторить
        </button>
      </main>
    );
  if (user === undefined || leaving)
    return (
      <main className="center" role="status">
        <Loader2 className="spin" />{" "}
        {leaving ? "Завершаем сеанс" : "Открываем студию"}
      </main>
    );
  return user ? <div key={user.id}>{children(user, logout)}</div> : <Login />;
}
