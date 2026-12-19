import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, client } from "./client";
import type { Message } from "./main";

const cursors = new WeakMap<Message[], string>();

export function withDraft(rows: Message[], id: string, text: string) {
  const updated = rows.map((row) =>
    row.id === id ? { ...row, draft: text } : row,
  );
  const cursor = cursors.get(rows);
  if (cursor) cursors.set(updated, cursor);
  return updated;
}

export async function listMail(
  email: string,
  box: string,
  signal: AbortSignal,
  preview?: (rows: Message[]) => void,
): Promise<Message[]> {
  const previous = client.getQueryData<Message[]>(["mail", email, box]);
  const cursor = previous && cursors.get(previous);
  const response = await fetch("/api/mail/" + box, {
    signal,
    headers: {
      Accept: "application/x-ndjson",
      ...(cursor ? { "X-Mail-Cursor": cursor } : {}),
    },
  });
  if (response.status === 204 && previous && cursor) return previous;
  if (!response.ok) throw Error("Не удалось загрузить список писем");
  if (!response.headers.get("content-type")?.includes("application/x-ndjson"))
    return response.json();
  const reader = response.body!.getReader();
  const decoder = new TextDecoder();
  const rows: Message[] = [];
  let replace: Set<string> | undefined;
  let rest = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) throw Error("Список писем получен не полностью");
      const lines = (rest + decoder.decode(value, { stream: true })).split(
        "\n",
      );
      rest = lines.pop()!;
      for (const line of lines) {
        const batch: Message[] | null | { replace: string[] } =
          JSON.parse(line);
        if (batch === null) {
          if (replace && previous) {
            for (const row of rows) replace.add(row.id);
            for (const row of previous)
              if (!replace.has(row.id)) rows.push(row);
            rows.sort(
              (a, b) =>
                b.received - a.received ||
                (a.id < b.id ? -1 : a.id > b.id ? 1 : 0),
            );
          }
          const next = response.headers.get("X-Mail-Cursor");
          if (next) cursors.set(rows, next);
          return rows;
        }
        if (!Array.isArray(batch)) {
          if (!previous || !cursor || replace || rows.length)
            throw Error("Неверное обновление списка");
          replace = new Set(batch.replace);
          continue;
        }
        if (!replace && !rows.length && batch.length >= 100) preview?.(batch);
        rows.push(...batch);
      }
    }
  } finally {
    reader.releaseLock();
  }
}

export function useBodyHits(boxes: string[], text: string, quick = false) {
  const [term, change] = useState("");
  useEffect(() => {
    const timer = window.setTimeout(() => change(text), 180);
    return () => window.clearTimeout(timer);
  }, [text]);
  const enabled = !!text && text === term && boxes.length > 0;
  const result = useQuery({
    queryKey: ["body-matches", boxes, term, quick],
    queryFn: async ({ signal }) => {
      const ids: string[][] = await Promise.all(
        boxes.map((id) =>
          api("body-matches/" + id, { text: term, quick }, signal),
        ),
      );
      return new Set(ids.flat());
    },
    enabled,
    gcTime: 0,
    refetchInterval: false,
  });
  return {
    ids: enabled ? result.data : undefined,
    pending: !!text && boxes.length > 0 && (!enabled || result.isPending),
    failed: enabled && result.isError,
  };
}
