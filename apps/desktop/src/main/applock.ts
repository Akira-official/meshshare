import { EventEmitter } from "node:events";
import { createHash, createHmac, randomBytes, scryptSync, timingSafeEqual } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { hostname } from "node:os";
import { dirname, join } from "node:path";
import { app } from "electron";
import type {
  AppLockAttemptResult,
  AppLockRecoveryCodesResult,
  AppLockState,
  AppLockTotpBeginResult,
} from "@meshshare/shared";

/**
 * The app lock: a local password gate on opening the Mesh Share desktop window.
 *
 * Everything is host-side and offline: the password is stored as an scrypt hash, the
 * optional authenticator backup is standard TOTP (RFC 6238 — works with Google
 * Authenticator, Authy, etc.), and recovery codes are one-time secrets stored only as
 * SHA-256 hashes. LAN browser clients are unaffected — they sign in with their accounts.
 *
 * Lost-password ladder:
 *   1. a 6-digit code from the enrolled authenticator app, or
 *   2. a one-time recovery code (initial set written to APP_LOCK_RECOVERY.txt on first run),
 *   3. last resort, at the server PC: delete applock.json — the next person to open the app
 *      chooses a new password. (A local lock can never be stronger than access to the disk.)
 *
 * There is no default password: the first person to open the app chooses one.
 */

const MIN_PASSWORD_LENGTH = 8;

const SCRYPT_PARAMS = { N: 16384, r: 8, p: 1, keylen: 32 };
const TOTP_STEP_SECONDS = 30;
const TOTP_DIGITS = 6;
/** Accept one step of clock drift either way, like the backend's account 2FA. */
const TOTP_DRIFT_WINDOW = 1;
const RECOVERY_CODE_COUNT = 8;
/** Failures allowed before throttling kicks in. */
const THROTTLE_FREE_ATTEMPTS = 5;
const THROTTLE_BASE_MS = 30_000;
const THROTTLE_MAX_MS = 15 * 60_000;

const BASE32_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";

interface PasswordRecord {
  salt: string; // hex
  hash: string; // hex
  N: number;
  r: number;
  p: number;
  keylen: number;
}

interface AppLockFile {
  version: 1;
  enabled: boolean;
  /** True on installs from before 0.6 that still use the password they were shipped with. */
  seeded: boolean;
  /** Null until the first person to open the app chooses one. */
  password: PasswordRecord | null;
  /** Base32 TOTP secret once enrollment is confirmed; null otherwise. */
  totpSecret: string | null;
  /** SHA-256 hex hashes of unused one-time recovery codes. */
  recoveryCodes: string[];
  updatedAt: string;
}

// ── small crypto helpers ─────────────────────────────────────────────────────

function base32Encode(buf: Buffer): string {
  let bits = 0;
  let value = 0;
  let output = "";
  for (const byte of buf) {
    value = (value << 8) | byte;
    bits += 8;
    while (bits >= 5) {
      output += BASE32_ALPHABET[(value >>> (bits - 5)) & 31];
      bits -= 5;
    }
  }
  if (bits > 0) output += BASE32_ALPHABET[(value << (5 - bits)) & 31];
  return output;
}

function base32Decode(encoded: string): Buffer {
  const clean = encoded.toUpperCase().replace(/[^A-Z2-7]/g, "");
  let bits = 0;
  let value = 0;
  const out: number[] = [];
  for (const ch of clean) {
    value = (value << 5) | BASE32_ALPHABET.indexOf(ch);
    bits += 5;
    if (bits >= 8) {
      out.push((value >>> (bits - 8)) & 0xff);
      bits -= 8;
    }
  }
  return Buffer.from(out);
}

function hashPassword(password: string): PasswordRecord {
  const salt = randomBytes(16);
  const { keylen, ...cost } = SCRYPT_PARAMS;
  const hash = scryptSync(password, salt, keylen, cost);
  return { salt: salt.toString("hex"), hash: hash.toString("hex"), ...SCRYPT_PARAMS };
}

function verifyPasswordRecord(password: string, record: PasswordRecord): boolean {
  const expected = Buffer.from(record.hash, "hex");
  const actual = scryptSync(password, Buffer.from(record.salt, "hex"), record.keylen, {
    N: record.N,
    r: record.r,
    p: record.p,
  });
  return expected.length === actual.length && timingSafeEqual(expected, actual);
}

function sha256Hex(value: string): string {
  return createHash("sha256").update(value, "utf-8").digest("hex");
}

/** RFC 4226 HOTP for one time-step counter. */
function hotp(secret: Buffer, counter: number): string {
  const message = Buffer.alloc(8);
  message.writeBigUInt64BE(BigInt(counter));
  const digest = createHmac("sha1", secret).update(message).digest();
  const offset = (digest.readUInt8(digest.length - 1) & 0x0f) as number;
  const code = digest.readUInt32BE(offset) & 0x7fffffff;
  return String(code % 10 ** TOTP_DIGITS).padStart(TOTP_DIGITS, "0");
}

function verifyTotpCode(secretBase32: string, code: string): boolean {
  const digitsOnly = code.replace(/\D/g, "");
  if (digitsOnly.length !== TOTP_DIGITS) return false;
  const secret = base32Decode(secretBase32);
  if (secret.length === 0) return false;
  const counter = Math.floor(Date.now() / 1000 / TOTP_STEP_SECONDS);
  for (let drift = -TOTP_DRIFT_WINDOW; drift <= TOTP_DRIFT_WINDOW; drift += 1) {
    const expected = Buffer.from(hotp(secret, counter + drift), "utf-8");
    const actual = Buffer.from(digitsOnly, "utf-8");
    if (expected.length === actual.length && timingSafeEqual(expected, actual)) return true;
  }
  return false;
}

/** Recovery codes look like "ABCDE-23456"; comparison ignores case, spaces and hyphens. */
function normalizeRecoveryCode(input: string): string {
  return input.toUpperCase().replace(/[^A-Z2-7]/g, "");
}

function generateRecoveryCodes(): string[] {
  return Array.from({ length: RECOVERY_CODE_COUNT }, () => {
    const raw = base32Encode(randomBytes(10)).slice(0, 10);
    return `${raw.slice(0, 5)}-${raw.slice(5, 10)}`;
  });
}

// ── the service ──────────────────────────────────────────────────────────────

export class AppLockService extends EventEmitter {
  private data: AppLockFile;
  private consecutiveFailures = 0;
  private throttledUntil = 0;

  constructor(private readonly filePath = join(app.getPath("userData"), "applock.json")) {
    super();
    this.data = this.loadOrSeed();
  }

  // ── persistence ────────────────────────────────────────────────────────────

  private loadOrSeed(): AppLockFile {
    if (existsSync(this.filePath)) {
      try {
        const parsed = JSON.parse(readFileSync(this.filePath, "utf-8")) as AppLockFile;
        if (parsed.version === 1 && (parsed.password === null || parsed.password?.hash)) {
          return parsed;
        }
        console.error("[applock] unrecognized applock.json — re-seeding");
      } catch (error) {
        console.error("[applock] failed to read applock.json — re-seeding", error);
      }
    }

    const recoveryCodes = generateRecoveryCodes();
    const seeded: AppLockFile = {
      version: 1,
      enabled: true,
      seeded: false,
      password: null,
      totpSecret: null,
      recoveryCodes: recoveryCodes.map(normalizeRecoveryCode).map(sha256Hex),
      updatedAt: new Date().toISOString(),
    };
    this.persist(seeded);
    this.writeInitialRecoveryFile(recoveryCodes);
    return seeded;
  }

  private persist(next: AppLockFile): void {
    next.updatedAt = new Date().toISOString();
    mkdirSync(dirname(this.filePath), { recursive: true });
    writeFileSync(this.filePath, JSON.stringify(next, null, 2), { encoding: "utf-8" });
    this.data = next;
  }

  /** Mirrors the backend's INITIAL_ADMIN.txt pattern so a recovery path exists from day one. */
  private writeInitialRecoveryFile(codes: string[]): void {
    const path = join(dirname(this.filePath), "APP_LOCK_RECOVERY.txt");
    try {
      writeFileSync(
        path,
        "Mesh Share — app lock recovery codes\n" +
          "=====================================\n" +
          "Each code unlocks the app once if you forget the password.\n" +
          "Store them somewhere safe and delete this file.\n\n" +
          codes.join("\n") +
          "\n",
        { encoding: "utf-8" },
      );
      console.warn(`[applock] initial recovery codes written to ${path}`);
    } catch (error) {
      console.error("[applock] could not write recovery-code file", error);
    }
  }

  // ── queries ────────────────────────────────────────────────────────────────

  isEnabled(): boolean {
    return this.data.enabled;
  }

  getState(): AppLockState {
    return {
      enabled: this.data.enabled,
      totpEnabled: this.data.totpSecret !== null,
      recoveryCodesRemaining: this.data.recoveryCodes.length,
      usingInitialPassword: this.data.seeded,
      needsSetup: this.data.password === null,
    };
  }

  // ── unlock & verification ──────────────────────────────────────────────────

  /**
   * Verify any acceptable secret: the password, a 6-digit authenticator code, or a one-time
   * recovery code (which is spent on success). Shared by unlock and every settings change.
   */
  private verifySecret(secret: string): boolean {
    const input = secret.trim();
    if (!input) return false;

    if (this.data.password && verifyPasswordRecord(input, this.data.password)) return true;

    if (this.data.totpSecret && verifyTotpCode(this.data.totpSecret, input)) return true;

    const normalized = normalizeRecoveryCode(input);
    // Recovery codes are exactly 10 base32 chars; skip hashing anything else.
    if (normalized.length === 10) {
      const hashed = sha256Hex(normalized);
      if (this.data.recoveryCodes.includes(hashed)) {
        this.persist({
          ...this.data,
          recoveryCodes: this.data.recoveryCodes.filter((c) => c !== hashed),
        });
        return true;
      }
    }
    return false;
  }

  private throttleCheck(): AppLockAttemptResult | null {
    const waitMs = this.throttledUntil - Date.now();
    if (waitMs <= 0) return null;
    const retryInSeconds = Math.ceil(waitMs / 1000);
    return {
      ok: false,
      error: `Too many attempts. Try again in ${retryInSeconds}s.`,
      retryInSeconds,
    };
  }

  private registerFailure(): AppLockAttemptResult {
    this.consecutiveFailures += 1;
    if (this.consecutiveFailures >= THROTTLE_FREE_ATTEMPTS) {
      const exponent = this.consecutiveFailures - THROTTLE_FREE_ATTEMPTS;
      const delay = Math.min(THROTTLE_BASE_MS * 2 ** exponent, THROTTLE_MAX_MS);
      this.throttledUntil = Date.now() + delay;
      return {
        ok: false,
        error: `Wrong password or code. Locked for ${Math.ceil(delay / 1000)}s.`,
        retryInSeconds: Math.ceil(delay / 1000),
      };
    }
    return { ok: false, error: "Wrong password or code. Try again." };
  }

  /** Run `action` only when not throttled and `current` verifies; else the failure result. */
  private withVerified(
    current: string,
    action: () => AppLockAttemptResult,
  ): AppLockAttemptResult {
    if (this.data.password === null) return { ok: false, error: "Choose an app password first." };
    const throttled = this.throttleCheck();
    if (throttled) return throttled;
    if (!this.verifySecret(current)) return this.registerFailure();
    this.consecutiveFailures = 0;
    return action();
  }

  /** Choose the first password and open the app. Works once; afterwards use changePassword. */
  setup(password: string): AppLockAttemptResult {
    if (this.data.password !== null) return { ok: false, error: "A password is already set." };
    if (password.trim().length < MIN_PASSWORD_LENGTH) {
      return { ok: false, error: `Use at least ${MIN_PASSWORD_LENGTH} characters.` };
    }
    this.persist({ ...this.data, password: hashPassword(password.trim()) });
    this.emit("unlocked");
    return { ok: true };
  }

  unlock(secret: string): AppLockAttemptResult {
    return this.withVerified(secret, () => {
      this.emit("unlocked");
      return { ok: true };
    });
  }

  // ── settings mutations (all re-verify a current secret first) ─────────────

  changePassword(current: string, next: string): AppLockAttemptResult {
    // Trimmed like every secret typed to unlock, or stray spaces would lock the owner out.
    const password = next.trim();
    if (password.length < MIN_PASSWORD_LENGTH) {
      return {
        ok: false,
        error: `New password must be at least ${MIN_PASSWORD_LENGTH} characters.`,
      };
    }
    return this.withVerified(current, () => {
      this.persist({ ...this.data, password: hashPassword(password), seeded: false });
      return { ok: true };
    });
  }

  setEnabled(enabled: boolean, current: string): AppLockAttemptResult {
    return this.withVerified(current, () => {
      this.persist({ ...this.data, enabled });
      return { ok: true };
    });
  }

  /** Pending secret between totpBegin and totpEnable (not persisted until confirmed). */
  private pendingTotpSecret: string | null = null;

  totpBegin(current: string): AppLockTotpBeginResult {
    const verified = this.withVerified(current, () => ({ ok: true }));
    if (!verified.ok) return verified;
    this.pendingTotpSecret = base32Encode(randomBytes(20));

    // Standard otpauth Key URI (github.com/google/google-authenticator/wiki/Key-Uri-Format):
    //   otpauth://totp/Issuer:account?secret=...&issuer=Issuer&algorithm=SHA1&digits=6&period=30
    // The label is "Issuer:account" and issuer is repeated as a param — Google Authenticator,
    // Authy, Microsoft Authenticator and 1Password all read this shape. The account carries the
    // machine name so several Mesh Share PCs stay distinguishable in the same app.
    const issuer = "Mesh Share";
    const account = `App Lock @ ${hostname() || "this PC"}`;
    const label = encodeURIComponent(`${issuer}:${account}`);
    const params = new URLSearchParams({
      secret: this.pendingTotpSecret,
      issuer,
      algorithm: "SHA1",
      digits: String(TOTP_DIGITS),
      period: String(TOTP_STEP_SECONDS),
    });
    // URLSearchParams renders spaces as "+"; otpauth parsers expect "%20" in the issuer.
    const query = params.toString().replace(/\+/g, "%20");
    return {
      ok: true,
      secret: this.pendingTotpSecret,
      otpauthUri: `otpauth://totp/${label}?${query}`,
    };
  }

  totpEnable(code: string): AppLockAttemptResult {
    if (!this.pendingTotpSecret) return { ok: false, error: "Start authenticator setup first." };
    if (!verifyTotpCode(this.pendingTotpSecret, code)) {
      return { ok: false, error: "That code didn't match — check the app and try again." };
    }
    this.persist({ ...this.data, totpSecret: this.pendingTotpSecret });
    this.pendingTotpSecret = null;
    return { ok: true };
  }

  totpDisable(current: string): AppLockAttemptResult {
    return this.withVerified(current, () => {
      this.persist({ ...this.data, totpSecret: null });
      return { ok: true };
    });
  }

  regenerateRecoveryCodes(current: string): AppLockRecoveryCodesResult {
    const verified = this.withVerified(current, () => ({ ok: true }));
    if (!verified.ok) return verified;
    const codes = generateRecoveryCodes();
    this.persist({
      ...this.data,
      recoveryCodes: codes.map(normalizeRecoveryCode).map(sha256Hex),
    });
    return { ok: true, codes };
  }
}
