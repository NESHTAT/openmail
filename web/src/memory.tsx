import { useState } from "react";
import { Bookmark } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { api, fields, useAction } from "./client";

const kinds = {
  fact: "Факт",
  mine: "Моё обязательство",
  theirs: "Обязательство другого участника",
};
const states = { active: "В работе", done: "Выполнено", cancelled: "Отменено" };
type Entry = {
  id: string;
  message: string;
  subject: string;
  files: string[];
  quote: string;
  note: string;
  part: number | null;
  revision: number;
  due: string | null;
  kind: keyof typeof kinds;
  state: keyof typeof states;
};

function Editor({
  initial,
  suggestion,
  save,
}: {
  initial?: Entry;
  suggestion?: string;
  save: (data: object) => Promise<void>;
}) {
  const [kind, choose] = useState<string>(
    initial?.kind || (suggestion ? "mine" : "fact"),
  );
  const { busy, run } = useAction();
  return (
    <form
      onSubmit={(event) => {
        const data = fields(event);
        run(() => save({ ...data, due: data.due || null }));
      }}
    >
      <select
        aria-label="Тип записи"
        name="kind"
        value={kind}
        onChange={(e) => choose(e.target.value)}
      >
        {Object.entries(kinds).map(([v, label]) => (
          <option key={v} value={v}>
            {label}
          </option>
        ))}
      </select>
      <textarea
        aria-label="Запись в память"
        required
        name="note"
        maxLength={1000}
        defaultValue={initial?.note ?? suggestion}
        placeholder="Что нужно запомнить?"
      />
      {kind !== "fact" && (
        <>
          <label>
            Срок, если согласован
            <input name="due" type="date" defaultValue={initial?.due || ""} />
          </label>
          {initial && (
            <select
              aria-label="Статус"
              name="state"
              defaultValue={initial.state}
            >
              {Object.entries(states).map(([v, label]) => (
                <option key={v} value={v}>
                  {label}
                </option>
              ))}
            </select>
          )}
        </>
      )}
      <button className="primary" disabled={busy}>
        {initial ? "Сохранить изменения" : "Подтвердить и запомнить"}
      </button>
    </form>
  );
}

export function Remember({
  message,
  suggestion,
  source,
  part,
}: {
  message: string;
  suggestion?: boolean;
  source: string;
  part?: number;
}) {
  const [quote, set] = useState("");
  if (!source.trim()) return null;
  return (
    <div className="remember">
      {!quote ? (
        <button
          onClick={() => {
            const selection = window.getSelection()?.toString().trim() || "";
            set(
              (selection && source.includes(selection)
                ? selection
                : source.trim()
              ).slice(0, 1000),
            );
          }}
        >
          <Bookmark />
          {suggestion
            ? "Добавить обязательство"
            : `Запомнить из ${part === undefined ? "письма" : "вложения"}`}
        </button>
      ) : (
        <section className="note">
          <label>
            Дословная цитата из источника
            <textarea
              value={quote}
              maxLength={1000}
              rows={3}
              onChange={(e) => set(e.target.value)}
            />
          </label>
          {source.includes(quote.trim()) && quote.trim() ? (
            <Editor
              suggestion={suggestion ? source : undefined}
              save={async (data) => {
                await api("memory/confirm/" + message, {
                  ...data,
                  quote,
                  part,
                  confirmed: true,
                });
                set("");
              }}
            />
          ) : (
            <p>Выберите непрерывный фрагмент исходного текста.</p>
          )}
          <button onClick={() => set("")}>Отмена</button>
        </section>
      )}
    </div>
  );
}

export function useEntries(account: string) {
  return useQuery<Entry[]>({
    queryKey: ["memory", account],
    queryFn: () => api("memory/" + account),
    gcTime: 0,
  });
}

export function localDay(today = new Date()) {
  return new Date(today.getTime() - today.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 10);
}

export function Deadlines({
  account,
  open,
}: {
  account: string;
  open: (id: string, part?: number) => void;
}) {
  const { data = [], isPending, isError } = useEntries(account);
  const day = localDay();
  const due = data
    .filter((n) => n.state === "active" && n.due && n.due <= day)
    .sort((a, b) => a.due!.localeCompare(b.due!));
  return (
    <>
      <h3>Подтверждённые сроки</h3>
      {isError ? (
        <p>Не удалось загрузить сроки</p>
      ) : isPending ? (
        <p>Загружаем сроки…</p>
      ) : !due.length ? (
        <p>Нет просроченных обязательств и сроков на сегодня</p>
      ) : (
        due.map((n) => (
          <button
            key={n.id}
            onClick={() => open(n.message, n.part ?? undefined)}
          >
            <small>
              {n.due === day ? "Сегодня" : `Просрочено · ${n.due}`} ·{" "}
              {n.kind === "mine" ? "Моё" : "Жду от других"}
            </small>
            {n.note}
          </button>
        ))
      )}
    </>
  );
}

export function Memory({
  account,
  open,
  onChange,
}: {
  account: string;
  open: (id: string, part?: number) => void;
  onChange: () => void;
}) {
  const { data = [], isError } = useEntries(account);
  const [editing, edit] = useState("");
  const [query, search] = useState("");
  const { run, busy } = useAction();
  const local = localDay();
  const overdue = data.filter(
    (n) => n.due && n.due < local && n.state === "active",
  );
  return (
    <section className="memory">
      <h2>
        <Bookmark />
        Память · {data.length}
        {overdue.length > 0 && <b>Просрочено: {overdue.length}</b>}
      </h2>
      {isError ? (
        <p>Не удалось загрузить память</p>
      ) : !data.length ? (
        <p>
          Выделите фразу в письме или вложении и нажмите «Запомнить». Здесь
          появятся только подтверждённые вами записи.
        </p>
      ) : (
        <>
          <input
            value={query}
            onChange={(e) => search(e.target.value)}
            placeholder="Поиск по записям, цитатам и темам"
          />
          {data
            .filter((n) =>
              [n.note, n.quote, n.subject]
                .join(" ")
                .toLowerCase()
                .includes(query.toLowerCase()),
            )
            .map((n) => (
              <section className="entry" key={n.id + ":" + n.revision}>
                <small>
                  {kinds[n.kind]} {n.kind !== "fact" && "· " + states[n.state]}{" "}
                  {n.due && "· " + n.due}{" "}
                  {overdue.includes(n) && "· Просрочено"}
                </small>
                <h3>{n.note}</h3>
                <blockquote>{n.quote}</blockquote>
                <button onClick={() => open(n.message, n.part ?? undefined)}>
                  Источник: {n.part === null ? n.subject : n.files[n.part]}
                </button>
                {editing === n.id ? (
                  <>
                    <Editor
                      initial={n}
                      save={async (data) => {
                        await api("memory/edit/" + n.id, {
                          ...data,
                          revision: n.revision,
                        });
                        edit("");
                        onChange();
                      }}
                    />
                    <button onClick={() => edit("")}>Отмена</button>
                  </>
                ) : (
                  <>
                    <button onClick={() => edit(n.id)}>Изменить</button>
                    <button
                      disabled={busy}
                      onClick={() =>
                        run(async () => {
                          await api(
                            `memory/delete/${n.id}?revision=${n.revision}`,
                            {},
                          );
                          onChange();
                        })
                      }
                    >
                      Забыть
                    </button>
                  </>
                )}
              </section>
            ))}
        </>
      )}
    </section>
  );
}
