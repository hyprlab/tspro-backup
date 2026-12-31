# Architecture

How the pieces fit together, and why. TS Pro Backup is the receiving half of
an off-site backup pair: each Trusted Servants Pro install has a "TS Pro
Backup" backup target that speaks this server's [API](API.md).

## The app

A Flask app factory (`app/__init__.py`, `create_app`) with SQLAlchemy on
SQLite, served by gunicorn in one container. The blueprints:

| Blueprint | File | What it does |
|---|---|---|
| `auth` | `app/auth.py` | Console sign-in and sign-out, the forced password change, Cloudflare Turnstile |
| `main` | `app/routes.py` | The web console: dashboard, sites, backups, remote restore, settings, accounts. Session cookies through Flask-Login |
| `mfa` | `app/mfa.py` | Two-factor sign-in: the code after the password, setting it up, managing it in Settings |
| `avatars` | `app/avatars.py` | Account photos: saving, removing and serving them |
| `api` | `app/api.py` | `/api/v1`, the protocol TS Pro speaks. Authenticated by a per-site API key and CSRF-exempt, because it is stateless |

## Two-factor sign-in

The same as TS Pro's: time-based codes (`app/totp.py`, RFC 6238), with
`mfa_required` saying an account must have it and `mfa_enabled` that it is set
up. After the right password `auth.begin_sign_in()` keeps the account in the
session for ten minutes, and only `auth.finish_sign_in()` starts the real one,
after the code. The failure count is cleared there too, so knowing the
password buys no extra guesses at the code.

A secret being set up waits in the session encrypted, because Flask's session
cookie is signed but readable, and each session gets its own. Only the session
that finished the setup may go on without a code. The QR code is drawn on the
server as SVG, so the secret passes through no script.

## Models

In `app/models.py`:

- `AdminUser`: a console account, `admin` or `user`. Its photo is a small
  JPEG on the row. The browser crops and scales it, so the server has no image
  library; it accepts only a JPEG of at most 512 by 512 pixels. Its second
  factor is in `app/second_factor.py`.
- `Setting`: one row (id 1) with the Turnstile configuration, the
  encryption-at-rest switch and the default retention.
- `Site`: one connected TS Pro install. The API key is stored as a SHA-256
  hash plus a visible prefix. Per-site retention and encryption overrides,
  the site's `e2ee_public_key` (`tsppk2_...`), and the remote-restore
  pairing (callback URL, an encrypted restore token, the host an admin
  pinned or confirmed).
- `Backup`: one stored archive. `scope` is `full` (the whole site) or
  `frontend` (the public frontend only). Records the original size and
  SHA-256, and whether the bytes on disk are wrapped at rest.

## Schema migrations

There is no Alembic. `_migrate_sqlite()` in `app/__init__.py` runs at every
boot and adds any missing column with `ALTER TABLE ADD COLUMN`;
`db.create_all()` handles fresh installs. A new model column needs a matching
entry there, or upgraded installs break. A migration an older version can't
read back is a MAJOR release ([RELEASING.md](RELEASING.md)).

## Storage

Archives live at `<DATA_DIR>/storage/site-<id>/<uuid>.bin`.
`storage.ingest()` hashes the upload, detects whether TS Pro already
encrypted it, optionally wraps it at rest, writes it under a `.part` name and
renames it when complete, creates the `Backup` row, then applies retention.
`open_for_download()` removes the at-rest layer into a temporary file.

Chunked uploads are staged under `upload-chunks/site-<id>/<upload_id>/` and
reassembled at finalize. A background reaper removes abandoned chunks.

## Encryption

Three separate layers, each with its own key:

| Layer | Code | Key held by | Protects against |
|---|---|---|---|
| End-to-end | `app/pubkey.py` | The operator only | Anyone with the server or its storage |
| At rest | `app/restenc.py` | The server | Someone with the storage volume but not the key |
| Stored secrets | `app/crypto.py` | The server | Reading the Turnstile secret, two-factor secrets or restore tokens straight from the database |

**End-to-end** is the real protection. Each site has a keypair, minted by
`Site.issue_keypair()`; the private half is shown once and never stored.
`/ping` hands out the public key, and TS Pro encrypts every backup to it in
a `TSPEPK02` envelope. The key is a hybrid of X25519 and ML-KEM-1024
(FIPS 203): the two shared secrets, the whole envelope header and the
recipient's key are hashed with SHA3-256 into an AES-256-GCM key, so an
archive stays secret unless both X25519 and ML-KEM are broken. The body is
sealed in 1 MiB chunks, each verified before it is written out on decrypt,
with the last chunk marked so a truncated archive fails. The header carries
the first 8 bytes of the key's SHA-256, which lets the upload gate in
`app/api.py` refuse an archive encrypted to some other key, without holding
any private key. The server never holds the private key and never decrypts.
The full layout is in the docstring of `app/pubkey.py`, which must stay
byte-identical to TS Pro's copy; `tests/pubkey_vectors.json` pins both
formats.

A site whose keypair dates from before 2.0 has an X25519-only key and its
archives are `TSPEPK01` envelopes (ephemeral X25519, HKDF-SHA256, one
AES-256-GCM stream). Those still upload, download and decrypt. Rotating the
keypair moves the site to a current key; the server cannot re-encrypt what
it already stores, since it has no private key.

**At rest** is streaming AES-256-GCM with PBKDF2-HMAC-SHA256 (600,000
iterations) in 1 MiB blocks, in the `TSPENC01` format shared with TS Pro's
`app/bundle_crypto.py`. The passphrase comes from `TSPB_REST_PASSPHRASE` or a
generated `<DATA_DIR>/rest.key`.

**Stored secrets** use AES-256-GCM, as in TS Pro's `app/crypto.py`, under a
key derived with HKDF-SHA512 from `TSPB_FERNET_KEY` or a generated
`<DATA_DIR>/secret.key`. Values stored before 2.0 are Fernet tokens under
the same key; they are still read, and rewritten at the first boot of 2.0
after the database is copied to `tspro_backup-before-2.0.db`. The session
cookie and CSRF tokens are signed with HMAC-SHA512.

`tools/check-crypto.py` runs before every release and fails if code below
this baseline appears (Fernet, SHA-1 or MD5, a classical key exchange on its
own, a non-GCM cipher mode). The few deliberate uses, such as reading what
1.x wrote, are listed in it with the reason.

## Retention

Grandfather-father-son, in `app/retention.py`. `survivors()` is a pure
function: it keeps the newest backup in each of the last N distinct days,
weeks, months and years. `prune_site_scope()` deletes the rest. It runs per
scope, so frontend snapshots never evict whole-site backups. A policy of all
zeros keeps everything, so a misconfiguration can never empty a site.

## Remote restore

The console can push a stored full backup back into the live TS Pro install,
for a corrupted database or a locked-out admin. TS Pro registers its
public URL and a shared restore token through `POST /api/v1/register`;
`app/restore_push.py` then streams the stored ciphertext to TS Pro's
inbound restore endpoints, together with the operator's private key, which
passes through in memory and is never stored or logged.

TS Pro accepts a restore only with both the token and a private key
matching the site's public key, so a stolen token alone can't push an
archive. Pushes refuse plain HTTP and never follow redirects. When the
registered endpoint changes, the operator must confirm it by typing its
hostname, and an admin can pin the expected host per site. Decryption
happens only in TS Pro; this server stays unable to read the backups.
