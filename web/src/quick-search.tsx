import { useEffect, useMemo, useRef, useState } from "react";
import {
  ContactRound,
  Mail,
  Paperclip,
  Search,
  X,
  type LucideIcon,
} from "lucide-react";
import { directory } from "./contacts";
import { useBodyHits } from "./mail-list";
import type { Message } from "./main";
import { groups } from "./sidebar";
import "./quick-search.css";

type Props = {
  account: string;
  mail: Message[];
  mailbox: string;
  loading: boolean;
  failed: boolean;
  close: () => void;
  open: (id: string, part?: number) => void;
  navigate: (name: string, address?: string) => void;
};

type Result = {
  title: string;
  detail: string;
  icon: LucideIcon;
  run: () => void;
};

const normalize = (text: string) => text.toLowerCase().replaceAll("ё", "е");
const commands = groups.flatMap(([, items]) =>
  items.map(([id, label, icon]) => ({ id, label, icon })),
);
const shortcuts = new Map([
  ["compose", "Новое письмо"],
  ["Сегодня", "Сводка дня"],
  ["Календарь", "Встречи и сроки"],
  ["Умный поиск", "Фильтры по датам, проектам и суммам"],
]);

export function QuickSearch({
  account,
  mail,
  mailbox,
  loading,
  failed,
  close,
  open,
  navigate,
}: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [text, setText] = useState("");
  const [cursor, setCursor] = useState(0);
  const messages = useMemo(
    () => mail.filter((m) => ["INBOX", "SENT", "ARCHIVE"].includes(m.folder)),
    [mail],
  );
  const people = useMemo(
    () => Array.from(directory(messages).values()),
    [messages],
  );
  const needle = normalize(text.trim());
  const hits = useBodyHits([account], needle, true);
  const results = useMemo(() => {
    const matches = (value: string) => normalize(value).includes(needle);
    const actions: Result[] = commands
      .filter(({ id, label }) =>
        needle
          ? matches(label) || (id === "Поручения" && matches(id))
          : shortcuts.has(id),
      )
      .map(({ id, label, icon }) => ({
        title: label,
        detail: shortcuts.get(id) ?? "Команда",
        icon,
        run: () => navigate(id),
      }));
    const contacts: Result[] = needle
      ? people
          .filter((p) => matches(p.name) || matches(p.address))
          .slice(0, 5)
          .map((p) => ({
            title: p.name || p.address,
            detail:
              p.name &&
              p.address.includes("@") &&
              normalize(p.name) !== normalize(p.address)
                ? p.address
                : "Контакт",
            icon: ContactRound,
            run: () => navigate("Контакты", p.address),
          }))
      : [];
    const files: Result[] = [];
    const letters: Result[] = [];
    const bodyHits: Result[] = [];
    for (const m of messages) {
      const title = m.subject || "Без темы";
      if (needle && files.length < 5) {
        for (const [part, name] of m.files.entries()) {
          if (matches(name))
            files.push({
              title: name,
              detail: title,
              icon: Paperclip,
              run: () => open(m.id, part),
            });
          if (files.length === 5) break;
        }
      }
      if (letters.length >= 8) {
        if (files.length === 5) break;
        continue;
      }
      const row = {
        title,
        detail: m.sender,
        icon: Mail,
        run: () => open(m.id),
      };
      if (
        !needle ||
        matches(m.subject) ||
        matches(m.sender) ||
        matches(m.recipients)
      ) {
        letters.push(row);
      } else if (
        bodyHits.length < 8 &&
        (hits.ids?.has(m.id) || matches(m.body ?? ""))
      )
        bodyHits.push(row);
      if (!needle && letters.length === 4) break;
    }
    return [
      ...actions,
      ...contacts,
      ...files,
      ...letters.concat(bodyHits).slice(0, 8),
    ];
  }, [messages, people, needle, open, navigate, hits.ids]);
  const active = Math.min(cursor, results.length - 1);
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  useEffect(() => {
    dialog.current
      ?.querySelector('[aria-selected="true"]')
      ?.scrollIntoView({ block: "nearest" });
  }, [active, needle]);
  function pick(item: Result) {
    dialog.current?.close();
    close();
    item.run();
  }
  return (
    <dialog
      className="quick"
      ref={dialog}
      aria-label="Быстрый поиск"
      onCancel={close}
      onClick={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <div>
        <div className="quick-field">
          <Search aria-hidden="true" />
          <input
            role="combobox"
            aria-label="Поиск по ящику"
            autoComplete="off"
            aria-controls="quick-list"
            aria-expanded="true"
            aria-autocomplete="list"
            aria-activedescendant={active >= 0 ? `quick-${active}` : undefined}
            placeholder="Письма, файлы, контакты, команды"
            maxLength={200}
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setCursor(0);
            }}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing || active < 0) return;
              if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                e.preventDefault();
                setCursor(
                  (active + (e.key === "ArrowDown" ? 1 : -1) + results.length) %
                    results.length,
                );
              } else if (e.key === "Enter") {
                e.preventDefault();
                pick(results[active]);
              }
            }}
          />
          <button aria-label="Закрыть быстрый поиск" onClick={close}>
            <X />
          </button>
        </div>
        <div
          className="quick-list"
          id="quick-list"
          role="listbox"
          aria-label="Результаты"
        >
          {results.map(({ title, detail, icon: Icon }, i) => (
            <div
              key={i}
              id={`quick-${i}`}
              role="option"
              aria-selected={active === i}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => pick(results[i])}
            >
              <Icon aria-hidden="true" />
              <span>
                <strong>{title}</strong>
                <small>{detail}</small>
              </span>
            </div>
          ))}
        </div>
        {hits.failed && <p role="alert">Поиск по тексту недоступен</p>}
        {(failed || loading || !results.length) && (
          <p role="status">
            {failed
              ? "Не удалось загрузить почту"
              : loading
                ? "Загружаю почту…"
                : hits.pending
                  ? "Ищу в тексте писем…"
                  : "Ничего не найдено. Попробуйте другое слово."}
          </p>
        )}
        <div className="quick-foot">
          <span>{mailbox}</span>
          <span>↑ ↓ выбор · Enter открыть · Esc закрыть</span>
        </div>
      </div>
    </dialog>
  );
}
