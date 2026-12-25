# Bugs & Iterations

## ITER-001 — 2026-10-20 — Initial archive import
- Built `scripts/sync.py`: paginates `/api/v1/archive`, fetches each post's HTML, converts to Markdown with markdownify, writes `essays/YYYY-MM-DD-slug.md` + `essays/INDEX.md`.
- Imported 36 essays (2025-10-16 → 2026-10-17). The first archive page only returns 23, so pagination is required.
- Strips Substack's "Thanks for reading / Subscribe now" boilerplate. Images stay as Substack CDN links.

## BUG-001 — 2026-10-20 — Trailing spaces broke subtitle italics
- **Problem:** "We are not yours to monetise" rendered its subtitle as `*Embers of a silent revolution *`, which Markdown won't italicise.
- **Root cause:** Substack stores some titles/subtitles with trailing whitespace; `to_md` used them raw.
- **Fix:** `to_md` strips title and subtitle. Re-sync cleaned 10 essays (front matter, heading, subtitle, INDEX).

## BUG-002 — 2026-12-25 — Substack archive API migrated from offset to cursor pagination
- **Problem:** `uv run scripts/sync.py` failed with `HTTP Error 400: Bad Request` on `/api/v1/archive?sort=new&offset=0&limit=50`.
- **Root cause:** Substack rejected `offset=` and `limit=50` (max 25) and changed `/api/v1/archive` from a bare JSON array to `{"posts": [...], "nextCursor": str | null}`.
- **Fix (Pyramid: L1 + L3):** Replaced offset pagination in `scripts/sync.py` with schema-validated cursor pagination (`parse_archive_page`, `PAGE_LIMIT = 25`, loop guard, slug dedup, transient retry), added built-in `--verify` invariant checker, and added `tests/test_sync.py`.

## ITER-002 — 2026-12-25 — Synced 4 missing essays (38 -> 42 total)
- Added `2026-10-21-a-civilization-before-the-mirror.md`, `2026-10-22-compulsion.md`, `2026-12-15-the-ground-beneath-the-ladder.md`, and `2026-12-19-the-ladder-and-the-veil.md`; rebuilt `essays/INDEX.md` with zero diff on existing 38 essays.
- Cross-checked completeness against `sort=new` (42), `sort=top` (41), RSS `/feed` (20), and homepage HTML.
- **RSI:** 1 pass (~4m); top loss = broken offset pagination in `sync.py` (HTTP 400); fix = L1 schema-validated cursor pagination + L3 `--verify` & `tests/test_sync.py`.
