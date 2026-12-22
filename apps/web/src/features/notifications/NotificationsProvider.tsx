import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, Bell, CheckCircle2, Info, X } from "lucide-react";
import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import { refreshSession } from "@/lib/http";
import { useStore } from "@/lib/store";
import { dismissToast, toast, toastStore, type Toast } from "@/lib/toast";
import { formatWhen, genId } from "@/lib/utils";

export interface LiveNotification {
  id: string;
  type: string;
  title: string;
  message: string;
  level: "info" | "warning" | "success" | string;
  timestamp: string;
}

interface NotificationsContext {
  items: LiveNotification[];
  unread: number;
  markAllRead: () => void;
  clear: () => void;
}

const Ctx = createContext<NotificationsContext | null>(null);

// eslint-disable-next-line react-refresh/only-export-components -- lives with its provider
export function useNotifications(): NotificationsContext {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useNotifications must be used within NotificationsProvider");
  return ctx;
}

const MAX_ITEMS = 50;

export function NotificationsProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [items, setItems] = useState<LiveNotification[]>([]);
  const [unread, setUnread] = useState(0);
  const toasts = useStore(toastStore);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | undefined;
    let closed = false;
    let delay = 2_000;

    const connect = () => {
      const proto = window.location.protocol === "https:" ? "wss" : "ws";
      socket = new WebSocket(`${proto}://${window.location.host}/ws`);

      socket.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data);
          const item: LiveNotification = { id: genId(), ...payload };
          setItems((prev) => [item, ...prev].slice(0, MAX_ITEMS));
          setUnread((n) => n + 1);
          // Uploads arrive by the hundred; those only go to the bell.
          if (item.type !== "file_uploaded") toast(item);

          // Keep relevant screens fresh when something happens live.
          if (item.type === "device_pending") queryClient.invalidateQueries({ queryKey: ["devices"] });
          if (item.type === "file_uploaded") queryClient.invalidateQueries({ queryKey: ["files"] });
        } catch {
          /* ignore malformed frames */
        }
      };

      socket.onopen = () => {
        delay = 2_000;
      };
      socket.onclose = () => {
        if (closed) return;
        // The socket signs in with the same short-lived cookie, which may be why it closed.
        reconnectTimer = setTimeout(() => void refreshSession().then(() => !closed && connect()), delay);
        delay = Math.min(delay * 1.5, 30_000);
      };
    };

    connect();
    return () => {
      closed = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      socket?.close();
    };
  }, [queryClient]);

  const value: NotificationsContext = {
    items,
    unread,
    markAllRead: () => setUnread(0),
    clear: () => {
      setItems([]);
      setUnread(0);
    },
  };

  return (
    <Ctx.Provider value={value}>
      {children}
      <ToastStack toasts={toasts} onDismiss={dismissToast} />
    </Ctx.Provider>
  );
}

function ToastStack({ toasts, onDismiss }: { toasts: Toast[]; onDismiss: (id: string) => void }) {
  return (
    <div className="pointer-events-none fixed left-1/2 top-4 z-[60] flex w-80 -translate-x-1/2 flex-col gap-2" role="status" aria-live="polite">
      <AnimatePresence>
        {toasts.map((toast) => (
          <motion.div
            key={toast.id}
            layout
            initial={{ opacity: 0, y: -12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -12 }}
            className="pointer-events-auto flex items-start gap-3 rounded-xl border bg-card p-3 shadow-xl"
          >
            <LevelIcon level={toast.level} />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">{toast.title}</p>
              {toast.message && <p className="text-xs text-muted-foreground">{toast.message}</p>}
              {toast.action && (
                <button
                  onClick={() => {
                    toast.action?.run();
                    onDismiss(toast.id);
                  }}
                  className="mt-1 text-sm font-medium text-primary hover:underline"
                >
                  {toast.action.label}
                </button>
              )}
            </div>
            <button aria-label="Dismiss" onClick={() => onDismiss(toast.id)} className="text-muted-foreground hover:text-foreground">
              <X className="h-4 w-4" />
            </button>
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  );
}

export function LevelIcon({ level }: { level: string }) {
  if (level === "warning") return <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" />;
  if (level === "error") return <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-destructive" />;
  if (level === "success") return <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-success" />;
  return <Info className="mt-0.5 h-4 w-4 shrink-0 text-primary" />;
}

/** Bell + dropdown for the top bar. */
export function NotificationBell() {
  const { items, unread, markAllRead, clear } = useNotifications();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, []);

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => {
          setOpen((o) => !o);
          markAllRead();
        }}
        className="relative rounded-lg p-2 text-muted-foreground hover:bg-secondary hover:text-foreground"
        aria-label="Notifications"
      >
        <Bell className="h-4 w-4" />
        {unread > 0 && (
          <span className="absolute -right-0.5 -top-0.5 grid h-4 min-w-4 place-items-center rounded-full bg-destructive px-1 text-[10px] font-semibold text-destructive-foreground">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 top-11 z-50 w-80 overflow-hidden rounded-xl border bg-card shadow-2xl">
          <div className="flex items-center justify-between border-b px-4 py-2.5">
            <span className="text-sm font-medium">Notifications</span>
            {items.length > 0 && (
              <button onClick={clear} className="text-xs text-muted-foreground hover:text-foreground">
                Clear all
              </button>
            )}
          </div>
          <div className="max-h-96 overflow-y-auto scrollbar-thin">
            {items.length === 0 ? (
              <p className="px-4 py-8 text-center text-sm text-muted-foreground">You're all caught up.</p>
            ) : (
              items.map((item) => (
                <div key={item.id} className="flex items-start gap-3 border-b px-4 py-3 last:border-0">
                  <LevelIcon level={item.level} />
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium">{item.title}</p>
                    <p className="text-xs text-muted-foreground">{item.message}</p>
                    <p className="mt-0.5 text-[10px] text-muted-foreground">
                      {formatWhen(item.timestamp)}
                    </p>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
