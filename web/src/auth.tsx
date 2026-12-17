import { useState, useEffect, useRef, FormEvent } from "react";
import {
  ArrowRight,
  Play,
  Pause,
  Mail,
  LockKeyhole,
  Eye,
  EyeOff,
  ShieldCheck,
  Sun,
  Moon,
  Monitor,
  KeyRound,
} from "lucide-react";
import { api, client, fields } from "./client";
import { Pixels } from "./courier";
import { useQuery } from "@tanstack/react-query";

const showPostmaster = false;

export function Brand() {
  return (
    <a
      className="mail-brand mail-logo"
      href="/app"
      aria-label="OpenMail"
      title="Открыть OpenMail"
    />
  );
}

function Postmaster() {
  const video = useRef<HTMLVideoElement>(null);
  const [playing, setPlaying] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const player = video.current!;
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => {
      if (motion.matches) player.pause();
      else void player.play().catch(() => setPlaying(false));
    };
    update();
    motion.addEventListener("change", update);
    return () => motion.removeEventListener("change", update);
  }, []);
  return (
    <section className="postmaster" aria-label="Почтовый помощник OpenMail">
      <Brand />
      <div className="agent-scene">
        <video
          ref={video}
          aria-label="Робот разбирает письма и отмечает важные звёздочкой"
          muted
          loop
          playsInline
          preload="none"
          poster="/app/postmaster.webp"
          onPlaying={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
        >
          <source src="/app/postmaster.webm" type="video/webm" />
          <source
            src="/app/postmaster.mp4"
            type="video/mp4"
            onError={() => setFailed(true)}
          />
        </video>
      </div>
      <div className="agent-caption">
        <h2>Сначала — важное.</h2>
        <p>
          OpenMail подскажет, какие письма ждут ответа, и соберёт поручения
          в одном месте.
        </p>
      </div>
      {!failed && (
        <button
          className="playback"
          aria-label={playing ? "Приостановить видео" : "Воспроизвести видео"}
          onClick={() => {
            const player = video.current!;
            if (player.paused)
              void player.play().catch(() => setPlaying(false));
            else player.pause();
          }}
        >
          {playing ? <Pause /> : <Play />}
        </button>
      )}
    </section>
  );
}

function Appearance() {
  const [active, select] = useState(localStorage.theme || "system");
  document.documentElement.dataset.theme = active;
  return (
    <div className="appearance" role="group" aria-label="Оформление">
      {(
        [
          ["light", "Светлая", Sun],
          ["system", "Системная", Monitor],
          ["dark", "Тёмная", Moon],
        ] as const
      ).map(([id, title, Icon]) => (
        <button
          key={id}
          title={title}
          aria-label={title}
          aria-pressed={active === id}
          onClick={() => {
            localStorage.theme = id;
            select(id);
          }}
        >
          <Icon />
        </button>
      ))}
    </div>
  );
}

type Mode = "login" | "register" | "reset";
export function Auth() {
  const {
    data: options,
    isError,
    refetch,
  } = useQuery<{ email_codes: boolean }>({
    queryKey: ["auth-options"],
    queryFn: () => api("auth-options"),
    refetchInterval: false,
  });
  const [action, mode] = useState<Mode>(
    location.pathname === "/register" ? "register" : "login",
  );
  const [sent, send] = useState(false);
  const [email, setEmail] = useState("");
  const [visible, reveal] = useState(false);
  const [error, warn] = useState("");
  const [busy, wait] = useState(false);
  const login = action === "login";
  const direct = action === "register" && options?.email_codes === false;
  function change(next: Mode) {
    history.replaceState(
      null,
      "",
      next === "register" ? "/register" : "/login",
    );
    mode(next);
    send(false);
    reveal(false);
    warn("");
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    const data = fields(event);
    if (busy) return;
    wait(true);
    warn("");
    try {
      if (!login && !options) return;
      if (!login && !direct && !sent) {
        await api("code", { email, action });
        send(true);
      } else {
        await api("auth", { ...data, email, action });
        await client.invalidateQueries({ queryKey: ["me"] });
      }
    } catch (e) {
      warn(
        e instanceof TypeError
          ? "Нет связи с сервером. Попробуйте ещё раз."
          : e instanceof Error
            ? e.message
            : "Не удалось войти",
      );
    } finally {
      wait(false);
    }
  }
  return (
    <main className={showPostmaster ? "access" : "access access-simple"}>
      {showPostmaster && <Postmaster />}
      <section className="auth-side">
        {showPostmaster ? (
          <Appearance />
        ) : (
          <div className="access-bar">
            <Brand />
            <Appearance />
          </div>
        )}
        {!login && !options ? (
          <div role="status">
            {isError ? (
              <button onClick={() => refetch()}>Повторить подключение</button>
            ) : (
              "Загрузка…"
            )}
          </div>
        ) : (
          <form className="access-form" key={action} onSubmit={submit}>
            <div className="intro">
              <h1>
                {login
                  ? "С возвращением"
                  : sent
                    ? "Проверьте почту"
                    : action === "register"
                      ? "Создать аккаунт"
                      : "Восстановить доступ"}
              </h1>
              <p>
                {login
                  ? "Войдите в свой аккаунт OpenMail"
                  : sent
                    ? "Введите код из письма и задайте пароль. Код действует 10 минут."
                    : direct
                      ? "Адрес нужен для входа. Придумайте отдельный пароль для OpenMail."
                      : "На этот адрес придёт код подтверждения."}
              </p>
            </div>
            <div>
              <div className="access-label">
                <label htmlFor="access-mail">Электронная почта</label>
                {sent && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => change(action)}
                  >
                    Изменить
                  </button>
                )}
              </div>
              <div className="access-field">
                <Mail />
                <input
                  id="access-mail"
                  type="email"
                  placeholder="name@example.com"
                  autoComplete="username"
                  required
                  readOnly={sent || busy}
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>
            </div>
            {sent && (
              <div>
                <div className="access-label">
                  <label htmlFor="access-code">Код из письма</label>
                </div>
                <div className="access-field">
                  <KeyRound />
                  <input
                    id="access-code"
                    autoFocus
                    name="code"
                    inputMode="numeric"
                    pattern="[0-9]{8}"
                    maxLength={8}
                    required
                    autoComplete="one-time-code"
                    placeholder="8 цифр"
                  />
                </div>
              </div>
            )}
            {(login || direct || sent) && (
              <div>
                <div className="access-label">
                  <label htmlFor="access-password">
                    {login
                      ? "Пароль"
                      : direct
                        ? "Пароль OpenMail"
                        : "Новый пароль"}
                  </label>
                  {login && options?.email_codes && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => change("reset")}
                    >
                      Забыли пароль?
                    </button>
                  )}
                </div>
                <div className="access-field">
                  <LockKeyhole />
                  <input
                    id="access-password"
                    name="password"
                    type={visible ? "text" : "password"}
                    autoComplete={login ? "current-password" : "new-password"}
                    placeholder={login ? "Введите пароль" : "От 12 символов"}
                    required
                    minLength={12}
                    maxLength={256}
                  />
                  <button
                    type="button"
                    aria-label={visible ? "Скрыть пароль" : "Показать пароль"}
                    onClick={() => reveal(!visible)}
                  >
                    {visible ? <EyeOff /> : <Eye />}
                  </button>
                </div>
              </div>
            )}
            {error && (
              <div className="access-error" role="alert">
                {error}
              </div>
            )}
            <button className="enter" disabled={busy}>
              {login
                ? "Войти"
                : direct
                  ? "Создать аккаунт"
                  : sent
                    ? "Подтвердить"
                    : "Получить код"}
              {busy ? <Pixels /> : <ArrowRight />}
            </button>
            <div className="switch-mode">
              {login
                ? "Нет аккаунта? "
                : action === "register"
                  ? "Уже есть аккаунт? "
                  : ""}
              <button
                type="button"
                disabled={busy || (login && !options)}
                onClick={() => change(login ? "register" : "login")}
              >
                {login ? "Создать аккаунт" : "Вернуться ко входу"}
              </button>
            </div>
          </form>
        )}
        <div className="access-privacy">
          <ShieldCheck /> Данные хранятся на вашем сервере
        </div>
      </section>
    </main>
  );
}
