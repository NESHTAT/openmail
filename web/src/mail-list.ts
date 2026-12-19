import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "./client";
import type { Message } from "./main";

export async function listMail(
  box: string,
  signal: AbortSignal,
  preview?: (rows: Message[]) => void,
): Promise<Message[]> {
  const response = await fetch("/api/mail/" + box, {
    signal,
    headers: { Accept: "application/x-ndjson" },
  });
  if (!response.ok) throw Error("Не удалось загрузить список писем");
  if (!response.headers.get("content-type")?.includes("application/x-ndjson"))
    return response.json();
  const reader = response.body!.getReader();
  const decoder = new TextDecoder();
  const rows: Message[] = [];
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
        const batch: Message[] | null = JSON.parse(line);
        if (batch === null) return rows;
        if (!rows.length && batch.length >= 100) preview?.(batch);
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
