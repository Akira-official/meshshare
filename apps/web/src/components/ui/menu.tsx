import { MoreVertical, type LucideIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { cn } from "@/lib/utils";

export interface MenuItem {
  label: string;
  icon: LucideIcon;
  onSelect: () => void;
  destructive?: boolean;
}

const WIDTH = 192;

/** A "more actions" button with a keyboard-friendly menu. */
export function Menu({ items, label }: { items: MenuItem[]; label: string }) {
  const [position, setPosition] = useState<{ top: number; left: number } | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);

  const close = (refocus = true) => {
    setPosition(null);
    if (refocus) button.current?.focus();
  };

  const toggle = () => {
    if (position) return close();
    const box = button.current!.getBoundingClientRect();
    const height = items.length * 36 + 10;
    // Open upwards near the bottom of the window.
    const top = box.bottom + height > window.innerHeight ? box.top - height : box.bottom + 4;
    setPosition({ top: Math.max(8, top), left: Math.max(8, box.right - WIDTH) });
  };

  useEffect(() => {
    if (!position) return;
    list.current?.querySelector("button")?.focus();
    const outside = (e: MouseEvent) => {
      const target = e.target as Node;
      if (!list.current?.contains(target) && !button.current?.contains(target)) setPosition(null);
    };
    const dismiss = () => setPosition(null);
    document.addEventListener("mousedown", outside);
    window.addEventListener("resize", dismiss);
    window.addEventListener("scroll", dismiss, true);
    return () => {
      document.removeEventListener("mousedown", outside);
      window.removeEventListener("resize", dismiss);
      window.removeEventListener("scroll", dismiss, true);
    };
  }, [position]);

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape" || e.key === "Tab") {
      e.preventDefault();
      return close();
    }
    const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const buttons = Array.from(list.current?.querySelectorAll("button") ?? []);
    const at = buttons.indexOf(document.activeElement as HTMLButtonElement);
    buttons[(at + step + buttons.length) % buttons.length]?.focus();
  };

  if (items.length === 0) return null;
  return (
    <>
      <button
        ref={button}
        onClick={toggle}
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={position !== null}
        className="rounded-lg p-2 text-muted-foreground hover:bg-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <MoreVertical className="h-4 w-4" />
      </button>
      {position &&
        createPortal(
          <div
            ref={list}
            role="menu"
            aria-label={label}
            onKeyDown={onKeyDown}
            style={{ ...position, width: WIDTH }}
            className="fixed z-50 rounded-xl border bg-popover p-1 shadow-xl"
          >
            {items.map((item) => (
              <button
                key={item.label}
                role="menuitem"
                onClick={() => {
                  close();
                  item.onSelect();
                }}
                className={cn(
                  "flex h-9 w-full items-center gap-2.5 rounded-lg px-2.5 text-sm outline-none focus:bg-accent hover:bg-accent",
                  item.destructive && "text-destructive",
                )}
              >
                <item.icon className="h-4 w-4" />
                {item.label}
              </button>
            ))}
          </div>,
          document.body,
        )}
    </>
  );
}
