# API

The `/api/v1` protocol a TS Pro site uses to talk to this server. It is
shaped like TS Pro's other backup targets (`put / list / delete / fetch`), so
the TS Pro side is a thin client.

## Authentication

Every request carries the site's API key, as `Authorization: Bearer <key>` or
`X-API-Key: <key>`. The key identifies the site; each site sees only its own
backups. The API is stateless and has no CSRF check.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/ping` | Auth check and capabilities: scopes, retention, encryption at rest, `require_e2ee`, `e2ee_alg`, `e2ee_public_key`, `e2ee_post_quantum`, `remote_restore`. |
| `POST` | `/api/v1/register` | The site publishes its public base URL (`callback_url`), a `restore_token` and `restore_enabled`, for remote restore. Idempotent. A host that resolves to a non-public address is refused unless the server sets `TSPB_RESTORE_ALLOW_PRIVATE=1`. |
| `POST` | `/api/v1/backups` | Single-shot upload: multipart `file`, `scope` (`full` or `frontend`), optional `note`. |
| `POST` | `/api/v1/backups/chunk` | One part of a chunked upload: `upload_id` (a client UUID), `chunk_index`, `total_chunks`, `chunk`. |
| `POST` | `/api/v1/backups/finalize` | Reassemble the chunks and store them: `upload_id`, `scope`, `filename`, `total_chunks`, optional `note`. |
| `GET` | `/api/v1/backups` | This site's backups, optionally `?scope=`. |
| `GET` | `/api/v1/backups/<id>` | One backup's metadata. |
| `GET` | `/api/v1/backups/<id>/download` | The original bytes, with the at-rest layer removed. |
| `DELETE` | `/api/v1/backups/<id>` | Delete one backup. |

Use the chunked pair for archives larger than a reverse proxy's request body
limit. Uploads are checked against free disk space and any site quota before
they are accepted.

When the site requires end-to-end encryption and has a key, an upload is
refused unless it is an envelope of that key's kind: `TSPEPK02` for a
current key, and addressed to that key, or `TSPEPK01` for a key issued
before 2.0. See [ARCHITECTURE.md](ARCHITECTURE.md#encryption).

`e2ee_alg` in `/ping` names the envelope the site's key calls for. A client
that can produce `TSPEPK02` sends `X-TSPro-E2EE: TSPEPK01, TSPEPK02` on its
requests; TS Pro does from 4.0. A client that sends no such header is taken
to know only `TSPEPK01`, and `/ping` answers it `426` with the reason when
the site's key is a current one.

## Example

```bash
curl -H "Authorization: Bearer tspb_XXXX" \
     -F scope=full -F file=@tsp-export-20260531-030000.zip \
     https://backup.example.org/api/v1/backups
```
