import { useMemo, useState } from "react";
import { ContactRound, FolderKanban, X } from "lucide-react";
import type { Message } from "./main";
import { Materials, search, useProjects } from "./projects";

type Person = { address: string; name: string; count: number; latest: Message };

export function directory(mail: Message[]) {
  const people = new Map<string, Person>();
  for (const m of mail) {
    for (const [address, name] of Object.entries(m.contacts ?? {})) {
      const person = people.get(address);
      if (person) {
        person.count++;
        if (!person.name) person.name = name;
      } else people.set(address, { address, name, count: 1, latest: m });
    }
  }
  return people;
}

export function Contacts({
  mail,
  account,
  selected,
  select,
  open,
  project,
  review,
  loading,
  failed,
}: {
  mail: Message[];
  account: string;
  selected: string[];
  select: (keys: string[]) => void;
  open: (id: string, part?: number) => void;
  project: (id: string) => void;
  review: (keys: string[]) => void;
  loading: boolean;
  failed: boolean;
}) {
  const [query, setQuery] = useState("");
  const [limit, more] = useState(30);
  const [adding, add] = useState(false);
  const projects = useProjects(account);
  const people = useMemo(() => directory(mail), [mail]);
  const chosen = selected.filter((key) => people.has(key));
  const rows = useMemo(
    () =>
      mail.filter((m) =>
        selected.some((key) => m.contacts && Object.hasOwn(m.contacts, key)),
      ),
    [mail, selected],
  );
  const links = useMemo(
    () => projects.data?.filter((p) => search(rows, p.terms).length),
    [rows, projects.data],
  );
  const needle = query.trim().toLowerCase();
  const options = Array.from(people.values()).filter(
    (p) =>
      !chosen.includes(p.address) &&
      (p.address.includes(needle) || p.name.toLowerCase().includes(needle)),
  );
  function change(keys: string[]) {
    select(keys);
    add(false);
    setQuery("");
    more(30);
  }
  if (loading) return <p>Загружаю контакты…</p>;
  if (failed) return <p role="alert">Не удалось загрузить переписку.</p>;
  return (
    <section className="assistant projects">
      <h2>
        <ContactRound /> Контакты <b>{people.size}</b>
      </h2>
      {!chosen.length || adding ? (
        <>
          <p>
            {adding
              ? "Выберите ещё один адрес для общей карточки."
              : "Отправители и получатели из этого ящика, начиная с последней переписки."}
          </p>
          <div className="project-options">
            <input
              type="search"
              aria-label="Поиск контактов"
              placeholder="Имя, адрес или домен"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                more(30);
              }}
            />
            {adding && <button onClick={() => change(chosen)}>Отмена</button>}
          </div>
          <div className="project-results">
            {options.slice(0, limit).map(({ address, name, count, latest }) => (
              <button
                key={address}
                onClick={() => change([...chosen, address])}
              >
                <strong>{name || address}</strong>
                <small>
                  {name && address.includes("@") ? address + " · " : ""}Писем:{" "}
                  {count} ·{" "}
                  {new Date(latest.received * 1000).toLocaleDateString("ru")}
                </small>
                <span>{latest.subject || "Без темы"}</span>
              </button>
            ))}
            {!options.length && <p>Нет подходящих контактов.</p>}
            {options.length > limit && (
              <button onClick={() => more(limit + 30)}>Показать ещё</button>
            )}
          </div>
        </>
      ) : (
        <>
          <div className="project-options">
            <button onClick={() => change([])}>Все контакты</button>
            {chosen.length < Math.min(20, people.size) && (
              <button onClick={() => add(true)}>Добавить к просмотру</button>
            )}
          </div>
          {chosen.map((key) => {
            const name = people.get(key)?.name;
            return (
              <div key={key} className="project-options">
                <strong>{name || key}</strong>
                {name && key.includes("@") && <small>{key}</small>}
                {chosen.length > 1 && (
                  <button
                    aria-label={"Убрать из просмотра: " + key}
                    onClick={() => change(chosen.filter((k) => k !== key))}
                  >
                    <X />
                  </button>
                )}
              </div>
            );
          })}
          {chosen.some((key) => !key.includes("@")) && (
            <small>
              Адрес не указан. Переписка однофамильцев с одинаковым именем может
              совпасть.
            </small>
          )}
          <div className="project-options">
            <button className="primary" onClick={() => review(chosen)}>
              Сводка Пикселя
            </button>
            {links?.map((p) => (
              <button key={p.id} onClick={() => project(p.id)}>
                <FolderKanban /> {p.name}
              </button>
            ))}
          </div>
          {projects.isError && (
            <p role="alert">Не удалось проверить связанные проекты.</p>
          )}
          <Materials
            key={JSON.stringify(chosen)}
            rows={rows}
            contacts={chosen}
            account={account}
            open={open}
            loading={loading}
            failed={failed}
          />
        </>
      )}
    </section>
  );
}
