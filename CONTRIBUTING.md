# Contributing

Thanks for helping. Bug reports, fixes, translations and documentation are all welcome.

## Report a bug

Open an issue with the version, what you did, what happened and what you expected. Server logs are in
`C:\ProgramData\MeshShare\logs`. Remove names, addresses and file names you don't want public.

For security problems, follow [SECURITY.md](SECURITY.md) instead.

## Set up

Follow [Run it from source](README.md#run-it-from-source). Data from a development run goes in `data/`, which git ignores.

## Before you open a pull request

For a large change, open an issue first so we can agree on the approach.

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

- Add a test for server changes, especially anything involving permissions.
- Check permissions on the server. Hiding a button is not protection.
- The interface runs over plain HTTP, so browser features limited to HTTPS (`crypto.randomUUID`, `navigator.clipboard`) don't work. Use the helpers in `apps/web/src/lib/utils.ts`.
- New database columns on existing tables must be added in `apps/server/app/db/bootstrap.py`, or upgrades will break.

By contributing, you agree that your work is licensed under the [Apache License 2.0](LICENSE).
