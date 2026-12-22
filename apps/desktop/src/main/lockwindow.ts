import { join } from "node:path";
import { BrowserWindow } from "electron";

/**
 * The lock screen shown before the main window when the app lock is enabled. It is a tiny
 * self-contained page (inline HTML via a data: URL) so it needs neither the backend nor the
 * web build — the app can be unlocked even while the server is still booting. It talks to
 * the main process only through the same typed preload bridge as the main window.
 */

const LOCK_PAGE_HTML = /* html */ `<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <meta http-equiv="Content-Security-Policy"
        content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'" />
  <title>Mesh Share — Locked</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    html, body { height: 100%; }
    body {
      display: grid; place-items: center;
      background: #0a0d14; color: #e6e9f0;
      font-family: "Segoe UI", system-ui, sans-serif;
      -webkit-user-select: none; user-select: none;
    }
    .card { width: 340px; text-align: center; }
    .logo {
      width: 56px; height: 56px; margin: 0 auto 14px;
      display: grid; place-items: center; border-radius: 16px;
      background: rgba(88, 101, 242, 0.15); font-size: 26px;
    }
    h1 { font-size: 18px; font-weight: 600; letter-spacing: 0.2px; }
    p.sub { margin-top: 6px; font-size: 13px; color: #8b93a7; }
    form { margin-top: 18px; display: flex; flex-direction: column; gap: 10px; }
    input {
      width: 100%; padding: 11px 12px; border-radius: 10px;
      border: 1px solid #262c3d; background: #11141d; color: #e6e9f0;
      font-size: 14px; outline: none; text-align: center;
    }
    input:focus { border-color: #5865f2; }
    button {
      padding: 11px 12px; border: 0; border-radius: 10px; cursor: pointer;
      background: #5865f2; color: white; font-size: 14px; font-weight: 600;
    }
    button:disabled { opacity: 0.5; cursor: default; }
    .error { min-height: 18px; margin-top: 10px; font-size: 12.5px; color: #f04747; }
    .hint { margin-top: 14px; font-size: 12px; color: #626b80; line-height: 1.5; }
  </style>
</head>
<body>
  <div class="card">
    <div class="logo">🔒</div>
    <h1 id="title">Mesh Share is locked</h1>
    <p class="sub" id="sub">Enter the app password to open it on this PC.</p>
    <form id="form">
      <input id="secret" type="password" autofocus autocomplete="off"
             placeholder="App password" aria-label="App password or code" />
      <input id="repeat" type="password" autocomplete="off" hidden
             placeholder="Repeat password" aria-label="Repeat password" />
      <button id="unlock" type="submit">Unlock</button>
    </form>
    <div class="error" id="error"></div>
    <p class="hint" id="hint">
      Forgot it? A 6-digit code from your authenticator app or a one-time
      recovery code works here too.
    </p>
  </div>
  <script>
    const form = document.getElementById("form");
    const input = document.getElementById("secret");
    const button = document.getElementById("unlock");
    const error = document.getElementById("error");
    const repeat = document.getElementById("repeat");
    let countdownTimer = null;
    let choosing = false;

    // First run: nobody has a password yet, so ask for one instead.
    window.meshshare.applock.getState().then((state) => {
      if (!state.needsSetup) return;
      choosing = true;
      repeat.hidden = false;
      document.getElementById("title").textContent = "Choose an app password";
      document.getElementById("sub").textContent = "You'll need it to open Mesh Share on this PC.";
      document.getElementById("hint").textContent =
        "At least 8 characters. Other people connect with their own accounts and never need this one.";
      input.placeholder = "New password";
      input.setAttribute("aria-label", "New password");
      button.textContent = "Save and open";
    });

    function startCountdown(seconds) {
      let remaining = seconds;
      button.disabled = true;
      clearInterval(countdownTimer);
      const tick = () => {
        if (remaining <= 0) {
          clearInterval(countdownTimer);
          button.disabled = false;
          error.textContent = "";
          return;
        }
        error.textContent = "Too many attempts — wait " + remaining + "s.";
        remaining -= 1;
      };
      tick();
      countdownTimer = setInterval(tick, 1000);
    }

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (button.disabled || !input.value) return;
      if (choosing && input.value !== repeat.value) {
        error.textContent = "The passwords don't match.";
        return;
      }
      button.disabled = true;
      try {
        const { applock } = window.meshshare;
        const result = await (choosing ? applock.setup(input.value) : applock.unlock(input.value));
        if (result.ok) {
          error.textContent = "";
          button.textContent = "Unlocked ✓";
          return; // main process swaps this window for the app
        }
        input.value = "";
        repeat.value = "";
        input.focus();
        if (result.retryInSeconds) {
          startCountdown(result.retryInSeconds);
        } else {
          error.textContent = result.error || "Wrong password or code.";
          button.disabled = false;
        }
      } catch {
        error.textContent = "Something went wrong — try again.";
        button.disabled = false;
      }
    });
  </script>
</body>
</html>`;

export function createLockWindow(): BrowserWindow {
  const window = new BrowserWindow({
    width: 460,
    height: 560,
    resizable: false,
    maximizable: false,
    fullscreenable: false,
    show: false,
    backgroundColor: "#0a0d14",
    title: "Mesh Share — Locked",
    autoHideMenuBar: true,
    webPreferences: {
      preload: join(__dirname, "../preload/index.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  });

  window.once("ready-to-show", () => window.show());
  // The lock page is self-contained; never allow navigation or new windows from it.
  window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  window.webContents.on("will-navigate", (event) => event.preventDefault());

  void window.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(LOCK_PAGE_HTML)}`);
  return window;
}
