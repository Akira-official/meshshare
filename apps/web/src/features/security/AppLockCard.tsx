import { AlertTriangle, Check, Copy, Laptop, Lock, RefreshCw, Smartphone } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { QRCodeSVG } from "qrcode.react";
import { useEffect, useState } from "react";
import type { AppLockState } from "@meshshare/shared";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useDesktopBridge } from "@/hooks/useDesktop";
import { copyText } from "@/lib/utils";

/**
 * Desktop-only management card for the app lock (the password gate on opening the Mesh
 * Share window on the server PC). Rendered only when the desktop preload bridge exists —
 * LAN browsers never see it. Every change re-verifies a current secret in the main process.
 */
export function AppLockCard() {
  const bridge = useDesktopBridge();
  const [state, setState] = useState<AppLockState | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // Change-password form
  const [currentPw, setCurrentPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [confirmPw, setConfirmPw] = useState("");

  // Authenticator enrollment
  const [totpStage, setTotpStage] = useState<"idle" | "password" | "scanning">("idle");
  const [totpPassword, setTotpPassword] = useState("");
  const [totpSecret, setTotpSecret] = useState("");
  const [otpauthUri, setOtpauthUri] = useState("");
  const [totpCode, setTotpCode] = useState("");

  // Recovery codes
  const [recoveryPassword, setRecoveryPassword] = useState("");
  const [freshCodes, setFreshCodes] = useState<string[]>([]);

  const queryClient = useQueryClient();
  const refresh = () =>
    bridge?.applock.getState().then((next) => {
      setState(next);
      queryClient.setQueryData(["app-lock"], next); // the dashboard reminder reads this
    });
  useEffect(() => {
    void refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (!bridge || !state) return null;

  const flash = (message: string) => {
    setNotice(message);
    setError("");
    window.setTimeout(() => setNotice(""), 4000);
  };
  const fail = (message?: string) => setError(message || "Something went wrong.");

  const changePassword = async () => {
    if (newPw !== confirmPw) return fail("New passwords don't match.");
    const result = await bridge.applock.changePassword(currentPw, newPw);
    if (!result.ok) return fail(result.error);
    setCurrentPw("");
    setNewPw("");
    setConfirmPw("");
    flash("App password changed.");
    void refresh();
  };

  const beginTotp = async () => {
    const result = await bridge.applock.totpBegin(totpPassword);
    if (!result.ok || !result.secret || !result.otpauthUri) return fail(result.error);
    setTotpSecret(result.secret);
    setOtpauthUri(result.otpauthUri);
    setTotpStage("scanning");
    setError("");
  };

  const enableTotp = async () => {
    const result = await bridge.applock.totpEnable(totpCode.trim());
    if (!result.ok) return fail(result.error);
    setTotpStage("idle");
    setTotpPassword("");
    setTotpCode("");
    flash("Authenticator backup enabled. Its codes now unlock the app.");
    void refresh();
  };

  const disableTotp = async () => {
    const result = await bridge.applock.totpDisable(totpPassword);
    if (!result.ok) return fail(result.error);
    setTotpPassword("");
    flash("Authenticator backup removed.");
    void refresh();
  };

  const regenerateCodes = async () => {
    const result = await bridge.applock.regenerateRecoveryCodes(recoveryPassword);
    if (!result.ok || !result.codes) return fail(result.error);
    setFreshCodes(result.codes);
    setRecoveryPassword("");
    setError("");
    void refresh();
  };

  return (
    <div className="mt-6 rounded-2xl border bg-card p-5">
      <div className="flex items-center gap-3">
        <div className="grid h-10 w-10 place-items-center rounded-xl bg-primary/15">
          <Laptop className="h-5 w-5 text-primary" />
        </div>
        <div className="flex-1">
          <p className="font-medium">App lock on this PC</p>
          <p className="text-sm text-muted-foreground">
            A password is required to open the Mesh Share app itself. Others can use this PC,
            but not open Mesh Share. LAN users are unaffected.
          </p>
        </div>
        <span className="rounded-full bg-success/15 px-2.5 py-1 text-xs font-medium text-success">
          {state.enabled ? "On" : "Off"}
        </span>
      </div>

      {state.usingInitialPassword && (
        <div className="mt-4 flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
          <span>
            The app still opens with its <b>initial password</b>. Change it below to one only
            you know.
          </span>
        </div>
      )}

      {/* Change password */}
      <div className="mt-5 border-t pt-5">
        <p className="mb-2 flex items-center gap-1.5 text-sm font-medium">
          <Lock className="h-4 w-4" /> Change app password
        </p>
        <div className="grid gap-2 sm:grid-cols-3">
          <Input
            type="password"
            placeholder="Current password or code"
            value={currentPw}
            onChange={(e) => setCurrentPw(e.target.value)}
          />
          <Input
            type="password"
            placeholder="New password (min 8)"
            value={newPw}
            onChange={(e) => setNewPw(e.target.value)}
          />
          <Input
            type="password"
            placeholder="Repeat new password"
            value={confirmPw}
            onChange={(e) => setConfirmPw(e.target.value)}
          />
        </div>
        <Button
          className="mt-2"
          size="sm"
          onClick={() => void changePassword()}
          disabled={!currentPw || newPw.length < 8 || !confirmPw}
        >
          Update password
        </Button>
        <p className="mt-1.5 text-xs text-muted-foreground">
          Forgot the password? Unlock with an authenticator or recovery code. It counts as
          “current” here, so you can set a new one.
        </p>
      </div>

      {/* Authenticator backup */}
      <div className="mt-5 border-t pt-5">
        <p className="mb-1 flex items-center gap-1.5 text-sm font-medium">
          <Smartphone className="h-4 w-4" /> Google Authenticator backup
        </p>
        <p className="mb-3 text-sm text-muted-foreground">
          {state.totpEnabled
            ? "6-digit codes from your authenticator app unlock Mesh Share."
            : "Add the app lock to Google Authenticator (or Authy) so a 6-digit code can unlock it if you forget the password."}
        </p>

        {!state.totpEnabled && totpStage === "idle" && (
          <Button size="sm" variant="secondary" onClick={() => setTotpStage("password")}>
            Set up authenticator
          </Button>
        )}

        {!state.totpEnabled && totpStage === "password" && (
          <div className="flex gap-2">
            <Input
              type="password"
              placeholder="App lock password"
              className="max-w-xs"
              value={totpPassword}
              onChange={(e) => setTotpPassword(e.target.value)}
            />
            <Button size="sm" onClick={() => void beginTotp()} disabled={!totpPassword}>
              Continue
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setTotpStage("idle")}>
              Cancel
            </Button>
          </div>
        )}

        {!state.totpEnabled && totpStage === "scanning" && (
          <div>
            <div className="flex flex-col items-center gap-3 sm:flex-row sm:items-start">
              <div className="rounded-xl bg-white p-3">
                <QRCodeSVG value={otpauthUri} size={148} />
              </div>
              <div className="text-sm text-muted-foreground">
                <p>
                  Scan with your authenticator app. It appears under{" "}
                  <span className="font-medium text-foreground">Mesh Share</span> as an
                  “App Lock” entry.
                </p>
                <p className="mt-2">Or enter this key manually:</p>
                <button
                  onClick={() => void copyText(totpSecret)}
                  className="mt-1 flex items-center gap-2 rounded-lg bg-secondary px-2.5 py-1.5 font-mono text-xs"
                >
                  {totpSecret} <Copy className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
            <div className="mt-3 flex gap-2">
              <Input
                inputMode="numeric"
                placeholder="123456"
                className="max-w-[140px] text-center tracking-[0.3em]"
                value={totpCode}
                onChange={(e) => setTotpCode(e.target.value)}
              />
              <Button size="sm" onClick={() => void enableTotp()} disabled={totpCode.trim().length < 6}>
                Confirm
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setTotpStage("idle")}>
                Cancel
              </Button>
            </div>
          </div>
        )}

        {state.totpEnabled && (
          <div className="flex gap-2">
            <Input
              type="password"
              placeholder="App lock password"
              className="max-w-xs"
              value={totpPassword}
              onChange={(e) => setTotpPassword(e.target.value)}
            />
            <Button size="sm" variant="outline" onClick={() => void disableTotp()} disabled={!totpPassword}>
              Remove authenticator
            </Button>
          </div>
        )}
      </div>

      {/* Recovery codes */}
      <div className="mt-5 border-t pt-5">
        <p className="mb-1 flex items-center gap-1.5 text-sm font-medium">
          <RefreshCw className="h-4 w-4" /> Recovery codes
        </p>
        <p className="mb-3 text-sm text-muted-foreground">
          {state.recoveryCodesRemaining} unused one-time code
          {state.recoveryCodesRemaining === 1 ? "" : "s"}. Each unlocks the app once if all
          else fails. Generating new codes replaces the old ones.
        </p>

        {freshCodes.length > 0 ? (
          <div>
            <div className="mb-3 flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
              <span>
                Save these now. They won't be shown again. The previous codes no longer work.
              </span>
            </div>
            <div className="grid grid-cols-2 gap-2 font-mono text-sm sm:grid-cols-4">
              {freshCodes.map((code) => (
                <div key={code} className="rounded-lg bg-secondary px-3 py-2 text-center">
                  {code}
                </div>
              ))}
            </div>
            <div className="mt-3 flex gap-2">
              <Button size="sm" variant="secondary" onClick={() => void copyText(freshCodes.join("\n"))}>
                <Copy className="h-4 w-4" /> Copy all
              </Button>
              <Button size="sm" onClick={() => setFreshCodes([])}>
                <Check className="h-4 w-4" /> I've saved them
              </Button>
            </div>
          </div>
        ) : (
          <div className="flex gap-2">
            <Input
              type="password"
              placeholder="App lock password"
              className="max-w-xs"
              value={recoveryPassword}
              onChange={(e) => setRecoveryPassword(e.target.value)}
            />
            <Button size="sm" variant="secondary" onClick={() => void regenerateCodes()} disabled={!recoveryPassword}>
              Generate new codes
            </Button>
          </div>
        )}
      </div>

      {error && <p className="mt-4 text-sm text-destructive">{error}</p>}
      {notice && <p className="mt-4 text-sm text-success">{notice}</p>}
    </div>
  );
}
