import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Bookmark,
  CheckCheck,
  FolderKanban,
  Mail,
  Paperclip,
  Plus,
} from "lucide-react";
import { api, fields, useAction } from "./client";
import { localDay, useEntries } from "./memory";
import type { Message } from "./main";

type Project = { id: string; name: string; terms: string[]; revision: number };
type Item = { message: Message; title: string; detail: string; part?: number };
const sections = {
  Письма: Mail,
  Вложения: Paperclip,
  Задачи: CheckCheck,
  Договорённости: Bookmark,
};

export function search(mail: Message[], project: Project) {
  return mail.filter((m) => {
    if (!["INBOX", "SENT", "ARCHIVE"].includes(m.folder)) return false;
    if (m.body === undefined) return m.project_ids?.includes(project.id);
    const text = [m.subject, m.sender, m.recipients, ...m.files, m.body]
      .join("\n")
      .toLowerCase();
    return project.terms.some((term) => text.includes(term));
  });
}

export function useProjects(account: string) {
  return useQuery<Project[]>({
    queryKey: ["projects", account],
    queryFn: () => api("projects/" + account),
    gcTime: 0,
  });
}

export function Projects({
  review,
  account,
  mail,
  selected,
  select,
  open,
  loading,
  failed,
}: {
  review: (id: string, name: string) => void;
  account: string;
  mail: Message[];
  selected: string;
  select: (id: string) => void;
  open: (id: string, part?: number) => void;
  loading: boolean;
  failed: boolean;
}) {
  const path = "projects/" + account;
  const { data: projects = [], isPending, isError } = useProjects(account);
  const { busy, run } = useAction();
  const [editing, edit] = useState<Project | "new" | null>(null);
  const current = projects.find((p) => p.id === selected) ?? projects[0];
  const source = editing === "new" ? null : editing;
  const rows = useMemo(
    () => (current ? search(mail, current) : []),
    [mail, current],
  );
  function display(id: string) {
    select(id);
    edit(null);
  }
  const revisionPath = (p: Project) => `${path}/${p.id}?revision=${p.revision}`;
  if (isPending) return <p>Загружаю проекты…</p>;
  if (isError) return <p role="alert">Не удалось загрузить проекты.</p>;
  return (
    <section className="assistant projects">
      <h2>
        <FolderKanban /> Проекты <b>{projects.length}</b>
      </h2>
      {!editing && projects.length > 0 && (
        <div className="project-options">
          {projects.map((p) => (
            <button
              key={p.id}
              aria-pressed={p.id === current.id}
              onClick={() => display(p.id)}
            >
              {p.name}
            </button>
          ))}
          <button onClick={() => edit("new")}>
            <Plus /> Новый проект
          </button>
        </div>
      )}
      {editing || !current ? (
        <form
          key={source?.id ?? "new"}
          onSubmit={(e) => {
            const data = fields(e);
            const terms = data.terms
              .split(/[,\n]/)
              .map((s) => s.trim())
              .filter(Boolean);
            if (
              !data.name.trim() ||
              !terms.length ||
              terms.length > 20 ||
              terms.some((t) => t.length < 2 || t.length > 120)
            ) {
              alert(
                "Укажите название и от 1 до 20 фраз длиной от 2 до 120 символов.",
              );
              return;
            }
            run(async () => {
              const id = await api(source ? revisionPath(source) : path, {
                name: data.name,
                terms,
              });
              display(source?.id ?? id);
            });
          }}
        >
          <p>
            Соберите переписку по проекту из этого ящика. Новые письма появятся
            здесь автоматически.
          </p>
          <label>
            Название проекта
            <input
              required
              name="name"
              maxLength={80}
              defaultValue={source?.name}
              placeholder="Например, Орбита"
            />
          </label>
          <label>
            Слова или адреса через запятую
            <textarea
              required
              name="terms"
              rows={3}
              maxLength={2420}
              defaultValue={source?.terms.join(", ")}
              placeholder="Орбита, partner@example.org"
            />
          </label>
          <small>
            Достаточно одного совпадения в теме, адресах, тексте или имени
            файла. Спам и корзину не учитываем.
          </small>
          <div className="project-options">
            <button className="primary" disabled={busy}>
              {source ? "Сохранить правила" : "Создать проект"}
            </button>
            {projects.length > 0 && (
              <button type="button" disabled={busy} onClick={() => edit(null)}>
                Отмена
              </button>
            )}
          </div>
        </form>
      ) : (
        <>
          <p>
            Совпадение по любой фразе:{" "}
            <strong>{current.terms.join(", ")}</strong>
          </p>
          <div className="project-options">
            <button
              className="primary"
              disabled={busy || loading || failed}
              onClick={() => review(current.id, current.name)}
            >
              Сводка Пикселя
            </button>
            <button disabled={busy} onClick={() => edit(current)}>
              Изменить правила
            </button>
            <button
              disabled={busy}
              onClick={() => {
                if (
                  confirm(
                    `Удалить проект «${current.name}»? Письма, задачи и записи памяти останутся.`,
                  )
                )
                  run(async () => {
                    await api(revisionPath(current) + "&delete=true", null);
                    display("");
                  });
              }}
            >
              Удалить проект
            </button>
          </div>
          <Materials
            key={current.id}
            account={account}
            rows={rows}
            open={open}
            loading={loading}
            failed={failed}
          />
        </>
      )}
    </section>
  );
}

export function Materials({
  account,
  rows,
  open,
  loading,
  failed,
  contacts,
}: {
  account: string;
  rows: Message[];
  open: (id: string, part?: number) => void;
  loading: boolean;
  failed: boolean;
  contacts?: string[];
}) {
  const memory = useEntries(account);
  const [tab, choose] = useState("Письма");
  const [limit, more] = useState(20);
  const byId = new Map(rows.map((m) => [m.id, m]));
  const letters = rows.map((message) => ({
    message,
    title: message.subject || "Без темы",
    detail:
      (message.folder === "SENT"
        ? "Кому: " + message.recipients
        : message.sender) +
      " · " +
      new Date(message.received * 1000).toLocaleDateString("ru"),
  }));
  const groups: Record<string, Item[]> = {
    Письма: letters,
    Вложения: rows.flatMap((message) =>
      message.files.map((title, part) => ({
        message,
        title,
        part,
        detail: message.subject,
      })),
    ),
    Задачи: rows
      .filter((m) => ["принято", "предложено"].includes(m.task))
      .map((message) => ({
        message,
        title: message.analysis.task,
        detail: message.task + " · " + message.subject,
      })),
    Договорённости: (memory.data ?? []).flatMap((n) => {
      const message = byId.get(n.message);
      if (!message || n.state !== "active") return [];
      const due = n.due
        ? (n.due < localDay() ? "Просрочено · " : "") + n.due + " · "
        : "";
      return [
        {
          message,
          title: n.note,
          detail:
            due +
            { mine: "Моё", theirs: "Жду от других", fact: "Факт" }[n.kind] +
            " · " +
            message.subject,
          part: n.part ?? undefined,
        },
      ];
    }),
  };
  if (contacts) {
    groups["Ждут ответа"] = letters.filter(
      ({ message: m }) => m.folder === "INBOX" && m.analysis.reply,
    );
    groups["Жду ответа"] = letters.filter(
      ({ message: m }) =>
        m.analysis.waiting &&
        (!m.pending_contacts ||
          m.pending_contacts.some((a) => contacts.includes(a))),
    );
  }
  return (
    <>
      <div
        className="project-options"
        role="group"
        aria-label={contacts ? "Материалы контактов" : "Материалы проекта"}
      >
        {Object.keys(groups).map((name) => {
          const Icon = sections[name as keyof typeof sections] ?? Mail;
          return (
            <button
              key={name}
              aria-pressed={tab === name}
              onClick={() => {
                choose(name);
                more(20);
              }}
            >
              <Icon /> {name} · {groups[name].length}
            </button>
          );
        })}
      </div>
      {failed || (tab === "Договорённости" && memory.isError) ? (
        <p role="alert">Не удалось загрузить материалы.</p>
      ) : loading || (tab === "Договорённости" && memory.isPending) ? (
        <p>Загружаю материалы…</p>
      ) : !groups[tab].length ? (
        <p>
          {rows.length
            ? "В этом разделе пока ничего нет."
            : "Писем по этим правилам пока нет. Попробуйте другую фразу."}
        </p>
      ) : (
        <div className="project-results">
          {groups[tab]
            .slice(0, limit)
            .map(({ message, title, detail, part }, i) => (
              <button
                key={message.id + ":" + i}
                onClick={() => open(message.id, part)}
              >
                <strong>{title}</strong>
                <small>{detail}</small>
              </button>
            ))}
          {groups[tab].length > limit && (
            <button onClick={() => more(limit + 20)}>Показать ещё</button>
          )}
        </div>
      )}
    </>
  );
}
