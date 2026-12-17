import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  Check,
  Download,
  LogOut,
  Mail,
  Monitor,
  Moon,
  Plus,
  ShieldCheck,
  Sun,
  UserRound,
  Database,
  Sparkles,
} from "lucide-react";
import { api, client, fields, useAction } from "./client";
import { ModelSettings } from "./model-settings";
import { MailNotifications } from "./notifications";
import type { Me } from "./main";
import "./settings.css";

const sections = [
  ["Общие", UserRound],
  ["Почта", Mail],
  ["Безопасность", ShieldCheck],
  ["Ассистент", Sparkles],
  ["Данные", Database],
] as const;

function Themes() {
  const [theme, set] = useState(localStorage.theme || "system");
  return (
    <div className="theme-choices" role="group" aria-label="Тема оформления">
      {(
        [
          ["light", "Светлая", Sun],
          ["dark", "Тёмная", Moon],
          ["system", "Системная", Monitor],
        ] as const
      ).map(([id, title, Icon]) => (
        <button
          key={id}
          aria-pressed={theme === id}
          onClick={() => {
            localStorage.theme = id;
            document.documentElement.dataset.theme = id;
            set(id);
          }}
        >
          <div className={"theme-sample " + id} aria-hidden="true">
            <div>
              <i />
              <i />
              <i />
            </div>
            <div>
              <i />
              <i />
              <i />
              <i />
            </div>
          </div>
          <span>
            <Icon />
            {title}
            {theme === id && <Check />}
          </span>
        </button>
      ))}
    </div>
  );
}

function Sessions() {
  const { data = [], isError } = useQuery<
    { ref: string; expires: number; current: boolean }[]
  >({ queryKey: ["sessions"], queryFn: () => api("sessions"), gcTime: 0 });
  const { run, busy } = useAction();
  return (
    <>
      {isError && <p>Не удалось загрузить сеансы</p>}
      {data.map((s) => (
        <div key={s.ref} className="pref-row">
          <div>
            <strong>{s.current ? "Текущий сеанс" : "Другой сеанс"}</strong>
            <p>До {new Date(s.expires * 1000).toLocaleString("ru")}</p>
          </div>
          {!s.current && (
            <button
              disabled={busy}
              onClick={() => run(() => api("sessions/" + s.ref, {}))}
            >
              Завершить
            </button>
          )}
        </div>
      ))}
    </>
  );
}

export function Settings({
  initialSection,
  me,
  choose,
  back,
}: {
  me: Me;
  initialSection: string;
  choose: (id: string) => void;
  back: () => void;
}) {
  const [section, select] = useState(initialSection);
  const [editing, edit] = useState(false);
  const [verify, code] = useState(false);
  const [error, setError] = useState("");
  const [busy, wait] = useState(false);
  const [address, setAddress] = useState("");
  async function submit(url: string, body: object = {}, exit = true) {
    if (busy) return;
    wait(true);
    setError("");
    try {
      const result = await api(url, body);
      if (result?.verify) {
        code(true);
        return;
      }
      if (exit) {
        client.clear();
        location.replace("/login");
        return;
      }
      await client.invalidateQueries();
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "Не удалось сохранить изменения",
      );
    } finally {
      wait(false);
    }
  }
  function cancel() {
    edit(false);
    code(false);
    setError("");
    setAddress("");
  }
  return (
    <section className="preferences">
      <div className="prefs-inner">
        <div className="prefs-heading">
          <button aria-label="Назад" onClick={back}>
            <ArrowLeft />
          </button>
          <h1>Настройки</h1>
        </div>
        <div className="pref-tabs" role="group" aria-label="Разделы настроек">
          {sections.map(([title, Icon]) => (
            <button
              key={title}
              aria-pressed={section === title}
              disabled={busy}
              onClick={() => {
                cancel();
                select(title);
              }}
            >
              <Icon />
              {title}
            </button>
          ))}
        </div>
        <div key={section} className="pref-content">
          {error && <p role="alert">{error}</p>}
          {section === "Общие" && (
            <>
              <h2>Аккаунт</h2>
              <div className="pref-panel">
                <div className="pref-row">
                  <div>
                    <strong>{me.email}</strong>
                    <p>Логин для входа в OpenMail</p>
                  </div>
                  <button
                    disabled={busy}
                    onClick={() => (editing ? cancel() : edit(true))}
                  >
                    {editing ? "Отмена" : "Изменить логин"}
                  </button>
                </div>
                {editing && (
                  <form onSubmit={(e) => submit("login-email", fields(e))}>
                    <label>
                      Новый адрес
                      <input
                        name="email"
                        type="email"
                        required
                        autoComplete="email"
                        readOnly={verify}
                        value={address}
                        onChange={(e) => setAddress(e.target.value)}
                      />
                    </label>
                    <label>
                      Текущий пароль
                      <input
                        name="password"
                        type="password"
                        required
                        autoComplete="current-password"
                      />
                    </label>
                    {verify && (
                      <label>
                        Код из письма на новый адрес
                        <input
                          name="code"
                          inputMode="numeric"
                          autoComplete="one-time-code"
                          pattern="[0-9]{8}"
                          required
                        />
                      </label>
                    )}
                    <p>
                      После смены адреса войдите заново. Подключённые ящики
                      сохранятся.
                    </p>
                    <button className="primary" disabled={busy}>
                      {verify ? "Подтвердить код" : "Сохранить логин"}
                    </button>
                  </form>
                )}
              </div>
              <h2>Оформление</h2>
              <Themes />
              <div className="pref-row">
                <div>
                  <strong>Выход из аккаунта</strong>
                  <p>Завершить сеанс на этом устройстве</p>
                </div>
                <button disabled={busy} onClick={() => submit("logout")}>
                  <LogOut />
                  Выйти
                </button>
              </div>
            </>
          )}
          {section === "Почта" && (
            <>
              <MailNotifications accounts={me.accounts} />
              <h2>Почтовые ящики</h2>
              <div className="pref-panel">
                {me.accounts.map((a) => (
                  <div key={a.id} className="pref-row">
                    <div>
                      <strong>{a.login}</strong>
                      <p>
                        {a.host
                          ? `${a.host} · ${a.state} · ${a.days} дн.`
                          : "Демонстрационные письма"}
                      </p>
                      {a.last_sync ? (
                        <p>
                          Синхронизация:{" "}
                          {new Date(a.last_sync * 1000).toLocaleString("ru")}
                        </p>
                      ) : null}
                    </div>
                    <button onClick={() => choose(a.id)}>Открыть</button>
                    <button
                      className="danger"
                      disabled={busy}
                      onClick={() =>
                        confirm(
                          `Отключить ${a.login} и удалить все локальные данные этого ящика?`,
                        ) && submit(`accounts/${a.id}/delete`, {}, false)
                      }
                    >
                      Отключить
                    </button>
                  </div>
                ))}
                <div className="pref-row">
                  <button className="primary" onClick={() => choose("")}>
                    <Plus />
                    Подключить почту
                  </button>
                </div>
              </div>
            </>
          )}
          {section === "Безопасность" && (
            <>
              <h2>Смена пароля</h2>
              <div className="pref-panel">
                <form
                  onSubmit={(e) => {
                    const { password, new: next, repeat } = fields(e);
                    if (next !== repeat)
                      return setError("Новые пароли не совпадают");
                    if (next === password)
                      return setError("Введите другой пароль");
                    submit("security", { password, new: next });
                  }}
                >
                  <label>
                    Текущий пароль
                    <input
                      type="password"
                      required
                      name="password"
                      autoComplete="current-password"
                    />
                  </label>
                  <label>
                    Новый пароль
                    <input
                      type="password"
                      required
                      minLength={12}
                      maxLength={256}
                      placeholder="Не менее 12 символов"
                      name="new"
                      autoComplete="new-password"
                    />
                  </label>
                  <label>
                    Повторите пароль
                    <input
                      type="password"
                      required
                      name="repeat"
                      autoComplete="new-password"
                    />
                  </label>
                  <p>После смены пароля все сеансы завершатся.</p>
                  <button className="primary" disabled={busy}>
                    Сменить пароль
                  </button>
                </form>
              </div>
              <h2>Активные сеансы</h2>
              <div className="pref-panel">
                <Sessions />
                <div className="pref-row">
                  <button
                    disabled={busy}
                    onClick={() => submit("logout?all_sessions=true")}
                  >
                    Завершить все сеансы
                  </button>
                </div>
              </div>
            </>
          )}
          {section === "Ассистент" && <ModelSettings email={me.email} />}
          {section === "Данные" && (
            <>
              <h2>Экспорт</h2>
              <div className="pref-panel">
                <div className="pref-row">
                  <div>
                    <strong>Копия данных</strong>
                    <p>Письма, черновики, прочитанные вложения и память</p>
                  </div>
                  <a href="/api/export" download>
                    <Download />
                    Скачать JSON
                  </a>
                </div>
              </div>
              <h2>Удаление аккаунта</h2>
              <div className="pref-panel">
                <form
                  onSubmit={(e) => {
                    const f = fields(e);
                    if (
                      confirm(
                        "Удалить аккаунт и все его локальные данные без возможности восстановления?",
                      )
                    )
                      submit("security?delete=true", f);
                  }}
                >
                  <p>
                    Локальные данные всех ящиков будут удалены навсегда. Письма
                    на почтовых серверах сохранятся.
                  </p>
                  <label>
                    Текущий пароль
                    <input
                      required
                      name="password"
                      type="password"
                      autoComplete="current-password"
                    />
                  </label>
                  <button className="danger" disabled={busy}>
                    Удалить аккаунт
                  </button>
                </form>
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
