# Documentation

The README is the front door. Everything else lives here, and every file in
this directory is listed below; `tools/check-docs.py` fails if one is not.

| File | What is in it |
| --- | --- |
| [FEATURES.md](FEATURES.md) | Everything the server does |
| [DOCUMENTATION.md](DOCUMENTATION.md) | Installing, configuration, TLS, upgrading, backing up the server |
| [API.md](API.md) | The `/api/v1` protocol TS Pro speaks |
| [ARCHITECTURE.md](ARCHITECTURE.md) | How the pieces fit together, the encryption layers, and why |
| [SECURITY.md](SECURITY.md) | The security model, and how to report a problem |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Commits, prose style, code, credit, issue replies |
| [RELEASING.md](RELEASING.md) | SemVer, the beta and stable channels, and the ship procedure |
| [CREDITS.md](CREDITS.md) | Who contributed what |

## Where a new piece of documentation goes

| What you have | Where it goes |
| --- | --- |
| A feature worth pitching | [FEATURES.md](FEATURES.md), and the README's feature list only if it displaces a bullet already there |
| How to set something up or run it | [DOCUMENTATION.md](DOCUMENTATION.md) |
| A change to the wire protocol | [API.md](API.md) |
| A design decision and its reasoning | [ARCHITECTURE.md](ARCHITECTURE.md) |
| A convention for anyone editing the repository | [CONTRIBUTING.md](CONTRIBUTING.md) |
| A change to how releases are made | [RELEASING.md](RELEASING.md) |
| Credit for somebody's work | `CONTRIBUTORS` for the name, [CREDITS.md](CREDITS.md) for the work |
| What changed in a release | [CHANGELOG.md](../CHANGELOG.md) |
| Artwork for the README or the docs | `app/static/img/`, never `docs/`, which holds Markdown only |

A new `docs/*.md` must be added to the first table and linked from somewhere
it will be found.
