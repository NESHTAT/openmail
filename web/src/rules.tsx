import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, ListFilter, Plus, Trash2 } from "lucide-react";
import { api, client } from "./client";
import type { Message } from "./main";

const fields = {
  sender: "Отправитель",
  subject: "Тема",
  body: "Текст письма",
  files: "Название файла",
};
type Rule = {
  field: keyof typeof fields;
  phrase: string;
  category: string;
  enabled: boolean;
};
type Group = { revision: number; rules: Rule[] };
type Preview = {
  revision: number;
  counts: number[];
  samples: { index: number; subject: string; sender: string }[];
};

export function categoryOf(m: Message) {
  return m.category || m.rule_category || m.analysis.category;
}

export function Sorting({
  account,
  categories,
  mail,
  open,
  failed,
  loading,
}: {
  account: string;
  categories: string[];
  mail: Message[];
  open: (id: string) => void;
  failed: boolean;
  loading: boolean;
}) {
  const path = "rules/" + account;
  const queryKey = ["rules", account];
  const saved = useQuery<Group>({
    queryKey,
    queryFn: () => api(path),
    gcTime: 0,
  });
  const [draft, setDraft] = useState<Group>();
  const [sample, setPreview] = useState<Preview>();
  const [busy, wait] = useState(false);
  const [status, notify] = useState("");
  const [category, choose] = useState("");
  const [limit, more] = useState(20);
  const group = draft ?? saved.data;
  if (!group)
    return (
      <p>
        {saved.isError ? "Не удалось загрузить правила." : "Загружаю правила…"}
      </p>
    );
  const { revision, rules } = group;
  const conflict = draft && saved.data && revision !== saved.data.revision;
  const preview =
    !conflict && sample?.revision === revision ? sample : undefined;
  const messages = mail.filter((m) => ["INBOX", "ARCHIVE"].includes(m.folder));
  const results = messages.filter((m) => categoryOf(m) === category);

  function change(next: Rule[]) {
    setDraft({ revision, rules: next });
    setPreview(undefined);
    notify("");
  }
  function patch(index: number, values: Partial<Rule>) {
    change(rules.map((r, i) => (i === index ? { ...r, ...values } : r)));
  }
  function move(i: number, by: number) {
    const next = [...rules];
    [next[i], next[i + by]] = [next[i + by], next[i]];
    change(next);
  }
  async function submit(test: boolean) {
    if (rules.some((r) => r.phrase.trim().length < 2)) {
      notify("В каждом правиле нужна фраза от двух символов.");
      return;
    }
    wait(true);
    notify("");
    try {
      if (test) {
        const result = await api(path + "?preview=true", { rules, revision });
        setPreview({ ...result, revision });
      } else {
        const result = await api(path, { rules, revision });
        await client.cancelQueries({ queryKey });
        client.setQueryData<Group>(queryKey, (old) =>
          old && old.revision <= result.revision ? result : old,
        );
        setDraft(undefined);
        setPreview(undefined);
        await client.invalidateQueries({ queryKey: ["mail"] });
        notify("Правила сохранены.");
      }
    } catch (error) {
      notify(
        error instanceof Error
          ? error.message
          : "Не удалось сохранить правила.",
      );
    } finally {
      wait(false);
    }
  }
  return (
    <section className="assistant projects sorting">
      <h2>
        <ListFilter /> Сортировка <b>{rules.length} / 40</b>
      </h2>
      <p>
        Для входящих и архива действует первое включённое правило, где поле
        содержит фразу. Регистр не важен. Ручные категории и пометку
        «Подозрительное» правила не меняют.
      </p>
      <small>
        После сохранения категории обновятся у загруженных и новых писем. На
        почтовом сервере письма останутся на месте.
      </small>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void submit(false);
        }}
      >
        {rules.map((r, i) => (
          <fieldset className="sort-rule" key={i} disabled={busy}>
            <legend>Правило №{i + 1}</legend>
            <div className="rule-fields">
              <label>
                Где искать
                <select
                  value={r.field}
                  onChange={(e) =>
                    patch(i, { field: e.target.value as Rule["field"] })
                  }
                >
                  {Object.entries(fields).map(([v, label]) => (
                    <option key={v} value={v}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Содержит
                <input
                  required
                  minLength={2}
                  maxLength={120}
                  value={r.phrase}
                  placeholder="Например, договор"
                  onChange={(e) => patch(i, { phrase: e.target.value })}
                />
              </label>
              <label>
                Категория
                <select
                  value={r.category}
                  onChange={(e) => patch(i, { category: e.target.value })}
                >
                  {categories.map((c) => (
                    <option key={c}>{c}</option>
                  ))}
                </select>
              </label>
            </div>
            <div className="project-options">
              <button
                type="button"
                aria-pressed={r.enabled}
                onClick={() => patch(i, { enabled: !r.enabled })}
              >
                {r.enabled ? "Включено" : "Выключено"}
              </button>
              <button
                type="button"
                aria-label="Поднять правило"
                disabled={!i}
                onClick={() => move(i, -1)}
              >
                <ArrowUp />
              </button>
              <button
                type="button"
                aria-label="Опустить правило"
                disabled={i === rules.length - 1}
                onClick={() => move(i, 1)}
              >
                <ArrowDown />
              </button>
              <button
                type="button"
                aria-label="Удалить правило"
                onClick={() => change(rules.filter((_, index) => index !== i))}
              >
                <Trash2 />
              </button>
            </div>
            {preview && (
              <div className="rule-samples">
                <strong>Совпадений: {preview.counts[i]}</strong>
                {preview.samples
                  .filter((s) => s.index === i)
                  .map((s, j) => (
                    <small key={j}>
                      {s.sender} · {s.subject || "Без темы"}
                    </small>
                  ))}
              </div>
            )}
          </fieldset>
        ))}
        <div className="project-options">
          <button
            type="button"
            disabled={busy || rules.length >= 40}
            onClick={() =>
              change([
                ...rules,
                {
                  field: "subject",
                  phrase: "",
                  category: "Работа",
                  enabled: true,
                },
              ])
            }
          >
            <Plus /> Добавить правило
          </button>
          {!!rules.length && (
            <button
              type="button"
              disabled={busy || !!conflict}
              onClick={() => submit(true)}
            >
              Проверить
            </button>
          )}
          {draft && (
            <>
              <button className="primary" disabled={busy || !!conflict}>
                Сохранить правила
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setDraft(undefined);
                  setPreview(undefined);
                  notify("");
                  void saved.refetch();
                }}
              >
                Отменить изменения
              </button>
            </>
          )}
        </div>
        {conflict ? (
          <p role="alert">
            Правила изменены в другой вкладке. Отмените свои изменения, чтобы
            загрузить новую версию.
          </p>
        ) : (
          status && <span role="status">{status}</span>
        )}
        {preview && (
          <small>
            Показано до трёх примеров на правило. Проверка не меняет категории.
          </small>
        )}
      </form>
      <h3>Письма по категориям</h3>
      {failed ? (
        <p role="alert">Не удалось загрузить письма.</p>
      ) : loading ? (
        <p>Загружаю письма…</p>
      ) : (
        <>
          <div className="project-options">
            {categories.map((c) => {
              const n = messages.filter((m) => categoryOf(m) === c).length;
              return n ? (
                <button
                  key={c}
                  aria-pressed={category === c}
                  onClick={() => {
                    choose(category === c ? "" : c);
                    more(20);
                  }}
                >
                  {c} · {n}
                </button>
              ) : null;
            })}
          </div>
          <div className="project-results">
            {results.slice(0, limit).map((m) => (
              <button key={m.id} onClick={() => open(m.id)}>
                <strong>{m.subject || "Без темы"}</strong>
                <small>
                  {m.sender} ·{" "}
                  {m.category
                    ? "Вручную"
                    : m.rule_position
                      ? `Правило №${m.rule_position}`
                      : "Пиксель"}
                </small>
              </button>
            ))}
            {results.length > limit && (
              <button onClick={() => more(limit + 20)}>Показать ещё</button>
            )}
          </div>
        </>
      )}
    </section>
  );
}
