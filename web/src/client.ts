import { QueryClient } from "@tanstack/react-query";
import { useState, FormEvent, useSyncExternalStore } from "react";

type DraftWriter = { flush: () => Promise<unknown>; dirty: () => boolean };
const writers = new Set<DraftWriter>();
export function registerDraftWriter(writer: DraftWriter) {
  writers.add(writer);
  return () => writers.delete(writer);
}

declare global {
  interface Window {
    openMailFlushDrafts: () => Promise<boolean>;
  }
}

// Native shells keep the engine alive until all editors acknowledge the last edit.
window.openMailFlushDrafts = async () => {
  await Promise.all([...writers].map((writer) => writer.flush()));
  return ![...writers].some((writer) => writer.dirty());
};

const loopback = ["localhost", "127.0.0.1", "[::1]"].includes(
  location.hostname,
);
function subscribeNetwork(change: () => void) {
  window.addEventListener("offline", change);
  window.addEventListener("online", change);
  return () => {
    window.removeEventListener("offline", change);
    window.removeEventListener("online", change);
  };
}
export function useOffline() {
  return useSyncExternalStore(subscribeNetwork, () => !navigator.onLine);
}

export const client = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
      refetchInterval: 10000,
      // The local engine remains reachable when the OS loses its network.
      networkMode: loopback ? "always" : "online",
      refetchOnReconnect: true,
    },
  },
});
export async function api(url: string, data?: unknown, signal?: AbortSignal) {
  const res = await fetch(
    "/api/" + url,
    data === undefined
      ? { signal }
      : {
          signal,
          method: "POST",
          headers: { "Content-Type": "application/json", "X-OpenMail": "1" },
          body: JSON.stringify(data),
        },
  );
  if (res.status === 401 && url === "me") return null;
  if (!res.ok)
    throw Error(
      (await res.json().catch(() => ({}))).detail || "Запрос не выполнен",
    );
  return res.json();
}
export function fields(e: FormEvent<HTMLFormElement>) {
  e.preventDefault();
  return Object.fromEntries(new FormData(e.currentTarget)) as Record<
    string,
    string
  >;
}
export function useAction() {
  const [busy, set] = useState(false);
  return {
    busy,
    run: async (fn: () => Promise<unknown>) => {
      set(true);
      try {
        await fn();
        await client.invalidateQueries();
      } catch (e) {
        alert(e instanceof Error ? e.message : "Ошибка соединения");
      } finally {
        set(false);
      }
    },
  };
}
