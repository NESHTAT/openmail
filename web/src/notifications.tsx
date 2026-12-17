import { useEffect, useRef, useState } from "react";
import type { Me } from "./main";
import { client } from "./client";
import { localDay } from "./memory";

type Box = Me["accounts"][number];
const options = {
  mail: "Новая почта",
  morning: "Утренняя сводка",
  deadlines: "Сроки и просрочки",
};
type Kind = keyof typeof options;
const kinds = Object.keys(options) as Kind[];
const key = (box: Box, kind: Kind = "mail") =>
  `openmail:notify:${box.id}` + (kind === "mail" ? "" : `:${kind}`);
const supported = window.isSecureContext && "Notification" in window;

function show(body: string, tag = "openmail-inbox", open?: () => void) {
  const notice = new Notification("OpenMail", { body, tag });
  notice.onclick = () => {
    window.focus();
    open?.();
    notice.close();
  };
}

function daily(box: Box, open: () => void) {
  const now = new Date();
  const hour = now.getHours();
  if (hour < 9 || hour >= 21) return;
  const day = localDay(now);
  const ready = (kind: Kind) => {
    const stored = localStorage.getItem(key(box, kind));
    return stored !== null && stored !== day;
  };
  const morning = hour < 12 && ready("morning");
  const due =
    [box.next_due, box.next_event].some((date) => date && date <= day) &&
    ready("deadlines");
  if (!morning && !due) return;
  const text = morning
    ? due
      ? "Утренняя сводка готова. Есть сроки на сегодня или просрочки."
      : "Утренняя сводка готова. Откройте раздел «Сегодня»."
    : "Проверьте сроки на сегодня и просрочки в разделе «Сегодня».";
  show(text, `openmail-today-${box.id}`, open);
  if (morning) localStorage.setItem(key(box, "morning"), day);
  if (due) localStorage.setItem(key(box, "deadlines"), day);
}

export function useMailNotifications(
  accounts: Box[],
  updated: number,
  open: (id: string) => void,
) {
  const previous = useRef(new Map<string, number>());
  const current = useRef(accounts);
  useEffect(() => {
    current.current = accounts;
    return () => {
      current.current = [];
    };
  }, [accounts]);
  useEffect(() => {
    if (!supported || Notification.permission !== "granted") return;
    for (const box of accounts) {
      if (
        !box.host ||
        !kinds.some(
          (kind) =>
            kind !== "mail" && localStorage.getItem(key(box, kind)) !== null,
        )
      )
        continue;
      const active = () => current.current.some((item) => item.id === box.id);
      const send = () => {
        if (active())
          daily(box, () => {
            if (active()) open(box.id);
          });
      };
      // Recheck the day inside the lock when several tabs refresh together.
      if (navigator.locks) {
        void navigator.locks
          .request(`openmail-daily-${box.id}`, send)
          .catch(() => {});
      } else {
        try {
          send();
        } catch {
          /* Notification support may change at runtime. */
        }
      }
    }
  }, [accounts, updated]);
  useEffect(() => {
    // React Query pauses its normal polling in hidden tabs.
    const timer = window.setInterval(() => {
      if (
        document.hidden &&
        supported &&
        Notification.permission === "granted" &&
        accounts.some((box) =>
          kinds.some((kind) => localStorage.getItem(key(box, kind)) !== null),
        )
      ) {
        void client.refetchQueries(
          { queryKey: ["me"], exact: true },
          { cancelRefetch: false },
        );
      }
    }, 30000);
    return () => window.clearInterval(timer);
  }, [accounts]);
  useEffect(() => {
    const next = new Map<string, number>();
    let notify = false;
    for (const box of accounts) {
      if (!box.host || box.arrival == null) continue;
      const before = previous.current.get(box.id);
      next.set(box.id, box.arrival);
      if (before === undefined || box.arrival <= before || !box.unread)
        continue;
      // Only a sequence number is shared across tabs. No sender, subject or login.
      const seen = localStorage.getItem(key(box));
      if (seen === null || Number(seen) >= box.arrival) continue;
      localStorage.setItem(key(box), String(box.arrival));
      notify = true;
    }
    previous.current = next;
    if (notify && supported && Notification.permission === "granted") {
      try {
        show("Во входящих есть новая почта");
      } catch {
        // Some mobile browsers expose Notification but require a service worker.
      }
    }
  }, [accounts]);
}

export function MailNotifications({ accounts }: { accounts: Box[] }) {
  const boxes = accounts.filter((box) => box.host);
  const [error, setError] = useState("");
  const [, refresh] = useState(0);
  const [busy, setBusy] = useState(false);
  if (!boxes.length) return null;
  const blocked = supported && Notification.permission === "denied";
  async function toggle(box: Box, kind: Kind, enabled: boolean) {
    setError("");
    if (enabled) {
      if (
        kind !== "mail" &&
        localStorage.getItem(key(box, kind)) === localDay()
      )
        localStorage.setItem(key(box, kind) + ":last", localDay());
      localStorage.removeItem(key(box, kind));
      refresh((n) => n + 1);
      return;
    }
    setBusy(true);
    try {
      if ((await Notification.requestPermission()) !== "granted") {
        setError("Разрешите уведомления в настройках браузера.");
        return;
      }
      show(`Уведомления включены: ${options[kind].toLowerCase()}`);
      const initial =
        kind === "mail"
          ? String(box.arrival ?? 0)
          : localStorage.getItem(key(box, kind) + ":last") || "";
      localStorage.setItem(key(box, kind), initial);
    } catch {
      setError("Браузер не смог показать уведомление на этом устройстве.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <h2>Уведомления</h2>
      <div className="pref-panel">
        <div className="pref-row">
          <p>
            Пока OpenMail открыт, уведомления приходят без адреса, темы и текста
            писем. Сводка — с 9:00 до 12:00, напоминание об открытых сроках — с
            9:00 до 21:00 по местному времени. Каждое — один раз в день.
          </p>
        </div>
        {!supported ? (
          <p>Нужен браузер с поддержкой уведомлений и HTTPS или localhost.</p>
        ) : (
          boxes.map((box) => {
            return (
              <div className="pref-row alert-options" key={box.id}>
                <strong>{box.login}</strong>
                {kinds.map((kind) => {
                  const enabled = localStorage.getItem(key(box, kind)) !== null;
                  return (
                    <div key={kind}>
                      <span>{options[kind]}</span>
                      <button
                        aria-pressed={enabled}
                        disabled={busy || (blocked && !enabled)}
                        aria-label={`${options[kind]}: ${box.login}`}
                        onClick={() => toggle(box, kind, enabled)}
                      >
                        {enabled ? "Выключить" : "Включить"}
                      </button>
                    </div>
                  );
                })}
              </div>
            );
          })
        )}
        {(error || blocked) && (
          <p role="alert">{error || "Уведомления заблокированы в браузере."}</p>
        )}
      </div>
    </>
  );
}
