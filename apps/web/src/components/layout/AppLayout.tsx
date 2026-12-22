import { useQuery } from "@tanstack/react-query";
import { LogOut, Menu, Moon, Sun } from "lucide-react";
import { useEffect, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { UpdateBanner } from "@/components/UpdateBanner";
import { Button } from "@/components/ui/button";
import { ConfirmHost } from "@/components/ui/confirm";
import { useCurrentUser, useLogout } from "@/features/auth/useAuth";
import { networkApi, rememberStableUrls } from "@/features/network/api";
import { ConnectionBanner } from "@/features/network/ConnectionBanner";
import { NotificationBell, NotificationsProvider } from "@/features/notifications/NotificationsProvider";
import { UploadPanel } from "@/features/uploads/UploadPanel";
import { refreshSession } from "@/lib/http";
import { useStore } from "@/lib/store";
import { themeStore, toggleTheme } from "@/lib/theme";
import { Sidebar } from "./Sidebar";

const RENEW_EVERY = 15 * 60_000;

/**
 * Keep the 30-minute access cookie fresh. API calls renew it on demand, but plain links and
 * video players can't, so it must never be allowed to lapse while the app is open.
 */
function useSessionKeepAlive() {
  useEffect(() => {
    let last = Date.now();
    const renew = () => {
      last = Date.now();
      void refreshSession();
    };
    const timer = setInterval(renew, RENEW_EVERY);
    // Timers stop while a laptop sleeps, so catch up as soon as someone returns.
    const onVisible = () => {
      if (document.visibilityState === "visible" && Date.now() - last > RENEW_EVERY) renew();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);
}

/** Authenticated app chrome: persistent sidebar + top bar, with the routed page in the middle. */
export function AppLayout() {
  const { user } = useCurrentUser();
  const logout = useLogout();
  const theme = useStore(themeStore);
  const { pathname } = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  useSessionKeepAlive();
  useEffect(() => setMenuOpen(false), [pathname]);

  const network = useQuery({ queryKey: ["network"], queryFn: networkApi.get });
  useEffect(() => {
    if (network.data) rememberStableUrls(network.data.stable_urls);
  }, [network.data]);

  return (
    <NotificationsProvider>
      <div className="flex h-full">
        <Sidebar open={menuOpen} onClose={() => setMenuOpen(false)} />
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="flex items-center gap-2 border-b px-4 py-2.5 sm:px-6">
            <Button variant="ghost" size="icon" className="lg:hidden" onClick={() => setMenuOpen(true)} aria-label="Open menu">
              <Menu className="h-5 w-5" />
            </Button>
            <div className="ml-auto flex items-center gap-1">
              {user?.roles.map((role) => (
                <span
                  key={role.id}
                  className="mr-1 hidden items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium sm:flex"
                >
                  <span className="h-2 w-2 rounded-full" style={{ backgroundColor: role.color }} />
                  {role.name}
                </span>
              ))}
              <button
                onClick={toggleTheme}
                aria-label={theme === "dark" ? "Use light theme" : "Use dark theme"}
                title={theme === "dark" ? "Light theme" : "Dark theme"}
                className="rounded-lg p-2 text-muted-foreground hover:bg-secondary hover:text-foreground"
              >
                {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
              </button>
              <NotificationBell />
              <Button variant="ghost" size="sm" onClick={() => logout.mutate()} loading={logout.isPending}>
                <LogOut className="h-4 w-4" /> Sign out
              </Button>
            </div>
          </header>
          <ConnectionBanner />

          <main className="min-h-0 flex-1 overflow-y-auto scrollbar-thin">
            <UpdateBanner />
            <Outlet />
          </main>
        </div>
      </div>
      <UploadPanel />
      <ConfirmHost />
    </NotificationsProvider>
  );
}
