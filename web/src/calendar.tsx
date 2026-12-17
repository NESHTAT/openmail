import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  CalendarPlus,
  CalendarRange,
  ChevronLeft,
  ChevronRight,
  Download,
} from "lucide-react";
import { api, fields, useAction } from "./client";
import { localDay, useEntries } from "./memory";

const kinds = { meeting: "Встреча", task: "Срок задачи", reply: "Жду ответа" };
type EventItem = {
  id: string;
  message: string;
  subject: string;
  title: string;
  kind: keyof typeof kinds;
  day: string;
  clock: string | null;
  minutes: number;
  revision: number;
  state: "active" | "done";
};
type View = { account: string; open: (id: string, part?: number) => void };
const calendarPath = (account: string) => "calendar/" + account;
function useEvents(account: string) {
  return useQuery<EventItem[]>({
    queryKey: ["calendar", account],
    queryFn: () => api(calendarPath(account)),
    gcTime: 0,
  });
}
const formatted = (day: string) => day.split("-").reverse().join(".");
const endpoint = (event: EventItem, action: string) =>
  `calendar/${action}/${event.id}?revision=${event.revision}`;

function Editor({
  message,
  title,
  day,
  event,
  close,
}: {
  message: string;
  title: string;
  day: string;
  event?: EventItem;
  close: (day?: string) => void;
}) {
  const [clock, time] = useState(event?.clock ?? "");
  const { run, busy } = useAction();
  return (
    <form
      className="event-editor note"
      onSubmit={(e) => {
        const data = fields(e);
        run(async () => {
          await api(
            event ? endpoint(event, "edit") : "calendar/add/" + message,
            {
              ...data,
              clock: clock || null,
              minutes: Number(data.minutes || 30),
              state: event?.state ?? "active",
            },
          );
          close(data.day);
        });
      }}
    >
      <label>
        Событие
        <select name="kind" defaultValue={event?.kind ?? "meeting"}>
          {Object.entries(kinds).map(([v, label]) => (
            <option key={v} value={v}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <label>
        Название события
        <input
          required
          name="title"
          maxLength={200}
          defaultValue={title.slice(0, 200)}
        />
      </label>
      <label>
        Дата события
        <input
          type="date"
          name="day"
          required
          min="1900-01-01"
          max="9999-12-31"
          defaultValue={day}
        />
      </label>
      <label>
        Время (местное)
        <input
          type="time"
          value={clock}
          onChange={(e) => time(e.target.value)}
        />
      </label>
      {clock ? (
        <label>
          Длительность, мин
          <input
            name="minutes"
            type="number"
            min={1}
            max={1440}
            required
            defaultValue={event?.minutes ?? 30}
          />
        </label>
      ) : (
        <small>Без времени — на весь день.</small>
      )}
      <small>Проверьте дату и время. Приглашения не отправляются.</small>
      <div className="project-options">
        <button className="primary" disabled={busy}>
          {event ? "Сохранить событие" : "Добавить событие"}
        </button>
        <button type="button" disabled={busy} onClick={() => close()}>
          Отмена
        </button>
      </div>
    </form>
  );
}

export function AddEvent({
  message,
  subject,
  body,
}: {
  message: string;
  subject: string;
  body: string;
}) {
  const [editing, edit] = useState(false);
  const [saved, show] = useState("");
  const date = (subject + "\n" + body).match(
    /\b(\d\d)\.(\d\d)\.((?:19|20)\d\d)\b/,
  );
  const day = date ? `${date[3]}-${date[2]}-${date[1]}` : "";
  return (
    <div className="remember">
      {editing ? (
        <Editor
          message={message}
          title={subject}
          day={day}
          close={(value) => {
            edit(false);
            show(value || "");
          }}
        />
      ) : (
        <button onClick={() => edit(true)}>
          <CalendarPlus /> В календарь
        </button>
      )}
      {!editing && saved && (
        <small role="status">Добавлено в календарь · {formatted(saved)}</small>
      )}
    </div>
  );
}

export function TodayEvents({ account, open }: View) {
  const { data = [], isError } = useEvents(account);
  const today = localDay();
  const rows = data.filter((e) => e.state === "active" && e.day <= today);
  if (isError) return <p>Не удалось загрузить календарь</p>;
  if (!rows.length) return null;
  return (
    <>
      <h3>Календарь · сегодня и ранее</h3>
      {rows.map((e) => (
        <button key={e.id} onClick={() => open(e.message)}>
          <small>
            {formatted(e.day)} {e.clock} · {kinds[e.kind]}
          </small>
          {e.title}
        </button>
      ))}
    </>
  );
}

function EventCard({
  item,
  open,
  move,
}: {
  item: EventItem;
  open: View["open"];
  move: (day: string) => void;
}) {
  const { run, busy } = useAction();
  const [editing, edit] = useState<EventItem>();
  const { id, revision, message, subject, ...data } = item;
  if (editing)
    return (
      <Editor
        event={editing}
        message={message}
        day={editing.day}
        title={editing.title}
        close={(day) => {
          edit(undefined);
          if (day) move(day);
        }}
      />
    );
  const done = item.state === "done";
  return (
    <section className="event-card">
      <small>
        {formatted(item.day)} ·{" "}
        {item.clock ? `${item.clock} · ${item.minutes} мин` : "Весь день"} ·{" "}
        {kinds[item.kind]}
        {done ? " · Завершено" : ""}
      </small>
      <strong>{item.title}</strong>
      <button onClick={() => open(message)}>
        Письмо: {subject || "Без темы"}
      </button>
      <div className="project-options">
        <button disabled={busy} onClick={() => edit(item)}>
          Изменить
        </button>
        <button
          disabled={busy}
          onClick={() =>
            run(() =>
              api(endpoint(item, "edit"), {
                ...data,
                state: done ? "active" : "done",
              }),
            )
          }
        >
          {done ? "Вернуть" : "Завершить"}
        </button>
        <button
          disabled={busy}
          onClick={() => {
            if (confirm("Удалить событие из календаря? Письмо останется."))
              run(() => api(endpoint(item, "delete"), null));
          }}
        >
          Удалить
        </button>
      </div>
    </section>
  );
}

export function Calendar({ account, open }: View) {
  const today = localDay();
  const [month, change] = useState(today.slice(0, 7));
  const [selected, select] = useState("");
  const events = useEvents(account);
  const notes = useEntries(account);
  const first = new Date(month + "-01T12:00:00");
  function move(day: string) {
    change(day.slice(0, 7));
    select(day.length > 7 ? day : "");
  }
  function step(n: number) {
    const target = new Date(first);
    target.setMonth(first.getMonth() + n);
    move(localDay(target).slice(0, 7));
  }
  const last = new Date(first);
  last.setMonth(first.getMonth() + 1, 0);
  const count = last.getDate();
  const days = Array.from(
    { length: count },
    (_, i) => `${month}-${String(i + 1).padStart(2, "0")}`,
  );
  const all = [
    ...(events.data ?? []).map((event) => ({
      day: event.day,
      time: event.clock || "",
      id: event.id,
      active: event.state === "active",
      content: <EventCard item={event} open={open} move={move} />,
    })),
    ...(notes.data ?? [])
      .filter((n) => n.due && n.state === "active")
      .map((n) => ({
        day: n.due!,
        time: "",
        id: n.id,
        active: true,
        content: (
          <section className="event-card">
            <small>
              {formatted(n.due!)} ·{" "}
              {n.kind === "mine" ? "Моё обязательство" : "Обещали мне"}
              {n.due! < today ? " · Просрочено" : ""}
            </small>
            <strong>{n.note}</strong>
            <button onClick={() => open(n.message, n.part ?? undefined)}>
              Письмо: {n.subject || "Без темы"}
            </button>
          </section>
        ),
      })),
  ];
  const months = [...new Set(all.map((item) => item.day.slice(0, 7)))].sort();
  const items = all
    .filter((item) => item.day.startsWith(month))
    .sort((a, b) => (a.day + a.time).localeCompare(b.day + b.time));
  const visible = items.filter((item) => !selected || item.day === selected);
  return (
    <section className="assistant projects calendar">
      <h2>
        <CalendarRange /> Календарь
      </h2>
      <div className="project-options">
        <button
          aria-label="Предыдущий месяц"
          disabled={month === "0001-01"}
          onClick={() => step(-1)}
        >
          <ChevronLeft />
        </button>
        <strong>
          {first.toLocaleDateString("ru", { month: "long", year: "numeric" })}
        </strong>
        <button
          aria-label="Следующий месяц"
          disabled={month === "9999-12"}
          onClick={() => step(1)}
        >
          <ChevronRight />
        </button>
        <button onClick={() => move(today)}>К сегодняшнему дню</button>
        {!!months.length && (
          <select
            aria-label="Месяцы с записями"
            value={months.includes(month) ? month : ""}
            onChange={(e) => move(e.target.value)}
          >
            <option value="" disabled>
              Месяцы с записями
            </option>
            {months.map((value) => (
              <option key={value} value={value}>
                {new Date(value + "-01T12:00:00").toLocaleDateString("ru", {
                  month: "long",
                  year: "numeric",
                })}
              </option>
            ))}
          </select>
        )}
      </div>
      {events.isError || notes.isError ? (
        <p role="alert">Не удалось загрузить календарь.</p>
      ) : events.isPending || notes.isPending ? (
        <p>Загружаю календарь…</p>
      ) : (
        <>
          <div className="month-grid">
            {["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"].map((d) => (
              <small key={d}>{d}</small>
            ))}
            {Array.from({ length: (first.getDay() + 6) % 7 }, (_, i) => (
              <span key={i} />
            ))}
            {days.map((day, i) => {
              const amount = items.filter((item) => item.day === day).length;
              return (
                <button
                  key={day}
                  aria-label={`${formatted(day)}, записей: ${amount}`}
                  aria-current={day === today ? "date" : undefined}
                  aria-pressed={day === selected}
                  onClick={() => select(day === selected ? "" : day)}
                >
                  {i + 1}
                  {amount > 0 && <b>{amount}</b>}
                </button>
              );
            })}
          </div>
          <div className="project-options">
            {selected && <button onClick={() => select("")}>Весь месяц</button>}
            {items.some((item) => item.active) && (
              <a
                href={`/api/${calendarPath(account)}/export.ics?month=${month}`}
                download
              >
                <Download /> Активные за месяц · ICS
              </a>
            )}
          </div>
          <small>
            Сроки из памяти появятся автоматически. Чтобы добавить встречу,
            задачу или напоминание об ответе, откройте письмо и нажмите «В
            календарь».
          </small>
          {visible.length ? (
            visible.map((item) => <div key={item.id}>{item.content}</div>)
          ) : (
            <p>
              {selected
                ? "На этот день записей нет."
                : "В этом месяце записей нет."}
            </p>
          )}
        </>
      )}
    </section>
  );
}
