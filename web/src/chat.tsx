import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowUp,
  Check,
  ChevronDown,
  ChevronRight,
  Mail,
  Paperclip,
  Plus,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import { api } from "./client";
import { Courier } from "./courier";
import "./chat.css";

type Source = {
  id: string;
  subject: string;
  text: string;
  part?: number;
  key?: string;
  label?: string;
  late?: boolean;
  draft?: string;
  reminder?: boolean;
  saved?: boolean;
};
export type Review = {
  question: string;
  scope:
    | { project: string }
    | { contacts: string[] }
    | { filters: Record<string, string | boolean> };
};
type Turn = {
  scope?: Review["scope"];
  question: string;
  reply: string;
  sources: Source[];
  model?: string;
  includedMail?: boolean;
  failed?: boolean;
  total?: number;
  offset?: number;
};
type Props = {
  review?: Review;
  reviewed: () => void;
  dictation: boolean;
  visible: boolean;
  close: () => void;
  account: string;
  ai: {
    model: string;
    base: string;
    connection: string;
    local?: boolean;
    chatConsent?: boolean;
  };
  mail: { id: string }[];
  current?: { id: string; subject: string };
  open: (id: string, part?: number) => void;
  reviewDraft: (id: string, text: string) => void;
};

function Consent({
  ai,
  subject,
  review = false,
  accept,
  cancel,
}: {
  ai: Props["ai"];
  subject?: string;
  review?: boolean;
  accept: (remember: boolean) => void;
  cancel: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className="pixel-consent"
      aria-labelledby="consent-title"
      onCancel={(event) => {
        event.stopPropagation();
        event.preventDefault();
        cancel();
      }}
      onClick={(event) => {
        event.stopPropagation();
        if (event.target === ref.current) cancel();
      }}
    >
      <div>
        <header>
          <Courier />
          <strong id="consent-title">
            {subject !== undefined ? "Передать письмо?" : "Разрешить отправку?"}
          </strong>
          <button type="button" aria-label="Отмена" onClick={cancel}>
            <X />
          </button>
        </header>
        <p>
          {review
            ? "Для черновика отправлю инструкцию без истории чата."
            : "Отправлю сообщение и до четырёх предыдущих обменов с моделью."}{" "}
          {subject === undefined
            ? "Письма и вложения не передаются."
            : `Также отправлю тему и до 12 000 символов письма «${subject || "Без темы"}».`}
        </p>
        <div className="pixel-destination">
          <Sparkles />
          <span>
            {ai.model}
            <small>{ai.base}</small>
          </span>
        </div>
        <footer>
          {subject === undefined && (
            <button type="button" onClick={() => accept(false)}>
              Один раз
            </button>
          )}
          <button
            type="button"
            className="primary"
            onClick={() => accept(subject === undefined)}
          >
            {subject === undefined ? "До конца чата" : "Отправить один раз"}
          </button>
        </footer>
      </div>
    </dialog>
  );
}

function ReviewDraft({
  source,
  ai,
  account,
  reviewDraft,
}: Pick<Props, "ai" | "account" | "reviewDraft"> & { source: Source }) {
  const [answer, setAnswer] = useState("");
  const [working, setWorking] = useState(false);
  const [error, setError] = useState(false);
  const [confirming, confirmDraft] = useState(false);
  async function generate() {
    confirmDraft(false);
    setWorking(true);
    setError(false);
    try {
      const result = await api("agent/" + account, {
        current: source.id,
        question: source.reminder
          ? "Это моё исходящее письмо. Составь от моего имени короткое вежливое напоминание получателю на русском языке. Уточни, когда ждать ответ. Не выдумывай сроки, факты или обещания. Верни только текст черновика."
          : "Составь короткий деловой ответ отправителю на русском языке. Учти конкретные просьбы из письма. Не выдумывай сроки, факты или обещания. Верни только текст черновика.",
        ai: {
          ...ai,
          consent: true,
          approvedMail: ai.local ? undefined : source.id,
          history: [],
        },
      });
      setAnswer(result.reply);
    } catch {
      setError(true);
    } finally {
      setWorking(false);
    }
  }
  return (
    <details>
      <summary>
        {source.saved
          ? "Сохранённый черновик"
          : source.reminder
            ? "Напомнить о письме"
            : "Вариант ответа"}
      </summary>
      {answer && <small>{ai.model}</small>}
      <p>{answer || source.draft}</p>
      {ai.base && (ai.local || ai.chatConsent !== false) && !source.saved && (
        <button
          disabled={working}
          onClick={() => (ai.local ? generate() : confirmDraft(true))}
        >
          <Sparkles />
          {working ? "Готовлю ответ…" : "Подготовить с AI"}
        </button>
      )}
      {confirming && (
        <Consent
          ai={ai}
          subject={source.subject || ""}
          review
          accept={generate}
          cancel={() => confirmDraft(false)}
        />
      )}
      {error && <p role="alert">Модель не ответила. Попробуйте ещё раз.</p>}
      <button
        disabled={working}
        onClick={() => reviewDraft(source.id, answer || source.draft!)}
      >
        Открыть в редакторе <ChevronRight />
      </button>
    </details>
  );
}

export function Chat({
  review,
  reviewed,
  dictation,
  visible,
  close,
  account,
  ai,
  mail,
  current,
  open,
  reviewDraft,
}: Props) {
  const panel = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const hasSources = turns.some((turn) => turn.sources.length > 0);
  const ids = useMemo(
    () => new Set(hasSources ? mail.map((message) => message.id) : []),
    [mail, hasSources],
  );
  const [draft, setDraft] = useState("");
  const [pending, wait] = useState("");
  const [replay, wave] = useState(0);
  const [waving, setWaving] = useState(false);
  useEffect(() => {
    if (!replay) return;
    setWaving(true);
    const timer = window.setTimeout(() => setWaving(false), 3200);
    return () => window.clearTimeout(timer);
  }, [replay]);
  const [attached, attach] = useState("");
  const needsConsent = !!ai.base && !ai.local && ai.chatConsent === false;
  const hasModel = Boolean(ai.base && ai.model && !needsConsent);
  const [useModel, selectModel] = useState(hasModel);
  const [trusted, trust] = useState(false);
  const [confirming, ask] = useState<{ mail?: string }>();
  const [menu, showMenu] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!visible) {
      showMenu(false);
      ask(undefined);
    }
  }, [visible]);
  const provider =
    ai.base === "https://api.groq.com/openai/v1" ? "Groq" : ai.model;
  const context = current && current.id === attached ? current : undefined;
  useEffect(() => {
    if (confirming && confirming.mail !== context?.id) ask(undefined);
  }, [confirming, context?.id]);
  const busy = !!pending;
  const suggestions = [
    "Сводка за сегодня",
    "Кто мне не ответил?",
    "Кому я не ответил?",
    "Письма без ответа дольше 3 дней",
    "Открытые поручения",
    "Разбор недели и черновики",
    "Договорённости за месяц",
    "Найди счета за последний месяц",
    "Вложения",
    "Что я обещал?",
  ];
  useEffect(() => {
    const dialog = panel.current!;
    const small = matchMedia("(max-width: 1199px)");
    function show() {
      dialog.close();
      if (!visible) return;
      if (small.matches) dialog.showModal();
      else dialog.show();
      if (dictation || !small.matches)
        input.current?.focus({ preventScroll: true });
    }
    show();
    small.addEventListener("change", show);
    return () => small.removeEventListener("change", show);
  }, [visible, dictation]);
  useEffect(() => {
    if (!visible) return;
    const esc = (event: KeyboardEvent) => {
      if (
        event.key === "Escape" &&
        !document.querySelector("dialog:modal") &&
        !document.querySelector(":popover-open")
      )
        close();
    };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [visible, close]);
  useEffect(() => {
    const el = log.current;
    if (!visible || !el) return;
    const last = el.lastElementChild as HTMLElement | null;
    if (last)
      el.scrollTo({
        top: last.offsetTop - 16,
        behavior: matchMedia("(prefers-reduced-motion: reduce)").matches
          ? "instant"
          : "smooth",
      });
  }, [visible, turns, pending]);
  useEffect(() => {
    if (!review || busy) return;
    reviewed();
    void send(review.question, false, 0, false, review.scope);
  }, [review, busy]);
  async function send(
    text: string,
    model = false,
    offset = 0,
    approved = false,
    scope?: Review["scope"],
  ) {
    const question = text.trim();
    if (!question || busy) return;
    const history = turns
      .filter((t) => t.model && !t.failed && !t.includedMail)
      .slice(-4)
      .map(({ question, reply }) => ({ question, reply }));
    if (
      model &&
      !ai.local &&
      !approved &&
      (context || (!ai.chatConsent && !trusted))
    ) {
      ask({ mail: context?.id });
      return;
    }
    const previous = turns
      .slice()
      .reverse()
      .find((t) => t.sources.length && t.sources.every((s) => ids.has(s.id)))
      ?.sources.map((s) => s.id);
    wait(question);
    if (model) attach("");
    if (!scope) setDraft("");
    input.current?.focus();
    try {
      const answer = await api("agent/" + account, {
        ...scope,
        question,
        timezone_minutes: -new Date().getTimezoneOffset(),
        offset,
        previous,
        current: model ? context?.id : current?.id,
        ai: model
          ? {
              ...ai,
              consent: true,
              approvedMail: approved && !ai.local ? context?.id : undefined,
              history,
            }
          : undefined,
      });
      setTurns((old) =>
        [
          ...old,
          {
            ...answer,
            scope,
            question,
            offset,
            model: model && !answer.localReport ? ai.model : undefined,
            includedMail: model && !!context,
          },
        ].slice(-50),
      );
    } catch (error) {
      setTurns((old) =>
        [
          ...old,
          {
            question,
            reply:
              error instanceof Error && !(error instanceof TypeError)
                ? error.message
                : "Не удалось получить ответ. Проверьте подключение и повторите вопрос.",
            sources: [],
            failed: true,
          },
        ].slice(-50),
      );
    } finally {
      wait("");
    }
  }
  return (
    <div className={"chat-dock" + (visible ? " shown" : "")}>
      <dialog
        id="pixel-chat"
        ref={panel}
        className="pixel-chat"
        aria-label="Чат с Пикселем"
        onCancel={(e) => {
          e.preventDefault();
          close();
        }}
        onClick={(e) => {
          if (
            e.target === panel.current &&
            e.clientX < panel.current.getBoundingClientRect().left
          )
            close();
        }}
      >
        <div className="chat-head">
          <button
            type="button"
            className="chat-avatar"
            aria-label="Помахать Пикселю"
            title="Помахать Пикселю"
            onClick={() => wave((n) => n + 1)}
          >
            <Courier key={replay} working={busy || waving} />
          </button>
          <span className="agent-title">
            Пиксель<small>{busy ? "Думаю…" : "Почтовый ассистент"}</small>
          </span>
          <button
            aria-label="Новый чат"
            title="Новый чат"
            disabled={busy}
            onClick={() => {
              setTurns([]);
              trust(false);
              setDraft("");
              attach("");
              input.current?.focus();
            }}
          >
            <Plus />
          </button>
          <button
            aria-label="Закрыть чат"
            title="Закрыть чат · Esc"
            onClick={close}
          >
            <X />
          </button>
        </div>
        <div className="chat-log" ref={log} role="log" aria-label="Переписка">
          <div className="chat-welcome">
            <strong>Привет! Я Пиксель.</strong>
            <p>
              Выберите вопрос или напишите свой. Нажмите на письмо в ответе,
              чтобы открыть его.
            </p>
            {!turns.length && !busy && (
              <div className="chat-prompts">
                {current && (
                  <button onClick={() => send("О чём это письмо?")}>
                    О чём это письмо?
                  </button>
                )}
                {suggestions.map((q) => (
                  <button key={q} onClick={() => send(q)}>
                    {q}
                  </button>
                ))}
              </div>
            )}
          </div>
          {turns.map((t, i) => (
            <div className="exchange" key={i + ":" + t.question}>
              <div className="chat-question">{t.question}</div>
              <div className="chat-label">
                <Courier />
                Пиксель
              </div>
              <div className="chat-answer">{t.reply}</div>
              {t.failed && (
                <button
                  onClick={() => {
                    setDraft(t.question);
                    input.current?.focus();
                  }}
                >
                  Вернуть вопрос
                </button>
              )}
              {t.sources
                .filter((s) => ids.has(s.id))
                .map((s) => (
                  <div
                    className={s.label ? "review-item" : undefined}
                    key={s.key || s.id + ":" + s.part}
                  >
                    {s.label && (
                      <strong className={s.late ? "late" : ""}>
                        {s.label}
                      </strong>
                    )}
                    <button
                      className="chat-source"
                      onClick={() => {
                        if (panel.current?.matches(":modal")) close();
                        open(s.id, s.part);
                      }}
                    >
                      <strong>
                        <Mail />
                        {s.subject || "Без темы"} <ChevronRight />
                      </strong>
                      <span>{s.text}</span>
                    </button>
                    {s.draft && (
                      <ReviewDraft
                        source={s}
                        account={account}
                        ai={ai}
                        reviewDraft={reviewDraft}
                      />
                    )}
                  </div>
                ))}
              {t.total !== undefined &&
                t.total > (t.offset || 0) + t.sources.length && (
                  <button
                    disabled={busy}
                    onClick={() =>
                      send(
                        t.question,
                        false,
                        (t.offset || 0) + t.sources.length,
                        false,
                        t.scope,
                      )
                    }
                  >
                    Показать ещё · осталось{" "}
                    {t.total - (t.offset || 0) - t.sources.length}
                  </button>
                )}
            </div>
          ))}
          {pending && (
            <div className="exchange">
              <div className="chat-question">{pending}</div>
              <div className="chat-wait" role="status">
                <Courier working />
                <span>Пиксель печатает</span>
                <span className="typing-dots" aria-hidden="true">
                  <i />
                  <i />
                  <i />
                </span>
              </div>
            </div>
          )}
        </div>
        {confirming && confirming.mail === context?.id && (
          <Consent
            ai={ai}
            subject={context ? context.subject || "" : undefined}
            cancel={() => ask(undefined)}
            accept={(remember) => {
              ask(undefined);
              if (remember) trust(true);
              send(draft, true, 0, true);
            }}
          />
        )}
        <form
          className="chat-compose"
          onSubmit={(e) => {
            e.preventDefault();
            send(draft, useModel);
          }}
        >
          {needsConsent && (
            <a className="consent-link" href="/app?setup=groq">
              Разрешить чат с {provider} в настройках
            </a>
          )}
          {current && (
            <button
              type="button"
              className="chat-context"
              title={current.subject}
              onClick={() => send("О чём это письмо?")}
              disabled={busy}
            >
              <Mail />
              <span>{current.subject || "Без темы"}</span>
              <ChevronRight />
            </button>
          )}
          <div className="chat-input">
            {dictation && !draft && (
              <small role="status">
                Нажмите микрофон на клавиатуре телефона и продиктуйте сообщение.
              </small>
            )}
            <textarea
              ref={input}
              rows={2}
              placeholder="Напишите Пикселю…"
              maxLength={2000}
              value={draft}
              aria-label="Сообщение Пикселю"
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  e.currentTarget.form?.requestSubmit();
                }
              }}
            />
            <div className="chat-actions">
              {hasModel ? (
                <div
                  className="mode-picker"
                  onBlur={(event) => {
                    if (!event.currentTarget.contains(event.relatedTarget))
                      showMenu(false);
                  }}
                  onKeyDown={(event) => {
                    if (menu && event.key === "Escape") {
                      event.preventDefault();
                      event.stopPropagation();
                      showMenu(false);
                      trigger.current?.focus();
                    }
                  }}
                >
                  <button
                    type="button"
                    ref={trigger}
                    aria-label="Режим ответа Пикселя"
                    aria-expanded={menu}
                    disabled={busy}
                    onClick={() => showMenu(!menu)}
                  >
                    {useModel ? <Sparkles /> : <Search />}
                    <span>{useModel ? provider : "Поиск по почте"}</span>
                    <ChevronDown />
                  </button>
                  {menu && (
                    <div
                      className="mode-options"
                      role="group"
                      aria-label="Режим ответа"
                    >
                      {[true, false].map((model) => (
                        <button
                          type="button"
                          key={String(model)}
                          aria-pressed={model === useModel}
                          onClick={() => {
                            selectModel(model);
                            attach("");
                            showMenu(false);
                            input.current?.focus();
                          }}
                        >
                          {model ? <Sparkles /> : <Search />}
                          <span>
                            {model ? provider : "Поиск по почте"}
                            <small>
                              {model
                                ? ai.model
                                : "Локально, без отправки данных"}
                            </small>
                          </span>
                          {model === useModel && <Check />}
                        </button>
                      ))}
                      {trusted && (
                        <button
                          type="button"
                          onClick={() => {
                            trust(false);
                            showMenu(false);
                            input.current?.focus();
                          }}
                        >
                          Спрашивать каждый раз
                        </button>
                      )}
                    </div>
                  )}
                </div>
              ) : (
                <small>Локально</small>
              )}
              {useModel && current && (
                <button
                  className="attach-mail"
                  type="button"
                  disabled={busy}
                  aria-pressed={!!context}
                  aria-label="Прикрепить открытое письмо"
                  title={
                    context ? "Убрать письмо" : "Прикрепить открытое письмо"
                  }
                  onClick={() => attach(context ? "" : current.id)}
                >
                  <Paperclip />
                  {context && <Check />}
                </button>
              )}
              <button
                type="submit"
                className="primary"
                aria-label="Спросить"
                title={
                  useModel
                    ? `Отправить в ${provider} · Enter`
                    : "Спросить локально · Enter"
                }
                disabled={busy || !draft.trim()}
              >
                <ArrowUp />
              </button>
            </div>
          </div>
          {context && (
            <small role="status">
              Прикреплено: {context.subject || "Без темы"}
            </small>
          )}
        </form>
      </dialog>
    </div>
  );
}
