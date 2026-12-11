import io
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "fetch_tmdb_descriptions.py"
SPEC = importlib.util.spec_from_file_location("fetch_tmdb_descriptions", SCRIPT_PATH)
fetcher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fetcher)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()


class FetchDescriptionsTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.data_path = Path(self.temp_dir.name) / "data.json"
        self.data = {
            "Browse": {
                "DVD": {
                    "A": {"title": "Unique Film", "image": "a.jpg", "description": ""},
                    "B": {
                        "title": "Already Described",
                        "image": "b.jpg",
                        "description": "Keep this text.",
                    },
                    "C": {"title": "Ambiguous Show", "image": "c.jpg", "description": ""},
                }
            }
        }
        self.data_path.write_text(json.dumps(self.data), encoding="utf-8")
        self.responses = {
            "Unique Film": [
                {
                    "media_type": "person",
                    "id": 20,
                    "name": "Unique Film",
                    "overview": "not a title result",
                },
                {
                    "media_type": "movie",
                    "id": 10,
                    "title": "Unique Film",
                    "overview": "Fetched synopsis.",
                },
                {
                    "media_type": "movie",
                    "id": 11,
                    "title": "A Different Film",
                    "overview": "Not an exact match.",
                },
            ],
            "Ambiguous Show": [
                {
                    "media_type": "tv",
                    "id": 30,
                    "name": "Ambiguous Show",
                    "overview": "TV synopsis.",
                },
                {
                    "media_type": "movie",
                    "id": 31,
                    "title": "Ambiguous Show",
                    "overview": "Movie synopsis.",
                },
            ],
        }

    def tearDown(self):
        self.temp_dir.cleanup()

    def fake_urlopen(self, request, timeout):
        self.assertEqual(timeout, 20)
        headers = dict(request.header_items())
        self.assertEqual(headers.get("Authorization"), "Bearer test-token")
        title = parse_qs(urlsplit(request.full_url).query)["query"][0]
        payload = {"results": self.responses[title]}
        return FakeResponse(json.dumps(payload).encode("utf-8"))

    def run_script(self, *args):
        with (
            patch.object(fetcher, "urlopen", side_effect=self.fake_urlopen),
            patch.dict(os.environ, {"TMDB_READ_ACCESS_TOKEN": "test-token"}),
            patch.object(
                sys,
                "argv",
                ["fetch_tmdb_descriptions.py", "--file", str(self.data_path), *args],
            ),
        ):
            return fetcher.main()

    def test_apply_fills_only_unique_exact_matches(self):
        self.assertEqual(self.run_script("--apply"), 0)
        updated = json.loads(self.data_path.read_text(encoding="utf-8"))
        items = updated["Browse"]["DVD"]
        self.assertEqual(items["A"]["description"], "Fetched synopsis.")
        self.assertEqual(items["B"]["description"], "Keep this text.")
        self.assertEqual(items["C"]["description"], "")

    def test_default_dry_run_does_not_change_file(self):
        original = self.data_path.read_bytes()
        self.assertEqual(self.run_script(), 0)
        self.assertEqual(self.data_path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
