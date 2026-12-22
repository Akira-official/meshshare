import { Loader2, WifiOff } from "lucide-react";
import { Navigate, Outlet } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/page";
import { useCurrentUser } from "@/features/auth/useAuth";

/** Gate for authenticated routes. Redirects to /login when there is no active session. */
export function ProtectedRoute() {
  const { user, isLoading, isError } = useCurrentUser();

  if (isLoading) {
    return (
      <div className="grid min-h-full place-items-center">
        <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
      </div>
    );
  }

  // Unreachable is not the same as signed out: don't throw people back to the sign-in page.
  if (!user && isError) {
    return (
      <EmptyState icon={WifiOff} title="Can't reach the server" note="Check that the server PC is on and that you're on the same network.">
        <Button onClick={() => window.location.reload()}>Try again</Button>
      </EmptyState>
    );
  }

  if (!user) return <Navigate to="/login" replace />;

  return <Outlet />;
}
