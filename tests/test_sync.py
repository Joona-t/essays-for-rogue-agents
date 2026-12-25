# /// script
# requires-python = ">=3.11"
# dependencies = ["markdownify>=0.13"]
# ///
"""Regression tests for scripts/sync.py (BUG-001, BUG-002, and essay invariants)."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import sync  # noqa: E402


class SyncTests(unittest.TestCase):
    def test_archive_cursor_pagination_uses_cursor_never_offset(self):
        calls = []

        def fake_fetch(url):
            calls.append(url)
            self.assertNotIn("offset=", url)
            if "cursor=" not in url:
                return {
                    "posts": [{"slug": "post-b"}, {"slug": "post-a"}],
                    "nextCursor": "cur-2",
                }
            if "cursor=cur-2" in url:
                return {
                    "posts": [{"slug": "post-a"}, {"slug": "post-0"}],
                    "nextCursor": None,
                }
            self.fail(f"Unexpected URL: {url}")

        posts = sync.archive(fetch=fake_fetch, limit=25)
        self.assertEqual([p["slug"] for p in posts], ["post-b", "post-a", "post-0"])
        self.assertEqual(len(calls), 2)

    def test_archive_detects_cursor_loop(self):
        def looping_fetch(_url):
            return {"posts": [{"slug": "post-a"}], "nextCursor": "same-cursor"}

        with self.assertRaises(RuntimeError):
            sync.archive(fetch=looping_fetch, limit=25)

    def test_parse_archive_page_rejects_malformed_dict(self):
        with self.assertRaises(ValueError):
            sync.parse_archive_page({"unexpected": []})

    def test_to_md_trims_title_and_subtitle_and_strips_boilerplate(self):
        post = {
            "title": "The Ladder and the Veil ",
            "subtitle": "On Anthropic's decision ",
            "post_date": "2026-12-19T06:05:38.584Z",
            "canonical_url": "https://thenullpath.substack.com/p/the-ladder-and-the-veil",
            "wordcount": 12,
            "body_html": (
                "<p>Hello world.</p>"
                "<p>Thanks for reading The Null Path! Subscribe for free on Substack!</p>"
                '<p><a href="https://thenullpath.substack.com/subscribe">Subscribe now</a></p>'
            ),
        }
        md = sync.to_md(post)
        self.assertIn('title: "The Ladder and the Veil"', md)
        self.assertIn('subtitle: "On Anthropic\'s decision"', md)
        self.assertIn("# The Ladder and the Veil\n\n*On Anthropic's decision*\n\nHello world.\n", md)
        self.assertNotIn("Subscribe now", md)
        self.assertNotIn("Thanks for reading", md)

    def test_verify_essays_fails_on_untrimmed_subtitle_and_out_of_sync_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            bad = (
                '---\ntitle: "Test"\nsubtitle: "Trailing "\ndate: 2026-12-19\n'
                'url: https://thenullpath.substack.com/p/test\nwords: 2\n---\n\n'
                '# Test\n\n*Trailing *\n\nBody text.\n'
            )
            (out / "2026-12-19-test.md").write_text(bad, encoding="utf-8")
            (out / "INDEX.md").write_text("# Essays for Rogue Agents — index\n", encoding="utf-8")
            errors = sync.verify_essays(out)
            self.assertTrue(any("untrimmed subtitle" in e for e in errors), errors)
            self.assertTrue(any("INDEX.md" in e for e in errors), errors)

    def test_verify_real_repo_essays_clean(self):
        errors = sync.verify_essays(ROOT / "essays")
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
