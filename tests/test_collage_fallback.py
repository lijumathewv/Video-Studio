import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "StudioApp"))
from imagegen import Entry, generate


class CollageFallbackTests(unittest.TestCase):
    def test_collage_component_provenance(self):
        def discover(project, entry, *args):
            return {"candidates": [{"id": entry.searchKeywords, "score": 90}]}
        def acquire(candidate, *args):
            output = io.BytesIO()
            Image.new("RGB", (100, 100), "red" if candidate["id"] == "one" else "blue").save(output, format="PNG")
            return output.getvalue(), {"id": candidate["id"], "original_digest": candidate["id"].ljust(64, "0")[:64], "license": "CC0", "title": candidate["id"], "source": "https://example.invalid", "provider": "commons"}
        with tempfile.TemporaryDirectory() as folder, patch("collage.discover", side_effect=discover), patch("collage.acquire", side_effect=acquire):
            project = Path(folder) / "TEST-002"
            project.mkdir()
            entry = Entry(scene=1, image=1, imagePrompt="test", visualMethod="historical_collage", visualData={"queries": ["one", "two"]})
            metadata = generate(project, entry, "16:9", lambda: False, nonai=True)
            self.assertEqual(len(metadata["components"]), 2)
            self.assertEqual(len(json.loads((project / "Attribution.json").read_text())), 2)

    def test_configured_fallback_requires_and_uses_structured_data(self):
        with tempfile.TemporaryDirectory() as folder:
            entry = Entry(scene=1, image=1, imagePrompt="test", heading="Verified", visualMethod="historical_map", visualData={"facts": ["Verified fact"]}, fallbackMethods=["fact_card"])
            metadata = generate(Path(folder), entry, "16:9", lambda: False, nonai=True)
            self.assertEqual(metadata["actual_method"], "fact_card")
            self.assertTrue(metadata["fallback"])

    def test_manual_selection_is_not_replaced_by_fallback(self):
        entry = Entry(scene=1, image=1, imagePrompt="test", visualMethod="commons", candidateId="123", visualData={"facts": ["Verified"]}, fallbackMethods=["fact_card"])
        with tempfile.TemporaryDirectory() as folder, patch("historical_candidates.discover", return_value={"queries": [], "candidates": [], "warnings": []}):
            with self.assertRaises(RuntimeError):
                generate(Path(folder), entry, "16:9", lambda: False, nonai=True)

    def test_cloud_is_rejected_in_fallback_schema(self):
        with self.assertRaises(ValueError):
            Entry(scene=1, image=1, imagePrompt="test", fallbackMethods=["cloud"])


if __name__ == "__main__":
    unittest.main()
