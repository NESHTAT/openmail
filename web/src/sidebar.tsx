import { useEffect, useRef, useState } from "react";
import { motion } from "motion/react";
import {
  Bookmark,
  Archive,
  Send,
  ShieldAlert,
  Trash2,
  Mails,
  CalendarDays,
  CalendarRange,
  CheckCheck,
  FilePenLine,
  FolderKanban,
  ContactRound,
  Search,
  ListFilter,
  Inbox,
  Mail,
  MailPlus,
  PenLine,
  Mic,
  MessageCircleReply,
  PanelLeftClose,
  Paperclip,
  Settings,
  Star,
  X,
} from "lucide-react";
import { Brand } from "./auth";
import { Courier } from "./courier";

const tabs = [
  [
    "Сегодня",
    "M7 1h2v1h2v2h2v2h2v9H9V10H7v5H1V6h2V4h2V2h2zM7 4v1H5v2H3v6h2V8h6v5h2V7h-2V5H9V4z",
  ],
  [
    "Все",
    "M0 2h16v12H0zM2 4v1h2v1h2v1h4V6h2V5h2V4zM2 7v5h12V7h-2v1h-2v1H6V8H4V7z",
  ],
  ["chat", ""],
  [
    "Поручения",
    "M1 2h2v1h1V2h1V1h2v2H6v1H5v1H3V4H2V3H1zM8 2h7v2H8zM1 7h2v1h1V7h1V6h2v2H6v1H5v1H3V9H2V8H1zM8 7h7v2H8zM2 12h3v2H2zM8 12h7v2H8z",
  ],
  [
    "more",
    "M1 1h6v6H1zM9 1h6v6H9zM1 9h6v6H1zM9 9h6v6H9zM3 3h2v2H3zM11 3h2v2h-2zM3 11h2v2H3zM11 11h2v2h-2z",
  ],
];

export const groups = [
  [
    "Почта",
    [
      ["compose", "Написать", PenLine],
      ["Все", "Входящие", Inbox],
      ["Общая лента", "Общая лента", Mails],
      ["Новые", "Непрочитанные", Mail],
      ["Важные", "Важные", Star],
      ["Ждут ответа", "Ждут ответа", MessageCircleReply],
      ["Черновики", "Черновики", FilePenLine],
      ["Исходящие", "Исходящие", Send],
      ["Вложения", "Вложения", Paperclip],
      ["Отправленные", "Отправленные", Send],
      ["Архив", "Архив", Archive],
      ["Спам", "Спам", ShieldAlert],
      ["Корзина", "Корзина", Trash2],
    ],
  ],
  [
    "Рабочее пространство",
    [
      ["Сегодня", "Сегодня", CalendarDays],
      ["Календарь", "Календарь", CalendarRange],
      ["Проекты", "Проекты", FolderKanban],
      ["Контакты", "Контакты", ContactRound],
      ["Умный поиск", "Умный поиск", Search],
      ["Сортировка", "Сортировка", ListFilter],
      ["Поручения", "Задачи", CheckCheck],
      ["Память", "Память", Bookmark],
    ],
  ],
  [
    "Аккаунт",
    [
      ["connect", "Добавить ящик", MailPlus],
      ["settings", "Настройки", Settings],
    ],
  ],
] as const;

export function sectionLabel(id: string) {
  for (const [, items] of groups) {
    const item = items.find(([key]) => key === id);
    if (item) return item[1];
  }
  return id;
}

type Props = {
  current: string;
  counts?: Record<string, number>;
  select: (key: string) => void;
  assistant: (voice: boolean) => void;
  working?: boolean;
};

export function Sidebar({
  current,
  counts,
  select,
  assistant,
  working,
}: Props) {
  const active = tabs.some(([id]) => id === current) ? current : "more";
  const [mini, shrink] = useState(
    () => localStorage.getItem("sidebar") === "mini",
  );
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const desktop = matchMedia("(min-width: 801px)");
    const close = () => dialog.current?.close();
    desktop.addEventListener("change", close);
    return () => desktop.removeEventListener("change", close);
  }, []);
  function links(mobile: boolean) {
    return groups.map(([title, items]) => (
      <div className="side-group" key={title}>
        {title === "Почта" ? (
          !mobile && <div className="sidebar-logo">{!mini && <Brand />}</div>
        ) : (
          <small>{title}</small>
        )}
        {items.map(([id, label, Icon]) => {
          if (mobile && tabs.some(([key]) => key === id)) return null;
          const active = id === current;
          const count = counts?.[id];
          return (
            <button
              key={id}
              type="button"
              aria-label={label}
              title={label}
              aria-current={active ? "page" : undefined}
              onClick={() => {
                dialog.current?.close();
                select(id);
              }}
            >
              {active && (
                <motion.i
                  layoutId={mobile ? "drawer-page" : "sidebar-page"}
                  transition={{ type: "spring", stiffness: 465, damping: 39 }}
                />
              )}
              <Icon />
              <span>{label}</span>
              {!!count && <b key={count}>{count}</b>}
            </button>
          );
        })}
      </div>
    ));
  }
  const action = mini ? "Развернуть меню" : "Свернуть меню";
  return (
    <>
      <nav
        className={"sidebar" + (mini ? " mini" : "")}
        aria-label="Боковая панель"
      >
        <button
          className="fold"
          aria-expanded={!mini}
          title={action}
          aria-label={action}
          onClick={() => {
            localStorage.setItem("sidebar", mini ? "full" : "mini");
            shrink(!mini);
          }}
        >
          {mini ? (
            <span className="mail-logo compact-logo" aria-hidden="true" />
          ) : (
            <PanelLeftClose />
          )}
        </button>
        {links(false)}
      </nav>
      <nav className="rail" aria-label="Разделы">
        <div className="pixel-tabs">
          {tabs.map(([id, path]) =>
            id === "chat" ? (
              <button
                key={id}
                className="pixel-ai"
                aria-label="Ассистент"
                aria-haspopup="dialog"
                onClick={() => assistant(false)}
              >
                <Courier working={working} />
              </button>
            ) : (
              <button
                key={id}
                aria-label={id === "more" ? "Открыть меню" : sectionLabel(id)}
                aria-haspopup={id === "more" ? "dialog" : undefined}
                aria-current={active === id ? "page" : undefined}
                onClick={() =>
                  id === "more" ? dialog.current?.showModal() : select(id)
                }
              >
                {active === id && (
                  <motion.i
                    layoutId="active-section"
                    transition={{ type: "spring", stiffness: 440, damping: 35 }}
                  />
                )}
                <svg viewBox="0 0 16 16" aria-hidden="true">
                  <path fillRule="evenodd" d={path} />
                </svg>
              </button>
            ),
          )}
        </div>
      </nav>
      <dialog
        ref={dialog}
        className="drawer"
        aria-label="Меню OpenMail"
        onClick={(e) => {
          if (e.target === e.currentTarget) dialog.current?.close();
        }}
      >
        <nav className="sidebar" aria-label="Разделы меню">
          <div className="drawer-top">
            <strong>Ещё</strong>
            <button
              aria-label="Закрыть меню"
              onClick={() => dialog.current?.close()}
            >
              <X />
            </button>
          </div>
          {counts && (
            <button
              className="voice-action"
              onClick={() => {
                dialog.current?.close();
                assistant(true);
              }}
            >
              <Mic />
              Диктовка Пикселю
            </button>
          )}
          {links(true)}
        </nav>
      </dialog>
    </>
  );
}
