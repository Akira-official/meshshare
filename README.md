<div align="center">

<img src="apps/web/public/icon.png" alt="" width="88" />

# Mesh Share

**File sharing for your office network. No cloud, no accounts elsewhere, nothing to install on other PCs.**

[![Checks](https://github.com/Akira-official/meshshare/actions/workflows/checks.yml/badge.svg)](https://github.com/Akira-official/meshshare/actions/workflows/checks.yml)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
![Server: Windows 10 / 11](https://img.shields.io/badge/Server-Windows_10_%2F_11-0078D4)
![Clients: any browser](https://img.shields.io/badge/Clients-any_browser-34A853)

[Get started](#get-started) · [Features](#features) · [Security](#security) · [Full guide](docs/GUIDE.md) · [Report a problem](https://github.com/Akira-official/meshshare/issues/new/choose)

</div>

![A shared folder with two large video uploads in progress](docs/images/upload.png)

Install Mesh Share on one Windows PC. Everyone else on the network opens
`http://meshshare.local:8765` in a browser, signs in, and shares files. Your files stay on your own
disk, and it all works without internet.

It was built for a media team moving large recordings between editing PCs, as a replacement for
Windows shared folders and the guest-account, permission and changed-IP problems that come with them.

## Features

**Moving files**

- Drag in files or whole folders. If the network drops or the PC sleeps, uploads continue from where they stopped.
- Every overwrite keeps the old version, and deleted files go to a trash you can restore from.
- Preview video, audio, images, PDF and text in the browser.
- File names work in any language.

**Sharing a drive as it is**

- Share a whole drive, or one folder on it, straight from the server PC. Nothing is uploaded or copied.
- People browse, preview and download. They can't change or delete anything on it.
- Hidden and system files stay private, and the drive with Windows on it can't be shared whole.

**Staying connected**

- One address, `meshshare.local`, that keeps working when the server's IP address changes.
- Checks for the usual Windows Firewall problem and offers a one-click repair.
- Runs beside the clock, so closing the window doesn't disconnect anyone.

**Control**

- Roles with 21 permissions, plus a simple "who can open it" list for any folder.
- Share links with a password, an expiry date, a download limit, or view-only access.
- Two-step sign-in, optional approval of new devices, and a full activity log.

**Looking after it**

- Scheduled backups and one-click restore.
- Keep files on any disk, with an optional live copy on a second one.
- Live view of network speed, CPU, memory and disk.

## Screenshots

| | |
| --- | --- |
| ![Dashboard with recent files, free space and the address to share](docs/images/dashboard.png) **Dashboard** | ![Dialog for choosing which people and roles can open a folder](docs/images/folder-access.png) **Choose who can open a folder** |
| ![Folder listing in the light theme](docs/images/files-light.png) **Light theme** | ![List of users with their roles and storage used](docs/images/users.png) **People and roles** |
| ![Live network speed, processor, memory and disk use](docs/images/monitoring.png) **Live monitoring** | ![Log of sign-ins, uploads and permission changes](docs/images/activity.png) **Activity log** |

_Screenshots use sample data._

## Get started

### Install it

1. Download the installer from [Releases](https://github.com/Akira-official/meshshare/releases) and run it on the PC that will hold the files. It isn't code-signed yet, so Windows may show an "unknown publisher" warning.
2. Open Mesh Share and choose an app password. It protects the app window on that PC.
3. Sign in as `admin` with the password in `C:\ProgramData\MeshShare\INITIAL_ADMIN.txt`. Change it under your name at the bottom left, then delete that file.
4. Add people under **Users**.
5. On any other PC, open `http://meshshare.local:8765`.

If that name doesn't open, **Connect a PC** in the app lists other addresses to try.

### Run it from source

You need Windows, [Node.js 20+](https://nodejs.org), [pnpm 9+](https://pnpm.io) and [uv](https://docs.astral.sh/uv/).

```powershell
git clone https://github.com/Akira-official/meshshare.git
cd meshshare
pnpm install
uv sync --project apps/server
pnpm dev
```

To build the installer yourself:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build-installer.ps1
```

## How it works

```mermaid
flowchart LR
  subgraph server["Server PC (Windows)"]
    app["Desktop app<br/>Electron"] -->|starts and watches| api["Server<br/>FastAPI"]
    api --> db[("SQLite")]
    api --> disk[("Files on your disk")]
    api -.->|optional copy| mirror[("Second disk")]
  end
  pc1["Browser"] -->|local network| api
  pc2["Browser"] -->|local network| api
  pc3["Browser"] -->|local network| api
```

| Folder | What's inside |
| --- | --- |
| [`apps/server`](apps/server) | Python server: accounts, permissions, files, backups |
| [`apps/web`](apps/web) | React interface, used by both the app and browsers |
| [`apps/desktop`](apps/desktop) | Windows app: installer, tray, firewall, app lock |
| [`packages/shared`](packages/shared) | Types shared by the app and the interface |

The [full guide](docs/GUIDE.md) covers settings, the API, the data folder and every feature in detail.

## Security

Passwords are stored as Argon2id hashes, permissions are checked on the server for every request, and
no install ships with a default password.

Know these limits before you rely on it:

- **Traffic isn't encrypted.** Mesh Share uses plain HTTP on the local network. Use it on a network you trust, and don't expose it to the internet.
- **Files aren't encrypted on disk.** Anyone with access to the server PC's disk can read them. BitLocker helps.
- **It hasn't had an independent security review.**

Found a vulnerability? Please [report it privately](SECURITY.md).

## What's next

- HTTPS on the local network
- Storage limits per person
- Comments on files
- A signed installer

Something wrong, or an idea? [Open an issue](https://github.com/Akira-official/meshshare/issues/new/choose). Mesh Share
doesn't take pull requests, but you're free to fork it. [More on this](CONTRIBUTING.md).

## License

[Apache 2.0](LICENSE). Made by Vyoma Group.
