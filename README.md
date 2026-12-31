<p align="center">
  <img src="app/static/img/icon.png" width="120" alt="TS Pro Backup logo">
</p>

<h1 align="center">TS Pro Backup</h1>

<p align="center">
  Off-site, encrypted backup storage for Trusted Servants Pro.
</p>

<p align="center">
  <a href="https://hyprlab.co">Website</a> ·
  <a href="docs/FEATURES.md">Features</a> ·
  <a href="docs/DOCUMENTATION.md">Documentation</a> ·
  <a href="https://github.com/hyprlab/tspro-backup/releases">Releases</a> ·
  <a href="https://hub.docker.com/r/hyprlab/tspro-backup">Docker Hub</a>
  <br>
  <img alt="License: AGPL-3.0" src="https://img.shields.io/badge/license-AGPL--3.0-blue">
</p>

---

TS Pro Backup is a self-hostable server you deploy off-site from your
[Trusted Servants Pro](https://github.com/hyprlab/trusted-servants-pro)
install. Each install ("site") connects to its API with its own key and pushes
whole-site and frontend-only backups here. The server stores them, applies a
retention policy, and has a web console, styled like TS Pro, for managing
sites and browsing backups.

## Features

- End-to-end encryption, on by default: TS Pro encrypts each backup to the
  site's public key, and the private key that can decrypt it is shown once
  and never stored here.
- Post-quantum keys that combine X25519 with ML-KEM-1024, so a backup stays
  unreadable unless both are broken.
- Optional encryption at rest with streaming AES-256-GCM, server-wide or per
  site, separate from the end-to-end layer.
- Grandfather-father-son retention that keeps the newest backup for each of
  the last N days, weeks, months and years, run separately for whole-site and
  frontend backups.
- Remote restore pushes a stored whole-site backup back into the live TS Pro
  site, for a corrupted database or a locked-out admin. It is off by default.
- A console with a dashboard, sites, and a backup browser to download, delete
  or restore backups.
- Two-factor sign-in with an authenticator app and recovery codes, required for
  new admins; lockout per username and per IP; optional Cloudflare Turnstile.
- Admin and user roles: users manage sites and backups but can't rotate keys,
  delete sites or change a site's encryption policy.
- An HTTP API shaped like TS Pro's other backup targets, with chunked uploads
  for multi-GB bundles behind a proxy's body-size cap.
- A non-root container with secure response headers, `0600` data files, and
  upload size and quota caps.

**[All features →](docs/FEATURES.md)**

## Installing

You need [Docker](https://docs.docker.com/get-docker/) with the Compose
plugin.

```bash
git clone https://github.com/hyprlab/tspro-backup.git
cd tspro-backup
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # paste as TSPB_SECRET_KEY in .env
docker compose up -d
```

Open **<http://localhost:8095>** and sign in with `TSPB_ADMIN_USERNAME` /
`TSPB_ADMIN_PASSWORD` from `.env` (`admin` / `admin` unless changed). A
default password has to be changed before anything else is reachable.

Then add a site under **Sites > Add site**, copy its **API key** and
**private key** (both are shown once), and in TS Pro admin add a **TS Pro
Backup** target pointing at `https://<this-host>/api/v1` with that API key.

> **The private key is the only thing that can decrypt your backups**, and
> this server never keeps a copy. If it is lost, the stored archives can't
> be recovered. Keep it in a password manager.

In production, serve the console over HTTPS behind a reverse proxy.
[docs/DOCUMENTATION.md](docs/DOCUMENTATION.md) covers installing without a
clone, the first-run setup, TLS, every setting, upgrading and backing up the
server itself.

## Documentation

| | |
| --- | --- |
| [Features](docs/FEATURES.md) | The full feature list |
| [Documentation](docs/DOCUMENTATION.md) | Installing, configuration, TLS, upgrading, backing up the server |
| [API](docs/API.md) · [Architecture](docs/ARCHITECTURE.md) | The `/api/v1` protocol TS Pro speaks, how the pieces fit, and the encryption layers |
| [Security](docs/SECURITY.md) | The security model, and reporting a problem |
| [Contributing](docs/CONTRIBUTING.md) · [Releasing](docs/RELEASING.md) · [Credits](docs/CREDITS.md) | Commits, prose style, credit, and how releases are made |
| [Changelog](CHANGELOG.md) | What changed in each release |

## Privacy

Everything TS Pro Backup stores stays in its `./data` volume: the sites,
settings, users, backup metadata and the archives, which are ciphertext when
end-to-end encryption is on. It sends no telemetry. It makes no requests of
its own except to Cloudflare to confirm a sign-in when Turnstile is turned on,
and to a site when you push a remote restore to it.

## AI notice

TS Pro Backup is built by a human maintainer who uses generative AI as a
development tool. The maintainer decides what gets built, reviews the results,
tests every release and signs off on everything that ships. The app itself
contains no AI and makes no requests to AI services.

Bug reports and pull requests are welcome whether or not AI tools were
involved, and everything merged is reviewed by a person.

## Contributing

TS Pro Backup is maintained by Hyprlab with the help of the open source
community. Bug reports, feature requests, security reviews and code are all
welcome, and a clear bug report is often as useful as a patch.
**[How to contribute →](docs/CONTRIBUTING.md)**

## Contact & support

- Website: [hyprlab.co](https://hyprlab.co)
- Issues: [github.com/hyprlab/tspro-backup/issues](https://github.com/hyprlab/tspro-backup/issues)
- Email: [hyprlab@proton.me](mailto:hyprlab@proton.me)
- Security issues: see [SECURITY.md](docs/SECURITY.md)
- [Buy me a coffee](https://buymeacoffee.com/hyprlab)

## License

TS Pro Backup is free software, licensed under the **GNU Affero General
Public License v3.0 or later** ([AGPL-3.0-or-later](LICENSE)). The typeface
and libraries it uses are listed in [docs/CREDITS.md](docs/CREDITS.md#third-party-work).

© 2026 Hyprlab
