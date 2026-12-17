import { useId, useRef, type ReactNode } from "react";
import { Check, ChevronDown } from "lucide-react";

type Props = {
  value: string;
  options: string[];
  onChange: (value: string) => void;
  label?: string;
  disabled?: boolean;
  display?: (value: string) => string;
  triggerContent?: ReactNode;
  renderOption?: (value: string) => ReactNode;
  menuWidth?: number;
  menuTitle?: string;
  action?: { label: string; icon: ReactNode; run: () => void };
};

export function CategoryPicker({
  value,
  options,
  onChange,
  label = "Категория",
  disabled,
  display = (item) => item,
  triggerContent,
  renderOption,
  menuWidth = 230,
  menuTitle,
  action,
}: Props) {
  const id = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);

  function position() {
    const panel = menu.current!;
    const anchor = trigger.current!;
    panel.style.maxHeight = "none";
    const rect = anchor.getBoundingClientRect();
    if (label !== "Категория")
      panel.style.width = `${Math.min(innerWidth - 16, Math.max(menuWidth, rect.width))}px`;
    const below = window.innerHeight - rect.bottom;
    const up = below < panel.scrollHeight + 20 && rect.top > below;
    panel.style.maxHeight = `${Math.max(0, (up ? rect.top : below) - 16)}px`;
    panel.style.left = `${Math.max(8, Math.min(rect.right, innerWidth - 8) - panel.offsetWidth)}px`;
    panel.style.top = `${up ? rect.top - panel.offsetHeight - 6 : rect.bottom + 6}px`;
    const selected =
      panel.querySelector<HTMLButtonElement>('[aria-checked="true"]') ??
      panel.querySelector("button");
    selected?.focus({ preventScroll: true });
    selected?.scrollIntoView({ block: "nearest" });
  }

  return (
    <>
      <button
        ref={trigger}
        className="category-trigger"
        type="button"
        disabled={disabled}
        aria-label={`${label}: ${display(value)}`}
        aria-haspopup="menu"
        popoverTarget={id}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            menu.current?.showPopover();
          }
        }}
      >
        {triggerContent ?? <span>{display(value)}</span>}
        <ChevronDown />
      </button>
      <div
        id={id}
        ref={menu}
        className="category-menu"
        popover="auto"
        role="menu"
        aria-label={label}
        onToggle={(e) => {
          if (e.currentTarget.matches(":popover-open")) position();
        }}
        onBlur={(e) => {
          if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget))
            e.currentTarget.hidePopover();
        }}
        onKeyDown={(e) => {
          const items = Array.from(e.currentTarget.querySelectorAll("button"));
          const index = items.indexOf(
            document.activeElement as HTMLButtonElement,
          );
          const next: Record<string, number> = {
            ArrowDown: (index + 1) % items.length,
            ArrowUp: (index + items.length - 1) % items.length,
            Home: 0,
            End: items.length - 1,
          };
          if (Object.hasOwn(next, e.key)) {
            e.preventDefault();
            items[next[e.key]].focus();
          }
        }}
      >
        {menuTitle && <small>{menuTitle}</small>}
        {options.map((option) => (
          <button
            type="button"
            key={option}
            tabIndex={-1}
            role="menuitemradio"
            aria-checked={option === value}
            onClick={() => {
              menu.current?.hidePopover();
              trigger.current?.focus({ preventScroll: true });
              if (option !== value) onChange(option);
            }}
          >
            {renderOption ? renderOption(option) : display(option)}
            {option === value && <Check />}
          </button>
        ))}
        {action && (
          <button
            type="button"
            role="menuitem"
            tabIndex={-1}
            onClick={() => {
              menu.current?.hidePopover();
              trigger.current?.focus({ preventScroll: true });
              action.run();
            }}
          >
            {action.icon}
            {action.label}
          </button>
        )}
      </div>
    </>
  );
}
