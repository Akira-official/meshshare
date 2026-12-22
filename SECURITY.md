# Security

## Report a vulnerability

Please don't open a public issue. Use **Report a vulnerability** on the repository's
[Security tab](https://github.com/Akira-official/meshshare/security/advisories/new). Include the version,
steps to reproduce it, and what an attacker could do.

Fixes go into the latest version only, so please check that it's affected.

## Known limits

- Traffic on the local network is plain HTTP. Someone who can capture it can read passwords and files.
- Files and the database aren't encrypted on disk.
- The app lock protects the app window. It doesn't protect against someone who can read or change files on the server PC.
- Mesh Share is not meant to be reachable from the internet.
