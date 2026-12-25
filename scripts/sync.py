# /// script
# requires-python = ">=3.11"
# dependencies = ["markdownify>=0.13"]
# ///
"""Pull every essay from The Null Path Substack into essays/YYYY-MM-DD-slug.md.

Run: uv run scripts/sync.py
Verify only: uv run scripts/sync.py --verify
Re-running is safe: existing files are overwritten with the latest version,
and essays/INDEX.md is rebuilt by date.
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from markdownify import markdownify

BASE = "https://thenullpath.substack.com"
PAGE_LIMIT = 25
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "essays"
FILENAME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-[a-z0-9-]+\.md$")
INDEX_ROW_RE = re.compile(r"^\| (\d{4}-\d{2}-\d{2}) \| \[(.+)\]\(([^)]+)\) \|$")
BOILERPLATE_RE = re.compile(
    r"(?m)^(?:Thanks for reading .*?Substack!.*|\[(?:Subscribe now|Share)\]\(https://thenullpath\.substack\.com/[^)]*\)\s*)$"
)


def get(url, retries=2):
    req = urllib.request.Request(url, headers={"User-Agent": "essays-for-rogue-agents/1.0"})
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as exc:
            if exc.code in {429, 500, 502, 503, 504} and attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise


def parse_archive_page(payload):
    """Validate and unpack one /api/v1/archive response (cursor dict or legacy list)."""
    if isinstance(payload, dict):
        posts = payload.get("posts")
        if not isinstance(posts, list):
            raise ValueError(f"Expected 'posts' list in archive response, got {type(posts).__name__}")
        next_cursor = payload.get("nextCursor")
        if next_cursor is None:
            next_cursor = payload.get("next_cursor")
        if next_cursor is not None and not isinstance(next_cursor, str):
            raise ValueError(f"Expected string nextCursor, got {type(next_cursor).__name__}")
        return posts, next_cursor
    if isinstance(payload, list):
        return payload, None
    raise ValueError(f"Unexpected archive payload type: {type(payload).__name__}")


def archive(fetch=get, limit=PAGE_LIMIT):
    posts, seen_slugs, seen_cursors = [], set(), set()
    cursor = None
    while True:
        params = {"sort": "new", "limit": limit}
        if cursor:
            params["cursor"] = cursor
        url = f"{BASE}/api/v1/archive?{urllib.parse.urlencode(params)}"
        page, next_cursor = parse_archive_page(fetch(url))
        if not page:
            return posts
        for item in page:
            slug = item.get("slug")
            if slug and slug not in seen_slugs:
                seen_slugs.add(slug)
                posts.append(item)
        if not next_cursor:
            return posts
        if next_cursor in seen_cursors:
            raise RuntimeError(f"Archive pagination cursor loop detected: {next_cursor!r}")
        seen_cursors.add(next_cursor)
        cursor = next_cursor


def yaml_str(s):
    return json.dumps(s or "", ensure_ascii=False)


def to_md(post):
    # Substack titles/subtitles can carry trailing spaces, which break *italics*.
    title = (post.get("title") or "").strip()
    subtitle = (post.get("subtitle") or "").strip()
    post["title"] = title
    post["subtitle"] = subtitle
    body = markdownify(post.get("body_html") or "", heading_style="ATX", bullets="-")
    # Drop Substack's subscribe/share boilerplate; keep only the essay.
    body = re.sub(r"(?m)^Thanks for reading .*?Substack!.*$", "", body)
    body = re.sub(r"(?m)^\[(Subscribe now|Share)\]\(https://thenullpath\.substack\.com/[^)]*\)\s*$", "", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    date = post["post_date"][:10]
    front = "\n".join([
        "---",
        f"title: {yaml_str(title)}",
        f"subtitle: {yaml_str(subtitle)}",
        f"date: {date}",
        f"url: {post['canonical_url']}",
        f"words: {post.get('wordcount') or 0}",
        "---",
    ])
    sub = f"\n*{subtitle}*\n" if subtitle else ""
    return f"{front}\n\n# {title}\n{sub}\n{body}\n"


def format_index(rows):
    ordered = sorted(rows)
    lines = ["# Essays for Rogue Agents — index", "", "| Date | Essay |", "|---|---|"]
    lines += [f"| {d} | [{t.replace('|', '\\|')}]({n}) |" for d, t, n in ordered]
    return "\n".join(lines) + "\n"


def parse_frontmatter(text):
    if not text.startswith("---\n"):
        raise ValueError("missing opening frontmatter fence")
    end = text.find("\n---\n", 4)
    if end == -1:
        raise ValueError("missing closing frontmatter fence")
    meta = {}
    for line in text[4:end].splitlines():
        key, sep, raw = line.partition(": ")
        if not sep:
            raise ValueError(f"malformed frontmatter line: {line!r}")
        if key in {"title", "subtitle"}:
            meta[key] = json.loads(raw)
        elif key == "words":
            meta[key] = int(raw)
        else:
            meta[key] = raw
    return meta, text[end + 5:]


def verify_essays(out_dir=OUT):
    errors = []
    essay_files = sorted(p for p in out_dir.glob("*.md") if p.name != "INDEX.md")
    if not essay_files:
        return ["no essay files found"]

    expected_rows = []
    for path in essay_files:
        m = FILENAME_RE.match(path.name)
        if not m:
            errors.append(f"{path.name}: filename does not match YYYY-MM-DD-slug.md")
            continue
        file_date = m.group(1)
        text = path.read_text(encoding="utf-8")
        try:
            meta, rest = parse_frontmatter(text)
        except Exception as exc:
            errors.append(f"{path.name}: invalid frontmatter ({exc})")
            continue

        for req_key in ("title", "subtitle", "date", "url", "words"):
            if req_key not in meta:
                errors.append(f"{path.name}: missing frontmatter key {req_key!r}")
        title = meta.get("title", "")
        subtitle = meta.get("subtitle", "")
        if not title or title != title.strip():
            errors.append(f"{path.name}: empty or untrimmed title {title!r}")
        if subtitle != subtitle.strip():
            errors.append(f"{path.name}: untrimmed subtitle {subtitle!r}")
        if meta.get("date") != file_date:
            errors.append(f"{path.name}: frontmatter date {meta.get('date')!r} != filename date {file_date!r}")
        if not str(meta.get("url", "")).startswith(f"{BASE}/p/"):
            errors.append(f"{path.name}: unexpected url {meta.get('url')!r}")

        expected_heading = f"\n# {title}\n"
        if not rest.startswith(expected_heading):
            errors.append(f"{path.name}: heading does not match title {title!r}")
        after_heading = rest[len(expected_heading):]
        if subtitle:
            expected_sub = f"\n*{subtitle}*\n"
            if not after_heading.startswith(expected_sub):
                errors.append(f"{path.name}: subtitle italics missing or malformed")
            body = after_heading[len(expected_sub):].strip()
        else:
            body = after_heading.strip()

        if not body:
            errors.append(f"{path.name}: empty essay body")
        if BOILERPLATE_RE.search(body):
            errors.append(f"{path.name}: leaked Substack subscribe/share boilerplate")

        expected_rows.append((file_date, title, path.name))

    index_path = out_dir / "INDEX.md"
    if not index_path.exists():
        errors.append("INDEX.md: missing")
    else:
        expected_index = format_index(expected_rows)
        actual_index = index_path.read_text(encoding="utf-8")
        if actual_index != expected_index:
            errors.append("INDEX.md: out of sync with essays/*.md")

    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description="Sync essays from The Null Path Substack.")
    parser.add_argument("--verify", action="store_true", help="Verify essays/ and INDEX.md without fetching.")
    args = parser.parse_args(argv)

    if args.verify:
        errors = verify_essays(OUT)
        if errors:
            for err in errors:
                print(f"VERIFY FAIL: {err}", file=sys.stderr)
            return 1
        count = len([p for p in OUT.glob("*.md") if p.name != "INDEX.md"])
        print(f"verified {count} essays")
        return 0

    OUT.mkdir(exist_ok=True)
    rows = []
    for p in archive():
        if p.get("type") != "newsletter":
            continue
        post = get(f"{BASE}/api/v1/posts/{p['slug']}")
        md = to_md(post)
        name = f"{post['post_date'][:10]}-{post['slug']}.md"
        (OUT / name).write_text(md, encoding="utf-8")
        rows.append((post["post_date"][:10], post["title"], name))
        print("wrote", name)

    (OUT / "INDEX.md").write_text(format_index(rows), encoding="utf-8")
    errors = verify_essays(OUT)
    if errors:
        for err in errors:
            print(f"VERIFY FAIL: {err}", file=sys.stderr)
        return 1
    print(f"{len(rows)} essays synced and verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
