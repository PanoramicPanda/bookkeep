# panda/main integration branch

`panda/main` is the branch deployed to the home server. It is `develop` plus
**merges** (never squashes or rebases) of independent feature branches, so each
feature can still be offered upstream on its own.

## Merged into panda/main

| Branch | Source | What it does |
|---|---|---|
| `feat/library-availability-in-search` | fork, upstream PR #95 | Library availability in search/discover, better Hardcover matching for synced books. Also contains the ABS format fix from #93 (same hunks). |
| `feature/oidc-user-permission-defaults` | fork, upstream PR #96 | Configurable default permissions for new OIDC users. |
| `pr/93-abs-format-detection` | upstream PR #93 (ntrantham) | Per-item ebook vs audiobook availability from Audiobookshelf. No-op on top of #95, merged for traceability. |
| `pr/94-prowlarr-magnet-qbittorrent` | upstream PR #94 (ntrantham) | Prowlarr magnet URL selection, qBittorrent 5.x add response. |
| `fix/hardlink-dir-fallback` | fork | Folder imports fall back to a copy when hardlinking fails across mounts. |
| `fix/enforce-can-download` | fork | API enforces the per-user `can_download` permission. |
| `fix/entrypoint-redact-db-url` | fork | Container start no longer logs the DB password. |
| `fix/entrypoint-alembic-detection` | local fix | Entrypoint read `alembic current` output and, when the DB was one migration behind, stamped head without running it (broke 037 on first deploy). Now reads `alembic_version` directly. |
| `fix/admin-request-notes` | local fix | Admin requests table truncated the requester's note with no way to read it; clicking it now opens the full note (and pre-fills the existing admin note). |
| `feature/manual-availability` | fork | Admin "Library status" panel: mark formats available by hand, link a book to an Audiobookshelf item. Adds migration **037**. |
| `feature/request-notifications` | fork | Apprise notification on new requests (Settings > General > Notifications). |

Not merged: #83 (Anna's Archive language, adds migration 037), #81 (PWA).

Alembic: a single head is required. Check with `alembic heads` in `backend/`
after every merge; if two branches fork the head, add a merge migration on
`panda/main` only.

## Workflow

1. **Fix or extend a feature on its own branch**, based on `develop`
   (or on the feature branch it belongs to). Never commit to `panda/main`
   directly, except integration-only glue (merge migrations, this file).
2. Re-merge into the integration branch:
   ```
   git checkout panda/main
   git merge --no-ff <feature-branch>
   ```
3. New third-party PRs: fetch them into a local branch, then merge the same way:
   ```
   git fetch upstream pull/<N>/head:pr/<N>-<short-name>
   git merge --no-ff pr/<N>-<short-name>
   ```
4. If upstream `develop` moves: `git merge upstream/develop` into `develop`,
   then merge `develop` into `panda/main`.
5. Deploy: on the server, `git pull` in the source checkout, then rebuild and
   recreate only the `bookkeep` service.
