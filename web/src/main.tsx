import { useState, useEffect, useRef, useMemo } from "react";
import {
  api,
  client,
  fields,
  registerDraftWriter,
  useAction,
  useOffline,
} from "./client";
import { Memory, Remember, Deadlines } from "./memory";
import { AddEvent, Calendar, TodayEvents } from "./calendar";
import { Auth, Brand } from "./auth";
import { Sidebar, sectionLabel } from "./sidebar";
import { Actions, useSelection } from "./organize";
import { Preview } from "./preview";
import { Settings } from "./settings";
import { initAppearance } from "./appearance";
import { contactKey, preferred, usePixel } from "./pixel";
import { Projects } from "./projects";
import { Contacts } from "./contacts";
import { SmartSearch } from "./search";
import { QuickSearch } from "./quick-search";
import { listMail, useBodyHits, withDraft } from "./mail-list";
import { Sorting, categoryOf } from "./rules";
import { Templates } from "./templates";
import { Composer, useLetters, deliveryLabels, type Source } from "./compose";
import type { Review } from "./chat";
import { useMailNotifications } from "./notifications";
import { Chat } from "./chat";
import { Collecting, Courier, Pixels } from "./courier";
import { CategoryPicker } from "./category-picker";
import { createRoot } from "react-dom/client";
import {
  QueryClientProvider,
  useQuery,
  useQueries,
  type UseQueryResult,
} from "@tanstack/react-query";
import { MotionConfig, motion } from "motion/react";
import {
  Inbox,
  Reply,
  ReplyAll,
  Forward,
  FilePenLine,
  FileImage,
  FileSpreadsheet,
  FileText,
  FileType,
  Paperclip,
  Search,
  RefreshCw,
  Sparkles,
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  ArrowLeft,
  ListFilter,
  X,
  Mail,
  Plus,
  MessageSquareText,
  Tag,
  CircleCheck,
  PanelRight,
} from "lucide-react";
import "@fontsource-variable/inter";
import "@fontsource-variable/manrope";
import "./style.css";
import "./auth.css";
import "./workspace.css";
import "./sidebar.css";

type Account = {
  local_folders?: Record<string, string> | null;
  protocol?: string | null;
  smtp_host?: string | null;
  smtp_port?: number | null;
  smtp_sender?: string | null;
  smtp_login?: string | null;
  smtp?: string | null;
  next_event?: string | null;
  next_due?: string | null;
  arrival?: number | null;
  folders?: Record<string, string>;
  unread: number;
  oauth?: string;
  id: string;
  host: string;
  login: string;
  state: string;
  days: number;
  last_sync: number;
};
export type Me = {
  desktop?: boolean;
  email: string;
  accounts: Account[];
  hosts: string[];
  custom_imap?: boolean;
  document_parser?: boolean;
  ews_enabled?: boolean;
  smtp_enabled?: boolean;
  providers: Record<string, string[]>;
  oauth: Record<string, { host: string; configured: boolean }>;
  categories: string[];
  ai: {
    base: string;
    model: string;
    connection: string;
    local?: boolean;
    chatConsent?: boolean;
  };
};
export type Message = {
  local_revision: number;
  local_folder: string | null;
  source_folder: string;
  local_unread: number | null;
  contacts?: Record<string, string>;
  pending_contacts?: string[];
  account: string;
  folder: string;
  id: string;
  sender: string;
  subject: string;
  recipients: string;
  body?: string;
  project_ids?: string[];
  thread: string;
  received: number;
  files: string[];
  category: string | null;
  rule_category?: string;
  rule_position?: number;
  task: string;
  draft: string;
  unread: number;
  analysis: {
    promises?: string[];
    waiting?: string;
    waitingFor?: string;
    category: string;
    summary: string;
    task: string;
    requests?: string[];
    important: boolean;
    reply: boolean;
    ai?: { model: string; summary: string; quote: string; reply: string };
  };
};
document.documentElement.dataset.theme = localStorage.theme || "system";
initAppearance();
const passwordPages: Record<string, string> = {
  "imap.mail.ru": "https://account.mail.ru/user/2-step-auth/passwords/",
  "imap.gmail.com": "https://myaccount.google.com/apppasswords",
  "imap.yandex.ru": "https://id.yandex.ru/security/app-passwords",
};
async function authorize(data: Record<string, unknown>) {
  if (/OpenMail(Mac|Desktop)\//.test(navigator.userAgent)) {
    alert(
      "Для подключения OAuth откройте OpenMail в браузере через меню приложения и войдите в тот же аккаунт.",
    );
    return;
  }
  const { url } = await api("oauth/start", data);
  location.assign(url);
}

function OAuthReturn() {
  const [error, setError] = useState("");
  useEffect(() => {
    const params = new URLSearchParams(location.search);
    const provider = location.pathname.split("/").pop();
    history.replaceState(null, "", "/app");
    api("oauth/finish", {
      provider,
      state: params.get("state"),
      code: params.get("code") || "",
    })
      .then((id) => location.replace("/app?mailbox=" + encodeURIComponent(id)))
      .catch((e) => setError(e.message || "Не удалось завершить подключение"));
  }, []);
  return (
    <div className="boot">
      {error ? (
        <div className="card">
          <h2>Почта не подключена</h2>
          <p role="alert">{error}</p>
          <a href="/app?connect">Вернуться к подключению</a>
        </div>
      ) : (
        <Collecting label="Проверяю доступ к входящим" />
      )}
    </div>
  );
}

function Connect({
  me,
  choose,
  section,
}: {
  me: Me;
  choose: (id: string) => void;
  section?: string;
}) {
  const { run, busy } = useAction();
  const add = (b: Record<string, unknown>) =>
    run(async () => {
      setIssue("");
      try {
        const id = await api("accounts", b);
        await client.invalidateQueries({ queryKey: ["me"] });
        choose(id);
      } catch (error) {
        if (!b.exchange) throw error;
        setIssue(
          error instanceof Error
            ? error.message
            : "Не удалось подключиться к Exchange.",
        );
      }
    });
  const demo = me.accounts.find((a) => !a.host);
  const [login, setLogin] = useState("");
  const [manual, setManual] = useState("");
  const [customHost, setCustomHost] = useState("");
  const [useEws, setEws] = useState(false);
  const [days, setDays] = useState("7");
  const [viaOAuth, setOAuth] = useState<boolean>();
  const [issue, setIssue] = useState("");
  const [authorizing, wait] = useState(false);
  const domain = login
    .trim()
    .toLowerCase()
    .match(/^[^@]+@([^@]+)$/)?.[1];
  const suggested = Object.keys(me.providers).find(
    (host) => domain && me.providers[host].includes(domain),
  );
  const exchange = !suggested && manual === "@exchange";
  const ews = exchange && useEws;
  const name = customHost.trim().toLowerCase();
  const host = exchange
    ? ews
      ? name.replace(/^https:\/\/([^/]+)\/ews\/exchange\.asmx\/?$/, "$1")
      : name
    : suggested || manual;
  const validHost =
    host.length <= 253 &&
    /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/.test(host);
  const allowed = exchange
    ? validHost &&
      !Object.hasOwn(me.providers, host) &&
      (ews ? me.ews_enabled : me.custom_imap || me.hosts.includes(host))
    : me.hosts.includes(host);
  const service = Object.keys(me.oauth).find(
    (name) => me.oauth[name].host === host,
  );
  const config = service ? me.oauth[service] : undefined;
  const external =
    !exchange &&
    service &&
    (service === "microsoft" || (viaOAuth ?? config?.configured));
  const label = service === "google" ? "Google" : "Microsoft";
  return (
    <section className="center">
      <div>
        <div className="badge">
          <Inbox /> {section ? sectionLabel(section) : "Начало работы"}
        </div>
        <h1>{demo ? "Ваши ящики" : "С чего начнём?"}</h1>
        {section && (
          <p role="status">
            Чтобы открыть раздел «{sectionLabel(section)}», добавьте ящик или
            попробуйте демонстрацию.
          </p>
        )}
        <p>
          Попробуйте Пикселя на вымышленных письмах. Подключать почту или
          добавлять ключ AI не нужно.
        </p>
        <button
          disabled={busy}
          className="primary"
          onClick={() => (demo ? choose(demo.id) : add({ demo: true }))}
        >
          {busy ? (
            <>
              Подключаем <Pixels />
            </>
          ) : (
            <>
              Открыть демонстрацию <ArrowRight />
            </>
          )}
        </button>
      </div>
      <form
        className="card mail-connect"
        onSubmit={(e) => {
          const f = fields(e);
          if (external) {
            wait(true);
            setIssue("");
            authorize({ ...f, provider: service, days: Number(f.days) }).catch(
              (e) => {
                wait(false);
                setIssue(e.message);
              },
            );
            return;
          }
          if (allowed)
            add({
              ...f,
              host,
              exchange,
              ...(ews ? { protocol: "ews" } : {}),
              days: Number(f.days),
            });
        }}
      >
        <h2>Подключите почту</h2>
        <small>
          OpenMail не отмечает письма прочитанными. Отправка через SMTP требует
          подтверждения.
        </small>
        <input
          name="login"
          required
          placeholder="Адрес почты или логин"
          aria-label="Адрес почты или логин"
          autoComplete="username"
          disabled={busy || authorizing}
          value={login}
          onChange={(e) => {
            setLogin(e.target.value);
            if (suggested) setManual("");
            setOAuth(undefined);
            setIssue("");
          }}
        />
        {suggested ? (
          <small>IMAP · {suggested} · TLS 993</small>
        ) : (
          (me.hosts.length > 0 || me.custom_imap || me.ews_enabled) && (
            <CategoryPicker
              label="Сервер IMAP"
              options={[...me.hosts, "@exchange"]}
              display={(host) =>
                host === "@exchange"
                  ? "Exchange — свой сервер"
                  : host || "Выберите сервер IMAP"
              }
              disabled={busy || authorizing}
              value={manual}
              onChange={(host) => {
                setManual(host);
                setEws(!me.hosts.length && !me.custom_imap && !!me.ews_enabled);
                setOAuth(undefined);
                setIssue("");
              }}
            />
          )
        )}
        {exchange && (
          <>
            {me.ews_enabled && (
              <div
                className="mail-methods"
                role="group"
                aria-label="Протокол Exchange"
              >
                {[false, true].map((value) => (
                  <button
                    type="button"
                    key={String(value)}
                    aria-pressed={value === ews}
                    disabled={busy || authorizing}
                    onClick={() => {
                      setEws(value);
                      setIssue("");
                    }}
                  >
                    {value ? "EWS · HTTPS" : "IMAP · TLS"}
                  </button>
                ))}
              </div>
            )}
            <label className="exchange-host">
              Сервер Exchange
              <input
                autoFocus
                required
                autoCapitalize="none"
                spellCheck={false}
                autoComplete="off"
                disabled={busy || authorizing}
                placeholder={
                  ews
                    ? "https://mail.example.org/EWS/Exchange.asmx"
                    : "mail.company.ru"
                }
                maxLength={ews ? 290 : 253}
                value={customHost}
                onChange={(e) => {
                  setCustomHost(e.target.value);
                  setIssue("");
                }}
              />
            </label>
            {ews ? (
              <small>
                EWS · HTTPS 443 · Только чтение. Введите имя сервера или ссылку
                на /EWS/Exchange.asmx. Нужен вход Basic. NTLM и ActiveSync не
                поддерживаются.
              </small>
            ) : (
              <small>
                IMAP · TLS 993 · Только чтение. Введите публичное имя сервера
                без https:// и /owa. Для Exchange Online выберите
                outlook.office365.com.
              </small>
            )}
            {host && !allowed && (
              <small role="alert">
                {!validHost
                  ? ews
                    ? "Укажите имя или HTTPS-адрес /EWS/Exchange.asmx."
                    : "Укажите имя вида mail.company.ru без порта и пути."
                  : Object.hasOwn(me.providers, host)
                    ? "Выберите этот сервер из списка."
                    : "Администратор должен добавить сервер в IMAP_HOSTS."}
              </small>
            )}
          </>
        )}
        {allowed ? (
          <>
            {service === "google" && (
              <div
                className="mail-methods"
                role="group"
                aria-label="Способ подключения"
              >
                <button
                  type="button"
                  aria-pressed={!!external}
                  onClick={() => {
                    setOAuth(true);
                    setIssue("");
                  }}
                >
                  Google
                </button>
                <button
                  type="button"
                  aria-pressed={!external}
                  onClick={() => {
                    setOAuth(false);
                    setIssue("");
                  }}
                >
                  Пароль приложения
                </button>
              </div>
            )}
            {external && config ? (
              <div className="mail-oauth" key={service}>
                <small>
                  Выберите в {label} тот же адрес. OpenMail проверит доступ к
                  входящим в режиме чтения.
                </small>
                {service === "google" && (
                  <small>
                    Google запрашивает полный доступ к почте для IMAP. OpenMail
                    не отправляет и не удаляет письма.
                  </small>
                )}
                {!config.configured && (
                  <>
                    <strong>Настройка OAuth · {label}</strong>
                    <small>
                      Для этой установки нужен идентификатор приложения.{" "}
                      <a
                        target="_blank"
                        rel="noopener noreferrer"
                        href={
                          service === "google"
                            ? "https://console.cloud.google.com/auth/clients"
                            : "https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade"
                        }
                      >
                        Открыть консоль {label}
                      </a>
                    </small>
                    <small>
                      Адрес возврата:{" "}
                      <code>
                        {location.origin}/oauth/{service}
                      </code>
                    </small>
                    <input
                      required
                      name="client_id"
                      placeholder="Client ID приложения"
                      aria-label="Client ID приложения"
                      autoComplete="off"
                    />
                    {service === "google" && (
                      <input
                        required
                        type="password"
                        name="client_secret"
                        aria-label="Client secret приложения"
                        placeholder="Client secret приложения"
                        autoComplete="new-password"
                      />
                    )}
                  </>
                )}
              </div>
            ) : (
              <>
                {exchange ? (
                  <small>
                    Используйте логин для {ews ? "EWS" : "IMAP"} (например,
                    CORP\login или адрес почты) и пароль, выданный для этого
                    сервера. Подключение будет проверено до сохранения.
                  </small>
                ) : (
                  <small>
                    Включите IMAP в настройках почты и используйте отдельный
                    пароль приложения.
                    {passwordPages[host] && (
                      <>
                        {" "}
                        <a
                          href={passwordPages[host]}
                          target="_blank"
                          rel="noopener noreferrer"
                        >
                          Создать пароль приложения
                        </a>
                      </>
                    )}
                  </small>
                )}
                <input
                  key={exchange ? `${ews}:${host}:${login}` : host}
                  type="password"
                  name="password"
                  autoComplete="new-password"
                  aria-label={
                    exchange ? "Пароль Exchange" : "Пароль приложения"
                  }
                  disabled={busy || authorizing}
                  required
                  placeholder={
                    exchange ? "Пароль Exchange" : "Пароль приложения"
                  }
                />
              </>
            )}
            <input type="hidden" name="days" value={days} />
            <CategoryPicker
              label="Период синхронизации"
              value={days}
              options={["7", "30", "90"]}
              display={(value) => `${value} дней`}
              onChange={setDays}
              disabled={busy || authorizing}
            />
            <p>
              До 500 писем в каждой включённой папке. Сначала загружаются только
              входящие. При переносе или удалении письма на сервере локальные
              правки могут быть потеряны.
            </p>
            {issue && <small role="alert">{issue}</small>}
            <button disabled={busy || authorizing} className="primary">
              {busy || authorizing ? (
                <Pixels />
              ) : external ? (
                `Войти через ${label}`
              ) : exchange ? (
                "Проверить и подключить"
              ) : (
                "Подключить"
              )}
            </button>
          </>
        ) : suggested ||
          (!me.hosts.length && !me.custom_imap && !me.ews_enabled) ? (
          <p>
            Сервер {suggested} не разрешён. Добавьте его в список{" "}
            <code>IMAP_HOSTS</code> и перезапустите OpenMail.
          </p>
        ) : null}
      </form>
    </section>
  );
}
type DocumentText = { part: number; text: string; sha256: string };
function Attachments({
  m,
  parser,
  desktop,
  target,
  onForget,
}: {
  m: Message;
  parser: boolean;
  desktop: boolean;
  target?: number;
  onForget: () => void;
}) {
  const { run, busy } = useAction();
  const [expanded, show] = useState<number>();
  const path = "documents/" + m.id;
  const {
    data = [],
    isPending,
    isError,
  } = useQuery<DocumentText[]>({
    queryKey: ["documents", m.id],
    queryFn: () => api(path),
    gcTime: 0,
  });
  useEffect(() => {
    if (target !== undefined && data.some((doc) => doc.part === target)) {
      show(target);
      document
        .getElementById("part-" + target)
        ?.scrollIntoView({ block: "start" });
    }
  }, [target, data]);
  return (
    <section className="attachments">
      {m.files.map((name, i) => {
        const item = data.find((d) => d.part === i);
        const image = /\.(png|jpe?g)$/i.test(name);
        const plain = /\.(txt|csv)$/i.test(name);
        const simple = image || plain;
        const document = /\.(docx|xlsx|pdf)$/i.test(name);
        const Icon = image
          ? FileImage
          : /\.(xlsx|csv)$/i.test(name)
            ? FileSpreadsheet
            : /\.pdf$/i.test(name)
              ? FileType
              : /\.(txt|docx)$/i.test(name)
                ? FileText
                : Paperclip;
        return (
          <div key={i} id={"part-" + i} className="attachment">
            <div className="row">
              <Icon aria-hidden="true" />
              <strong>{name}</strong>
              {(simple || (parser && document)) && (
                <Preview name={name} path={`${path}/${i}/preview`} />
              )}
              {item ? (
                <button onClick={() => show(expanded === i ? undefined : i)}>
                  {expanded === i ? "Свернуть" : "Открыть текст"}
                </button>
              ) : (desktop && plain) || (parser && (simple || document)) ? (
                <button
                  disabled={busy || isPending || isError}
                  onClick={() =>
                    run(async () => {
                      await api(path + "/" + i, {});
                      show(i);
                    })
                  }
                >
                  {isError
                    ? "Нет связи"
                    : busy
                      ? "Обработка…"
                      : image
                        ? "Распознать текст"
                        : "Прочитать локально"}
                </button>
              ) : document ? (
                <small>Текст доступен в серверной версии</small>
              ) : !simple ? (
                <small>Только имя файла</small>
              ) : null}
            </div>
            {item && expanded === i && (
              <>
                <small>
                  Извлечённый текст · часть {i + 1} · SHA-256{" "}
                  {item.sha256.slice(0, 12)}
                </small>
                {item.text.includes("[OCR]") && (
                  <small>Локальное OCR · Сверьте результат с оригиналом.</small>
                )}
                {item.text.endsWith("[сокращено]") && (
                  <small>
                    Текст сокращён. Поиск и сравнение учитывают только
                    показанную часть.
                  </small>
                )}
                <pre>{item.text}</pre>
                <Remember message={m.id} source={item.text} part={i} />
                <small>
                  При удалении текста удалятся связанные записи памяти.
                </small>
                <button
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await api(`${path}/${i}/remove`, {});
                      show(undefined);
                      onForget();
                    })
                  }
                >
                  Удалить извлечённый текст
                </button>
              </>
            )}
          </div>
        );
      })}
      <small>
        Предпросмотр не сохраняется. Распознанный или извлечённый текст
        сохраняется для поиска и не передаётся модели.
      </small>
    </section>
  );
}
const pageSize = 100;
// useQueries returns a new wrapper array on every render. Keep the mailbox
// lists stable across navigation and background requests with unchanged data.
function combineMailboxes(results: UseQueryResult<Message[]>[]) {
  return {
    lists: results.map((result) => result.data),
    loading: results.some((result) => result.isLoading),
    failed: results.some((result) => result.isError),
  };
}
const folders: Record<string, string> = {
  Отправленные: "SENT",
  Архив: "ARCHIVE",
  Спам: "JUNK",
  Корзина: "TRASH",
};
const folderLabel = (folder: string) =>
  Object.keys(folders).find((label) => folders[label] === folder) || "Все";
function threadKey(m: Message) {
  const isolated = ["JUNK", "TRASH"].includes(m.folder) ? m.folder : "mail";
  return JSON.stringify([m.account, isolated, m.thread || m.id]);
}
type PendingDraft = {
  text: string;
  base: string;
  account: string;
  timer?: number;
  saving?: Promise<void>;
  error?: string;
};

// Keep one writer per message across folder and account switches.
function useDrafts(email: string) {
  const pending = useRef(new Map<string, PendingDraft>());
  const [, render] = useState(0);
  const refresh = () => render((n) => n + 1);
  useEffect(() => {
    const queue = pending.current;
    function warn(e: BeforeUnloadEvent) {
      if (queue.size) {
        e.preventDefault();
        e.returnValue = true;
      }
    }
    window.addEventListener("beforeunload", warn);
    const unregister = registerDraftWriter({
      dirty: () => queue.size > 0,
      flush: async () => {
        await Promise.all(
          [...queue].map(async ([id, draft]) => {
            if (draft.saving) await draft.saving;
            // Suggestions awaiting explicit acceptance are not autosaved.
            if (draft.timer !== undefined && !draft.error) await save(id);
          }),
        );
      },
    });
    return () => {
      unregister();
      window.removeEventListener("beforeunload", warn);
      for (const draft of queue.values()) window.clearTimeout(draft.timer);
      queue.clear();
    };
  }, []);

  function save(id: string) {
    const d = pending.current.get(id);
    if (!d || d.saving) return d?.saving;
    d.saving = write(id, d);
    return d.saving;
  }
  async function write(id: string, d: PendingDraft) {
    window.clearTimeout(d.timer);
    d.timer = undefined;
    d.error = undefined;
    refresh();
    const text = d.text;
    try {
      await api("message/" + id, { draft: text, previous_draft: d.base });
      if (pending.current.get(id) !== d) return;
      d.base = text;
      const queryKey = ["mail", email, d.account];
      if (!client.getQueryData(queryKey) && client.isFetching({ queryKey }))
        await client.fetchQuery({
          queryKey,
          structuralSharing: false,
          queryFn: ({ signal }) => listMail(email, d.account, signal),
        });
      await client.cancelQueries({ queryKey });
      client.setQueryData<Message[]>(
        queryKey,
        (rows) => rows && withDraft(rows, id, text),
      );
      if (d.text === text) {
        window.clearTimeout(d.timer);
        pending.current.delete(id);
      }
    } catch (e) {
      d.error = e instanceof Error ? e.message : "Ошибка соединения";
    } finally {
      d.saving = undefined;
      refresh();
      if (d.timer !== undefined && !d.error) {
        window.clearTimeout(d.timer);
        d.timer = window.setTimeout(() => save(id), 750);
      }
    }
  }
  function update(m: Message, text: string, auto = false) {
    const d: PendingDraft = pending.current.get(m.id) ?? {
      base: m.draft || "",
      account: m.account,
      text,
    };
    window.clearTimeout(d.timer);
    d.text = text;
    d.error = undefined;
    d.timer = auto ? window.setTimeout(() => save(m.id), 750) : undefined;
    if (!d.saving && d.base === text) {
      window.clearTimeout(d.timer);
      pending.current.delete(m.id);
    } else pending.current.set(m.id, d);
    refresh();
  }
  return { get: (id: string) => pending.current.get(id), update, save };
}

function Reader({
  compose,
  m,
  drafts,
  me,
  thread,
  open,
  target,
  onForget,
}: {
  m: Message;
  drafts: ReturnType<typeof useDrafts>;
  compose: (mode: Source["mode"]) => void;
  me: Me;
  thread: Message[];
  open: (id: string) => void;
  target?: number;
  onForget: () => void;
}) {
  const { run, busy } = useAction();
  const edit = (b: unknown) => run(() => api("message/" + m.id, b));
  const pending = drafts.get(m.id);
  const detail = useQuery<{ body: string }>({
    queryKey: ["message-body", me.email, m.account, m.id],
    queryFn: ({ signal }) => api("message/" + m.id, undefined, signal),
    enabled: m.body === undefined,
    refetchInterval: false,
    gcTime: 0,
    staleTime: Infinity,
  });
  const body = m.body ?? detail.data?.body;
  const pixel = usePixel(m.account);
  const tone = preferred(pixel.data, contactKey(m.contacts));
  const draft = pending?.text ?? m.draft ?? "";
  const set = (text: string) => drafts.update(m, text);
  const { analysis: x } = m;
  return (
    <article className="reader">
      <div className="paper">
        <h2>{m.subject || "Без темы"}</h2>
        {thread.length > 1 && (
          <details className="conversation">
            <summary>Переписка · {thread.length}</summary>
            {thread.map((t) => (
              <button
                key={t.id}
                disabled={t.id === m.id}
                onClick={() => open(t.id)}
              >
                <strong>{t.folder === "SENT" ? "Вы" : t.sender}</strong>
                <small>
                  {sectionLabel(folderLabel(t.folder))} ·{" "}
                  {t.received
                    ? new Date(t.received * 1000).toLocaleString("ru", {
                        dateStyle: "short",
                        timeStyle: "short",
                      })
                    : "Без даты"}
                </small>
                <span>
                  {(t.body ?? t.analysis.summary)?.slice(0, 100) || t.subject}
                </span>
              </button>
            ))}
          </details>
        )}
        <div className="byline">
          <Avatar sender={m.sender} />
          <div>
            <strong>{m.sender}</strong>
            <small>Кому: {m.recipients}</small>
          </div>
          <small>
            {m.received
              ? new Date(m.received * 1000).toLocaleString("ru")
              : "Дата не указана"}
          </small>
        </div>
        <div className="reply-actions">
          <button onClick={() => compose("reply")}>
            <Reply />
            Ответить
          </button>
          <button onClick={() => compose("all")}>
            <ReplyAll />
            Ответить всем
          </button>
          <button onClick={() => compose("forward")}>
            <Forward />
            Переслать
          </button>
        </div>
        {body !== undefined ? (
          <div className="body">{body}</div>
        ) : detail.isError ? (
          <button onClick={() => detail.refetch()}>
            Загрузить текст заново
          </button>
        ) : (
          <p role="status">Открываю письмо…</p>
        )}
        {!!x.promises?.length && (
          <section className="promise-review">
            <strong>Возможные обещания · проверьте</strong>
            {x.promises.map((quote) => (
              <div key={quote}>
                <p>«{quote}»</p>
                <Remember message={m.id} source={quote} suggestion />
              </div>
            ))}
          </section>
        )}
        {body !== undefined && (
          <>
            <Remember message={m.id} source={body} />
            <AddEvent message={m.id} subject={m.subject} body={body} />
          </>
        )}
        {!!m.files.length && (
          <Attachments
            m={m}
            parser={!!me.document_parser}
            desktop={!!me.desktop}
            target={target}
            onForget={onForget}
          />
        )}
      </div>
      <aside className="insights">
        <h3>
          <Sparkles /> Разбор письма
        </h3>
        <div className="property">
          <Tag />
          Категория
          <CategoryPicker
            options={me.categories}
            value={categoryOf(m)}
            action={
              m.category
                ? {
                    label: "Вернуть автосортировку",
                    icon: <ListFilter />,
                    run: () => edit({ category: "" }),
                  }
                : undefined
            }
            onChange={(category) => edit({ category })}
          />
        </div>
        {m.rule_position && <small>По правилу №{m.rule_position}</small>}
        <div className="property">
          <MessageSquareText />
          Ответ{" "}
          <b>{x.waiting ? "Жду ответа" : x.reply ? "Нужен" : "Не требуется"}</b>
        </div>
        <div className="property">
          <Paperclip />
          Вложения <b>{m.files.length}</b>
        </div>
        <section>
          <strong>
            {x.ai ? "Анализ · " + x.ai.model : "Локальная выжимка"}
          </strong>
          <p>{x.ai?.summary || x.summary}</p>
          {x.ai && <blockquote>{x.ai.quote}</blockquote>}
        </section>
        {m.task && (
          <section>
            <strong>
              <CircleCheck />
              Основное поручение · {m.task}
            </strong>
            <p>{x.task}</p>
            {(m.task === "предложено"
              ? ["принято", "отклонено"]
              : m.task === "принято"
                ? ["выполнено", "отменено"]
                : []
            ).map((t, i) => (
              <button
                disabled={busy}
                className={!i ? "primary" : ""}
                key={t}
                onClick={() => edit({ task: t })}
              >
                {m.task === "предложено"
                  ? i
                    ? "Отклонить"
                    : "Принять"
                  : i
                    ? "Отменить"
                    : "Завершить"}
              </button>
            ))}
            {x.requests?.slice(1).map((request) => (
              <div key={request}>
                <p>{request}</p>
                <Remember message={m.id} source={request} suggestion />
              </div>
            ))}
          </section>
        )}
      </aside>
      <section className="compose">
        <h3>
          <FilePenLine />
          Черновик ответа
        </h3>
        <Templates
          message={m}
          draft={draft}
          insert={(text) => drafts.update(m, text, true)}
        />
        {me.ai.base && (me.ai.local || me.ai.chatConsent !== false) && (
          <form
            onSubmit={(e) => {
              const f = fields(e);
              if (
                me.ai.local ||
                confirm(
                  `Передать тему, текст этого письма, стиль «${f.style}» и инструкцию на ${me.ai.base} (${me.ai.model}) для анализа и нового черновика?`,
                )
              )
                run(async () =>
                  set(
                    (
                      await api("infer/" + m.id, {
                        ...f,
                        ...me.ai,
                        consent: true,
                      })
                    ).reply,
                  ),
                );
            }}
          >
            <select
              name="style"
              aria-label="Стиль черновика AI"
              key={tone}
              defaultValue={tone === "Деловой" ? "Деловой стиль" : tone}
            >
              {[
                "Кратко",
                "Деловой стиль",
                "Дружелюбный",
                "Официальный",
                "Подробно",
                "Уточняющие вопросы",
                "Отказ",
                "Подтверждение",
              ].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
            <input
              name="instructions"
              placeholder="Инструкция модели"
              maxLength={500}
            />
            <button disabled={busy}>
              <Sparkles />
              Подготовить с AI
            </button>
          </form>
        )}
        <textarea
          aria-label="Черновик"
          value={draft}
          onChange={(e) => drafts.update(m, e.target.value, true)}
          maxLength={12000}
          rows={5}
        />
        <button
          className="primary"
          disabled={busy || !pending || !!pending.saving}
          onClick={() => drafts.save(m.id)}
        >
          {pending?.saving
            ? "Сохраняю…"
            : pending?.error
              ? "Повторить сохранение"
              : !pending && draft
                ? "Сохранено"
                : "Сохранить черновик"}
        </button>
        {pending?.error && <p role="alert">Не сохранено. {pending.error}</p>}
        {pending?.timer !== undefined && !pending.error && (
          <small role="status">Автосохранение…</small>
        )}
      </section>
    </article>
  );
}
function Avatar({ sender }: { sender: string }) {
  const text = sender.split("<")[0].trim() || sender;
  return (
    <div aria-hidden className="avatar" data-color={text.charCodeAt(0) % 4}>
      {text
        .split(/\s+/)
        .slice(0, 2)
        .map((s) => s[0])
        .join("")
        .toUpperCase()}
    </div>
  );
}
function Skeleton({ rows = 6 }: { rows?: number }) {
  return (
    <div role="status" aria-label="Загрузка" className="bones">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i}>
          <i />
          <i />
          <i />
        </div>
      ))}
    </div>
  );
}
const tools = [
  "Сегодня",
  "Календарь",
  "Память",
  "Проекты",
  "Контакты",
  "Умный поиск",
  "Сортировка",
];
const syncing = (a: Account) =>
  ["Загрузка", "Синхронизация", "В очереди"].includes(a.state);
function Workspace({
  briefingRequest,
  drafts,
  me,
  a,
  controls,
  choose,
  initialPage,
}: {
  me: Me;
  a: Account;
  controls: React.ReactNode;
  choose: (id: string) => void;
  initialPage: string;
  briefingRequest: number;
  drafts: ReturnType<typeof useDrafts>;
}) {
  const [preview, setPreview] = useState<Message[]>([]);
  const {
    data: complete,
    isError,
    isLoading,
    isFetching,
    refetch,
  } = useQuery<Message[]>({
    queryKey: ["mail", me.email, a.id],
    structuralSharing: false,
    queryFn: ({ signal }) =>
      listMail(me.email, a.id, signal, (rows) => {
        if (!signal.aborted && !client.getQueryData(["mail", me.email, a.id]))
          setPreview(rows);
      }),
    refetchInterval: syncing(a) ? 5000 : 60000,
  });
  const list = complete ?? preview;
  useEffect(() => {
    if (complete && preview.length) setPreview([]);
  }, [complete, preview]);
  const lastSync = useRef(a.last_sync);
  const offline = useOffline() && me.desktop;
  useEffect(() => {
    if (lastSync.current !== a.last_sync) {
      lastSync.current = a.last_sync;
      client.invalidateQueries({ queryKey: ["mail", me.email, a.id] });
    }
  }, [a.last_sync, a.id, me.email]);
  const [q, query] = useState(""),
    [tab, filter] = useState(
      tools.includes(initialPage) ||
        initialPage === "chat" ||
        initialPage === "compose"
        ? "Все"
        : initialPage,
    ),
    [id, selectMessage] = useState("");
  const [target, focusPart] = useState<number>();
  const [writing, write] = useState(initialPage === "compose" ? "new" : "");
  const [response, respond] = useState<{
    source: Source;
    box: Account;
    mail: Message[];
  }>();
  const letters = useLetters(a.id);
  const standalone =
    tab === "Черновики" || tab === "Исходящие"
      ? (letters.data ?? []).filter(
          (row) =>
            Boolean(row.delivery) === (tab === "Исходящие") &&
            row.subject.toLowerCase().includes(q.toLowerCase()),
        )
      : [];
  const [tool, setTool] = useState(
    tools.includes(initialPage) ? initialPage : "",
  );
  const [project, selectProject] = useState("");
  const [review, requestReview] = useState<Review>();
  const [people, selectPeople] = useState<string[]>([]);
  const unified = tab === "Общая лента" && !tool;
  const extra = useQueries({
    combine: combineMailboxes,
    queries: unified
      ? me.accounts
          .filter((box) => box.id !== a.id)
          .map((box) => ({
            queryKey: ["mail", me.email, box.id],
            structuralSharing: false,
            queryFn: ({ signal }: { signal: AbortSignal }) =>
              listMail(me.email, box.id, signal),
            refetchInterval: syncing(box) ? 5000 : 60000,
          }))
      : [],
  });
  const mail = useMemo(() => {
    if (!unified || !extra.lists.length) return list;
    const merged = list.slice();
    for (const rows of extra.lists) {
      if (rows) for (const item of rows) merged.push(item);
    }
    return merged.sort((x, y) => y.received - x.received);
  }, [unified, list, extra.lists]);
  const folder = folders[tab];
  const selection = useSelection();
  const title = a.local_folders?.[tab] ?? (tab === "Все" ? "Входящие" : tab);
  useEffect(() => {
    if (tab.startsWith("local:") && !a.local_folders?.[tab]) filter("Все");
  }, [tab, a.local_folders]);
  const folderStatus = a.folders?.[folder];
  const enabled = !!folderStatus && folderStatus !== "off";
  const [insights, toggle] = useState(true);
  const [chat, setChat] = useState(initialPage === "chat");
  const [dictation, setDictation] = useState(false);
  const [reading, read] = useState(false);
  const lastRequest = useRef(briefingRequest);
  useEffect(() => {
    if (lastRequest.current === briefingRequest) return;
    lastRequest.current = briefingRequest;
    setTool("Сегодня");
    read(false);
    setChat(false);
  }, [briefingRequest]);
  const [quick, setQuick] = useState(false);
  useEffect(() => {
    function find(event: KeyboardEvent) {
      if (
        (event.metaKey || event.ctrlKey) &&
        !event.altKey &&
        !event.shiftKey &&
        !event.isComposing &&
        (event.code === "KeyK" || event.key.toLowerCase() === "k") &&
        !document.querySelector("dialog:modal")
      ) {
        event.preventDefault();
        setQuick(true);
      }
    }
    window.addEventListener("keydown", find);
    return () => window.removeEventListener("keydown", find);
  }, []);
  function navigate(name: string) {
    selection.set(null);
    if (name === "compose") {
      write("new");
      return;
    }
    setTool(tools.includes(name) ? name : "");
    if (name in filters) {
      if (name === "Черновики") void letters.refetch();
      filter(name);
      query("");
      selectMessage("");
      focusPart(undefined);
    }
    read(false);
  }
  const [revision, reset] = useState(0);
  const reader = useRef<HTMLDivElement>(null);
  function open(id: string, part?: number) {
    selection.set(null);
    if (part === undefined)
      requestAnimationFrame(() => reader.current?.scrollTo(0, 0));
    setTool("");
    read(!!id);
    selectMessage(id);
    focusPart(part);
  }
  const { run, busy } = useAction();
  const filters = useMemo<Record<string, (m: Message) => unknown>>(
    () => ({
      Все: (m) => m.folder === "INBOX",
      "Общая лента": (m) => m.folder === "INBOX",
      Новые: (m) => m.folder === "INBOX" && m.unread,
      Важные: (m) => m.folder === "INBOX" && m.analysis.important,
      "Ждут ответа": (m) => m.folder === "INBOX" && m.analysis.reply,
      "Жду ответа": (m) => m.analysis.waiting,
      Обещания: (m) => m.analysis.promises?.length,
      Поручения: (m) => ["предложено", "принято"].includes(m.task),
      Черновики: (m) => m.draft,
      Исходящие: () => false,
      Вложения: (m) => !["TRASH", "JUNK"].includes(m.folder) && m.files.length,
      ...Object.fromEntries(
        Object.entries(folders).map(([label, role]) => [
          label,
          (m: Message) =>
            m.folder === role && !m.local_folder?.startsWith("local:"),
        ]),
      ),
      ...Object.fromEntries(
        Object.keys(a.local_folders ?? {}).map((key) => [
          key,
          (m: Message) => m.local_folder === key,
        ]),
      ),
    }),
    [a.local_folders],
  );
  const counts = useMemo(() => {
    const counts = Object.fromEntries(
      Object.entries(filters).map(([name, test]) => [
        name,
        list.filter(test).length,
      ]),
    );
    delete counts["Общая лента"];
    for (const row of letters.data ?? [])
      counts[row.delivery ? "Исходящие" : "Черновики"]++;
    return counts;
  }, [filters, list, letters.data]);
  useEffect(() => {
    if (!navigator.userAgent.includes("OpenMailMac/")) return;
    // The native panel reads a snapshot on demand, never a session token or message body.
    const bridge = window as Window & {
      openMailPanel?: (action?: string, details?: boolean) => unknown;
    };
    bridge.openMailPanel = (action, details) => {
      const recent = list.filter(filters.Все).slice(0, 3);
      if (!action)
        return {
          unread: counts.Новые,
          important: counts.Важные,
          waiting: counts["Ждут ответа"],
          tasks: counts.Поручения,
          recent: details
            ? recent.map((m) => ({
                id: m.id,
                subject: m.subject.slice(0, 100) || "Без темы",
                sender: m.sender.slice(0, 80),
              }))
            : [],
        };
      if (document.querySelector("dialog[open]")) return;
      if (action === "chat") {
        setDictation(false);
        setChat(true);
        return;
      }
      setChat(false);
      if (
        [
          "Сегодня",
          "Новые",
          "Важные",
          "Ждут ответа",
          "Поручения",
          "compose",
        ].includes(action)
      )
        navigate(action);
      else if (recent.some((m) => m.id === action)) {
        navigate("Все");
        open(action);
      }
    };
    return () => {
      delete bridge.openMailPanel;
    };
  });
  const { grouped, byAccount } = useMemo(() => {
    const grouped = new Map<string, Message[]>();
    const byAccount = new Map<string, Message[]>();
    for (const item of mail) {
      if (unified) {
        if (!byAccount.has(item.account)) byAccount.set(item.account, []);
        byAccount.get(item.account)!.push(item);
      }
      const key = threadKey(item);
      if (!grouped.has(key)) grouped.set(key, []);
      grouped.get(key)!.push(item);
    }
    return { grouped, byAccount };
  }, [mail, unified]);
  const hits = useBodyHits(
    unified ? me.accounts.map((box) => box.id) : [a.id],
    q,
  );
  const { filtered, heads, matches } = useMemo(() => {
    const needle = q.toLowerCase();
    const filtered = mail.filter(
      (m) =>
        filters[tab]?.(m) &&
        (!needle ||
          hits.ids?.has(m.id) ||
          [m.sender, m.recipients, m.subject, m.body, ...m.files, categoryOf(m)]
            .join(" ")
            .toLowerCase()
            .includes(needle)),
    );
    const heads = new Map<string, Message>();
    for (const m of filtered) {
      const key = threadKey(m);
      if (!heads.has(key)) heads.set(key, m);
    }
    return { filtered, heads, matches: Array.from(heads.values()) };
  }, [mail, tab, filters, q, hits.ids]);
  const loading =
    ((isLoading || extra.loading) && !mail.length) ||
    (!isError && !mail.length && syncing(a));
  const collecting = loading || syncing(a) || busy;
  const progress =
    a.state === "В очереди"
      ? "Жду начала синхронизации"
      : syncing(a)
        ? "Собираю письма"
        : "Открываю почту";
  const requested = id ? mail.find((m) => m.id === id) : undefined;
  const selected =
    requested && (heads.has(threadKey(requested)) || unified)
      ? requested
      : matches[0];
  const head = selected && heads.get(threadKey(selected));
  const index = head ? matches.indexOf(head) : -1;
  const rows = selection.picked ? filtered : matches;
  const totalRows = standalone.length + rows.length;
  const [cursor, setCursor] = useState(0);
  const pageCount = Math.ceil(totalRows / pageSize);
  const pageIndex = Math.max(0, Math.min(cursor, pageCount - 1));
  const start = pageIndex * pageSize;
  useEffect(() => {
    setCursor(0);
  }, [tab, q, !!selection.picked]);
  useEffect(() => {
    if (id && index >= 0 && !selection.picked)
      setCursor(Math.floor((standalone.length + index) / pageSize));
  }, [id, index, standalone.length, !!selection.picked]);
  function turnPage(next: number) {
    setCursor(next);
    if (!selection.picked) {
      const first = next * pageSize - standalone.length;
      selectMessage(
        first <= -pageSize ? "" : (matches[Math.max(0, first)]?.id ?? ""),
      );
      focusPart(undefined);
      reader.current?.scrollTo(0, 0);
    }
  }
  const context =
    unified && selected
      ? me.accounts.find((box) => box.id === selected.account) || a
      : a;
  const contextList = unified ? (byAccount.get(context.id) ?? []) : list;
  const dayStart = new Date().setHours(0, 0, 0, 0);
  const todayMail =
    tool === "Сегодня"
      ? list.filter(
          (m) =>
            m.received * 1000 >= dayStart && m.received * 1000 <= Date.now(),
        )
      : [];
  const todayInbox = todayMail.filter(filters.Все);
  function showSource(id: string, part?: number) {
    query("");
    const source = mail.find((m) => m.id === id);
    if (!unified)
      filter(
        source?.local_folder?.startsWith("local:")
          ? source.local_folder
          : folderLabel(source?.folder || "INBOX"),
      );
    open(id, part);
    requestAnimationFrame(() =>
      document
        .querySelector(part === undefined ? "article" : "#part-" + part)
        ?.scrollIntoView(),
    );
  }
  return (
    <>
      <header className="topbar">
        <Brand />
        <div className="finder">
          <button
            type="button"
            className="quick-trigger"
            aria-label="Быстрый поиск"
            title="Быстрый поиск по ящику"
            aria-haspopup="dialog"
            aria-keyshortcuts="Meta+k Control+k"
            onClick={() => setQuick(true)}
          >
            <Search />
          </button>
          <input
            type="search"
            aria-label="Поиск по почте"
            placeholder="Поиск по почте"
            maxLength={500}
            value={q}
            onFocus={() => {
              setTool("");
              read(false);
            }}
            onChange={(e) => {
              selection.set(null);
              query(e.target.value);
              open("");
            }}
          />
          {!q && (
            <kbd aria-hidden="true" onClick={() => setQuick(true)}>
              {/Mac/.test(navigator.platform) ? "⌘ K" : "Ctrl K"}
            </kbd>
          )}
        </div>
        <button
          className="chat-launch"
          aria-label="Ассистент"
          title={chat ? "Закрыть чат" : "Открыть чат с Пикселем"}
          aria-expanded={chat}
          aria-controls="pixel-chat"
          aria-haspopup="dialog"
          onClick={() => {
            setDictation(false);
            setChat((value) => !value);
          }}
        >
          <Courier working={collecting} />
        </button>
        {controls}
      </header>
      {quick && (
        <QuickSearch
          account={a.id}
          mail={list}
          mailbox={a.login || "Демоящик"}
          loading={isLoading}
          failed={isError}
          close={() => setQuick(false)}
          open={(id, part) => {
            setChat(false);
            showSource(id, part);
          }}
          navigate={(name, address) => {
            setChat(false);
            if (name === "settings" || name === "connect")
              return choose(name === "settings" ? name : "");
            if (name === "Контакты") selectPeople(address ? [address] : []);
            navigate(name);
          }}
        />
      )}
      <main className="desk">
        {(writing || response) && (
          <Composer
            offline={offline}
            smtp={(response?.box ?? a).smtp}
            source={response?.source}
            account={response?.box.id ?? a.id}
            login={
              (response?.box ?? a).smtp_sender ||
              (response?.box ?? a).login ||
              "Демоящик"
            }
            id={writing || "new"}
            mail={response?.mail ?? list}
            openMessage={showSource}
            close={() => {
              write("");
              respond(undefined);
            }}
          />
        )}
        <Sidebar
          current={tool || tab}
          counts={counts}
          working={collecting}
          assistant={(voice) => {
            setDictation(voice);
            setChat(true);
          }}
          select={(name) => {
            if (name === "settings" || name === "connect")
              choose(name === "settings" ? name : "");
            else navigate(name);
          }}
        />
        <div
          className={
            "surface" + (reading ? " reading" : "") + (tool ? " tooling" : "")
          }
        >
          <section className="inbox">
            <div className="bar">
              <h2>{title}</h2>
              {!loading && <b>{filtered.length + standalone.length}</b>}
              <div className="filter">
                <CategoryPicker
                  label="Фильтр"
                  value={tab}
                  options={Object.keys(filters)}
                  display={(key) =>
                    (a.local_folders?.[key] ?? sectionLabel(key)) +
                    (counts[key] === undefined ? "" : ` · ${counts[key]}`)
                  }
                  onChange={navigate}
                  triggerContent={<ListFilter />}
                />
              </div>
            </div>
            <Actions
              box={a}
              rows={filtered}
              selection={selection}
              tab={tab}
              navigate={navigate}
              unified={unified}
            />
            {folder === "ARCHIVE" && a.protocol === "ews" ? (
              <p>
                Показан локальный архив. Синхронизация архива EWS пока
                недоступна.
              </p>
            ) : (
              folder &&
              (a.host || !enabled) && (
                <div className="folder-status">
                  <small>
                    {!enabled
                      ? a.host
                        ? folderStatus === "off"
                          ? "Синхронизация выключена. Сохранённые письма остаются здесь."
                          : `Загрузить письма за ${a.days} дн. и обновлять папку?`
                        : "Добавьте пример письма в эту папку."
                      : folderStatus === "missing"
                        ? "Сервер не обозначил эту папку. Сохранённые письма не обновлены."
                        : folderStatus === "error"
                          ? "Не удалось обновить папку."
                          : folderStatus === "pending"
                            ? syncing(a)
                              ? "Папка в очереди"
                              : "Обновление приостановлено"
                            : "Синхронизация включена"}
                  </small>
                  <button
                    disabled={busy}
                    onClick={() =>
                      run(() =>
                        api("folders/" + a.id, { folder, enabled: !enabled }),
                      )
                    }
                  >
                    {enabled
                      ? "Отключить"
                      : a.host
                        ? "Включить"
                        : "Показать пример"}
                  </button>
                </div>
              )
            )}
            {unified && (
              <small className="feed-status">
                {extra.failed || isError
                  ? "Не все ящики доступны"
                  : extra.loading
                    ? "Загружаю ящики…"
                    : `Входящие · ящиков: ${me.accounts.length}`}
              </small>
            )}
            {!complete && preview.length > 0 && isFetching && (
              <small className="feed-status" role="status">
                Загружаю остальные письма…
              </small>
            )}
            {isError && mail.length > 0 && (
              <button onClick={() => refetch()}>
                Обновить неполный список
              </button>
            )}
            {hits.pending && (
              <small className="feed-status" role="status">
                Ищу в тексте писем…
              </small>
            )}
            {hits.failed && (
              <small className="feed-status" role="alert">
                Поиск по тексту недоступен
              </small>
            )}
            <div className="letters" key={`${tab}:${loading}:${pageIndex}`}>
              {(tab === "Черновики" || tab === "Исходящие") &&
                letters.isError && (
                  <p role="alert">Не удалось загрузить новые письма.</p>
                )}
              {standalone.slice(start, start + pageSize).map((row) => (
                <button
                  key={row.id}
                  className="letter"
                  onClick={() => write(row.id)}
                >
                  {row.recovered && !row.delivery && (
                    <span className="recovery-label">
                      Восстановленный ответ
                    </span>
                  )}
                  <strong>{row.subject || "Без темы"}</strong>
                  <small>
                    {row.delivery
                      ? deliveryLabels[row.delivery]
                      : "Новое письмо"}{" "}
                    ·{" "}
                    {new Date(
                      (row.scheduled_at ?? row.updated) * 1000,
                    ).toLocaleString("ru")}
                  </small>
                </button>
              ))}
              {isError && !mail.length ? (
                <p role="alert">Нет соединения. Повторяем запрос…</p>
              ) : loading ? (
                <>
                  <Collecting label={progress} />
                  <Skeleton />
                </>
              ) : matches.length ? (
                rows
                  .slice(
                    Math.max(0, start - standalone.length),
                    Math.max(0, start + pageSize - standalone.length),
                  )
                  .map((m) => (
                    <button
                      key={m.id}
                      className={
                        "letter " +
                        (m === head && !tool && !selection.picked
                          ? "active"
                          : "")
                      }
                      aria-pressed={selection.picked?.some(
                        (row) => row.id === m.id,
                      )}
                      onClick={() =>
                        selection.picked ? selection.toggle(m) : open(m.id)
                      }
                    >
                      {m === head && !tool && !selection.picked && (
                        <motion.i
                          className="selected-letter"
                          layoutId="current-letter"
                          transition={{
                            type: "spring",
                            stiffness: 385,
                            damping: 36,
                          }}
                        />
                      )}
                      {selection.picked ? (
                        <span className="pick" aria-hidden>
                          {selection.picked.some((row) => row.id === m.id)
                            ? "✓"
                            : ""}
                        </span>
                      ) : (
                        <Avatar
                          sender={m.folder === "SENT" ? m.recipients : m.sender}
                        />
                      )}
                      <div>
                        {unified && (
                          <small className="feed-address">
                            {
                              me.accounts.find((box) => box.id === m.account)
                                ?.login
                            }
                          </small>
                        )}
                        <div className="sender">
                          <b>
                            {m.folder === "SENT"
                              ? `Кому: ${m.recipients}`
                              : m.sender}
                          </b>
                          {(
                            selection.picked
                              ? !!m.unread
                              : grouped
                                  .get(threadKey(m))!
                                  .some(
                                    (t) =>
                                      t.folder === m.folder &&
                                      t.local_folder === m.local_folder &&
                                      t.unread,
                                  )
                          ) ? (
                            <i aria-label="Новое" />
                          ) : null}
                          <small>
                            {m.received
                              ? new Date(m.received * 1000).toLocaleTimeString(
                                  "ru",
                                  { hour: "2-digit", minute: "2-digit" },
                                )
                              : ""}
                          </small>
                        </div>
                        <strong>{m.subject || "Без темы"}</strong>
                        <span className="mail-snippet">
                          {m.analysis.summary || m.body}
                        </span>
                        <div className="tags">
                          {m.rule_category && (
                            <small title={`Правило №${m.rule_position}`}>
                              {m.rule_category}
                            </small>
                          )}
                          {grouped.get(threadKey(m))!.length > 1 && (
                            <small className="thread-count">
                              Переписка · {grouped.get(threadKey(m))!.length}
                            </small>
                          )}
                          {m.analysis.reply && <small>Ждёт ответа</small>}
                          {m.analysis.waiting && <small>Жду ответа</small>}
                          {!!m.analysis.promises?.length && (
                            <small>Возможное обещание</small>
                          )}
                          {m.task === "принято" && <small>В работе</small>}
                          {m.draft && <FilePenLine />}
                          {!!m.files.length && <Paperclip />}
                        </div>
                      </div>
                    </button>
                  ))
              ) : standalone.length || hits.pending ? null : (
                <div className="empty">
                  <Inbox />
                  {folder && !q
                    ? !enabled || folderStatus !== "ready"
                      ? "Нет загруженных писем"
                      : "Папка пуста"
                    : mail.length
                      ? "Ничего не найдено"
                      : "Загруженных писем нет"}
                  {mail.length > 0 && (!folder || q) && (
                    <button onClick={() => navigate("Все")}>
                      Сбросить фильтры
                    </button>
                  )}
                </div>
              )}
            </div>
            {pageCount > 1 && (
              <div
                className="mail-pages"
                role="group"
                aria-label="Страницы списка"
              >
                <button
                  aria-label="Предыдущая страница писем"
                  disabled={!pageIndex}
                  onClick={() => turnPage(pageIndex - 1)}
                >
                  <ChevronLeft />
                </button>
                <form
                  key={`${tab}:${q}:${pageIndex}`}
                  onSubmit={(e) => {
                    const { page } = fields(e);
                    turnPage(Number(page) - 1);
                  }}
                >
                  <input
                    aria-label="Страница писем"
                    title="Введите номер и нажмите Enter"
                    name="page"
                    type="number"
                    min={1}
                    max={pageCount}
                    required
                    defaultValue={pageIndex + 1}
                    onFocus={(e) => e.currentTarget.select()}
                  />
                  <small aria-live="polite">из {pageCount}</small>
                </form>
                <button
                  aria-label="Следующая страница писем"
                  disabled={pageIndex + 1 >= pageCount}
                  onClick={() => turnPage(pageIndex + 1)}
                >
                  <ChevronRight />
                </button>
              </div>
            )}
            {a.host && !unified && (
              <div className="sync">
                <small role="status">
                  {offline
                    ? "Без сети"
                    : loading || syncing(a)
                      ? progress
                      : a.state}
                  {(!collecting || offline) && a.last_sync
                    ? " · " +
                      new Date(a.last_sync * 1000).toLocaleString("ru", {
                        day: "numeric",
                        month: "short",
                        hour: "2-digit",
                        minute: "2-digit",
                      })
                    : ""}
                </small>
                {a.oauth && a.state === "Повторите вход" ? (
                  <button
                    disabled={busy}
                    onClick={() =>
                      run(() =>
                        authorize({
                          provider: a.oauth,
                          reconnect: a.id,
                          login: a.login,
                          days: a.days,
                        }),
                      )
                    }
                  >
                    Войти заново
                  </button>
                ) : ["Обновите пароль IMAP", "Обновите пароль EWS"].includes(
                    a.state,
                  ) ? (
                  <form
                    className="row"
                    onSubmit={(e) => {
                      const b = fields(e);
                      run(() => api("credential/" + a.id, b));
                    }}
                  >
                    <input
                      required
                      name="password"
                      type="password"
                      placeholder="Новый пароль приложения"
                    />
                    <button disabled={busy}>Подключить</button>
                  </form>
                ) : (
                  <button
                    disabled={collecting || offline}
                    onClick={() => run(() => api(`accounts/${a.id}/sync`, {}))}
                  >
                    {collecting && !offline ? (
                      <>
                        <Pixels /> В работе
                      </>
                    ) : (
                      <>
                        <RefreshCw /> Обновить
                      </>
                    )}
                  </button>
                )}
              </div>
            )}
          </section>
          <div className="detail">
            <div className="bar crumb">
              <button
                className="back"
                aria-label="К списку"
                onClick={() => {
                  setTool("");
                  read(false);
                }}
              >
                <ArrowLeft />
              </button>
              <Mail />
              <span>{context.login}</span>
              <ChevronRight />
              {tool || title}
              {tool ? (
                <button
                  className="push"
                  aria-label="Закрыть"
                  onClick={() => setTool("")}
                >
                  <X />
                </button>
              ) : (
                selected && (
                  <>
                    <small className="push">
                      {index < 0 && selected
                        ? sectionLabel(folderLabel(selected.folder))
                        : `${index + 1} из ${matches.length}`}
                    </small>
                    <button
                      aria-label="Предыдущее письмо"
                      disabled={index <= 0}
                      onClick={() => open(matches[index - 1].id)}
                    >
                      <ChevronLeft />
                    </button>
                    <button
                      aria-label="Следующее письмо"
                      disabled={index === matches.length - 1}
                      onClick={() => open(matches[index + 1].id)}
                    >
                      <ChevronRight />
                    </button>
                    <button
                      className="toggle"
                      aria-label="Разбор письма"
                      aria-pressed={insights}
                      onClick={() => toggle(!insights)}
                    >
                      <PanelRight />
                    </button>
                  </>
                )
              )}
            </div>
            {tool === "Сегодня" && (
              <div className="tool">
                <section className="assistant briefing">
                  <h2>
                    Сегодня ·{" "}
                    {new Date().toLocaleDateString("ru", {
                      day: "numeric",
                      month: "long",
                    })}
                  </h2>
                  {isError ? (
                    <p>Письма недоступны</p>
                  ) : loading ? (
                    <Skeleton rows={2} />
                  ) : (
                    <div className="day-summary">
                      <strong>
                        <Courier />
                        Сводка Пикселя
                      </strong>
                      <p>
                        С начала дня: входящих — {todayInbox.length}, из них
                        важных — {todayInbox.filter(filters.Важные).length}.{" "}
                        {a.folders?.SENT === "ready" &&
                          `Отправлено — ${todayMail.filter(filters.Отправленные).length}.`}
                      </p>
                      {a.folders?.SENT !== "ready" && (
                        <button onClick={() => navigate("Отправленные")}>
                          {a.host
                            ? "Настроить отправленные"
                            : "Посмотреть пример отправленного письма"}{" "}
                          <ChevronRight />
                        </button>
                      )}
                      <h3>По всей загруженной почте</h3>
                      {[
                        "Новые",
                        "Ждут ответа",
                        "Жду ответа",
                        "Обещания",
                        "Поручения",
                      ].map((name) => (
                        <button key={name} onClick={() => navigate(name)}>
                          {name === "Обещания"
                            ? "Проверить обещания"
                            : sectionLabel(name)}{" "}
                          · {counts[name]}
                        </button>
                      ))}
                    </div>
                  )}
                  <Deadlines account={a.id} open={showSource} />
                  <TodayEvents account={a.id} open={showSource} />
                  {list.some(filters.Обещания) && (
                    <>
                      <h3>Возможные обещания</h3>
                      {list
                        .filter(filters.Обещания)
                        .slice(0, 5)
                        .map((m) => (
                          <button key={m.id} onClick={() => showSource(m.id)}>
                            <small>
                              Кому: {m.recipients} · {m.subject}
                            </small>
                            {m.analysis.promises?.[0]}
                          </button>
                        ))}
                    </>
                  )}
                  {list.some(filters["Жду ответа"]) && (
                    <>
                      <h3>Кто ещё не ответил</h3>
                      {list
                        .filter(filters["Жду ответа"])
                        .slice(0, 5)
                        .map((m) => (
                          <button key={m.id} onClick={() => showSource(m.id)}>
                            <small>
                              {m.analysis.waitingFor || m.recipients} ·{" "}
                              {m.subject}
                            </small>
                            {m.analysis.waiting}
                          </button>
                        ))}
                    </>
                  )}
                  {!isError && !loading && (
                    <>
                      <h3>Открытые поручения · {counts.Поручения}</h3>
                      {!counts.Поручения && <p>Открытых поручений нет</p>}
                      {list
                        .filter(filters.Поручения)
                        .sort(
                          (a, b) =>
                            Number(b.analysis.important) -
                            Number(a.analysis.important),
                        )
                        .map((m) => (
                          <button key={m.id} onClick={() => showSource(m.id)}>
                            <small>
                              {m.analysis.important && "Важно · "}
                              {m.task} · {m.sender}
                            </small>
                            {m.analysis.task}
                          </button>
                        ))}
                    </>
                  )}
                </section>
              </div>
            )}
            {tool === "Календарь" && (
              <div className="tool">
                <Calendar account={a.id} open={showSource} />
              </div>
            )}
            {tool === "Сортировка" && (
              <div className="tool">
                <Sorting
                  account={a.id}
                  categories={me.categories}
                  mail={list}
                  open={showSource}
                  failed={isError}
                  loading={loading}
                />
              </div>
            )}
            {tool === "Умный поиск" && (
              <div className="tool">
                <SmartSearch
                  account={a.id}
                  review={(filters) => {
                    setDictation(false);
                    requestReview({
                      question: "Поиск по выбранным фильтрам",
                      scope: { filters },
                    });
                    setChat(true);
                  }}
                />
              </div>
            )}
            {tool === "Контакты" && (
              <div className="tool">
                <Contacts
                  mail={list}
                  account={a.id}
                  selected={people}
                  select={selectPeople}
                  open={showSource}
                  loading={loading}
                  failed={isError}
                  project={(id) => {
                    selectProject(id);
                    setTool("Проекты");
                  }}
                  review={(contacts) => {
                    setDictation(false);
                    requestReview({
                      scope: { contacts },
                      question:
                        "Что обсуждали с выбранными контактами и какие вопросы открыты?",
                    });
                    setChat(true);
                  }}
                />
              </div>
            )}
            {tool === "Проекты" && (
              <div className="tool">
                <Projects
                  review={(id, name) => {
                    setDictation(false);
                    requestReview({
                      scope: { project: id },
                      question: `Что происходит по проекту «${name}»?`,
                    });
                    setChat(true);
                  }}
                  account={a.id}
                  mail={list}
                  selected={project}
                  select={selectProject}
                  open={showSource}
                  loading={loading}
                  failed={isError}
                />
              </div>
            )}
            <div className="tool" hidden={tool !== "Память"}>
              <Memory
                account={a.id}
                open={showSource}
                onChange={() => reset((n) => n + 1)}
              />
            </div>
            <div
              ref={reader}
              className={"scroll-reader" + (insights ? "" : " compact")}
              hidden={!!tool}
              key={selected?.id}
            >
              {loading ? (
                <Collecting label={progress} />
              ) : selected ? (
                <Reader
                  compose={(mode) =>
                    respond({
                      source: { mode, message: selected.id },
                      box: context,
                      mail: contextList,
                    })
                  }
                  key={selected.id}
                  m={selected}
                  drafts={drafts}
                  me={me}
                  thread={grouped.get(threadKey(selected))!}
                  open={open}
                  target={target}
                  onForget={() => {
                    focusPart(undefined);
                    reset((n) => n + 1);
                  }}
                />
              ) : (
                <div className="empty">
                  <Mail />
                  Выберите письмо
                </div>
              )}
            </div>
          </div>
        </div>
        <Chat
          review={review}
          reviewed={() => requestReview(undefined)}
          dictation={dictation}
          key={JSON.stringify([revision, me.ai, context.id])}
          visible={chat}
          close={() => setChat(false)}
          account={context.id}
          ai={me.ai}
          mail={contextList}
          reviewDraft={(id, text) => {
            const message = contextList.find((m) => m.id === id);
            if (!message) return;
            const existing = drafts.get(id)?.text ?? message.draft;
            if (
              existing &&
              existing !== text &&
              !confirm(
                "В редакторе уже есть текст. Заменить его предложенным вариантом? Сохранённый черновик изменится только после сохранения.",
              )
            )
              return;
            drafts.update(message, text);
            setChat(false);
            toggle(true);
            showSource(id);
            requestAnimationFrame(() => {
              const field =
                reader.current?.querySelector<HTMLTextAreaElement>(
                  ".compose textarea",
                );
              field?.focus({ preventScroll: true });
              field?.scrollIntoView({ block: "center" });
            });
          }}
          current={tool ? undefined : selected}
          open={showSource}
        />
      </main>
    </>
  );
}
function Cabinet({ me, updated }: { me: Me; updated: number }) {
  const [briefingRequest, requestBriefing] = useState(0);
  useMailNotifications(me.accounts, updated, (account) => {
    choose(account, "Сегодня");
    requestBriefing((n) => n + 1);
  });
  const drafts = useDrafts(me.email);
  const setup = location.search === "?setup=groq";
  const requested = new URLSearchParams(location.search).get("mailbox");
  const first =
    me.accounts.find((item) => item.id === requested)?.id ||
    me.accounts[0]?.id ||
    "";
  const [id, setId] = useState(
    setup ? "settings" : location.search === "?connect" ? "" : first,
  );
  const [initialPage, page] = useState(setup ? "Ассистент" : "");
  const [last, remember] = useState(first);
  function choose(next: string, section = "") {
    if (next && next !== "settings") remember(next);
    page(section);
    setId(next);
  }
  const a = me.accounts.find((a) => a.id === id);
  const totalUnread = me.accounts.reduce((sum, box) => sum + box.unread, 0);
  const controls = a && (
    <div className="controls">
      <div className="account-switch">
        <CategoryPicker
          label="Ящики"
          menuTitle={`Подключённые ящики · ${me.accounts.length}`}
          action={{
            label: "Подключить ящик",
            icon: <Plus />,
            run: () => choose(""),
          }}
          value={id}
          options={me.accounts.map((box) => box.id)}
          onChange={choose}
          menuWidth={310}
          display={() => `${a.login}, всего непрочитанных: ${totalUnread}`}
          triggerContent={
            <>
              <svg
                className="mailbox-icon"
                viewBox="0 0 18 18"
                fill="currentColor"
                aria-hidden="true"
                shapeRendering="crispEdges"
              >
                <path
                  fillRule="evenodd"
                  d="M3 2h15v12H3zM5 4v1h2v1h2v1h3V6h2V5h2V4zM5 7v5h11V7h-2v1h-2v1H9V8H7V7zM0 5h2v10h13v2H0z"
                />
              </svg>
              <span className="mailbox-label">Ящики</span>
              <span className="mailbox-address">{a.login}</span>
              {totalUnread > 0 && (
                <strong>{totalUnread > 99 ? "99+" : totalUnread}</strong>
              )}
            </>
          }
          renderOption={(key) => {
            const box = me.accounts.find((item) => item.id === key)!;
            return (
              <>
                <span>{box.login}</span>
                {box.unread > 0 && (
                  <strong aria-label={`Непрочитанных: ${box.unread}`}>
                    {box.unread}
                  </strong>
                )}
              </>
            );
          }}
        />
      </div>
    </div>
  );
  return (
    <div className="shell">
      {me.desktop && (
        <NetworkStatus connected={me.accounts.some((box) => !!box.host)} />
      )}
      {!a && (
        <header className="topbar">
          <Brand />
        </header>
      )}
      {a ? (
        <Workspace
          briefingRequest={briefingRequest}
          drafts={drafts}
          key={id}
          a={a}
          me={me}
          controls={controls}
          choose={choose}
          initialPage={initialPage || "Все"}
        />
      ) : (
        <main className="desk setup">
          <Sidebar
            current={id === "settings" ? "settings" : initialPage || "connect"}
            assistant={() => {
              const box =
                me.accounts.find((item) => item.id === last) || me.accounts[0];
              if (box) choose(box.id, "chat");
              else choose("settings", "Ассистент");
            }}
            select={(name) => {
              if (name === "settings" || name === "connect")
                choose(name === "settings" ? name : "");
              else
                choose(
                  me.accounts.find((x) => x.id === last)?.id ||
                    me.accounts[0]?.id ||
                    "",
                  name,
                );
            }}
          />
          {id === "settings" ? (
            <Settings
              key={initialPage}
              initialSection={initialPage || "Общие"}
              me={me}
              choose={choose}
              back={() =>
                choose(
                  me.accounts.find((x) => x.id === last)?.id ||
                    me.accounts[0]?.id ||
                    "",
                )
              }
            />
          ) : (
            <Connect
              me={me}
              section={initialPage}
              choose={(next) => choose(next, initialPage)}
            />
          )}
        </main>
      )}
    </div>
  );
}
function NetworkStatus({ connected }: { connected: boolean }) {
  const offline = useOffline();
  const previous = useRef(offline);
  const [wake, setWake] = useState(0);
  const handled = useRef(0);
  const lastCheck = useRef(0);
  const [notice, setNotice] = useState("");
  useEffect(() => {
    if (!connected || offline) return;
    let timer: number;
    function resume() {
      window.clearTimeout(timer);
      // Give the network adapter time to come back before requesting a sync.
      timer = window.setTimeout(() => {
        if (navigator.onLine && Date.now() - lastCheck.current >= 30000)
          setWake((n) => n + 1);
      }, 1500);
    }
    window.addEventListener("openmail-resume", resume);
    return () => {
      window.removeEventListener("openmail-resume", resume);
      window.clearTimeout(timer);
    };
  }, [connected, offline]);
  useEffect(() => {
    const restored = previous.current && !offline;
    previous.current = offline;
    const resumed = handled.current !== wake;
    handled.current = wake;
    if ((!restored && !resumed) || !connected || offline) return;
    lastCheck.current = Date.now();
    const controller = new AbortController();
    let timer: number;
    setNotice(
      restored
        ? "Сеть появилась. Проверяю ящики…"
        : "Проверяю ящики после сна…",
    );
    api("reconnect", {}, controller.signal)
      .then(({ queued }) => {
        if (controller.signal.aborted) return;
        setNotice(
          queued
            ? "Почта в очереди на обновление."
            : restored
              ? "Сеть появилась."
              : "",
        );
        void client.invalidateQueries({ queryKey: ["me"] });
      })
      .catch(() => {
        if (!controller.signal.aborted)
          setNotice(
            "Не удалось ускорить проверку. Почта обновится по расписанию.",
          );
      })
      .finally(() => {
        if (!controller.signal.aborted)
          timer = window.setTimeout(() => setNotice(""), 6000);
      });
    return () => {
      controller.abort();
      window.clearTimeout(timer);
      setNotice("");
    };
  }, [offline, connected, wake]);
  if (!offline && !notice) return null;
  return (
    <div className="network-status" role="status">
      {offline
        ? "Без сети · Доступны загруженные письма, поиск и черновики."
        : notice}
    </div>
  );
}
function App() {
  const me = useQuery<Me | null>({
    queryKey: ["me"],
    queryFn: () => api("me"),
    refetchInterval: ({ state }) =>
      state.data?.accounts.some(syncing) ? 2500 : 10000,
  });
  useEffect(() => {
    if (!me.isSuccess) return;
    const path = me.data
      ? "/app"
      : location.pathname === "/register"
        ? "/register"
        : "/login";
    const target =
      path +
      (!me.data && location.search === "?setup=groq" ? location.search : "");
    if (location.pathname + location.search !== target)
      history.replaceState(null, "", target);
  }, [me.isSuccess, me.data]);
  if (me.isSuccess && !me.data) return <Auth />;
  return (
    <>
      {me.isPending
        ? null
        : me.isError
          ? "Сервер недоступен"
          : me.data && (
              <Cabinet
                key={me.data.email}
                me={me.data}
                updated={me.dataUpdatedAt}
              />
            )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(
  <MotionConfig reducedMotion="user">
    <QueryClientProvider client={client}>
      {/^\/oauth\/(google|microsoft)$/.test(location.pathname) ? (
        <OAuthReturn />
      ) : (
        <App />
      )}
    </QueryClientProvider>
  </MotionConfig>,
);
