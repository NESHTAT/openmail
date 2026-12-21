import { useState } from "react";
import { Check, RotateCcw } from "lucide-react";

const choices = {
  accent: {
    blue: "Синий",
    violet: "Фиолетовый",
    green: "Зелёный",
    rose: "Розовый",
    amber: "Янтарный",
  },
  density: { compact: "Плотно", normal: "Обычно", relaxed: "Свободно" },
  reading: {
    small: "14",
    normal: "15",
    large: "17",
    bigger: "19",
    largest: "22",
  },
  snippets: { none: "Без текста", one: "1 строка", two: "2 строки" },
};
type Key = keyof typeof choices;
const defaults: Record<Key, string> = {
  accent: "blue",
  density: "normal",
  reading: "normal",
  snippets: "two",
};
const keys = Object.keys(defaults) as Key[];
const storage = "openmail.appearance";

function load() {
  const result = { ...defaults };
  try {
    const stored = JSON.parse(localStorage.getItem(storage) ?? "{}");
    for (const key of keys) {
      const value = stored?.[key];
      if (typeof value === "string" && Object.hasOwn(choices[key], value))
        result[key] = value;
    }
  } catch {
    // Ignore damaged preferences without touching the rest of the profile.
  }
  return result;
}

function apply(values: typeof defaults) {
  for (const key of keys) document.documentElement.dataset[key] = values[key];
}

export function initAppearance() {
  apply(load());
}

export function Appearance({ resetTheme }: { resetTheme: () => void }) {
  const [values, set] = useState(load);
  const [error, warn] = useState(false);
  function update(next: typeof defaults, reset = false) {
    set(next);
    apply(next);
    try {
      if (reset) {
        localStorage.removeItem(storage);
        resetTheme();
      } else localStorage.setItem(storage, JSON.stringify(next));
      warn(false);
    } catch {
      warn(true);
    }
  }
  function group(key: Key, title: string) {
    return (
      <div className="look-group" role="group" aria-label={title}>
        <strong>{title}</strong>
        <div>
          {Object.entries(choices[key]).map(([id, label]) => {
            const active = values[key] === id;
            return (
              <button
                key={id}
                type="button"
                aria-label={label}
                title={label}
                aria-pressed={active}
                onClick={() => update({ ...values, [key]: id })}
              >
                {key === "accent" ? (
                  <i data-accent={id}>{active && <Check aria-hidden />}</i>
                ) : (
                  label
                )}
              </button>
            );
          })}
        </div>
      </div>
    );
  }
  return (
    <section className="prefs-appearance" aria-label="Вид почты">
      <div className="look-controls">
        {group("accent", "Акцентный цвет")}
        {group("density", "Плотность списка")}
        {group("snippets", "Текст под темой")}
        {group("reading", "Размер текста письма, пиксели")}
      </div>
      <div className="look-example" aria-label="Пример оформления">
        <small>Пример оформления</small>
        <div className="look-row">
          <div className="sender">
            <b>Пиксель</b>
            <i />
            <small>09:41</small>
          </div>
          <strong>Планы на сегодня</strong>
          <span className="mail-snippet">
            Встреча в десять, а после обеда — обсуждение новых макетов.
          </span>
        </div>
        <div className="look-body">
          Доброе утро!
          <br />Я собрал важные письма и напоминания на сегодня.
        </div>
      </div>
      <div className="look-footer">
        <small>
          {error
            ? "Не удалось сохранить настройки на устройстве."
            : "Изменения сохраняются на этом устройстве."}
        </small>
        <button type="button" onClick={() => update(defaults, true)}>
          <RotateCcw />
          Сбросить оформление
        </button>
      </div>
    </section>
  );
}
