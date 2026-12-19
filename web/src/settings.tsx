import { Fragment, useState } from "react";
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
import { Appearance } from "./appearance";
import { PixelSettings } from "./pixel";
import type { Me } from "./main";
import "./settings.css";

const sections = [
  ["Общие", UserRound],
  ["Почта", Mail],
  ["Безопасность", ShieldCheck],
  ["Ассистент", Sparkles],
  ["Данные", Database],
] as const;

function BackupSettings() {
  const [busy, lock] = useState(false);
  const [name, saved] = useState("");
  const [error, warn] = useState("");
  async function create(form: HTMLFormElement) {
    if (busy) return;
    const password = new FormData(form).get("password");
    form.reset();
    lock(true);
    saved("");
    warn("");
    try {
      saved((await api("backup", { password })).name);
    } catch (e) {
      warn(e instanceof Error ? e.message : "Не удалось создать копию.");
    } finally {
      lock(false);
    }
  }
  return (
    <>
      <h2>Резервная копия на компьютере</h2>
      <div className="pref-panel">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void create(e.currentTarget);
          }}
        >
          <p>
            Для профиля с одним аккаунтом. Сохраняет базу всех ящиков, включая
            письма, черновики и настройки Пикселя. Дождитесь сохранения правок.
          </p>
          <label>
            Пароль OpenMail
            <input
              required
              name="password"
              type="password"
              autoComplete="current-password"
              disabled={busy}
            />
          </label>
          <button className="primary" disabled={busy}>
            {busy ? "Создаю и проверяю…" : "Создать резервную копию"}
          </button>
          {error && <p role="alert">{error}</p>}
          {name && (
            <p role="status">
              Готово: backups/{name}. Перенесите архив на другой носитель.
              Сохраните openmail.key отдельно — без него восстановление
              невозможно.
            </p>
          )}
          <details>
            <summary>Где найти копию и как восстановить?</summary>
            <p>
              Папка OpenMail: на Mac — ~/Library/Application Support/OpenMail, в
              Windows — %LOCALAPPDATA%/OpenMail, в Linux —
              $XDG_DATA_HOME/OpenMail или ~/.local/share/OpenMail. Архивы
              находятся в backups, ключ openmail.key — рядом с папкой backups.
            </p>
            <p>
              Полностью завершите OpenMail. Переименуйте прежнюю папку, создайте
              пустую на её месте. Скопируйте туда ключ и архив, назвав архив
              restore.openmail. Запустите приложение и войдите с паролем на
              момент копирования.
            </p>
            <p>
              Старая очередь не отправится автоматически. Сверьте «Исходящие» с
              почтовым сервером. Копии сохраняются до ручного удаления.
            </p>
          </details>
        </form>
      </div>
    </>
  );
}

function SmtpSettings({ box }: { box: Me["accounts"][number] }) {
  const [busy, lock] = useState(false);
  const [error, warn] = useState("");
  const [status, tell] = useState("");
  async function save(form: HTMLFormElement, reset = false) {
    if (busy) return;
    const data = Object.fromEntries(new FormData(form));
    lock(true);
    warn("");
    tell("Проверяю…");
    try {
      await api(
        "smtp/" + box.id,
        reset ? null : { ...data, port: Number(data.port) },
      );
      form.reset();
      await client.invalidateQueries({ queryKey: ["me"] });
      tell(reset ? "Настройки сброшены" : "SMTP проверен и сохранён.");
    } catch (e) {
      tell("");
      warn(e instanceof Error ? e.message : "Не удалось сохранить SMTP.");
    } finally {
      lock(false);
    }
  }
  return (
    <details className="smtp-settings">
      <summary>
        Свой SMTP{box.smtp_host ? ` · ${box.smtp_host}:${box.smtp_port}` : ""}
      </summary>
      <form
        key={JSON.stringify([
          box.smtp_host,
          box.smtp_port,
          box.smtp_login,
          box.smtp_sender,
        ])}
        onSubmit={(e) => {
          e.preventDefault();
          void save(e.currentTarget);
        }}
      >
        <p>
          Проверим вход на сервер без отправки письма. Укажите отдельные данные
          SMTP для {box.login}.
        </p>
        <label>
          Сервер SMTP
          <input
            name="host"
            required
            maxLength={253}
            placeholder="smtp.example.org"
            defaultValue={box.smtp_host ?? ""}
            autoComplete="off"
          />
        </label>
        <label>
          Защита соединения
          <select name="port" defaultValue={box.smtp_port ?? 587}>
            <option value={587}>STARTTLS · 587</option>
            <option value={465}>TLS · 465</option>
          </select>
        </label>
        <label>
          Адрес отправителя
          <input
            name="sender"
            type="email"
            required
            defaultValue={
              box.smtp_sender ?? (box.login.includes("@") ? box.login : "")
            }
          />
        </label>
        <label>
          Логин SMTP
          <input
            name="login"
            required
            autoComplete="off"
            defaultValue={box.smtp_login ?? box.login}
          />
        </label>
        <label>
          Пароль SMTP
          <input
            name="password"
            type="password"
            required
            autoComplete="new-password"
          />
        </label>
        <button className="primary" disabled={busy}>
          Проверить и сохранить SMTP
        </button>
        {box.smtp_host && (
          <button
            type="button"
            disabled={busy}
            onClick={(e) => {
              if (
                confirm(
                  "Сбросить пользовательский SMTP и вернуться к стандартным настройкам?",
                )
              )
                void save(e.currentTarget.form!, true);
            }}
          >
            Сбросить SMTP
          </button>
        )}
        {error && <p role="alert">{error}</p>}
        {status && <p role="status">{status}</p>}
      </form>
    </details>
  );
}

function Themes() {
  const [theme, set] = useState(localStorage.theme || "system");
  function choose(id: string) {
    document.documentElement.dataset.theme = id;
    set(id);
    localStorage.theme = id;
  }
  return (
    <>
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
            onClick={() => choose(id)}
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
      <Appearance resetTheme={() => choose("system")} />
    </>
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
                  <Fragment key={a.id}>
                    <div className="pref-row">
                      <div>
                        <strong>{a.login}</strong>
                        <p>
                          {a.host
                            ? `${a.protocol === "ews" ? "EWS" : "IMAP"} · ${a.host} · ${a.state} · ${a.days} дн.`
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
                    {a.host && me.smtp_enabled && <SmtpSettings box={a} />}
                  </Fragment>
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
          {section === "Ассистент" && (
            <>
              <PixelSettings accounts={me.accounts} />
              <ModelSettings email={me.email} />
            </>
          )}
          {section === "Данные" && (
            <>
              {me.desktop && <BackupSettings />}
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
                    на почтовых серверах сохранятся. Созданные ранее копии нужно
                    удалить отдельно.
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
