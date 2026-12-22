# Contributing

The best way to help is to [open an issue](https://github.com/Akira-official/meshshare/issues/new/choose).

- **Something is wrong?** Say what you did, what you expected and what happened instead.
- **Have an idea?** Describe what you're trying to do.
- **Found a security problem?** Report it privately, as [SECURITY.md](SECURITY.md) explains.

The maintainer reads the issues, decides what to fix or add, and makes the changes. Not everything will
be taken on.

## Pull requests

Mesh Share doesn't take pull requests. If you've found the cause of a bug, or a fix for it, describe it
in the issue.

You're free to fork Mesh Share and change your copy under the [Apache License 2.0](LICENSE).

## Working on your own copy

Follow [Run it from source](README.md#run-it-from-source). Data from a development run goes in `data/`,
which git ignores.

These are the checks that run on every change:

```powershell
# Server
cd apps/server
uv run ruff check .
uv run ruff format --check .
uv run mypy app
uv run pytest

# App and interface, from the project root
pnpm typecheck
pnpm --filter=@meshshare/web lint
pnpm --filter=@meshshare/desktop test
```

Worth knowing:

- Check permissions on the server. Hiding a button is not protection.
- The interface runs over plain HTTP, so browser features limited to HTTPS (`crypto.randomUUID`, `navigator.clipboard`) don't work. Use the helpers in `apps/web/src/lib/utils.ts`.
- New database columns on existing tables must be added in `apps/server/app/db/bootstrap.py`, or upgrades will break.
