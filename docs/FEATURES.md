# Features

Everything TS Pro Backup does. The [README](../README.md) has the short
version, [DOCUMENTATION.md](DOCUMENTATION.md) covers setting things up, and
[ARCHITECTURE.md](ARCHITECTURE.md) explains how the encryption layers work.

**Contents**

- [How it works](#how-it-works)
- [Encryption](#encryption)
- [Retention](#retention)
- [Remote restore](#remote-restore)
- [The console](#the-console)
- [Sign-in and users](#sign-in-and-users)
- [The API](#the-api)
- [Running it](#running-it)

## How it works

TS Pro Backup is a server you deploy off-site from your
[Trusted Servants Pro](https://github.com/hyprlab/trusted-servants-pro)
install. Each install ("site") connects to this server's API with its own key
and pushes backup archives here. The server stores them, applies a retention
policy, and has a web console for managing sites and browsing backups.

It receives two kinds of archive from TS Pro:

- **Whole-site backups** (`full`): the complete TS Pro export, meaning the
  SQLite database, uploads and the encryption key seed.
- **Frontend-only backups** (`frontend`): just the public web frontend.

Retention runs separately per scope, so a burst of frontend snapshots never
evicts your whole-site backups.

## Encryption

- **End-to-end encryption**, on by default: every site gets its own keypair.
  TS Pro encrypts each backup to the site's public key before upload; only the
  private key, shown once when the site is created and never stored here, can
  decrypt it. The server holds only ciphertext, and the API rejects any upload
  that isn't already encrypted.
- **Post-quantum keys**: keys combine X25519 with ML-KEM-1024, so a backup
  stays unreadable unless both are broken. A copy kept today can't be opened
  by a future quantum computer.
- An upload encrypted to a key other than the site's current one is refused,
  with the reason, instead of storing an archive the saved private key can't
  open.
- A site with a key from before 2.0 is marked "older key" in the console,
  with the steps to rotate it, and its backups are marked the same way.
- **Encryption at rest**: streaming AES-256-GCM, server-wide or per site. The
  server holds this key, so it protects the storage volume, not the data from
  the server; it is separate from the end-to-end layer.
- The site page shows the public-key fingerprint, to compare with TS Pro after
  creating or rotating a keypair.

## Retention

- Grandfather-father-son retention: keep the newest backup for each of the
  last N days, weeks, months and years.
- A server default, which each site can override tier by tier. 0 turns a tier
  off, and an all-zero policy keeps everything.
- Backups are pruned after each upload.

## Remote restore

- Push a stored whole-site backup back into the live TS Pro site from the
  console, for a corrupted database or a locked-out admin.
- Gated by a restore token and the operator's private key, and off by
  default: the site opts in from its TS Pro backup target, which registers
  its callback URL here.
- An optional restore callback pin: with a host pinned, the server refuses a
  site's restore registration for any other host.

## The console

- Styled like TS Pro, in light or dark, following the device or chosen with
  the sun and moon button in the account card or in Settings > Appearance.
- A dashboard with the number of sites and backups, the stored size, whether
  end-to-end encryption is required, the recent backups and the sites.
- **Sites**: add, edit and delete sites, rotate a site's API key or keypair,
  and see the API endpoint, key fingerprint and remote restore pairing. A
  new site's API key and private key are shown once.
- **Backups**: browse every stored backup, filtered by site and scope, and
  download, delete or restore one.
- **Settings**: your account photo, password and two-factor sign-in, Turnstile,
  end-to-end encryption and encryption at rest, the default retention, users,
  and About with the version, the license and links to the release notes, the
  source and the issue tracker.

## Sign-in and users

- Two-factor sign-in with any authenticator app (2FAS, Aegis, Google
  Authenticator, 1Password), and ten recovery codes that each work once. New
  admins must have it and set it up at their first sign-in; an admin can
  require it of anyone else, or reset it for someone who lost their phone.
- Lockout per username and per IP, a forced password change on first sign-in,
  optional Cloudflare Turnstile, and sessions invalidated on a password
  change.
- Admin and user roles: `user` accounts manage sites and backups but can't
  rotate keys, delete sites or change a site's encryption policy.

## The API

- An HTTP API shaped like TS Pro's other backup targets
  (`put / list / delete / fetch`), with per-site API keys
  ([API.md](API.md)).
- Single-shot and chunked uploads, for multi-GB bundles behind a proxy's
  body-size cap.

## Running it

- One Docker image, [`hyprlab/tspro-backup`](https://hub.docker.com/r/hyprlab/tspro-backup),
  with all its data in the `./data` volume.
- Hardened by default: a non-root container, secure response headers (CSP,
  HSTS, `X-Frame-Options`), `0600` data files, upload size and quota caps, and
  an envelope check on every end-to-end encrypted upload.
- Schema changes are applied at boot, so upgrading is a pull and a restart.
