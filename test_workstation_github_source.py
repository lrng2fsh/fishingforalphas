"""Exercise pinned source selection and provenance through the research planner."""
from hashlib import sha256
from io import BytesIO
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from workstation.planner import run_research


class GitHubSourceTests(TestCase):
    revision = "a" * 40
    url = f"https://github.com/example/research/blob/{revision}/rules.md#L2-L3"

    def run_excerpt(self, url, prompt=None):
        planner = Mock(model="fixture")
        planner.propose.return_value = {"steps": [{"tool": "github_excerpt", "arguments": {
            "url": url, "first_line": 2, "last_line": 3,
        }}]}
        return run_research(planner, prompt or f"Inspect [{url}].", None, None, {})[1]["steps"][0]

    @patch("workstation.github_sources.build_opener")
    def test_pinned_read_retains_source_and_excerpt(self, build_opener):
        text = b"# Rules\nEntry rule\nExit rule\n"
        opener = build_opener.return_value
        opener.open.return_value = BytesIO(text)
        step = self.run_excerpt(self.url)
        self.assertEqual(step["status"], "completed")
        self.assertEqual(opener.open.call_args.args[0].full_url,
                         f"https://raw.githubusercontent.com/example/research/{self.revision}/rules.md")
        result = step["result"]
        self.assertEqual(result["source"], {"url": self.url, "commit": self.revision})
        self.assertEqual(result["evidence"]["text_sha256"], sha256(text).hexdigest())
        self.assertEqual(result["evidence"]["excerpt"],
                         [{"line": 2, "text": "Entry rule"}, {"line": 3, "text": "Exit rule"}])

    @patch("workstation.github_sources.build_opener")
    def test_only_user_supplied_pinned_paths_are_fetched(self, build_opener):
        for url, prompt in (
            (self.url, "Inspect the strategy."),
            (self.url.replace(self.revision, "main"), None),
            (self.url.replace("github.com/", "github.com.example.net/"), None),
            (self.url.replace("rules.md", "../rules.md"), None),
        ):
            with self.subTest(url=url, prompt=prompt):
                self.assertEqual(self.run_excerpt(url, prompt)["status"], "failed")
        build_opener.assert_not_called()

    @patch("workstation.github_sources.build_opener")
    def test_unavailable_or_oversized_source_yields_failed_step(self, build_opener):
        opener = build_opener.return_value
        opener.open.side_effect = HTTPError(self.url, 302, "Redirect", {}, None)
        self.assertIn("could not be retrieved", self.run_excerpt(self.url)["error"])
        self.assertIsNone(build_opener.call_args.args[0].redirect_request(None, None, None, None, None, None))
        opener.open.side_effect = None
        opener.open.return_value = BytesIO(b"x" * (256 * 1024 + 1))
        self.assertIn("size limit", self.run_excerpt(self.url)["error"])
