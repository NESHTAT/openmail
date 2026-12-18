import { QueryClient } from "@tanstack/react-query";
import { useState, FormEvent } from "react";

export const client = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchInterval: 10000 } },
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
