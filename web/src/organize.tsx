import { useState } from "react";
import { CheckSquare, FolderOpen, Pencil, Trash2, X } from "lucide-react";
import { api, useAction } from "./client";
import type { Message, Me } from "./main";
import "./organize.css";

type Mark = {
  id: string;
  revision: number;
  folder?: string | null;
  unread?: number | null;
};
type Box = Me["accounts"][number];
export function useSelection() {
  const [picked, set] = useState<Message[] | null>(null);
  function toggle(m: Message) {
    set((rows) =>
      !rows
        ? null
        : rows.some((r) => r.id === m.id)
          ? rows.filter((r) => r.id !== m.id)
          : rows.length < 500
            ? [...rows, m]
            : rows,
    );
  }
  return { picked, set, toggle };
}

export function Actions({
  box,
  rows,
  tab,
  navigate,
  selection,
  unified,
}: {
  box: Box;
  rows: Message[];
  tab: string;
  navigate: (key: string) => void;
  selection: ReturnType<typeof useSelection>;
  unified: boolean;
}) {
  const { picked, set } = selection;
  const { busy, run } = useAction();
  const [manage, show] = useState(false);
  const [undo, remember] = useState<Mark[]>([]);
  const [editing, edit] = useState("");
  const names = box.local_folders ?? {};
  const targets = (picked ?? []).filter((m) => rows.some((r) => r.id === m.id));
  const movable = targets.every((m) =>
    ["INBOX", "ARCHIVE"].includes(m.source_folder),
  );
  const locked = busy || !targets.length || targets.length !== picked?.length;
  function apply(change: Omit<Mark, "revision" | "id">) {
    if (locked) return;
    const items = targets.map((m) => ({
      id: m.id,
      revision: m.local_revision,
      ...change,
    }));
    run(async () => {
      await api("organize", { items });
      remember(
        targets.map((m) => ({
          id: m.id,
          revision: m.local_revision + 1,
          ...("folder" in change ? { folder: m.local_folder } : {}),
          ...("unread" in change ? { unread: m.local_unread } : {}),
        })),
      );
      set(null);
    });
  }
  function save(name: string | null, key: string) {
    run(async () => {
      await api("organize/folders/" + box.id, {
        name,
        ...(key ? { id: key, before: names[key] } : {}),
      });
      edit("");
      if (!name && key === tab) navigate("Все");
    });
  }
  return (
    <div className="organize">
      {picked ? (
        <>
          <div>
            <button
              disabled={busy}
              onClick={() => set(targets.length ? [] : rows.slice(0, 500))}
            >
              {targets.length
                ? `Снять выбор · ${targets.length}`
                : rows.length > 500
                  ? "Первые 500"
                  : "Выбрать все"}
            </button>
            <button disabled={busy} onClick={() => set(null)}>
              Готово
            </button>
          </div>
          <small>Только в OpenMail · по одному письму в строке</small>
          <div>
            <button disabled={locked} onClick={() => apply({ unread: 0 })}>
              Прочитано
            </button>
            <button disabled={locked} onClick={() => apply({ unread: 1 })}>
              Не прочитано
            </button>
          </div>
          <select
            aria-label="Действие с письмами"
            value=""
            disabled={locked}
            onChange={(e) => {
              const key = e.target.value;
              if (key === "flags") apply({ unread: null });
              else if (key) apply({ folder: key === "restore" ? null : key });
            }}
          >
            <option disabled value="">
              Переместить или восстановить…
            </option>
            {movable && (
              <>
                <option value="INBOX">Во входящие</option>
                <option value="ARCHIVE">В архив</option>
                {!unified &&
                  Object.entries(names).map(([id, name]) => (
                    <option key={id} value={id}>
                      В папку: {name}
                    </option>
                  ))}
              </>
            )}
            <option value="TRASH">В корзину OpenMail</option>
            <option value="restore">В исходную папку</option>
            <option value="flags">Как прочитано на сервере</option>
          </select>
        </>
      ) : (
        <>
          <div>
            <button
              disabled={busy || !rows.length}
              onClick={() => {
                show(false);
                set([]);
              }}
            >
              <CheckSquare />
              Выбрать
            </button>
            {!unified && (
              <button
                aria-expanded={manage}
                onClick={() => {
                  show(!manage);
                  edit("");
                }}
              >
                <FolderOpen />
                Мои папки
              </button>
            )}
          </div>
          {manage && !unified && (
            <section>
              <small>Папки этого ящика только в OpenMail</small>
              <form
                key={editing + names[editing]}
                onSubmit={(e) => {
                  e.preventDefault();
                  const form = e.currentTarget;
                  const field = form.elements.namedItem(
                    "name",
                  ) as HTMLInputElement;
                  if (field.value.trim()) {
                    save(field.value.trim(), editing);
                    field.value = "";
                  }
                }}
              >
                <input
                  aria-label="Имя папки"
                  placeholder="Имя папки"
                  name="name"
                  required
                  maxLength={48}
                  defaultValue={names[editing] ?? ""}
                />
                <button disabled={busy}>
                  {editing ? "Сохранить" : "Создать"}
                </button>
                {editing && (
                  <button
                    type="button"
                    aria-label="Отменить переименование"
                    onClick={() => edit("")}
                  >
                    <X />
                  </button>
                )}
              </form>
              {Object.entries(names).map(([key, name]) => (
                <div key={key}>
                  <button
                    onClick={() => {
                      navigate(key);
                      show(false);
                    }}
                  >
                    {name}
                  </button>
                  <button
                    disabled={busy}
                    aria-label={`Переименовать ${name}`}
                    onClick={() => edit(key)}
                  >
                    <Pencil />
                  </button>
                  <button
                    disabled={busy}
                    aria-label={`Удалить ${name}`}
                    onClick={() => {
                      if (
                        confirm(
                          `Удалить папку «${name}»? Письма вернутся в исходные папки.`,
                        )
                      )
                        save(null, key);
                    }}
                  >
                    <Trash2 />
                  </button>
                </div>
              ))}
            </section>
          )}
          {!!undo.length && (
            <div role="status">
              Изменено: {undo.length}
              <button
                disabled={busy}
                onClick={() =>
                  run(async () => {
                    await api("organize", { items: undo });
                    remember([]);
                  })
                }
              >
                Отменить
              </button>
              <button
                disabled={busy}
                aria-label="Скрыть действие"
                onClick={() => remember([])}
              >
                <X />
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
