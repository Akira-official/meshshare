import { useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { useEffect } from "react";
import { refreshSession } from "@/lib/http";
import { useStore } from "@/lib/store";
import { isIpHost, rememberedStableUrls } from "./api";
import { onlineStore, watchConnection } from "./connection";

/** Appears only while the server can't be reached, and refreshes everything once it's back. */
export function ConnectionBanner() {
  const queryClient = useQueryClient();
  const online = useStore(onlineStore);

  useEffect(
    () => watchConnection(() => void refreshSession().then(() => queryClient.invalidateQueries())),
    [queryClient],
  );

  if (online) return null;
  // Opened by IP? The server may simply have a new one, and its name will still work.
  const named = isIpHost(window.location.hostname) && !window.location.hostname.startsWith("127.")
    ? rememberedStableUrls()[0]
    : undefined;

  return (
    <div role="alert" className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-warning/40 bg-warning/10 px-6 py-2.5 text-sm">
      <Loader2 className="h-4 w-4 shrink-0 animate-spin text-warning" />
      <span className="font-medium">Reconnecting to the server…</span>
      <span className="text-muted-foreground">
        {named ? (
          <>
            Its address may have changed. Try{" "}
            <a className="font-medium text-primary underline-offset-2 hover:underline" href={`${named}${window.location.pathname}`}>
              {named.replace("http://", "")}
            </a>
          </>
        ) : (
          "Uploads will continue by themselves once it's back."
        )}
      </span>
    </div>
  );
}
