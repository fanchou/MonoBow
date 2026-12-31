"""Keep the two entry points to the experiment in sync."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ReadmeParity(unittest.TestCase):
    def setUp(self):
        self.zh = (ROOT / "README.md").read_text(encoding="utf8")
        self.en = (ROOT / "README.en.md").read_text(encoding="utf8")

    def test_commands_and_results(self):
        for pattern in (r"```bash\n([^`]+)```", r"\d{2}:\d{2}(?:\.\d+)?"):
            blocks = re.findall(pattern, self.zh)
            self.assertTrue(blocks)
            self.assertEqual(blocks, re.findall(pattern, self.en))

        def results(text):
            return [
                re.findall(r"\d+(?:\.\d+)?", line)
                for line in text.splitlines()
                if line.startswith("|")
            ]

        self.assertTrue(results(self.zh))
        self.assertEqual(results(self.zh), results(self.en))

    def test_navigation_media_and_sources(self):
        def destinations(text, other):
            headings = re.findall(r"^### (.+)$", text, re.M)
            anchors = ["#" + h.lower().replace(" ", "-") for h in headings]
            urls = re.findall(r"\]\(([^)]+)\)", text)
            self.assertIn(other, urls)
            for url in urls:
                if url.startswith("#"):
                    self.assertIn(url, anchors)
                    yield anchors.index(url)
                elif url != other:
                    target = url.removeprefix(
                        "https://raw.githubusercontent.com/fanchou/MonoBow/main/"
                    )
                    if not target.startswith("https://"):
                        path = ROOT / target.split("#")[0]
                        self.assertTrue(
                            path.is_dir() if target.endswith("/") else path.is_file(),
                            url,
                        )
                    yield url

        self.assertEqual(
            list(destinations(self.zh, "README.en.md")),
            list(destinations(self.en, "README.md")),
        )
