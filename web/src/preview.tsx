import { Eye, X, ZoomIn, ZoomOut } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api } from "./client";
import "./preview.css";

type Content = {
  image?: string;
  text?: string;
  rows?: string[][];
  truncated?: boolean;
  extracted?: boolean;
};

export function Preview({ name, path }: { name: string; path: string }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const request = useRef<AbortController | null>(null);
  const [data, set] = useState<Content>();
  const [error, warn] = useState("");
  const [zoom, scale] = useState(1);
  useEffect(() => () => request.current?.abort(), []);
  function clear() {
    request.current?.abort();
    set(undefined);
    warn("");
    scale(1);
  }
  async function load() {
    clear();
    const controller = new AbortController();
    request.current = controller;
    if (!dialog.current?.open) dialog.current?.showModal();
    try {
      const result = await api(path, {}, controller.signal);
      if (!controller.signal.aborted) set(result);
    } catch (e) {
      if (!controller.signal.aborted)
        warn(e instanceof Error ? e.message : "Не удалось загрузить файл.");
    }
  }
  return (
    <>
      <button aria-label={`Предпросмотр: ${name}`} onClick={load}>
        <Eye size={16} />
        Просмотр
      </button>
      {createPortal(
        <dialog
          className="file-preview"
          ref={dialog}
          onClose={clear}
          aria-label={`Предпросмотр: ${name}`}
        >
          <header>
            <strong dir="auto">{name}</strong>
            {data?.image && !error && (
              <>
                <button
                  aria-label="Уменьшить"
                  disabled={zoom === 1}
                  onClick={() => scale(zoom - 0.5)}
                >
                  <ZoomOut />
                </button>
                <small>{zoom * 100}%</small>
                <button
                  aria-label="Увеличить"
                  disabled={zoom === 4}
                  onClick={() => scale(zoom + 0.5)}
                >
                  <ZoomIn />
                </button>
              </>
            )}
            <button
              aria-label="Закрыть предпросмотр"
              onClick={() => dialog.current?.close()}
            >
              <X />
            </button>
          </header>
          <div className="preview-body" tabIndex={0}>
            {error ? (
              <div role="alert">
                {error}
                <button onClick={load}>Повторить</button>
              </div>
            ) : !data ? (
              <p role="status">Загружаю вложение…</p>
            ) : data.image ? (
              <img
                alt={name}
                src={data.image}
                style={{ width: `${zoom * 100}%` }}
                onError={() =>
                  warn("Изображение повреждено или не поддерживается.")
                }
              />
            ) : data.rows ? (
              <table>
                <tbody>
                  {data.rows.map((row, i) => (
                    <tr key={i}>
                      <th scope="row">{i + 1}</th>
                      {row.map((cell, j) => (
                        <td key={j} dir="auto">
                          {cell}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <pre dir="auto">{data.text}</pre>
            )}
          </div>
          <footer>
            {data?.extracted ? "Извлечённый текст · без оформления. " : ""}
            {data?.truncated ? "Показано только начало файла. " : ""}Без
            сохранения в OpenMail
          </footer>
        </dialog>,
        document.body,
      )}
    </>
  );
}
