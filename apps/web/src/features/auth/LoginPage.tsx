import { motion } from "framer-motion";
import { AlertCircle, Eye, EyeOff, KeyRound, Loader2, ShieldCheck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { DevicePending } from "@/features/devices/DevicePending";
import { ApiError } from "@/lib/http";
import { isMfaChallenge } from "./api";
import { useCurrentUser, useLogin } from "./useAuth";

type DeviceGate = "pending" | "blocked" | null;

export function LoginPage() {
  const navigate = useNavigate();
  const { user, isLoading: checkingSession } = useCurrentUser();
  const login = useLogin();

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [rememberMe, setRememberMe] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [gate, setGate] = useState<DeviceGate>(null);
  const [mfaStep, setMfaStep] = useState(false);
  const [totpCode, setTotpCode] = useState("");

  // Already signed in? Skip the form.
  if (!checkingSession && user) return <Navigate to="/" replace />;

  const attempt = (code?: string) =>
    login.mutate(
      { username: username.trim(), password, remember_me: rememberMe, totp_code: code || undefined },
      {
        onSuccess: (result) => {
          if (isMfaChallenge(result)) {
            setMfaStep(true); // password OK — now ask for the authenticator code
            return;
          }
          navigate("/", { replace: true });
        },
        onError: (err) => {
          if (err instanceof ApiError && err.status === 403) {
            setGate(/blocked/i.test(err.message) ? "blocked" : "pending");
          }
        },
      },
    );

  const submit = (event: FormEvent) => {
    event.preventDefault();
    attempt();
  };

  if (gate) {
    return (
      <div className="grid min-h-full place-items-center px-4">
        <DevicePending
          blocked={gate === "blocked"}
          onApproved={() => attempt(totpCode)}
          onBack={() => setGate(null)}
        />
      </div>
    );
  }

  if (mfaStep) {
    const mfaError = login.error instanceof ApiError && login.error.status === 401;
    return (
      <div className="grid min-h-full place-items-center px-4">
        <motion.form
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          onSubmit={(e) => {
            e.preventDefault();
            attempt(totpCode.trim());
          }}
          className="w-full max-w-sm rounded-2xl border bg-card p-6 text-center"
        >
          <div className="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-2xl bg-primary/15 ring-1 ring-primary/30">
            <ShieldCheck className="h-7 w-7 text-primary" />
          </div>
          <h1 className="text-lg font-semibold">Two-factor authentication</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Enter the 6-digit code from your authenticator app (or a recovery code).
          </p>

          <Input
            autoFocus
            inputMode="numeric"
            autoComplete="one-time-code"
            value={totpCode}
            onChange={(e) => setTotpCode(e.target.value)}
            placeholder="123456"
            className="mt-4 text-center text-lg tracking-[0.4em]"
          />
          {mfaError && <p className="mt-2 text-sm text-destructive">That code didn't work. Try again.</p>}

          <Button type="submit" className="mt-4 w-full" loading={login.isPending} disabled={totpCode.trim().length < 6}>
            <KeyRound className="h-4 w-4" /> Verify & sign in
          </Button>
          <Button
            type="button"
            variant="ghost"
            className="mt-2 w-full"
            onClick={() => {
              setMfaStep(false);
              setTotpCode("");
            }}
          >
            Back
          </Button>
        </motion.form>
      </div>
    );
  }

  const errorMessage =
    login.error instanceof ApiError
      ? login.error.status === 429
        ? "Too many attempts. Please wait a moment and try again."
        : login.error.status === 403
          ? null // handled by the device gate
          : login.error.message
      : login.error
        ? "Unable to sign in. Please try again."
        : null;

  return (
    <div className="grid min-h-full place-items-center px-4">
      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.3 }}
        className="w-full max-w-sm"
      >
        <div className="mb-8 flex flex-col items-center text-center">
          <img src="/icon.png" alt="" className="mb-4 h-14 w-14" />
          <h1 className="text-xl font-semibold tracking-tight">Sign in to Mesh Share</h1>
          <p className="mt-1 text-sm text-muted-foreground">Your Files. Your Network. Your Rules.</p>
        </div>

        <form onSubmit={submit} className="space-y-4 rounded-2xl border bg-card p-6">
          {errorMessage && (
            <div className="flex items-start gap-2 rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{errorMessage}</span>
            </div>
          )}

          <div className="space-y-1.5">
            <label htmlFor="username" className="text-sm font-medium">
              Username
            </label>
            <Input
              id="username"
              autoComplete="username"
              autoFocus
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="admin"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="password" className="text-sm font-medium">
              Password
            </label>
            <div className="relative">
              <Input
                id="password"
                type={showPassword ? "text" : "password"}
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="pr-10"
              />
              <button
                type="button"
                onClick={() => setShowPassword((v) => !v)}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-muted-foreground hover:text-foreground"
                aria-label={showPassword ? "Hide password" : "Show password"}
                tabIndex={-1}
              >
                {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          <label className="flex cursor-pointer items-center gap-2 text-sm text-muted-foreground">
            <input
              type="checkbox"
              checked={rememberMe}
              onChange={(e) => setRememberMe(e.target.checked)}
              className="h-4 w-4 rounded border-input accent-primary"
            />
            Keep me signed in
          </label>

          <Button type="submit" className="w-full" loading={login.isPending}>
            {login.isPending ? "Signing in…" : "Sign in"}
          </Button>
        </form>

        {checkingSession && (
          <p className="mt-4 flex items-center justify-center gap-2 text-xs text-muted-foreground">
            <Loader2 className="h-3 w-3 animate-spin" /> Checking existing session…
          </p>
        )}
      </motion.div>
    </div>
  );
}
