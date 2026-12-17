import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { CategoryPicker as Picker } from "./category-picker";
import { useQuery } from "@tanstack/react-query";
import { CircleCheck, KeyRound, LockKeyhole, Trash2, X } from "lucide-react";
import { api, client, fields } from "./client";
import { Courier, Pixels } from "./courier";

type Connections = {
  active: string;
  server: { model: string; base: string } | null;
  catalog: Record<string, { base: string; models: string[]; local: boolean }>;
  items: {
    id: string;
    model: string;
    provider: string;
    chatConsent: boolean;
  }[];
};

export function ModelSettings({ email }: { email: string }) {
  const { data, isError, refetch } = useQuery<Connections>({
    queryKey: ["models", email],
    queryFn: () => api("models"),
    gcTime: 0,
  });
  const [provider, selectProvider] = useState("Groq");
  const [choice, selectModel] = useState("");
  const [busy, wait] = useState(false);
  const [error, fail] = useState("");
  const [notice, notify] = useState("");
  const [entered, setEntered] = useState(false);
  const [custom, setCustom] = useState("");
  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => notify(""), 4500);
    return () => window.clearTimeout(timer);
  }, [notice]);
  if (!data)
    return isError ? (
      <button onClick={() => refetch()}>Повторить загрузку моделей</button>
    ) : (
      <Pixels />
    );
  const catalog = data.catalog[provider];
  const model = choice || catalog.models[0] || "custom";
  const saved = data.items.find(
    (item) =>
      item.provider === provider &&
      item.model === (model === "custom" ? custom.trim() : model),
  );
  const options = [
    { id: "local", provider: "OpenMail", model: "Локальная обработка" },
    ...(data.server
      ? [
          {
            id: "server",
            provider: "Настройка сервера",
            model: data.server.model,
          },
        ]
      : []),
    ...data.items,
  ];
  const active = data.items.find((item) => item.id === data.active);
  async function change(path: string, payload: object, message: string) {
    if (busy) return;
    wait(true);
    fail("");
    notify("");
    try {
      await api("models" + path, payload);
      await Promise.all(
        ["models", "me"].map((name) =>
          client.invalidateQueries({ queryKey: [name] }),
        ),
      );
      notify(message);
    } catch (e) {
      fail(e instanceof Error ? e.message : "Не удалось сохранить модель");
    } finally {
      wait(false);
    }
  }
  return (
    <>
      <h2>Почтовый ассистент</h2>
      <div className="pref-panel model-list">
        <div className="pref-row">
          <Courier working={busy} />
          <strong>Пиксель</strong>
          <Picker
            label="Модель Пикселя"
            options={options.map((item) => item.id)}
            display={(id) => {
              const item = options.find((option) => option.id === id);
              return item
                ? `${item.provider} · ${item.model}`
                : "Выберите модель";
            }}
            value={data.active}
            disabled={busy}
            onChange={(id) =>
              change(`/${id}/activate`, {}, "Модель Пикселя изменена")
            }
          />
          {active && (
            <button
              className="danger"
              aria-label={`Удалить ${active.model}`}
              title="Удалить подключение"
              disabled={busy}
              onClick={() => {
                if (
                  confirm(
                    `Удалить подключение ${active.provider} · ${active.model}?`,
                  )
                )
                  change(`/${active.id}/delete`, {}, "Подключение удалено");
              }}
            >
              <Trash2 />
            </button>
          )}
        </div>
        {active &&
          data.catalog[active.provider] &&
          !data.catalog[active.provider].local && (
            <details className="model-access">
              <summary>
                {active.chatConsent
                  ? "Управление доступом"
                  : `Включить чат с ${active.provider}`}
              </summary>
              <p>
                {active.provider} получает сообщения и до четырёх предыдущих
                обменов. Для передачи письма нужно отдельное подтверждение.
              </p>
              <button
                disabled={busy}
                onClick={() =>
                  change(
                    `/${active.id}/consent`,
                    { consent: !active.chatConsent },
                    active.chatConsent
                      ? "Отправка сообщений отключена"
                      : `Отправка сообщений в ${active.provider} разрешена`,
                  )
                }
              >
                {active.chatConsent
                  ? "Отозвать разрешение"
                  : "Разрешить отправку сообщений"}
              </button>
            </details>
          )}
      </div>
      {notice &&
        createPortal(
          <div role="status" className="model-toast">
            <CircleCheck />
            <span>{notice}</span>
            <button aria-label="Скрыть уведомление" onClick={() => notify("")}>
              <X />
            </button>
          </div>,
          document.body,
        )}
      <h2>Подключить модель</h2>
      <div className="pref-panel">
        <form
          className="model-form"
          autoComplete="off"
          onSubmit={(event) => {
            const values = fields(event);
            const name = (model === "custom" ? values.custom : model).trim();
            if (!catalog.local) {
              if (!entered) {
                setEntered(true);
                return;
              }
              event.currentTarget.querySelector<HTMLInputElement>(
                "[name=key]",
              )!.value = "";
              setEntered(false);
            }
            change(
              "",
              {
                provider,
                model: name,
                ...(catalog.local
                  ? {}
                  : {
                      key: values.key.trim(),
                      consent: true,
                    }),
              },
              catalog.local
                ? `${provider} · ${name} подключена`
                : `${provider} подключён. Отправка сообщений разрешена.`,
            );
          }}
        >
          <div className="model-fields">
            <div className="picker-field">
              Провайдер
              <Picker
                label="Провайдер"
                options={Object.keys(data.catalog)}
                value={provider}
                disabled={busy}
                onChange={(next) => {
                  selectProvider(next);
                  setEntered(false);
                  setCustom("");
                  selectModel("");
                  fail("");
                  notify("");
                }}
              />
            </div>
            {!catalog.local && (
              <div className="picker-field">
                Модель
                <Picker
                  label="Модель"
                  options={[...catalog.models, "custom"]}
                  display={(name) =>
                    name === "custom" ? "Другая модель…" : name
                  }
                  value={model}
                  disabled={busy}
                  onChange={(next) => {
                    selectModel(next);
                    setCustom("");
                    fail("");
                    notify("");
                  }}
                />
              </div>
            )}
            {catalog.local && (
              <label key={provider}>
                ID установленной модели
                <input
                  required
                  name="custom"
                  maxLength={140}
                  disabled={busy}
                  placeholder={
                    provider === "Ollama"
                      ? "Например, qwen3:8b"
                      : "ID из локального сервера"
                  }
                />
              </label>
            )}
          </div>
          {!catalog.local && model === "custom" && (
            <label key={provider}>
              ID модели
              <input
                required
                name="custom"
                maxLength={140}
                disabled={busy}
                placeholder="Идентификатор из каталога провайдера"
                onChange={(event) => setCustom(event.target.value)}
              />
            </label>
          )}
          {catalog.local ? (
            <p>
              {provider} · {catalog.base}
            </p>
          ) : (
            <>
              <label>
                Ключ API · {provider}
                <input
                  key={provider}
                  name="key"
                  onChange={(event) => setEntered(!!event.target.value.trim())}
                  type="password"
                  autoComplete="new-password"
                  spellCheck={false}
                  minLength={8}
                  maxLength={1024}
                  required
                  disabled={busy}
                  placeholder={
                    saved ? "Новый ключ для замены" : "Вставьте ключ API"
                  }
                />
              </label>
              {provider === "Groq" && (
                <a
                  href="https://console.groq.com/keys"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  Получить ключ Groq ↗
                </a>
              )}
              {entered && (
                <div className="model-info" role="note">
                  <LockKeyhole />
                  <p>
                    При подключении вы разрешаете отправлять в <b>{provider}</b>{" "}
                    сообщения и до четырёх предыдущих обменов. Письма — только с
                    отдельного подтверждения. Проверка ключа — один запрос без
                    писем, возможна плата.
                  </p>
                </div>
              )}
            </>
          )}
          {error && <p role="alert">{error}</p>}
          <button className="primary" disabled={busy}>
            {busy ? <Pixels /> : <KeyRound />}
            {busy
              ? "Проверяю…"
              : entered && !catalog.local
                ? saved
                  ? "Разрешить и заменить ключ"
                  : "Разрешить и подключить"
                : "Проверить и подключить"}
          </button>
        </form>
      </div>
    </>
  );
}
