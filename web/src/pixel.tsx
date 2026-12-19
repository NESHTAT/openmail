import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, client } from "./client";
import type { Me } from "./main";

export const styles = [
  "Деловой",
  "Дружелюбный",
  "Кратко",
  "Официальный",
] as const;
export type Tone = (typeof styles)[number];
type Preferences = {
  revision: number;
  tone: Tone;
  by_name: boolean;
  contacts: { contact: string; tone: Tone }[];
};
const defaults = { tone: "Деловой" as Tone, by_name: true, contacts: [] };

export function usePixel(box: string) {
  const path = "pixel/" + box;
  const queryKey = ["pixel", box];
  const { data, isError, refetch } = useQuery<Preferences>({
    queryKey,
    queryFn: () => api(path),
    gcTime: 0,
    refetchInterval: false,
  });
  const [busy, wait] = useState(false);
  const [error, warn] = useState("");
  async function save(change: Partial<Omit<Preferences, "revision">>) {
    if (!data || busy) return;
    wait(true);
    warn("");
    try {
      const saved = await api(path, { ...data, ...change });
      await client.cancelQueries({ queryKey });
      client.setQueryData<Preferences>(queryKey, (old) =>
        old && old.revision > saved.revision ? old : saved,
      );
    } catch (e) {
      warn(e instanceof Error ? e.message : "Не удалось сохранить настройки.");
      void refetch();
    } finally {
      wait(false);
    }
  }
  function remember(contact: string, tone?: Tone) {
    const contacts =
      data?.contacts.filter((item) => item.contact !== contact) ?? [];
    if (tone) contacts.push({ contact, tone });
    return save({ contacts });
  }
  return { data, busy, error, isError, save, remember, refetch };
}

export function contactKey(contacts?: Record<string, string>) {
  const keys = Object.keys(contacts ?? {});
  return keys.length === 1 && keys[0].length <= 254 && !/[,;<>]/.test(keys[0])
    ? keys[0]
    : "";
}

export function preferred(data: Preferences | undefined, contact: string) {
  return (
    data?.contacts.find((item) => item.contact === contact)?.tone ??
    data?.tone ??
    defaults.tone
  );
}

function Profile({ box }: { box: string }) {
  const { data, busy, error, isError, save, remember, refetch } = usePixel(box);
  if (!data)
    return isError ? (
      <button onClick={() => refetch()}>Загрузить настройки заново</button>
    ) : (
      <p>Загружаю настройки…</p>
    );
  return (
    <div className="pref-panel pixel-profile">
      <div className="pref-row">
        <div>
          <strong>Стиль ящика</strong>
          <p>Для быстрых ответов и вопроса «Что ответить?» в локальном чате.</p>
        </div>
        <select
          aria-label="Стиль ящика"
          value={data.tone}
          disabled={busy}
          onChange={(e) => save({ tone: e.target.value as Tone })}
        >
          {styles.map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
      </div>
      <div className="pref-row">
        <div>
          <strong>Обращаться по имени</strong>
          <p>
            В приветствии, если известен один собеседник. В кратких ответах
            приветствия нет.
          </p>
        </div>
        <button
          disabled={busy}
          aria-label="Обращаться по имени"
          aria-pressed={data.by_name}
          onClick={() => save({ by_name: !data.by_name })}
        >
          {data.by_name ? "Включено" : "Выключено"}
        </button>
      </div>
      <div className="pref-row">
        <div>
          <strong>Стили контактов · {data.contacts.length}</strong>
          <p>
            В письме откройте «Шаблоны и подпись», выберите стиль и нажмите
            «Запомнить для контакта». Он будет важнее стиля ящика.
          </p>
        </div>
      </div>
      {data.contacts.map(({ contact, tone }) => (
        <div key={contact} className="pref-row">
          <div className={contact.includes("@") ? undefined : "demo-name"}>
            {contact}
          </div>
          <select
            disabled={busy}
            value={tone}
            aria-label={`Стиль для ${contact}`}
            onChange={(e) => remember(contact, e.target.value as Tone)}
          >
            {styles.map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
          <button
            disabled={busy}
            aria-label={`Забыть стиль: ${contact}`}
            onClick={() => remember(contact)}
          >
            Забыть
          </button>
        </div>
      ))}
      <div className="pref-row">
        <div>
          <p>
            Здесь хранятся только выбранные настройки. Шаблоны, подпись и записи
            из писем управляются отдельно.
          </p>
        </div>
        <button
          disabled={busy}
          onClick={() => {
            if (
              confirm(
                "Сбросить стиль ящика и удалить все стили контактов этого ящика?",
              )
            )
              void save(defaults);
          }}
        >
          Сбросить стили
        </button>
      </div>
      {error && (
        <div className="pref-row" role="alert">
          {error}
        </div>
      )}
    </div>
  );
}

export function PixelSettings({ accounts }: { accounts: Me["accounts"] }) {
  const [choice, choose] = useState("");
  const box = accounts.find((a) => a.id === choice) ?? accounts[0];
  if (!box) return null;
  return (
    <>
      <h2>Память Пикселя · ответы</h2>
      <label className="pixel-mailbox">
        Ящик для настройки
        <select value={box.id} onChange={(e) => choose(e.target.value)}>
          {accounts.map((a) => (
            <option value={a.id} key={a.id}>
              {a.login}
              {a.host ? ` · ${a.host}` : ""}
            </option>
          ))}
        </select>
      </label>
      <Profile key={box.id} box={box.id} />
    </>
  );
}
