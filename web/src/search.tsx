import { Search } from "lucide-react";
import { useState } from "react";
import { fields } from "./client";
import { useProjects } from "./projects";

export function SmartSearch({
  account,
  review,
}: {
  account: string;
  review: (filters: Record<string, string | boolean>) => void;
}) {
  const projects = useProjects(account);
  const [range, setRange] = useState(false);
  const [minimum, setMinimum] = useState("");
  return (
    <section className="assistant projects">
      <h2>
        <Search /> Умный поиск
      </h2>
      <p>
        Пиксель проверит входящие, отправленные и архив этого ящика. Для поиска
        внутри вложения сначала прочитайте его в письме.
      </p>
      <form
        className="search-filters"
        onReset={() => {
          setRange(false);
          setMinimum("");
        }}
        onSubmit={(e) => {
          const data = fields(e);
          if (data.comparison === "range") data.comparison = "gte";
          if (data.start && data.end && data.start > data.end) {
            alert("Проверьте даты: начало периода позже окончания.");
            return;
          }
          const filters: Record<string, string | boolean> = Object.fromEntries(
            Object.entries(data)
              .map(([k, v]) => [k, v.trim()])
              .filter(([, v]) => v),
          );
          filters.latest = !!data.latest;
          review(filters);
        }}
      >
        <label>
          Слово или фраза
          <input name="text" maxLength={200} placeholder="Например, макеты" />
        </label>
        <label>
          Отправитель
          <input name="sender" maxLength={200} placeholder="Имя или адрес" />
        </label>
        <label>
          Что искать
          <select name="kind">
            <option value="all">Письма и вложения</option>
            <option value="invoice">Счета</option>
            <option value="contract">Договоры</option>
            <option value="mail">Только письма</option>
            <option value="file">Только вложения</option>
          </select>
        </label>
        <label>
          Проект
          <select name="project">
            <option value="">Весь ящик</option>
            {projects.data?.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        {projects.isError && <small role="alert">Проекты недоступны</small>}
        <label>
          Дата с<input type="date" name="start" />
        </label>
        <label>
          Дата по
          <input type="date" name="end" />
        </label>
        <label>
          Сравнение
          <select
            name="comparison"
            onChange={(e) => setRange(e.target.value === "range")}
          >
            <option value="gte">Не меньше</option>
            <option value="gt">Больше</option>
            <option value="lt">Меньше</option>
            <option value="lte">Не больше</option>
            <option value="eq">Ровно</option>
            <option value="range">От и до включительно</option>
          </select>
        </label>
        <div className="search-amount">
          <label htmlFor="search-amount">
            {range ? "Сумма от" : "Сумма и валюта"}
          </label>
          <div className="row">
            <input
              id="search-amount"
              type="number"
              step="0.01"
              min="0"
              name="amount"
              required={range}
              placeholder={range ? "0,00" : "Любая"}
              value={minimum}
              onChange={(e) => setMinimum(e.target.value)}
            />
            <select name="currency" aria-label="Валюта">
              <option>RUB</option>
              <option>USD</option>
              <option>EUR</option>
            </select>
          </div>
        </div>
        {range && (
          <label>
            Сумма до
            <input
              type="number"
              step="0.01"
              min={minimum || "0"}
              name="amount_max"
              required
              placeholder="0,00"
            />
          </label>
        )}
        <label className="latest">
          <input type="checkbox" name="latest" /> Только последнее совпадение
        </label>
        <div className="project-options">
          <button className="primary">Найти</button>
          <button type="reset">Сбросить</button>
        </div>
      </form>
    </section>
  );
}
