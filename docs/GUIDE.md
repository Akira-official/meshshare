# Mesh Share guide

[Back to the README](../README.md)

> **Your Files. Your Network. Your Rules.**
>
> A self-hosted, local-first file-sharing platform for organizations — built to replace Windows
> File Sharing (SMB) with modern roles, permissions, versioning, sharing and auditing.
>
> _Made by **Vyoma Group**._

Mesh Share runs entirely inside your local network. **No cloud. No internet dependency. No
external accounts.** One machine (the "server PC") hosts everything; every other PC connects with
just a web browser.

---

## Table of contents

1. [What it is](#1-what-it-is)
2. [How it works (architecture)](#2-how-it-works-architecture)
3. [Complete feature list](#3-complete-feature-list)
4. [Technology stack](#4-technology-stack)
5. [Project structure](#5-project-structure)
6. [Prerequisites](#6-prerequisites)
7. [Install & run](#7-install--run)
8. [Build the Windows installer](#8-build-the-windows-installer)
9. [First login & LAN access](#9-first-login--lan-access)
10. [Roles & permissions](#10-roles--permissions)
11. [Feature deep-dives](#11-feature-deep-dives)
12. [Security model](#12-security-model)
13. [API reference](#13-api-reference)
14. [Configuration (environment variables)](#14-configuration-environment-variables)
15. [Data directory layout](#15-data-directory-layout)
16. [Testing](#16-testing)
17. [What's verified vs. manual](#17-whats-verified-vs-manual)
18. [Roadmap](#18-roadmap)

---

## 1. What it is

Mesh Share is like **Google Drive + Windows File Sharing + a Discord-style role system**, but it
lives entirely on **your** hardware and **your** LAN.

**Core philosophy:**

- Nothing leaves the local network — no cloud database, no cloud storage, no third-party APIs.
- Everything is stored locally: users, roles, permissions, files, versions, comments, logs,
  sessions, share links, configuration, backups.
- Works fully **offline**. The *only* thing that ever touches the internet is the optional
  software auto-update check (see [Auto-update](#auto-update)).

**Who it's for:** offices, companies, schools/colleges, news & media organizations, studios,
government offices, and home labs.

**Platforms:** the server runs on **Windows**. Clients use a desktop browser
(**Chrome / Edge / Firefox**). No mobile/tablet — desktop experience only.

---

## 2. How it works (architecture)

```
            ┌──────────────────── SERVER PC (you install the app here) ───────────────┐
            │                                                                          │
            │   Mesh Share.exe  (Electron desktop host)                                │
            │      ├── spawns & supervises → FastAPI backend  (port 8765)              │
            │      │                              ├── SQLite database                  │
            │      │                              ├── native file storage on disk      │
            │      │                              └── (optional) secure mirror drive    │
            │      ├── native window → the full React UI                               │
            │      ├── native folder picker (choose the mirror drive)                  │
            │      └── opportunistic auto-update (only when internet is available)      │
            └──────────────────────────────┬───────────────────────────────────────────┘
                                           │  LAN  (http://meshshare.local:8765)
              ┌────────────────────────────┼────────────────────────────┐
        Browser PC 1                  Browser PC 2                  Browser PC 3
     (Chrome / Edge / Firefox — nothing to install on client machines)
```

- **You install ONE desktop app** on the server PC. It runs the whole system — backend, database,
  file storage, and a native window with the full UI.
- **Everyone else uses a browser.** They open `http://meshshare.local:8765` and log in. No install.
- The **same React UI** is used by the desktop window *and* the LAN browsers, served by the
  backend so there's a single codebase for everyone.

---

## 3. Complete feature list

Everything below is **built and working**. The backend is covered by an automated test suite
(**0 tests, all passing**), and the desktop app lock has its own automated suite
(`npm test` in `apps/desktop`).

### Authentication & sessions
- Username/password login with **Argon2id** password hashing.
- **JWT access tokens** + **rotating opaque refresh tokens** (stored only as hashes).
- Remember-me, multiple simultaneous sessions, per-session listing, session expiry & revocation.
- Change-password (signs out other devices), admin password reset.
- Login **rate-limiting / lockout** to stop brute-forcing.
- Everyone can **change their own password**, which signs out their other devices.

### Open network by default (optional device gate)
- **Default: open LAN.** Anyone on the same network signs in with just their username &
  password — like classic local sharing, but with none of Windows' guest-account blocks.
- Admins can optionally flip on **device approval** (Devices page, persisted across restarts):
  then a machine must be approved before *any* account can sign in from it.
- The server PC itself (loopback) is always trusted so the Owner can bootstrap.
- When the gate is on, new devices show a live **"waiting for approval"** screen; admins
  approve/block/remove devices.

### Desktop app lock (server PC)
- Opening the **Mesh Share app itself** requires a local app password — others can use the PC,
  but can't open Mesh Share. LAN clients are unaffected (the server keeps serving them).
- Password is changeable in-app (**Security → App lock**); stored only as an **scrypt hash**.
- **Google Authenticator backup**: enroll a TOTP secret (QR or manual key); a 6-digit code
  unlocks the app if the password is forgotten.
- **8 one-time recovery codes** (written to `APP_LOCK_RECOVERY.txt` on first run, regenerable
  in-app). Unlock attempts are **throttled** against brute-force.

### Enterprise RBAC (Discord-style)
- **Bitwise permissions** (21 capabilities), 8 default roles + unlimited custom roles.
- **Role hierarchy guardrails** — you can't create/assign a role above your own rank, and only an
  administrator can grant the administrator permission (no privilege escalation).
- Global role permissions **and** folder-level permissions that **inherit down the tree**.
- **Who can open it** (folder menu): limit a folder and everything inside to chosen people and
  roles, each with view-only or full editing. Others don't see it in lists, search or recent files.

### File manager
- Folders & files, **drag-and-drop** of files or whole folders, and an upload panel with speed and
  time left that stays visible across pages.
- **Resumable uploads** — if the network drops, the PC sleeps or the server restarts, an upload
  waits and continues from where it stopped.
- Download, rename, move (files **and** folders, with cycle-prevention), delete to **Trash** (undo, restore, empty).
- Sort by name, size or date; select several items to move, delete or download.
- **Automatic versioning** — every overwrite keeps the previous content; one-click **restore**.
- **In-browser preview** — images, video, audio, PDF, text/markdown/code (no download needed).
- The **largest allowed file** (10 GB by default) can be changed on the Storage page.
- **Local search** across file & folder names (permission-filtered).
- **Traversal-safe storage** — blobs are addressed by internal IDs, so path-traversal is
  impossible by construction.

### Shared drives (no upload)
- **Files > Share a drive**, in the app on the server PC, shares a disk or a folder exactly where it is.
  Nothing is copied, so it takes no extra space and changes on the disk show at once.
- **View and download only**, for owners too. "Who can open it" works as for any folder.
- Never served: hidden, system and dot-named items, links that lead elsewhere, and Mesh Share's own
  data, file store and mirror. The drive with Windows on it can only be shared folder by folder.
- An unplugged drive says so and works again when it is back. Sharing the same place twice is refused
  and leaves the running share alone. **Stop sharing** never touches the files.
- Search on the Files page finds a shared drive by name, not the files inside it. Backups and the mirror
  don't include what's on it.

### Stable address & Windows networking
- The server announces **`meshshare.local`** on the LAN and re-announces it when its IP changes, so
  saved addresses keep working. **Connect a PC** lists every way in, with a QR code.
- Always uses port **8765** when it can (it waits for it at startup instead of picking a random one).
- The installer adds one **Windows Firewall** rule for private networks only; **Connect a PC**
  detects a missing or blocking rule and repairs it (Windows asks for administrator approval).
- Closing the window keeps the server running in the tray. **Quit** there stops sharing.
- Prevents automatic sleep while running, and can start with Windows (off by default).

### Share links
- Create a public link to a file with any mix of: **password** (Argon2), **expiry**,
  **download limit**, or **view-only** (preview, no download).
- Recipients open `/s/<token>` — a clean page, no login required.
- Download limit is enforced **atomically** (can never be exceeded, even under concurrency);
  password attempts are **rate-limited**; passwords never appear in URLs (two-step signed-token
  download flow). Revoked links are indistinguishable from non-existent ones.

### Backup & restore
- **One-click backup** of the entire system (database + files + versions + config) into a single
  downloadable `.zip`.
- Import a backup file, and **one-click restore** — which takes an automatic *safety backup* of
  the current state first (so restores are always reversible).
- Archive extraction is **hardened against zip-slip / path traversal**.

### Automatic backup scheduler
- **Hourly / daily / weekly** at a configurable time, with **retention** (auto-prunes old
  scheduled backups). Runs on a background thread; shows last run, next run, and status.

### Storage location (pick your disk)
- Choose **which disk/folder holds your files** in one click (native folder picker) — keep the
  app + database on the system drive while big user files live on a roomy data disk.
- Changing it **migrates existing files** to the new location automatically; one click resets to
  the default. Loopback-locked (server-PC only), like the mirror.

### Secure mirror drive (optional)
- Point Mesh Share at a **separate drive on the server PC**; every stored file is copied there in
  real time as a protective second copy.
- **Never served over the LAN** (no read endpoint) — only openable at the server PC.
- Settings are **loopback-locked** (configurable only on the server PC, with a native folder
  picker in the desktop app). Full-resync action to seed a newly-connected drive.

### Fast transfers
- Uploads stream **straight to disk in a single write** (a raw-body endpoint), instead of the
  double-write a multipart form incurs.
- Downloads are **never gzip-wasted**: compression is applied only to text/JSON (the SPA bundle,
  API responses), while file blobs & media stream through untouched — preserving HTTP **range
  requests** so video/audio seek and resumable downloads work. Large I/O uses 4 MiB buffers.

### Monitoring dashboard
- Live host (server PC) **CPU / per-core / RAM / disk / temperature / process count**, plus live
  **network throughput** — real upload/download **speed** (MB/s), not just cumulative totals.
- Refreshes every second. Gated behind the `VIEW_MONITORING` permission — the admin grants it
  only to trusted staff, so nobody overloads the server PC unnoticed.

### Activity & audit log
- **Everything is logged** — logins, permission changes, and every file movement (upload,
  download, preview, delete, move, rename, version restore, share access) with the acting user,
  timestamp, and **originating IP**.
- Filterable, paginated viewer. File-access logs are written *after* the response (a background
  task), so large transfers never wait on the log write.

### Live notifications (WebSockets)
- Device-approval requests and uploads **pop up in real time** as toasts + a bell with an unread
  badge — targeted by permission (e.g. approvals only reach `MANAGE_DEVICES` holders).
- Auto-reconnecting, cookie-authenticated.

### Auto-update
- The desktop app checks this project's GitHub Releases **only when the server PC has internet**, shows an
  **"Update available"** banner, and lets you download & install. Installing restarts the server, so the site is away for a moment.
  Offline → it silently skips. Versions before 0.7.0 can't do this: install 0.7.0 or later by hand once.
- **Restart & install** waits until no upload or download is running. **Install now** skips the wait.
- This is the single sanctioned online feature; **no user data ever travels over the internet**.

### Hardening (throughout)
- Content-Security-Policy + security headers, gzip, SameSite cookies, CORS locked to private IP
  ranges, input validation, rate limiting.

---

## 4. Technology stack

| Layer     | Choice                                                                    |
| --------- | ------------------------------------------------------------------------- |
| Desktop   | **Electron** + electron-updater + electron-vite + electron-builder        |
| Frontend  | **React 18**, TypeScript, Vite, TailwindCSS, TanStack Query, React Router, Framer Motion, Lucide icons |
| Backend   | **FastAPI**, SQLAlchemy 2.0, Alembic, Uvicorn, WebSockets, psutil         |
| Database  | **SQLite** (default) · PostgreSQL (optional)                              |
| Storage   | Native file system (no object storage)                                    |
| Security  | Argon2id (argon2-cffi), PyJWT                                             |
| Packaging | **PyInstaller** (freezes the backend into the installer)                  |
| Tooling   | **pnpm** (JavaScript) · **uv** (Python)                                    |

---

## 5. Project structure

```
meshshare/
├── package.json                    # root pnpm workspace + scripts
├── pnpm-workspace.yaml
├── README.md
├── docs/                           # this guide and screenshots
│
├── apps/
│   ├── desktop/                    # Electron host (TypeScript)
│   │   ├── src/main/               # main process: boots backend, window, updater, IPC, folder picker
│   │   ├── src/preload/            # secure bridge exposed to the UI
│   │   ├── electron.vite.config.ts
│   │   └── electron-builder.yml    # Windows installer config + update feed
│   │
│   ├── server/                     # FastAPI backend (Python, uv)
│   │   ├── app/
│   │   │   ├── core/               # config, paths, database, security, logging, ratelimit, time
│   │   │   ├── models/             # SQLAlchemy models (user, storage, device, share, mirror, schedule, log)
│   │   │   ├── schemas/            # Pydantic request/response schemas
│   │   │   ├── services/           # business logic (auth, rbac, files, storage, permissions,
│   │   │   │                       #   backup, backup_scheduler, mirror, share, notifications, audit)
│   │   │   ├── api/routes/         # HTTP + WebSocket endpoints (one file per feature)
│   │   │   ├── db/                 # bootstrap + default-role/owner seeding
│   │   │   ├── migrations/         # Alembic (for production schema management)
│   │   │   └── main.py             # app factory + lifespan (starts scheduler, mirror, notifications)
│   │   ├── packaging/              # PyInstaller spec
│   │   ├── tests/                  # pytest suite (0 tests)
│   │   └── pyproject.toml
│   │
│   └── web/                        # React UI (TypeScript, Vite)
│       └── src/
│           ├── components/         # layout (sidebar, top bar), UI primitives, modal
│           ├── features/           # feature-first: auth, dashboard, files, admin (users/roles),
│           │                       #   devices, monitoring, logs, backup, mirror, share, notifications
│           ├── hooks/              # useDesktop, useDebouncedValue
│           └── lib/                # http client, utils
│
├── packages/
│   └── shared/                     # shared TypeScript contracts (desktop ↔ UI IPC + types)
│
└── data/                          # runtime state (git-ignored) — created on first run
```

---

## 6. Prerequisites

Install these on the machine where you'll **run or build** Mesh Share:

- **[Node.js](https://nodejs.org/)** ≥ 20 (LTS)
- **[pnpm](https://pnpm.io/)** ≥ 9  (enable via `corepack enable`)
- **[Python](https://www.python.org/)** ≥ 3.11  (3.11 or 3.12 recommended for packaging)
- **[uv](https://docs.astral.sh/uv/)** (Python package manager)

> Client PCs (the ones that just use a browser) need **none** of this — only the server PC does,
> and once you build the installer even the server PC only needs the `.exe`.

### Install the tools on Windows (one time)

```powershell
winget install OpenJS.NodeJS.LTS
winget install Python.Python.3.12
winget install astral-sh.uv
```

Close and reopen PowerShell, then enable pnpm:

```powershell
corepack enable
corepack prepare pnpm@latest --activate
```

Verify:

```powershell
node -v ; pnpm -v ; python --version ; uv --version
```

---

## 7. Install & run

From the project root:

```powershell
# 1) Install the JavaScript packages (desktop + web + shared)
pnpm install

# 2) Install the Python backend packages
cd apps\server
uv sync

# 3) Run everything — opens the desktop window on the login screen
cd (git rev-parse --show-toplevel)
pnpm dev
```

`pnpm dev` starts the Vite UI dev server **and** the Electron host. The host launches the FastAPI
backend, waits until it's healthy, then opens the window.

**Demo the auto-update banner** with no release server:

```powershell
$env:MESHSHARE_SIMULATE_UPDATE = "1"
pnpm dev:desktop
```

### Useful root scripts

| Command                 | What it does                                            |
| ----------------------- | ------------------------------------------------------- |
| `pnpm dev`              | Run the UI + desktop host (host boots the backend)      |
| `pnpm dev:web`          | Run only the Vite UI dev server                         |
| `pnpm dev:server`       | Run only the backend (`uv run meshshare-server`)        |
| `pnpm build:web`        | Build the React UI to static files                      |
| `pnpm typecheck`        | Type-check all TypeScript packages                      |
| `pnpm lint` / `format`  | Lint / Prettier-format                                  |

---

## 8. Build the Windows installer

The short way is `powershell -ExecutionPolicy Bypass -File scripts/build-installer.ps1`. To do it by
hand, run these **in order** from the project root (the first build downloads Electron/NSIS tools, so it
needs internet once):

```powershell
# 1) Build the React UI
pnpm run build:web

# 2) Freeze the backend into a standalone folder of .exe + dependencies
cd apps\server
uv run pyinstaller packaging\meshshare-server.spec --noconfirm

# 3) Bundle the built UI next to the frozen backend
cd (git rev-parse --show-toplevel)
New-Item -ItemType Directory -Force apps\server\dist\meshshare-server\web | Out-Null
Copy-Item apps\web\dist\* apps\server\dist\meshshare-server\web -Recurse -Force

# 4) Build the installer
cd (git rev-parse --show-toplevel)
pnpm --filter=@meshshare/desktop run package
```

**Output:**

```
apps\desktop\release\Mesh-Share-Setup-<version>.exe
```

Double-click that `.exe` on the server PC to install. It bundles the backend, so the server PC
does **not** need Python or Node installed — only the *build* machine does.

> If step 2 says `pyinstaller not found`, run `uv sync --group dev` in `apps\server` first.

### Releasing an update

1. Set the new version in `package.json`, `apps/desktop/package.json`, `apps/server/pyproject.toml` and
   `apps/server/app/__init__.py`, then run `uv lock` in `apps/server`.
2. Write what changed in `docs/releases/v<version>.md`.
3. Push to `main`. Once the checks pass, GitHub builds the installer and creates a **draft** release.
4. Publish the draft. Installed copies offer the update within about 6 hours, or shortly after a restart.

Pushing again before you publish replaces the draft. If you fork Mesh Share, set your own repository
under `publish` in [`apps/desktop/electron-builder.yml`](../apps/desktop/electron-builder.yml).

---

## 9. First login & LAN access

On first run, Mesh Share creates an **Owner** account with a **randomly generated password** and
writes the credentials to:

```
C:\ProgramData\MeshShare\INITIAL_ADMIN.txt      (installed app)
data\INITIAL_ADMIN.txt             (dev run)
```

1. Open the desktop app on the server PC (or `http://127.0.0.1:8765`), sign in as `admin` using
   that password, and **change it immediately**, then delete the file.
2. Create users and assign roles from **Users** / **Roles**.
3. **Other PCs** open `http://meshshare.local:8765` in a browser. This name keeps working when the
   server's IP address changes.

**If the name doesn't open** (some routers and guest Wi-Fi block names between devices), use the
PC-name or IP address shown under **Connect a PC**. To keep an IP address from changing, reserve it
for the server PC in the router's DHCP settings.

**If nothing opens from other PCs**, open **Connect a PC** in the desktop app on the server PC. It
says whether Windows Firewall is blocking connections and can fix it.

---

## 10. Roles & permissions

### The 21 permissions (bitwise, Discord-style)

| Group          | Permissions                                                                                  |
| -------------- | -------------------------------------------------------------------------------------------- |
| Files          | `VIEW`, `UPLOAD`, `DOWNLOAD`, `DELETE`, `RENAME`, `MOVE`, `COPY`, `SHARE`, `COMMENT`, `RESTORE_VERSION` |
| Folders        | `CREATE_FOLDER`, `DELETE_FOLDER`                                                              |
| Administration | `MANAGE_USERS`, `MANAGE_ROLES`, `MANAGE_PERMISSIONS`, `MANAGE_STORAGE`, `MANAGE_SERVER`, `MANAGE_BACKUP`, `MANAGE_DEVICES`, `VIEW_MONITORING` |
| Super          | `ADMINISTRATOR` (implies **all** permissions)                                                |

### The 8 default roles

| Role          | Rank | Summary                                                        |
| ------------- | ---- | ------------------------------------------------------------- |
| Owner         | 100  | `ADMINISTRATOR` — full control of the server and all data      |
| Administrator | 90   | Full file control + all management (users, roles, storage, server, backup, devices, monitoring) |
| Manager       | 70   | Full file control + manage storage + view monitoring          |
| HR            | 50   | Create / edit / organize files & folders                      |
| Editor        | 40   | Create / edit / organize files                                |
| Staff         | 30   | View, upload, download, comment, create folders               |
| Viewer        | 20   | Read-only: view + download                                    |
| Guest         | 10   | View only                                                     |

Create **unlimited custom roles** with any permission mix in the **Roles** screen. System roles
can be re-coloured / re-described but their permissions are locked so they can't be broken.

---

## 11. Feature deep-dives

### Authentication & sessions
Passwords are hashed with Argon2id. On login the server issues a short-lived **access** JWT (cookie
`ms_access`) and a long-lived opaque **refresh** token (cookie `ms_refresh`, stored only as a
SHA-256 hash server-side). Refresh tokens **rotate** on every use, so a stolen token is
invalidated the moment the real client refreshes. Changing your password revokes all other
sessions.

### Device authorization (off by default — open network)
By default Mesh Share runs in **open-network mode**: any device on the LAN can sign in with a
valid username & password, so it behaves like local file sharing should — no per-device
ceremony, no Windows-style "guest accounts can't access shares" errors. Flipping the toggle on
the **Devices** page (or setting `MESHSHARE_REQUIRE_DEVICE_APPROVAL=true`) enables the gate:
new machines are recorded **pending** and refused (even with correct credentials) until an
admin approves them; a live "waiting for approval" screen polls status. The server PC itself
(loopback) is always auto-approved. The UI choice is persisted in `runtime_settings.json` and
survives restarts.

### Desktop app lock
The Electron host shows a **lock screen before the UI opens**: the app password (chosen the
first time it opens, changeable under **Security → App lock**) is required to open the app on the
server PC. The backend still starts and serves LAN browsers while locked — the lock gates
only the local window. Three ways in, tried automatically from one input box:

1. the **app password** (stored as an scrypt hash in `applock.json`, never plaintext),
2. a **6-digit Google Authenticator code** (standard TOTP; enrollment shows a QR + manual key),
3. a **one-time recovery code** (8 generated on first run into `APP_LOCK_RECOVERY.txt` next to
   `applock.json`; regenerate anytime from the app).

Forgot the password? Unlock with an authenticator or recovery code — either also counts as the
"current password" when setting a new one, so you can recover fully in-app. Last resort, at the
server PC: delete `applock.json` (in `%APPDATA%` under the app's data folder) and the next
person to open the app chooses a new password. Failed attempts are throttled with exponential backoff.

### File manager & versioning
Files live in folders; each stored blob is content-addressed by an internal UUID (never by the
user's filename), so directory-traversal can't happen. Re-uploading a file with the same name keeps
the old content as a **version**; the **version history** dialog restores any prior version
(snapshotting the current one first). Preview streams the file inline for images/video/audio/PDF/
text without counting as a download.

### Share links
`POST /api/files/{id}/shares` (needs `SHARE`) creates a link. The public flow is: view metadata →
`authorize` with the password (rate-limited) → receive a **short-lived signed token** → stream the
file with that token. Downloads consume a slot via a single atomic `UPDATE ... WHERE
download_count < max`, so the limit is never exceeded. View-only links allow preview but block
download.

### Backup & restore + scheduler
A backup is a `.zip` containing a **consistent SQLite snapshot** (via SQLite's online-backup API) +
the storage & versions trees + config. Restore replaces everything live (and re-seeds the DB via
the same API), after taking a safety backup first. The **scheduler** (Backup page) runs backups
hourly/daily/weekly and prunes old scheduled backups to your retention count.

### Secure mirror drive
Configure a target drive (loopback-only, `MANAGE_STORAGE`). Every stored blob is queued and copied
there by a background worker — so uploads never wait — into `<mirror>/storage/<same-path>`. The
mirror has **no read endpoint**, so LAN clients can't reach it. A **resync** copies any
pre-existing files.

### Monitoring
`GET /api/monitoring` (needs `VIEW_MONITORING`) returns live CPU/RAM/disk/temperature/network from
the server PC via psutil. The dashboard polls it every 2 seconds. Temperature degrades gracefully
where the OS doesn't expose sensors (common on Windows).

### Activity & audit log
Every meaningful action writes to the `audit_logs` table with actor, IP (X-Forwarded-For aware),
target, and message. The **Activity** screen filters by category/text and paginates. Download and
preview logs are written in a **background task after the response**, keeping big transfers fast.

### Live notifications
The UI opens a WebSocket to `/ws` (authenticated by the access cookie). The server pushes targeted
events — e.g. a new device pending (to `MANAGE_DEVICES` holders) or a file uploaded (to
`MANAGE_SERVER` holders) — which appear as toasts and in the bell dropdown. The socket
auto-reconnects.

---

## 12. Security model

Mesh Share is built for organizations with valuable files (e.g. a media channel), so security is
first-class:

- **Passwords:** Argon2id hashing; timing-equalized login so unknown usernames don't leak.
- **Sessions:** JWT access + rotating refresh (hashed at rest); expiry & revocation.
- **Device gate:** unknown machines can't sign in until an admin approves them.
- **RBAC:** bitwise permissions enforced on **every** endpoint; role-hierarchy guardrails prevent
  privilege escalation; folder-level permissions with inheritance; read-only / hidden folders.
- **Storage:** blobs addressed by internal UUID → directory-traversal impossible; backup/restore
  extraction is **zip-slip hardened**.
- **Sharing:** rate-limited passwords, atomic download-limit enforcement, short-lived signed
  download tokens (no passwords in URLs), revoked links return 404.
- **Mirror drive:** never exposed over the LAN; config is **loopback-locked** (server PC only,
  using the real socket IP — not a spoofable header).
- **Transport & app:** Content-Security-Policy + security headers, gzip, SameSite cookies, CORS
  locked to private IP ranges, login rate-limiting.
- **Auditing:** full IP-traced trail of who did what, including every download.

Cookies default to non-Secure because LAN traffic is usually plain HTTP; set
`MESHSHARE_COOKIE_SECURE=true` if you put the server behind HTTPS.

---

## 13. API reference

All REST endpoints are under `/api`. The WebSocket is at `/ws`. Unless noted, endpoints require an
authenticated session; the permission needed is in the right column.

### Auth — `/api/auth`
| Method | Path             | Purpose                          | Auth        |
| ------ | ---------------- | -------------------------------- | ----------- |
| POST   | `/login`         | Sign in (device-gated)           | public      |
| POST   | `/refresh`       | Rotate tokens                    | refresh cookie |
| POST   | `/logout`        | Sign out (revoke session)        | session     |
| GET    | `/me`            | Current user + permissions       | session     |
| POST   | `/password`      | Change own password              | session     |
| GET    | `/sessions`      | List active sessions             | session     |

### Users — `/api/users` (needs `MANAGE_USERS`)
`GET /` · `POST /` · `GET /{id}` · `PATCH /{id}` · `POST /{id}/password` · `DELETE /{id}`

### Roles — `/api/roles`
`GET /` (any user) · `GET /permissions/catalog` (any user) · `POST /` · `PATCH /{id}` ·
`DELETE /{id}` (create/edit/delete need `MANAGE_ROLES`)

### Devices — `/api/devices`
`GET /me` (public — your own device status) · `GET /` · `POST /{id}/approve` · `POST /{id}/block` ·
`DELETE /{id}` (management needs `MANAGE_DEVICES`)

### Files — `/api/files`
`GET /folders` · `GET /folders/{id}` · `POST /folders` · `PATCH /folders/{id}` ·
`DELETE /folders/{id}` · `POST /folders/{id}/upload` · `GET /search` · `GET /{id}` ·
`PATCH /{id}` · `DELETE /{id}` · `GET /{id}/download?inline=0|1` ·
`POST /{id}/versions/{vid}/restore` (each enforces the matching permission on the folder)

### Shared drives — `/api/drives`
`GET /{id}/items?path=…` · `GET /{id}/download?path=…&inline=0|1` (the drive's access rule applies) ·
`GET /available` · `POST /` · `DELETE /{id}` (need `MANAGE_STORAGE` **and** loopback / server PC)

### Shares
Management: `POST /api/files/{id}/shares` · `GET /api/files/{id}/shares` · `GET /api/shares` ·
`DELETE /api/shares/{id}` (need `SHARE`).
Public: `GET /api/share/{token}` · `POST /api/share/{token}/authorize` ·
`GET /api/share/{token}/download?t=…&inline=0|1`

### Logs — `/api/logs` (needs `MANAGE_SERVER`)
`GET /` with filters: `category`, `status`, `action`, `user_id`, `q`, `date_from`, `date_to`,
`limit`, `offset`

### Monitoring — `/api/monitoring` (needs `VIEW_MONITORING`)
`GET /` — live host metrics

### Backups — `/api/backups` (needs `MANAGE_BACKUP`)
`GET /` · `POST /` · `GET /{name}/download` · `POST /upload` · `POST /{name}/restore` ·
`DELETE /{name}` · `GET /schedule` · `PUT /schedule`

### Mirror — `/api/mirror` (needs `MANAGE_STORAGE` **and** loopback / server PC)
`GET /` · `PUT /` · `POST /resync`

### WebSocket — `/ws`
Authenticated by the access cookie; pushes notification events.

Interactive API docs are available at **`http://<server>:8765/api/docs`**.

---

## 14. Configuration (environment variables)

All settings are optional — a fresh install is secure by default. Override via environment
variables (prefix `MESHSHARE_`) or an `apps/server/.env` file.

| Variable                            | Default        | Meaning                                              |
| ----------------------------------- | -------------- | ---------------------------------------------------- |
| `MESHSHARE_HOST`                    | `0.0.0.0`      | Bind address (all interfaces = reachable on LAN)     |
| `MESHSHARE_PORT`                    | `8765`         | Backend port                                         |
| `MESHSHARE_ENVIRONMENT`             | `production`   | `development` / `production`                         |
| `MESHSHARE_DEBUG`                   | `false`        | Verbose logging + SQL echo                           |
| `MESHSHARE_DATA_DIR`                | see below      | Where all data lives                                 |
| `MESHSHARE_DATABASE_URL`            | (SQLite)       | Set to a `postgresql+psycopg://…` URL to use Postgres |
| `MESHSHARE_JWT_SECRET`              | auto-generated | Pin the JWT secret (else generated on first run)     |
| `MESHSHARE_ACCESS_TOKEN_TTL_MINUTES`| `30`           | Access-token lifetime                                |
| `MESHSHARE_REFRESH_TOKEN_TTL_DAYS`  | `7`            | Refresh lifetime                                     |
| `MESHSHARE_REMEMBER_ME_TTL_DAYS`    | `30`           | Refresh lifetime with "remember me"                  |
| `MESHSHARE_REQUIRE_DEVICE_APPROVAL` | `false`        | Require admin approval for new devices (also toggleable live on the Devices page) |
| `MESHSHARE_COOKIE_SECURE`           | `false`        | Set `true` when behind HTTPS                         |
| `MESHSHARE_COOKIE_SAMESITE`         | `lax`          | `lax` / `strict` / `none`                            |
| `MESHSHARE_MAX_UPLOAD_BYTES`        | `10 GiB`       | Global upload ceiling                                |
| `MESHSHARE_BACKUP_SCHEDULER_ENABLED`| `true`         | Run the automatic backup scheduler thread            |
| `MESHSHARE_MDNS_ENABLED`            | `true`         | Announce `meshshare.local` on the network            |
| `MESHSHARE_MIRROR_WORKER_ENABLED`   | `true`         | Run the mirror-drive background worker               |

---

## 15. Data directory layout

Everything persistent lives under one directory, so the whole system can be backed up or moved by
copying one folder. Location:

- **Windows (installed):** `C:\ProgramData\MeshShare`
- **Development:** `data`
- Override with `MESHSHARE_DATA_DIR`.

```
<data-dir>/
├── meshshare.db          # SQLite database (users, roles, files metadata, logs, shares, …)
├── storage/              # actual file blobs (content-addressed)
├── versions/             # (reserved) prior-version blobs
├── backups/              # backup .zip archives
├── logs/                 # rotating server log files
├── tmp/                  # scratch space for in-progress uploads/restores
├── config.json           # optional runtime config
├── runtime_settings.json # admin-changed settings (e.g. the device-approval toggle)
├── .jwt_secret           # auto-generated signing secret
└── INITIAL_ADMIN.txt     # first-run Owner credentials (delete after first login)
```

The **app lock** files live separately, in the desktop app's user-data folder
(`%APPDATA%\@meshshare\desktop` in dev, `%APPDATA%\Mesh Share` installed):

```
applock.json              # scrypt password hash, TOTP secret, recovery-code hashes
APP_LOCK_RECOVERY.txt     # first-run recovery codes (store safely, then delete)
```

---

## 16. Testing

The backend has a real pytest suite (**144 tests**) covering auth, two-factor authentication,
RBAC/admin, the file manager, device authorization (incl. the open-network toggle), logs,
monitoring, backup + restore, the backup scheduler, the mirror drive, share links, and
WebSocket notifications.

```powershell
cd apps\server
uv run pytest
```

The desktop **app lock** has its own automated suite (42 checks: seeding, unlock, TOTP
enrollment, recovery codes, lost-password path, persistence, throttling):

```powershell
cd apps\desktop
npm test
```

Type-check the front-end and desktop:

```powershell
cd (git rev-parse --show-toplevel)
pnpm typecheck
```

---

## 17. What's verified vs. manual

- ✅ **Backend** — 144 automated tests, all passing; `ruff` and strict `mypy` clean.
- ✅ **App lock** — 42 automated checks against the real module (`npm test` in `apps/desktop`).
- ✅ **Web UI** — type-checks and production-builds cleanly (code-split routes).
- ✅ **Desktop shell** — type-checks and bundles (electron-vite) cleanly.
- 🔲 **Live desktop GUI** — launching the actual Electron window and clicking through it is done by
  running `pnpm dev` on a real Windows desktop (it needs a display + the Electron binary). All code
  compiles and bundles; only the on-screen click-through is a manual step.

---

## 18. Roadmap

Built and shipping: authentication, two-factor authentication (TOTP + recovery codes),
open-network mode with optional device authorization, desktop app lock (password + authenticator
backup + recovery codes), RBAC, users/roles admin, file manager (versioning/preview/search),
share links, per-folder access, backup + restore + scheduler, secure mirror drive, monitoring, audit logs, live
notifications, opportunistic auto-update.

Planned next:

- Comments & mentions on files
- Optional LAN **TLS** (to enable Secure cookies over HTTPS)
- Storage pools / NAS mounts, quotas dashboard
- OCR / AI search

---

_Mesh Share — Your Files. Your Network. Your Rules. · Made by Vyoma Group._
