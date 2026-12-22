import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, Copy, ShieldCheck, ShieldOff, Smartphone } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { useState } from "react";
import { PageHeader } from "@/components/ui/page";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { authApi } from "@/features/auth/api";
import { useCurrentUser } from "@/features/auth/useAuth";
import { copyText } from "@/lib/utils";
import { AppLockCard } from "./AppLockCard";
import { PasswordCard } from "./PasswordCard";

type Stage = "idle" | "scanning" | "recovery";

export function SecurityPage() {
  const { user } = useCurrentUser();
  const queryClient = useQueryClient();
  const refreshMe = () => queryClient.invalidateQueries({ queryKey: ["auth", "me"] });

  const [stage, setStage] = useState<Stage>("idle");
  const [secret, setSecret] = useState("");
  const [otpauthUri, setOtpauthUri] = useState("");
  const [code, setCode] = useState("");
  const [recoveryCodes, setRecoveryCodes] = useState<string[]>([]);
  const [disablePassword, setDisablePassword] = useState("");

  const setup = useMutation({
    mutationFn: () => authApi.setup2fa(),
    onSuccess: (data) => {
      setSecret(data.secret);
      setOtpauthUri(data.otpauth_uri);
      setStage("scanning");
    },
  });

  const enable = useMutation({
    mutationFn: () => authApi.enable2fa(code.trim()),
    onSuccess: (data) => {
      setRecoveryCodes(data.recovery_codes);
      setStage("recovery");
      setCode("");
      refreshMe();
    },
  });

  const disable = useMutation({
    mutationFn: () => authApi.disable2fa(disablePassword),
    onSuccess: () => {
      setDisablePassword("");
      setStage("idle");
      refreshMe();
    },
  });

  const enabled = user?.two_factor_enabled;

  return (
    <div className="mx-auto max-w-2xl px-6 py-6">
      <PageHeader icon={ShieldCheck} title="Security" note="Your password and sign-in protection." />

      <PasswordCard />

      <div className="rounded-2xl border bg-card p-5">
        <div className="flex items-center gap-3">
          <div className={`grid h-10 w-10 place-items-center rounded-xl ${enabled ? "bg-success/15" : "bg-secondary"}`}>
            <Smartphone className={`h-5 w-5 ${enabled ? "text-success" : "text-muted-foreground"}`} />
          </div>
          <div className="flex-1">
            <p className="font-medium">Two-step sign-in</p>
            <p className="text-sm text-muted-foreground">
              {enabled
                ? "A code is needed every time you sign in."
                : "Also ask for a code from an app such as Google Authenticator."}
            </p>
          </div>
          <span
            className={`rounded-full px-2.5 py-1 text-xs font-medium ${enabled ? "bg-success/15 text-success" : "bg-secondary text-muted-foreground"}`}
          >
            {enabled ? "On" : "Off"}
          </span>
        </div>

        {/* Enable flow */}
        {!enabled && stage === "idle" && (
          <Button className="mt-4" onClick={() => setup.mutate()} loading={setup.isPending}>
            <ShieldCheck className="h-4 w-4" /> Set up
          </Button>
        )}

        {!enabled && stage === "scanning" && (
          <div className="mt-5 border-t pt-5">
            <p className="mb-3 text-sm font-medium">1. Scan this QR code with your authenticator app</p>
            <div className="flex flex-col items-center gap-3 sm:flex-row sm:items-start">
              <div className="rounded-xl bg-white p-3">
                <QRCodeSVG value={otpauthUri} size={168} />
              </div>
              <div className="text-sm text-muted-foreground">
                <p>It will appear as <span className="font-medium text-foreground">Mesh Share ({user?.username})</span>.</p>
                <p className="mt-2">Or enter this key manually:</p>
                <button
                  onClick={() => copyText(secret)}
                  className="mt-1 flex items-center gap-2 rounded-lg bg-secondary px-2.5 py-1.5 font-mono text-xs"
                >
                  {secret} <Copy className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>

            <p className="mb-2 mt-5 text-sm font-medium">2. Enter the 6-digit code to confirm</p>
            <div className="flex gap-2">
              <Input
                value={code}
                onChange={(e) => setCode(e.target.value)}
                inputMode="numeric"
                placeholder="123456"
                className="max-w-[160px] text-center text-lg tracking-[0.3em]"
              />
              <Button onClick={() => enable.mutate()} loading={enable.isPending} disabled={code.trim().length < 6}>
                Confirm
              </Button>
              <Button variant="ghost" onClick={() => setStage("idle")}>
                Cancel
              </Button>
            </div>
            {enable.isError && <p className="mt-2 text-sm text-destructive">{(enable.error as Error).message}</p>}
          </div>
        )}

        {/* Recovery codes (shown once) */}
        {stage === "recovery" && (
          <div className="mt-5 border-t pt-5">
            <div className="mb-3 flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
              <span>
                Save these <b>recovery codes</b> somewhere safe. Each works once if you lose your phone. They
                won't be shown again.
              </span>
            </div>
            <div className="grid grid-cols-2 gap-2 font-mono text-sm">
              {recoveryCodes.map((c) => (
                <div key={c} className="rounded-lg bg-secondary px-3 py-2 text-center">{c}</div>
              ))}
            </div>
            <div className="mt-3 flex gap-2">
              <Button variant="secondary" onClick={() => copyText(recoveryCodes.join("\n"))}>
                <Copy className="h-4 w-4" /> Copy all
              </Button>
              <Button onClick={() => setStage("idle")}>
                <Check className="h-4 w-4" /> I've saved them
              </Button>
            </div>
          </div>
        )}

        {/* Disable flow */}
        {enabled && (
          <div className="mt-4 border-t pt-4">
            <p className="mb-2 text-sm font-medium">Turn off two-step sign-in</p>
            <div className="flex gap-2">
              <Input
                type="password"
                value={disablePassword}
                onChange={(e) => setDisablePassword(e.target.value)}
                placeholder="Confirm your password"
                className="max-w-xs"
              />
              <Button variant="destructive" onClick={() => disable.mutate()} loading={disable.isPending} disabled={!disablePassword}>
                <ShieldOff className="h-4 w-4" /> Disable
              </Button>
            </div>
            {disable.isError && <p className="mt-2 text-sm text-destructive">{(disable.error as Error).message}</p>}
          </div>
        )}
      </div>

      {/* Desktop host only: manage the password gate on opening the app itself. */}
      <AppLockCard />
    </div>
  );
}
