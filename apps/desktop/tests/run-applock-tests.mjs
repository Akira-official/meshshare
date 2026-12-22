// Functional tests for the app lock (src/main/applock.ts), runnable without Electron:
// the module is bundled with esbuild and `electron` is aliased to a tiny stub so the
// real shipped code runs under plain Node. Run with:  npm test  (in apps/desktop)
//
// The TOTP reference implementation below was cross-checked against pyotp (the library
// the backend uses for account 2FA), so a code that passes here is a code Google
// Authenticator would produce.

import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { mkdtempSync, readFileSync, writeFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { build } from "esbuild";

const here = dirname(fileURLToPath(import.meta.url));
const workDir = mkdtempSync(join(tmpdir(), "meshshare-applock-test-"));

// ── bundle the real module with electron stubbed ─────────────────────────────
const stubPath = join(workDir, "electron-stub.js");
writeFileSync(
  stubPath,
  `module.exports = { app: { getPath: () => ${JSON.stringify(workDir)} } };\n`,
);
const bundlePath = join(workDir, "applock.cjs");
await build({
  entryPoints: [join(here, "../src/main/applock.ts")],
  bundle: true,
  platform: "node",
  format: "cjs",
  outfile: bundlePath,
  alias: {
    electron: stubPath,
    "@meshshare/shared": join(here, "../../../packages/shared/src"),
  },
  logLevel: "silent",
});
const { AppLockService } = await import(pathToFileURL(bundlePath));

// ── independent TOTP reference (validated against pyotp) ────────────────────
const B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
function b32decode(s) {
  let bits = 0;
  let value = 0;
  const out = [];
  for (const ch of s.toUpperCase().replace(/[^A-Z2-7]/g, "")) {
    value = (value << 5) | B32.indexOf(ch);
    bits += 5;
    if (bits >= 8) {
      out.push((value >>> (bits - 8)) & 0xff);
      bits -= 8;
    }
  }
  return Buffer.from(out);
}
function totpNow(secret) {
  const counter = Math.floor(Date.now() / 1000 / 30);
  const msg = Buffer.alloc(8);
  msg.writeBigUInt64BE(BigInt(counter));
  const digest = createHmac("sha1", b32decode(secret)).update(msg).digest();
  const offset = digest.readUInt8(digest.length - 1) & 0x0f;
  return String((digest.readUInt32BE(offset) & 0x7fffffff) % 1e6).padStart(6, "0");
}

const INITIAL = "First-Choice-1";
let count = 0;
function ok(name, cond) {
  count += 1;
  assert.ok(cond, name);
  console.log(`  ok - ${name}`);
}

// 1. First-run seeding
const lock = new AppLockService();
ok("applock.json created on first run", existsSync(join(workDir, "applock.json")));
ok("recovery file written on first run", existsSync(join(workDir, "APP_LOCK_RECOVERY.txt")));
ok("lock enabled by default", lock.isEnabled());
const state0 = lock.getState();
ok("8 recovery codes at seed", state0.recoveryCodesRemaining === 8);
ok("asks for a password on first run", state0.needsSetup === true);
ok("nothing unlocks before one is chosen", lock.unlock("").ok === false && lock.unlock("anything-at-all").ok === false);
ok("short first password rejected", lock.setup("short").ok === false);
ok("first password accepted", lock.setup(INITIAL).ok === true);
ok("first password can't be chosen twice", lock.setup("Someone-Else-2").ok === false);
ok("setup is finished", lock.getState().needsSetup === false);
ok(
  "password not stored in plaintext",
  !readFileSync(join(workDir, "applock.json"), "utf-8").includes(INITIAL),
);

// 2. Password unlock
ok("wrong password rejected", lock.unlock("nope").ok === false);
let unlockedEvent = false;
lock.on("unlocked", () => (unlockedEvent = true));
ok("chosen password unlocks", lock.unlock(INITIAL).ok === true);
ok("unlocked event emitted", unlockedEvent);

// 3. Recovery codes are real and one-time
const codes = readFileSync(join(workDir, "APP_LOCK_RECOVERY.txt"), "utf-8").match(
  /[A-Z2-7]{5}-[A-Z2-7]{5}/g,
);
ok("recovery file contains 8 codes", codes && codes.length === 8);
ok("recovery code unlocks", lock.unlock(codes[0]).ok === true);
ok("used recovery code is spent", lock.unlock(codes[0]).ok === false);
ok("case/hyphens ignored", lock.unlock(codes[1].toLowerCase().replace("-", "")).ok === true);

// 4. Authenticator (TOTP) enrollment and unlock
ok("totpEnable before begin fails", lock.totpEnable("123456").ok === false);
const begin = lock.totpBegin(INITIAL);
ok("totpBegin returns secret + otpauth URI", begin.ok && begin.otpauthUri.startsWith("otpauth://totp/"));
{
  const uri = new URL(begin.otpauthUri);
  ok("otpauth URI carries the enrolled secret", uri.searchParams.get("secret") === begin.secret);
  ok("otpauth URI advertises issuer 'Mesh Share'", uri.searchParams.get("issuer") === "Mesh Share");
  ok("otpauth URI declares SHA1/6/30", uri.searchParams.get("algorithm") === "SHA1" && uri.searchParams.get("digits") === "6" && uri.searchParams.get("period") === "30");
  ok("otpauth label is 'Issuer:account'", decodeURIComponent(uri.pathname.slice(1)).startsWith("Mesh Share:"));
}
ok("wrong confirm code rejected", lock.totpEnable("000000").ok === false);
ok("real confirm code enables TOTP", lock.totpEnable(totpNow(begin.secret)).ok === true);
ok("authenticator code unlocks the app", lock.unlock(totpNow(begin.secret)).ok === true);

// 5. Lost-password path: a TOTP code authorizes setting a new password
ok("short new password rejected", lock.changePassword(INITIAL, "short").ok === false);
ok("TOTP code accepted as 'current'", lock.changePassword(totpNow(begin.secret), "MyNewPass!42").ok === true);
ok("old password dead", lock.unlock(INITIAL).ok === false);
ok("new password unlocks", lock.unlock("MyNewPass!42").ok === true);
ok("initial-password flag cleared", lock.getState().usingInitialPassword === false);

// 6. Regenerating recovery codes replaces the old set
const regen = lock.regenerateRecoveryCodes("MyNewPass!42");
ok("regenerate returns 8 fresh codes", regen.ok && regen.codes.length === 8);
ok("old codes now dead", lock.unlock(codes[2]).ok === false);
ok("new code unlocks", lock.unlock(regen.codes[0]).ok === true);

// 7. Persistence across restart (a new service instance re-reads the file)
const lock2 = new AppLockService();
ok("restart keeps the new password", lock2.unlock("MyNewPass!42").ok === true);
ok("restart keeps TOTP", lock2.getState().totpEnabled === true);

// 8. Throttling after repeated failures
let throttled = null;
for (let i = 0; i < 8 && !throttled; i += 1) {
  const r = lock2.unlock("bad-password");
  if (r.retryInSeconds) throttled = r;
}
ok("throttle kicks in after repeated failures", throttled !== null);
ok("right password refused while throttled", lock2.unlock("MyNewPass!42").ok === false);

// 9. Enable/disable
const lock3 = new AppLockService();
ok("setEnabled(false) works", lock3.setEnabled(false, "MyNewPass!42").ok === true);
ok("isEnabled reflects off", lock3.isEnabled() === false);
ok("setEnabled(true) restores", lock3.setEnabled(true, "MyNewPass!42").ok === true);

console.log(`\napp-lock tests: ${count} passed, 0 failed`);
