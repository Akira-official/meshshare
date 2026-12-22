import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { createStore, useStore } from "@/lib/store";

interface ConfirmOptions {
  title: string;
  message: string;
  /** Says what will happen, e.g. "Delete permanently". */
  action: string;
  destructive?: boolean;
}

interface Pending extends ConfirmOptions {
  resolve: (ok: boolean) => void;
}

const pendingStore = createStore<Pending | null>(null);

/** Ask before doing something: `if (await confirm({...})) ...`. */
// eslint-disable-next-line react-refresh/only-export-components -- lives with its provider
export function confirm(options: ConfirmOptions): Promise<boolean> {
  pendingStore.get()?.resolve(false);
  return new Promise((resolve) => pendingStore.set({ ...options, resolve }));
}

/** Rendered once, in the app layout. */
export function ConfirmHost() {
  const pending = useStore(pendingStore);
  const answer = (ok: boolean) => {
    pending?.resolve(ok);
    pendingStore.set(null);
  };
  if (!pending) return null;
  return (
    <Modal
      open
      onClose={() => answer(false)}
      title={pending.title}
      footer={
        <>
          <Button variant="ghost" onClick={() => answer(false)}>
            Cancel
          </Button>
          <Button variant={pending.destructive ? "destructive" : "default"} onClick={() => answer(true)} autoFocus>
            {pending.action}
          </Button>
        </>
      }
    >
      <p className="text-sm text-muted-foreground">{pending.message}</p>
    </Modal>
  );
}
