import { execFile } from "node:child_process";
import { promisify } from "node:util";
import type { FirewallStatus } from "@meshshare/shared";
import { backendCommand, isDev } from "./config";

const run = promisify(execFile);

/** Must match installer/installer.nsh, which creates the same rule at install time. */
const RULE_NAME = "Mesh Share (LAN)";
/** Private networks (and Tailscale's range) only — never the open internet. */
const ALLOWED_REMOTE = "LocalSubnet,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10";

const quote = (value: string) => `'${value.replace(/'/g, "''")}'`;

function encode(script: string): string {
  return Buffer.from(script, "utf16le").toString("base64");
}

async function powershell(script: string, timeout: number): Promise<string> {
  const { stdout } = await run(
    "powershell.exe",
    ["-NoProfile", "-NonInteractive", "-EncodedCommand", encode(script)],
    { windowsHide: true, timeout },
  );
  return stdout.trim();
}

/**
 * Can other PCs get through Windows Firewall to the server?
 *
 * The classic failure: Windows asks "allow this app?" the first time it runs, someone presses
 * Cancel, and Windows silently records a *block* rule that overrides any allow rule. Everything
 * then works on this PC and nowhere else.
 */
export async function firewallStatus(): Promise<FirewallStatus> {
  if (process.platform !== "win32" || isDev) return "unknown";
  const exe = quote(backendCommand().command);
  try {
    const out = await powershell(
      `$ProgressPreference='SilentlyContinue'
$r = @(Get-NetFirewallApplicationFilter -Program ${exe} -ErrorAction SilentlyContinue | Get-NetFirewallRule | Where-Object { $_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' })
if ($r | Where-Object Action -eq 'Block') { 'blocked' } elseif ($r | Where-Object Action -eq 'Allow') { 'open' } else { 'missing' }`,
      30_000,
    );
    return out === "blocked" || out === "open" || out === "missing" ? out : "unknown";
  } catch {
    return "unknown";
  }
}

/** Replace any rules for the server with one correct one. Windows asks for admin approval. */
export async function repairFirewall(): Promise<FirewallStatus> {
  if (process.platform !== "win32" || isDev) return "unknown";
  const exe = quote(backendCommand().command);
  const elevated = encode(
    `Get-NetFirewallApplicationFilter -Program ${exe} -ErrorAction SilentlyContinue | Get-NetFirewallRule | Where-Object Direction -eq 'Inbound' | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName ${quote(RULE_NAME)} -Direction Inbound -Action Allow -Profile Any -Program ${exe} -RemoteAddress ${ALLOWED_REMOTE} | Out-Null`,
  );
  try {
    await powershell(
      `Start-Process powershell.exe -Verb RunAs -WindowStyle Hidden -Wait -ArgumentList '-NoProfile','-NonInteractive','-EncodedCommand','${elevated}'`,
      180_000,
    );
  } catch {
    // Declined at the Windows prompt; the status below reports the truth either way.
  }
  return firewallStatus();
}
