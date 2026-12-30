import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import DOMPurify from "dompurify";
import {
  Bold,
  Italic,
  Underline,
  Link,
  List,
  Table,
  Paperclip,
  ImagePlus,
  X,
  Download,
  Trash2,
  Sparkles,
} from "lucide-react";
import { api, client, registerDraftWriter } from "./client";
import { Templates } from "./templates";
import type { Message } from "./main";
import "./compose.css";

export const deliveryLabels = {
  scheduled: "Запланировано",
  sending: "Отправка начата · результат пока неизвестен",
  failed: "Не отправлено · можно повторить",
  unknown: "Статус неизвестен · проверьте у провайдера",
  accepted: "Принято почтовым сервером",
  demo: "Демо · без отправки",
};
type Delivery = keyof typeof deliveryLabels;
type Summary = {
  recovered?: boolean;
  revision: number;
  scheduled_at?: number | null;
  id: string;
  subject: string;
  updated: number;
  delivery: Delivery | null;
};
type FileItem = { name: string; image: string; data: string };
type Content = {
  references?: string[];
  to: string;
  cc: string;
  bcc: string;
  subject: string;
  html: string;
};
type Draft = {
  recovered_subject?: string | null;
  scheduled_at?: number | null;
  delivery?: Delivery | null;
  id: string;
  revision: number;
  content: Content;
  files: FileItem[];
};
export type Source = { message: string; mode: "reply" | "all" | "forward" };
const titles = {
  reply: "Ответить",
  all: "Ответить всем",
  forward: "Переслать",
};
type Props = {
  smtp?: string | null;
  offline?: boolean;
  source?: Source;
  account: string;
  login: string;
  id: string;
  mail: Message[];
  openMessage: (id: string) => void;
  close: () => void;
};
const empty: Draft = {
  id: "new",
  revision: 0,
  content: { to: "", cc: "", bcc: "", subject: "", html: "" },
  files: [],
};
const clean = (html: string) =>
  DOMPurify.sanitize(html, {
    ALLOWED_TAGS:
      "p div br b i u strong em a ul ol li table tbody thead tr th td blockquote".split(
        " ",
      ),
    ALLOWED_ATTR: ["href"],
    ALLOW_DATA_ATTR: false,
    ALLOW_ARIA_ATTR: false,
    ALLOWED_URI_REGEXP: /^https?:\/\//i,
  });
const path = (account: string) => "letters/" + account;
const legacyPrefix = "Восстановленный ответ: ";
const subjectKey = (value: string) =>
  value
    .trim()
    .replace(/^(?:(?:re|fw|fwd|ответ|пересылка):\s*)+/i, "")
    .replace(/\s+/g, " ")
    .toLowerCase();

function Recovery({
  draft,
  account,
  mail,
  visit,
}: {
  draft: Draft;
  account: string;
  mail: Message[];
  visit: (id: string) => void;
}) {
  const [expanded, expand] = useState(false);
  const legacy = draft.recovered_subject == null;
  if (legacy && !draft.content.subject.startsWith(legacyPrefix)) return null;
  const original =
    draft.recovered_subject ??
    draft.content.subject
      .slice(legacyPrefix.length)
      .replace(/ \(\d+\/\d+\)$/, "");
  const key = legacy && original === "Без темы" ? "" : subjectKey(original);
  const matches: Message[] = [];
  if (expanded && key) {
    for (const m of mail) {
      if (
        m.account !== account ||
        !["INBOX", "ARCHIVE", "SENT"].includes(m.folder) ||
        ["TRASH", "JUNK"].includes(m.source_folder)
      )
        continue;
      if (subjectKey(m.subject) === key) matches.push(m);
      if (matches.length === 6) break;
    }
  }
  return (
    <section className="reply-recovery" aria-label="Поиск переписки">
      <p>
        {legacy
          ? "Проверьте тему и адресата перед отправкой."
          : "При синхронизации не удалось связать ответ с письмом. Проверьте тему и укажите адресата вручную."}
      </p>
      {key && (
        <button aria-expanded={expanded} onClick={() => expand(!expanded)}>
          {expanded ? "Скрыть совпадения" : "Найти переписку по теме"}
        </button>
      )}
      {expanded &&
        (matches.length ? (
          <>
            <small>
              Совпадение темы не подтверждает связь. При переходе ответ
              сохранится в черновиках.
            </small>
            {matches.slice(0, 5).map((m) => (
              <button key={m.id} onClick={() => visit(m.id)}>
                <strong>{m.subject}</strong>
                <span>
                  {m.sender} ·{" "}
                  {new Date(m.received * 1000).toLocaleDateString("ru")}
                </span>
              </button>
            ))}
            {matches.length > 5 && (
              <small>Показаны первые пять совпадений.</small>
            )}
          </>
        ) : (
          <small role="status">
            В загруженных письмах этого ящика совпадений нет.
          </small>
        ))}
    </section>
  );
}
export function useLetters(account: string) {
  return useQuery<Summary[]>({
    queryKey: ["letters", account],
    queryFn: () => api(path(account)),
    gcTime: 0,
  });
}
export function Composer(props: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [textOnly, setTextOnly] = useState(false);
  const { source } = props;
  const query = useQuery<Draft>({
    queryKey: ["letter", props.account, props.id, source, textOnly],
    queryFn: async () =>
      source
        ? {
            ...(await api(
              `${path(props.account)}/prepare/${source.message}?mode=${source.mode}&text_only=${textOnly}`,
              null,
            )),
            id: "new",
          }
        : api(path(props.account) + "/" + props.id),
    enabled: !!source || props.id !== "new",
    gcTime: 0,
    staleTime: "static",
    refetchInterval: false,
  });
  const initial = !source && props.id === "new" ? empty : query.data;
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      className="composer"
      aria-label={
        initial?.delivery
          ? "Исходящие"
          : source
            ? titles[source.mode]
            : "Новое письмо"
      }
      onCancel={(e) => {
        e.preventDefault();
        dialog.current
          ?.querySelector<HTMLButtonElement>(".close-letter")
          ?.click();
      }}
      onKeyDown={(e) => e.stopPropagation()}
    >
      {initial?.delivery && initial.delivery !== "failed" ? (
        <Receipt
          draft={initial}
          status={initial.delivery}
          account={props.account}
          close={props.close}
        />
      ) : initial ? (
        <Editor {...props} initial={initial} textOnly={textOnly} />
      ) : (
        <>
          <p>
            {query.isError
              ? query.error.message
              : source
                ? "Готовлю письмо…"
                : "Открываю черновик…"}
          </p>
          {source && query.isError && !textOnly && (
            <button onClick={() => setTextOnly(true)}>
              Только сохранённый текст, без адресатов и файлов
            </button>
          )}
          <button className="close-letter" onClick={props.close}>
            Закрыть
          </button>
        </>
      )}
    </dialog>
  );
}

function Details({ draft }: { draft: Draft }) {
  const { content, files } = draft;
  return (
    <div className="delivery-details">
      {content.to && (
        <p>
          Кому: <bdi>{content.to}</bdi>
        </p>
      )}
      {content.cc && (
        <p>
          Копия: <bdi>{content.cc}</bdi>
        </p>
      )}
      {content.bcc && (
        <p>
          Скрытая копия: <bdi>{content.bcc}</bdi>
        </p>
      )}
      <p>
        Тема: <bdi>{content.subject || "Без темы"}</bdi>
      </p>
      <p>
        Вложения: {files.length ? files.map((f) => f.name).join(", ") : "нет"}
      </p>
    </div>
  );
}

function Receipt({
  draft,
  status,
  account,
  close,
}: {
  draft: Draft;
  status: Delivery;
  account: string;
  close: () => void;
}) {
  const [error, warn] = useState("");
  const [busy, lock] = useState(false);
  const [clock, tick] = useState(() => Date.now());
  const queued = status === "scheduled";
  const current = useLetters(account).data?.find((r) => r.id === draft.id);
  const changed =
    current &&
    (current.revision > draft.revision ||
      (status === "sending" && current.delivery !== status));
  const due = (draft.scheduled_at ?? 0) * 1000;
  const seconds = Math.max(0, Math.ceil((due - clock) / 1000));
  useEffect(() => {
    if (!queued || changed) return;
    const timer = setInterval(() => {
      tick(Date.now());
      if (Date.now() >= due)
        void client.invalidateQueries(
          { queryKey: ["letters", account], refetchType: "active" },
          { cancelRefetch: false },
        );
    }, 1000);
    return () => clearInterval(timer);
  }, [queued, changed, due, account]);
  async function cancelDelivery() {
    lock(true);
    try {
      await api(`${path(account)}/${draft.id}/cancel`, {
        revision: draft.revision,
      });
      void client.invalidateQueries({ queryKey: ["letters", account] });
      close();
    } catch (e) {
      warn(failure(e));
      lock(false);
    }
  }
  async function remove() {
    if (!confirm("Удалить локальную копию? Это не отменит отправку.")) return;
    try {
      await api(
        `${path(account)}/${draft.id}/delete?revision=${draft.revision}`,
        null,
      );
      void client.invalidateQueries({ queryKey: ["letters", account] });
      close();
    } catch (e) {
      warn(failure(e));
    }
  }
  return (
    <>
      <header>
        <h2>Исходящие</h2>
        <button className="close-letter" onClick={close}>
          Закрыть
        </button>
      </header>
      <strong role="status">
        {changed
          ? current.delivery
            ? deliveryLabels[current.delivery]
            : "Возвращено в черновики"
          : deliveryLabels[status]}
      </strong>
      {queued && !changed && (
        <div className="schedule-box">
          <b>{new Date(due).toLocaleString("ru")}</b>
          <p>
            {seconds === 0
              ? "Ожидает обработки"
              : seconds <= 60
                ? `До отправки: ${seconds} с`
                : "Можно отменить до начала отправки."}
          </p>
          <button className="primary" disabled={busy} onClick={cancelDelivery}>
            Отменить отправку
          </button>
          <small>Письмо вернётся в «Черновики».</small>
        </div>
      )}
      {changed && (
        <p>
          Статус изменился. Откройте письмо заново для просмотра актуальной
          версии.
        </p>
      )}
      {["sending", "unknown"].includes(
        changed ? (current.delivery ?? "") : status,
      ) && (
        <p>
          Не отправляйте письмо повторно, пока не проверите результат.
          Автоматического повтора нет.
        </p>
      )}
      <Details draft={draft} />
      <div
        className="letter-body"
        dangerouslySetInnerHTML={{ __html: clean(draft.content.html) }}
      />
      {!changed && !queued && status !== "sending" && (
        <button onClick={remove}>Удалить локальную копию</button>
      )}
      {error && <p role="alert">{error}</p>}
    </>
  );
}

function readFile(file: File, image: boolean): Promise<FileItem> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(Error("Не удалось прочитать файл."));
    reader.onload = () =>
      resolve({
        name: file.name,
        image: image ? file.type.slice(6) : "",
        data: String(reader.result).split(",")[1],
      });
    reader.readAsDataURL(file);
  });
}
const bytes = (file: FileItem) =>
  (file.data.length * 3) / 4 - (file.data.match(/=*$/)?.[0].length ?? 0);
const failure = (error: unknown) =>
  error instanceof Error ? error.message : "Ошибка сохранения.";

function Editor({
  openMessage,
  offline,
  smtp,
  source,
  textOnly,
  account,
  login,
  initial,
  mail,
  close,
}: Props & { initial: Draft; textOnly: boolean }) {
  const editor = useRef<HTMLDivElement>(null);
  const confirmation = useRef<HTMLDialogElement>(null);
  const [receipt, setReceipt] = useState<Draft>();
  const [checking, check] = useState<Draft>();
  const [later, plan] = useState(false);
  const [when, setWhen] = useState("");
  const date = new Date(when);
  const validTime =
    Number.isFinite(date.getTime()) &&
    date.getTime() >= Date.now() + 15000 &&
    date.getTime() <= Date.now() + 365 * 86400000;
  const demo = smtp === "demo";
  const linkDialog = useRef<HTMLDialogElement>(null);
  const linkRange = useRef<Range | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const pictures = useRef<HTMLInputElement>(null);
  const [content, show] = useState(initial.content);
  const [files, list] = useState(initial.files);
  const [status, tell] = useState(initial.revision ? "Сохранено" : "");
  const [error, warn] = useState("");
  const [busy, lock] = useState(false);
  const [text, updateText] = useState("");
  const [tips, review] = useState(false);
  const current = useRef(initial);
  const saved = useRef(source ? empty : initial);
  const timer = useRef<number>(undefined);
  const pending = useRef<Promise<boolean> | null>(null);
  const reading = useRef(false);
  const base = path(account) + "/";
  const refresh = () =>
    client.invalidateQueries({ queryKey: ["letters", account] });
  useEffect(() => {
    const node = editor.current!;
    node.innerHTML = clean(initial.content.html);
    if (source) {
      capture();
      if (!textOnly && source.mode !== "forward" && initial.content.to) {
        node.focus();
        window.getSelection()?.collapse(node, 0);
      }
    }
    updateText(node.innerText);
    const dirty = () => current.current !== saved.current || reading.current;
    const unregister = registerDraftWriter({ flush, dirty });
    function prevent(e: BeforeUnloadEvent) {
      if (dirty()) {
        e.preventDefault();
        e.returnValue = true;
      }
    }
    window.addEventListener("beforeunload", prevent);
    return () => {
      unregister();
      window.clearTimeout(timer.current);
      window.removeEventListener("beforeunload", prevent);
    };
  }, []);
  async function flush(): Promise<boolean> {
    window.clearTimeout(timer.current);
    if (pending.current) return pending.current;
    pending.current = (async () => {
      try {
        while (current.current !== saved.current) {
          const next = current.current;
          if (next.content.html.length > 40000)
            throw Error(
              "Сократите текст или форматирование до 40 000 символов HTML.",
            );
          tell("Сохраняю…");
          const result = await api(base + saved.current.id, {
            revision: saved.current.revision,
            content: next.content,
            files: next.files === saved.current.files ? undefined : next.files,
          });
          const version = { ...next, ...result };
          saved.current = version;
          if (next === current.current) current.current = version;
          void refresh();
        }
        tell("Сохранено");
        warn("");
        return true;
      } catch (e) {
        warn(failure(e));
        tell("Не сохранено");
        return false;
      }
    })();
    try {
      return await pending.current;
    } finally {
      pending.current = null;
    }
  }
  function change(patch: Partial<Content>, attachments?: FileItem[]) {
    const next = {
      ...current.current,
      content: { ...current.current.content, ...patch },
      files: attachments ?? current.current.files,
    };
    current.current = next;
    show(next.content);
    list(next.files);
    tell("Есть изменения");
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void flush(), 750);
  }
  function capture() {
    const node = editor.current!;
    updateText(node.innerText);
    change({ html: clean(node.innerHTML) });
  }
  function command(name: string, value?: string) {
    editor.current!.focus();
    document.execCommand(name, false, value);
    capture();
  }
  async function attach(batch: File[], image = false) {
    if (!batch.length || reading.current || busy) return;
    if (
      batch.length + files.length > 10 ||
      files.reduce((n, f) => n + bytes(f), 0) +
        batch.reduce((n, f) => n + f.size, 0) >
        5 * 1024 * 1024
    ) {
      warn("До 10 файлов общим размером до 5 МБ.");
      return;
    }
    if (
      batch.some((f) => f.name.length > 200 || /[\\/\x00-\x1f]/.test(f.name))
    ) {
      warn("Проверьте имена файлов (до 200 символов).");
      return;
    }
    if (
      image &&
      batch.some((f) => !["image/png", "image/jpeg"].includes(f.type))
    ) {
      warn("Выберите PNG или JPEG.");
      return;
    }
    reading.current = true;
    lock(true);
    try {
      change({}, [
        ...files,
        ...(await Promise.all(batch.map((file) => readFile(file, image)))),
      ]);
      warn("");
    } catch (e) {
      warn(failure(e));
    } finally {
      reading.current = false;
      lock(false);
    }
  }
  async function finish(
    action: "close" | "download" | "delete" | "review",
    message?: string,
  ) {
    if (busy) return;
    lock(true);
    try {
      if (action === "delete") {
        if (!confirm("Удалить этот черновик вместе с вложениями?")) return;
        window.clearTimeout(timer.current);
        if (pending.current) await pending.current;
        const { id, revision } = saved.current;
        if (revision)
          await api(`${base}${id}/delete?revision=${revision}`, null);
        void refresh();
        close();
        return;
      }
      if (current.current !== saved.current && !(await flush())) return;
      if (action === "close") {
        close();
        if (message) openMessage(message);
        return;
      }
      const { id, revision } = saved.current;
      if (action === "review") {
        plan(false);
        setWhen("");
        check(saved.current);
        confirmation.current!.showModal();
        return;
      }
      const response = await fetch(
        `/api/${base}${id}/draft.eml?revision=${revision}`,
      );
      if (!response.ok)
        throw Error(
          (await response.json()).detail || "Не удалось скачать письмо.",
        );
      const link = document.createElement("a");
      link.href = URL.createObjectURL(await response.blob());
      link.download = "OpenMail.eml";
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    } catch (e) {
      warn(failure(e));
    } finally {
      lock(false);
    }
  }
  async function send() {
    if (
      !checking ||
      busy ||
      checking !== current.current ||
      (later && !validTime)
    )
      return;
    confirmation.current!.close();
    lock(true);
    tell(demo ? "Демонстрация…" : "Ставлю в очередь…");
    try {
      const { delivery, scheduled_at } = await api(
        `${base}${checking.id}/send`,
        {
          revision: checking.revision,
          confirmed: true,
          smtp,
          ...(later
            ? { scheduled_at: date.getTime() / 1000 }
            : demo
              ? {}
              : { grace: true }),
        },
      );
      const result = {
        ...checking,
        revision: checking.revision + 1,
        delivery,
        scheduled_at,
      };
      current.current = saved.current = result;
      if (delivery === "failed") {
        tell("Не отправлено");
        warn(
          "Сервер не принял письмо. Проверьте адреса и доступ к SMTP. Письмо в «Исходящих».",
        );
      } else setReceipt(result);
    } catch (e) {
      tell("Проверьте исходящие");
      warn(failure(e) + " Проверьте статус в «Исходящих» перед повтором.");
    } finally {
      check(undefined);
      lock(false);
      void refresh();
    }
  }
  if (receipt?.delivery)
    return (
      <Receipt
        draft={receipt}
        status={receipt.delivery}
        account={account}
        close={close}
      />
    );
  const contacts = new Map<string, string>();
  for (const message of mail) {
    for (const [key, name] of Object.entries(message.contacts ?? {})) {
      if (key.includes("@") && !contacts.get(key)) contacts.set(key, name);
    }
  }
  const address = content.to.trim().toLowerCase();
  const suggestions = [
    !address && "Добавьте получателя.",
    !content.subject.trim() && "Укажите тему письма.",
    !text.trim() && "Напишите текст письма.",
    !files.length &&
      /вложени|прикреп|прилага|во влож/i.test(text) &&
      "Вы упомянули вложение. Проверьте, добавлен ли файл.",
    content.bcc &&
      "Адреса скрытой копии видны в файле EML. Не пересылайте сам файл.",
  ].filter(Boolean);
  return (
    <div
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        void attach(Array.from(e.dataTransfer.files));
      }}
    >
      <header>
        <h2>{source ? titles[source.mode] : "Новое письмо"}</h2>
        <small role="status">{status}</small>
        <button
          className="close-letter"
          aria-label="Закрыть редактор"
          disabled={busy}
          onClick={() => finish("close")}
        >
          <X />
        </button>
      </header>
      <fieldset disabled={busy}>
        <small>Ящик: {login}</small>
        {!initial.delivery && !source && (
          <Recovery
            draft={initial}
            account={account}
            mail={mail}
            visit={(id) => finish("close", id)}
          />
        )}
        {initial.delivery === "failed" && (
          <strong>{deliveryLabels.failed}</strong>
        )}
        {source && (
          <small>
            {textOnly
              ? "Только сохранённый текст. Проверьте полноту цитаты и добавьте адресатов вручную."
              : source.mode === "forward"
                ? "Проверьте цитату и вложения перед экспортом."
                : "Проверьте адресатов, в том числе свои дополнительные адреса."}
          </small>
        )}
        {(["to", "cc", "bcc", "subject"] as const).map((key, i) => (
          <label className="letter-line" key={key}>
            {["Кому", "Копия", "Скрытая копия", "Тема"][i]}
            <input
              value={content[key]}
              maxLength={500}
              placeholder={i === 0 ? "Адреса через запятую" : ""}
              list={i < 3 ? "letter-contacts" : undefined}
              onChange={(e) => change({ [key]: e.target.value })}
            />
          </label>
        ))}
        <datalist id="letter-contacts">
          {Array.from(contacts.keys()).map((k) => (
            <option key={k} value={k}>
              {contacts.get(k)}
            </option>
          ))}
        </datalist>
        <div className="letter-buttons" onMouseDown={(e) => e.preventDefault()}>
          {(
            [
              ["bold", "Полужирный", Bold],
              ["italic", "Курсив", Italic],
              ["underline", "Подчёркнутый", Underline],
              ["insertUnorderedList", "Список", List],
            ] as const
          ).map(([cmd, label, Icon]) => (
            <button
              key={cmd}
              title={label}
              aria-label={label}
              onClick={() => command(cmd)}
            >
              <Icon />
            </button>
          ))}
          <button
            aria-label="Ссылка"
            title="Ссылка"
            onClick={() => {
              editor.current!.focus();
              const selection = window.getSelection();
              linkRange.current =
                selection?.rangeCount &&
                editor.current!.contains(
                  selection.getRangeAt(0).commonAncestorContainer,
                )
                  ? selection.getRangeAt(0).cloneRange()
                  : null;
              linkDialog.current!.querySelector("form")!.reset();
              linkDialog.current!.showModal();
            }}
          >
            <Link />
          </button>
          <button
            aria-label="Таблица"
            title="Таблица 2 × 2"
            onClick={() =>
              command(
                "insertHTML",
                "<table><tbody><tr><td><br></td><td><br></td></tr><tr><td><br></td><td><br></td></tr></tbody></table><p><br></p>",
              )
            }
          >
            <Table />
          </button>
          <button
            aria-label="Изображение"
            title="Изображение под текстом"
            onClick={() => pictures.current?.click()}
          >
            <ImagePlus />
          </button>
          <button
            aria-label="Прикрепить файл"
            title="Прикрепить файл"
            onClick={() => picker.current?.click()}
          >
            <Paperclip />
          </button>
          <button aria-pressed={tips} onClick={() => review(!tips)}>
            <Sparkles /> Проверить с Пикселем
          </button>
        </div>
        <dialog
          ref={linkDialog}
          aria-label="Вставить ссылку"
          onCancel={(event) => event.stopPropagation()}
        >
          <form
            onSubmit={(event) => {
              event.preventDefault();
              const href = String(
                new FormData(event.currentTarget).get("url"),
              ).trim();
              const range = linkRange.current;
              linkDialog.current!.close();
              editor.current!.focus();
              const selection = window.getSelection();
              if (
                selection &&
                range &&
                editor.current!.contains(range.commonAncestorContainer)
              ) {
                selection.removeAllRanges();
                selection.addRange(range);
              }
              const anchor = document.createElement("a");
              anchor.href = href;
              anchor.textContent = selection?.toString() || href;
              command("insertHTML", anchor.outerHTML);
            }}
          >
            <label>
              Адрес ссылки
              <input
                name="url"
                required
                type="url"
                pattern="https?://\S+"
                placeholder="https://…"
                autoFocus
              />
            </label>
            <div className="letter-buttons">
              <button type="button" onClick={() => linkDialog.current!.close()}>
                Отмена
              </button>
              <button type="submit">Вставить</button>
            </div>
          </form>
        </dialog>
        <div
          className="letter-body"
          role="textbox"
          aria-multiline="true"
          aria-label="Текст письма"
          ref={editor}
          contentEditable={!busy}
          onInput={capture}
          onPaste={(e) => {
            e.preventDefault();
            command("insertText", e.clipboardData.getData("text/plain"));
          }}
        />
        {files.map((file, i) => (
          <div className="letter-file" key={i}>
            {file.image && (
              <img
                alt={file.name}
                src={`data:image/${file.image};base64,${file.data}`}
              />
            )}
            <span>
              {file.name} · {Math.ceil(bytes(file) / 1024)} КБ
            </span>
            <button
              aria-label={`Убрать ${file.name}`}
              onClick={() =>
                change(
                  {},
                  files.filter((_, index) => index !== i),
                )
              }
            >
              <X />
            </button>
          </div>
        ))}
        <input
          hidden
          ref={picker}
          type="file"
          multiple
          onChange={(e) => {
            void attach(Array.from(e.target.files ?? []));
            e.target.value = "";
          }}
        />
        <input
          hidden
          ref={pictures}
          type="file"
          accept="image/png,image/jpeg"
          multiple
          onChange={(e) => {
            void attach(Array.from(e.target.files ?? []), true);
            e.target.value = "";
          }}
        />
        <small>
          Перетащите до 10 файлов, всего до 5 МБ. Изображения через кнопку
          «Изображение» появятся под текстом.
        </small>
        {tips && (
          <div className="letter-review">
            <strong>Пиксель · локальная проверка</strong>
            {suggestions.length ? (
              suggestions.map((item) => <p key={String(item)}>{item}</p>)
            ) : (
              <p>
                Адресат, тема и текст заполнены. Проверьте адреса и содержание
                перед отправкой.
              </p>
            )}
          </div>
        )}
        <Templates
          message={{
            account,
            subject: content.subject,
            contacts:
              /^[^@\s,;<>]+@[^@\s,;<>]+$/.test(address) &&
              !content.cc.trim() &&
              !content.bcc.trim()
                ? { [address]: contacts.get(address) ?? "" }
                : {},
          }}
          draft={text}
          insert={(value, replace) => {
            const node = editor.current!;
            if (replace || !text) node.innerText = value;
            else if (value.startsWith(text)) {
              const part = document.createElement("div");
              part.innerText = value.slice(text.length).replace(/^\n/, "");
              node.append(part);
            } else if (
              confirm(
                "Для переноса подписи потребуется заменить форматирование простым текстом. Продолжить?",
              )
            )
              node.innerText = value;
            capture();
          }}
        />
        {content.bcc && (
          <small>
            Адреса скрытой копии включены в EML. Не пересылайте сам файл.
          </small>
        )}
        {offline && smtp && !demo && (
          <small role="status">
            Без сети. Сохраните черновик и отправьте его после подключения.
          </small>
        )}
        <div className="letter-buttons">
          {smtp && (
            <button
              className="primary"
              disabled={
                (offline && !demo) ||
                (!content.to.trim() &&
                  !content.cc.trim() &&
                  !content.bcc.trim())
              }
              onClick={() => finish("review")}
            >
              {demo
                ? "Проверить отправку"
                : saved.current.delivery === "failed"
                  ? "Повторить отправку"
                  : "Отправить"}
            </button>
          )}
          <button
            className={smtp ? undefined : "primary"}
            disabled={
              !initial.revision &&
              !content.html &&
              !content.subject &&
              !files.length &&
              !content.to
            }
            onClick={() => finish("download")}
          >
            <Download /> Скачать EML
          </button>
          <button onClick={() => finish("close")}>Сохранить и закрыть</button>
          <button
            aria-label="Удалить черновик"
            onClick={() => finish("delete")}
          >
            <Trash2 />
          </button>
        </div>
        <small>
          {demo
            ? "В демоящике письмо никуда не отправляется."
            : smtp
              ? `Отправка через ${smtp} после подтверждения.`
              : "SMTP недоступен. Для отправки откройте файл EML в почтовом клиенте."}
        </small>
      </fieldset>
      <dialog
        ref={confirmation}
        aria-label="Подтверждение отправки"
        onCancel={(e) => e.stopPropagation()}
        onClose={() => check(undefined)}
      >
        <h2>{demo ? "Демонстрация отправки" : "Отправить письмо?"}</h2>
        {offline && !demo && (
          <p role="status">
            Без сети. Дождитесь подключения для подтверждения отправки.
          </p>
        )}
        <p>
          {demo
            ? "Письмо останется в OpenMail. Получатели его не увидят."
            : `От: ${login} · ${smtp}`}
        </p>
        {checking && <Details draft={checking} />}
        <div className="schedule-box">
          <label>
            Когда отправить
            <select
              value={later ? "later" : "now"}
              onChange={(e) => plan(e.target.value === "later")}
            >
              <option value="now">
                {demo ? "Проверить сейчас" : "Через 15 секунд"}
              </option>
              <option value="later">По расписанию</option>
            </select>
          </label>
          {later && (
            <>
              <label>
                Дата и время
                <input
                  type="datetime-local"
                  value={when}
                  onChange={(e) => setWhen(e.target.value)}
                />
              </label>
              <small>
                {validTime
                  ? date.toLocaleString("ru", {
                      dateStyle: "long",
                      timeStyle: "long",
                    })
                  : "Выберите время от 15 секунд до года вперёд."}
              </small>
              <small>
                На компьютере оставьте OpenMail запущенным. При задержке более
                15 минут письмо не уйдёт.
              </small>
            </>
          )}
          {!demo && (
            <small>До начала отправки можно отменить в «Исходящих».</small>
          )}
        </div>
        <div className="letter-buttons">
          <button autoFocus onClick={() => confirmation.current!.close()}>
            Отмена
          </button>
          <button
            className="primary"
            disabled={busy || (offline && !demo) || (later && !validTime)}
            onClick={send}
          >
            {later
              ? demo
                ? "Запланировать проверку"
                : "Запланировать отправку"
              : demo
                ? "Проверить без отправки"
                : "Подтвердить отправку"}
          </button>
        </div>
      </dialog>
      {error && (
        <div role="alert">
          {error}
          {current.current !== saved.current && (
            <div className="letter-buttons">
              <button disabled={busy} onClick={() => flush()}>
                Повторить
              </button>
              <button
                disabled={busy}
                onClick={() => {
                  saved.current = empty;
                  void flush();
                }}
              >
                Сохранить как копию
              </button>
              <button
                disabled={busy}
                onClick={() => {
                  if (confirm("Потерять несохранённые изменения?")) close();
                }}
              >
                Закрыть без сохранения
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
