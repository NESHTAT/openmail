import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CopyPlus, PenLine, Trash2 } from "lucide-react";
import { api, client, fields } from "./client";
import type { Message } from "./main";
import { contactKey, preferred, usePixel, type Tone } from "./pixel";

type Template = { name: string; text: string };
type Library = { revision: number; signature: string; templates: Template[] };
type Props = {
  message: Pick<Message, "account" | "subject" | "contacts">;
  draft: string;
  insert: (text: string, replace: boolean) => void;
};
const tones = {
  Кратко: ["", "Спасибо!", "Какие детали важно учесть?", "Есть новости?"],
  Деловой: [
    "Здравствуйте",
    "Спасибо за письмо по теме «{тема}».",
    "Уточните, пожалуйста, детали по теме «{тема}».",
    "Подскажите, пожалуйста, есть ли новости по теме «{тема}»?",
  ],
  Дружелюбный: [
    "Привет",
    "Спасибо за письмо про «{тема}»!",
    "Давайте уточним пару деталей по теме «{тема}». Что сейчас важнее всего?",
    "Как продвигается работа по теме «{тема}»?",
  ],
  Официальный: [
    "Добрый день",
    "Благодарю за предоставленную информацию по теме «{тема}».",
    "Прошу предоставить дополнительные сведения по теме «{тема}».",
    "Прошу сообщить о текущем статусе рассмотрения вопроса «{тема}».",
  ],
};
const intents = ["Уточнить детали", "Поблагодарить", "Напомнить о себе"];
function add(text: string, part: string) {
  return [text, part].filter(Boolean).join("\n\n");
}

export function Templates(props: Props) {
  const [shown, show] = useState(false);
  return (
    <div className="quick-replies">
      <button aria-expanded={shown} onClick={() => show(!shown)}>
        <CopyPlus /> Шаблоны и подпись
      </button>
      {shown && <LibraryPanel {...props} />}
    </div>
  );
}

function LibraryPanel({ message, draft, insert }: Props) {
  const path = "replies/" + message.account;
  const queryKey = ["replies", message.account];
  const { data, isError, refetch } = useQuery<Library>({
    queryKey,
    queryFn: () => api(path),
    gcTime: 0,
    // Keep the revision paired with the form even when other actions invalidate queries.
    staleTime: "static",
    refetchInterval: false,
    refetchOnWindowFocus: false,
  });
  const [choice, choose] = useState("0");
  const pixel = usePixel(message.account);
  const contact = contactKey(message.contacts);
  const [override, setTone] = useState<{ contact: string; tone: Tone }>();
  const tone =
    override?.contact === contact
      ? override.tone
      : preferred(pixel.data, contact);
  const personal = pixel.data?.contacts.find(
    (item) => item.contact === contact,
  );
  const [editing, edit] = useState<"new" | "edit" | "signature">();
  const [busy, wait] = useState(false);
  const [status, notify] = useState("");
  const [signed, sign] = useState(true);
  if (!data)
    return isError ? (
      <button onClick={() => refetch()}>Загрузить шаблоны заново</button>
    ) : (
      <small>Загружаю шаблоны…</small>
    );
  const { templates, signature, revision } = data;
  const index = Number(choice) - intents.length;
  const custom = templates[index];
  const names = Object.values(message.contacts ?? {});
  const name = names.length === 1 ? names[0].trim().split(/\s+/)[0] : "";
  const style = tones[tone];
  const greeting = style[0]
    ? style[0] +
      (name && pixel.data?.by_name !== false ? ", " + name : "") +
      "!"
    : "";
  const subject = message.subject.trim() || "Без темы";
  const text = custom?.text ?? style[[2, 1, 3][Number(choice)] ?? 2];
  const filled = text.replace(/\{(имя|тема)\}/g, (_, key) =>
    key === "имя" ? name : subject,
  );
  const body = custom ? filled : add(greeting, filled);
  const preview = add(body, signed ? signature : "");
  const hasSignature =
    !!signature && (draft === signature || draft.endsWith("\n\n" + signature));
  const appended = add(
    signed && hasSignature ? draft.slice(0, -signature.length - 2) : draft,
    preview,
  );
  function apply(value: string, replace = false) {
    if (value.length > 12000) {
      notify("Черновик длиннее 12 000 символов. Сократите текст.");
      return;
    }
    if (
      replace &&
      !confirm("Заменить текущий черновик текстом из предпросмотра?")
    )
      return;
    insert(value, replace);
    notify("Текст вставлен в черновик.");
  }
  async function save(next: Template[], footer: string, selected: string) {
    wait(true);
    notify("");
    try {
      const library = await api(path, {
        revision,
        templates: next,
        signature: footer,
      });
      await client.cancelQueries({ queryKey });
      client.setQueryData<Library>(queryKey, (old) =>
        old && old.revision <= library.revision ? library : old,
      );
      choose(selected);
      edit(undefined);
      notify("Библиотека сохранена.");
    } catch (error) {
      notify(error instanceof Error ? error.message : "Не удалось сохранить.");
    } finally {
      wait(false);
    }
  }
  return (
    <section className="reply-library">
      {editing ? (
        <form
          onSubmit={(e) => {
            const values = fields(e);
            if (editing === "signature") {
              void save(templates, values.signature.trim(), choice);
              return;
            }
            const item = { name: values.name.trim(), text: values.text.trim() };
            if (!item.name || !item.text) {
              notify("Заполните название и текст.");
              return;
            }
            const next = [...templates];
            const pos = editing === "new" ? next.length : index;
            next[pos] = item;
            void save(next, signature, String(pos + intents.length));
          }}
        >
          {editing === "signature" ? (
            <label>
              Подпись ящика
              <textarea
                name="signature"
                maxLength={1000}
                rows={4}
                defaultValue={signature}
                placeholder="Оставьте пустым, чтобы убрать подпись"
              />
            </label>
          ) : (
            <>
              <label>
                Название шаблона
                <input
                  name="name"
                  required
                  maxLength={64}
                  defaultValue={editing === "edit" ? custom?.name : ""}
                />
              </label>
              <label>
                Текст шаблона
                <textarea
                  name="text"
                  required
                  maxLength={1000}
                  rows={5}
                  defaultValue={editing === "edit" ? custom?.text : ""}
                  placeholder="Здравствуйте, {имя}!"
                />
              </label>
              <small>
                Подстановки: {"{имя}"} и {"{тема}"}. Подпись добавляется
                отдельно.
              </small>
            </>
          )}
          <div className="reply-actions">
            <button className="primary" disabled={busy}>
              {editing === "signature"
                ? "Сохранить подпись"
                : "Сохранить шаблон"}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                edit(undefined);
                notify("");
              }}
            >
              Отмена
            </button>
          </div>
        </form>
      ) : (
        <>
          <div className="reply-actions">
            <select
              aria-label="Шаблон ответа"
              value={choice}
              disabled={busy}
              onChange={(e) => {
                choose(e.target.value);
                notify("");
              }}
            >
              <optgroup label="Быстрые ответы Пикселя">
                {intents.map((t, i) => (
                  <option key={t} value={i}>
                    {t}
                  </option>
                ))}
              </optgroup>
              {!!templates.length && (
                <optgroup label="Мои шаблоны">
                  {templates.map((t, i) => (
                    <option key={t.name} value={intents.length + i}>
                      {t.name}
                    </option>
                  ))}
                </optgroup>
              )}
            </select>
            {!custom && (
              <select
                aria-label="Стиль ответа"
                value={tone}
                onChange={(e) =>
                  setTone({ contact, tone: e.target.value as Tone })
                }
              >
                {Object.keys(tones).map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </select>
            )}
          </div>
          {!custom && pixel.data && (
            <>
              <small>
                Стиль ящика: {pixel.data.tone}
                {contact
                  ? ` · ${contact.includes("@") ? contact : names[0]}: ${personal?.tone ?? "как у ящика"}`
                  : ""}
              </small>
              <div className="reply-actions">
                <button
                  disabled={pixel.busy || tone === pixel.data.tone}
                  onClick={() => pixel.save({ tone })}
                >
                  Запомнить для ящика
                </button>
                {contact && (
                  <button
                    disabled={pixel.busy || personal?.tone === tone}
                    onClick={() => pixel.remember(contact, tone)}
                  >
                    Запомнить для контакта
                  </button>
                )}
                {personal && (
                  <button
                    disabled={pixel.busy}
                    onClick={() => {
                      setTone(undefined);
                      void pixel.remember(contact);
                    }}
                  >
                    Забыть стиль контакта
                  </button>
                )}
              </div>
            </>
          )}
          {pixel.error && <small role="alert">{pixel.error}</small>}
          {pixel.isError && (
            <button onClick={() => pixel.refetch()}>
              Загрузить стиль заново
            </button>
          )}
          <small>Предпросмотр · локально</small>
          <div className="reply-preview">{preview}</div>
          {custom && !name && text.includes("{имя}") && (
            <small>Не удалось определить имя. Проверьте обращение.</small>
          )}
          {signature && (
            <label className="reply-check">
              <input
                type="checkbox"
                checked={signed}
                onChange={(e) => sign(e.target.checked)}
              />{" "}
              С подписью
            </label>
          )}
          <div className="reply-actions">
            <button
              className="primary"
              disabled={busy || !body.trim()}
              onClick={() => apply(draft ? appended : preview)}
            >
              {draft ? "Добавить в конец" : "Вставить в черновик"}
            </button>
            {draft && (
              <button
                disabled={busy || !body.trim()}
                onClick={() => apply(preview, true)}
              >
                Заменить черновик
              </button>
            )}
            {draft && signature && !hasSignature && (
              <button
                disabled={busy}
                onClick={() => apply(add(draft, signature))}
              >
                Добавить подпись
              </button>
            )}
          </div>
          <div className="reply-actions">
            <button
              disabled={busy || templates.length >= 20}
              onClick={() => {
                edit("new");
                notify("");
              }}
            >
              Новый шаблон
            </button>
            {custom && (
              <>
                <button
                  disabled={busy}
                  onClick={() => {
                    edit("edit");
                    notify("");
                  }}
                >
                  Изменить шаблон
                </button>
                <button
                  aria-label="Удалить шаблон"
                  disabled={busy}
                  onClick={() => {
                    if (confirm("Удалить шаблон? Черновики сохранятся."))
                      void save(
                        templates.filter((_, i) => i !== index),
                        signature,
                        "0",
                      );
                  }}
                >
                  <Trash2 />
                </button>
              </>
            )}
            <button
              disabled={busy}
              onClick={() => {
                edit("signature");
                notify("");
              }}
            >
              <PenLine /> Подпись ящика
            </button>
          </div>
        </>
      )}
      {status && <small role="status">{status}</small>}
    </section>
  );
}
