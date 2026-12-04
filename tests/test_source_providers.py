import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "StudioApp"))
import commons_search
import museum_search
import smithsonian_search
import source_cache
from historical_library import validate_candidate


class ProviderTests(unittest.TestCase):
    def met_object(self):
        return {"objectID": 42, "isPublicDomain": True, "primaryImageSmall": "https://images.metmuseum.org/a.jpg", "primaryImage": "https://images.metmuseum.org/original/a.jpg", "objectURL": "https://www.metmuseum.org/art/collection/search/42", "title": "Historic vessel", "culture": "Example", "objectDate": "100 BCE"}

    def smith_row(self):
        return {"id": "nmah_123", "title": "Historic object", "unitCode": "NMAH", "url": "https://americanhistory.si.edu/object/123", "content": {"descriptiveNonRepeating": {"record_link": "https://americanhistory.si.edu/object/123", "metadata_usage": {"access": "CC0"}, "online_media": {"media": [{"content": "https://ids.si.edu/ids/deliveryService?id=123", "usage": {"access": "CC0"}}]}}, "freetext": {"date": [{"content": "1900"}], "name": [{"content": "Maker"}]}}}

    def test_met_uses_v11_search_and_cache(self):
        calls = []
        def request(provider, url, *args):
            calls.append(url)
            return {"objectIDs": [42]} if "/v1.1/search" in url else self.met_object()
        with tempfile.TemporaryDirectory() as folder, patch("source_cache.DB", Path(folder)/"cache.sqlite3"), patch("museum_search.request_json", side_effect=request):
            first = museum_search.search_met("vessel", refresh=True, limit=2)
            second = museum_search.search_met("vessel", refresh=False, limit=2)
            self.assertEqual(first[0]["id"], "met:42")
            self.assertEqual(first, second)
            self.assertTrue(any("/v1.1/search" in url for url in calls))
            self.assertFalse(any("/v1/search" in url for url in calls))

    def test_met_failure_is_explicit(self):
        with patch("museum_search.request_json", side_effect=RuntimeError("met HTTP 503")):
            with self.assertRaisesRegex(RuntimeError, "503"):
                museum_search.search_met("vessel", refresh=True)

    def test_smithsonian_requires_key_and_only_accepts_cc0(self):
        with patch("smithsonian_search.credential", return_value=""):
            with self.assertRaisesRegex(RuntimeError, "not configured"):
                smithsonian_search.search_smithsonian("history")
        row = self.smith_row()
        candidate = smithsonian_search._candidate(row, "history")
        self.assertEqual(candidate["license"], "CC0 1.0")
        row["content"]["descriptiveNonRepeating"]["online_media"]["media"][0]["usage"]["access"] = "restricted"
        self.assertIsNone(smithsonian_search._candidate(row, "history"))

    def test_source_url_validation(self):
        validate_candidate({"id": "met:42", "provider": "met", "license": "CC0", "creator": "Met", "license_url": "https://creativecommons.org/publicdomain/zero/1.0/", "url": "https://images.metmuseum.org/a.jpg", "source": "https://www.metmuseum.org/art/collection/search/42"})
        validate_candidate({"id": "smithsonian:nmah_123", "provider": "smithsonian", "license": "CC0 1.0", "creator": "Smithsonian", "license_url": "https://creativecommons.org/publicdomain/zero/1.0/", "url": "https://ids.si.edu/a.jpg", "source": "https://americanhistory.si.edu/object/123"})
        with self.assertRaises(ValueError):
            validate_candidate({"id": "smithsonian:nmah_123", "provider": "smithsonian", "license": "CC0 1.0", "url": "https://evil.invalid/a.jpg", "source": "https://americanhistory.si.edu/object/123"})

    def test_rate_limit_records_cooldown_without_leaking_url(self):
        error = urllib.error.HTTPError("https://example.invalid?api_key=secret", 429, "rate", {"Retry-After": "90"}, None)
        with tempfile.TemporaryDirectory() as folder, patch("source_cache.DB", Path(folder)/"cache.sqlite3"), patch("source_cache.urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "HTTP 429") as caught:
                source_cache.request_json("test-provider", "https://example.invalid?api_key=secret", interval=0)
            self.assertNotIn("secret", str(caught.exception))
            state = source_cache.availability("test-provider")
            self.assertFalse(state["available"])


if __name__ == "__main__":
    unittest.main()
