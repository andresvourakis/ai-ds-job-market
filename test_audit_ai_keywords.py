"""Offline checks for the optional control sample."""

import io
import json
import unittest
from unittest.mock import patch

from audit_ai_keywords import load_us_preview, snippets_for


def page(job_id, text, cursor=None, date="2026-11-01"):
    return io.BytesIO(json.dumps({
        "sample": {"country": "US", "size": 2, "refreshed_at": date},
        "jobs": [{"id": job_id, "title": "Example", "organization": "Example Co", "description_text": text}],
        "next_cursor": cursor,
    }).encode())


class PreviewTests(unittest.TestCase):
    @patch("audit_ai_keywords.urlopen")
    def test_uses_the_same_context_rule_and_preserves_the_cursor(self, fetch):
        fetch.side_effect = [page(1, "Contact tracing", "a+b"), page(2, "Tracing LLM calls")]
        df = load_us_preview()
        self.assertEqual(fetch.call_args.args[0], "https://api.thejobsapi.com/v1/demo/jobs?limit=100&cursor=a%2Bb")
        self.assertIn("Tracing LLM", snippets_for("Tracing", df, 1)[1][0])
        self.assertIn("Contact tracing", snippets_for("Tracing", df, 1, rejected=True)[1][0])

    @patch("audit_ai_keywords.urlopen")
    def test_rejects_partial_repeated_or_mixed_samples(self, fetch):
        for pages in ([page(1, "A")], [page(1, "A", "more"), page(1, "A")],
                      [page(1, "A", "more"), page(2, "B", date="2026-11-02")]):
            fetch.side_effect = pages
            with self.assertRaises(ValueError):
                load_us_preview()
