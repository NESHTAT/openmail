import { useEffect, useRef, useState } from "react";
import type { Me } from "./main";
import { client } from "./client";

type Box = Me["accounts"][number];
const key = (box: Box) => `openmail:notify:${box.id}`;
const supported = window.isSecureContext && "Notification" in window;

function show(body: string) {
  const notice = new Notification("OpenMail", { body, tag: "openmail-inbox" });
  notice.onclick = () => {
    window.focus();
    notice.close();
  };
}

export function useMailNotifications(accounts: Box[]) {
  const previous = useRef(new Map<string, number>());
  useEffect(() => {
    // React Query pauses its normal polling in hidden tabs.
    const timer = window.setInterval(() => {
      if (
        document.hidden &&
        supported &&
        Notification.permission === "granted" &&
        accounts.some((box) => localStorage.getItem(key(box)) !== null)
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
  async function toggle(box: Box, enabled: boolean) {
    setError("");
    if (enabled) {
      localStorage.removeItem(key(box));
      refresh((n) => n + 1);
      return;
    }
    setBusy(true);
    try {
      if ((await Notification.requestPermission()) !== "granted") {
        setError("Разрешите уведомления в настройках браузера.");
        return;
      }
      show("Уведомления о новой почте включены");
      localStorage.setItem(key(box), String(box.arrival ?? 0));
    } catch {
      setError("Браузер не смог показать уведомление на этом устройстве.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <h2>Уведомления о новой почте</h2>
      <div className="pref-panel">
        <div className="pref-row">
          <p>
            Пока OpenMail открыт в этом браузере, после синхронизации появится
            уведомление без адреса, темы и текста письма.
          </p>
        </div>
        {!supported ? (
          <p>Нужен браузер с поддержкой уведомлений и HTTPS или localhost.</p>
        ) : (
          boxes.map((box) => {
            const enabled = localStorage.getItem(key(box)) !== null;
            return (
              <div className="pref-row" key={box.id}>
                <div>
                  <strong>{box.login}</strong>
                </div>
                <button
                  aria-pressed={enabled}
                  disabled={busy || (blocked && !enabled)}
                  aria-label={`Уведомления: ${box.login}`}
                  onClick={() => toggle(box, enabled)}
                >
                  {enabled ? "Выключить" : "Включить"}
                </button>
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
