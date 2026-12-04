import sys
import json
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "StudioApp"))
from imagegen import Entry, Production, load
from non_ai_import import NonAIImport, merge_visuals


def production(video_type="long"):
    count = 1 if video_type == "short" else 3
    return Production(
        videoId="IH-009",
        title="Test",
        videoType=video_type,
        aspectRatio="9:16" if video_type == "short" else "16:9",
        voice="bm_george",
        speed=.95,
        entries=[Entry(scene=1, image=index, imagePrompt="Prompt", text="Narration", heading="Heading") for index in range(1, count+1)],
    )


class SchemaImportTests(unittest.TestCase):
    def test_schema_10_backward_compatibility_and_defaults(self):
        value = production()
        self.assertEqual(value.schemaVersion, "1.0")
        self.assertEqual(value.voice, "bm_george")
        self.assertEqual(value.speed, .95)
        self.assertEqual(value.aspectRatio, "16:9")
        self.assertEqual(len(value.entries), 3)
        short = production("short")
        self.assertEqual(short.aspectRatio, "9:16")
        self.assertEqual(len(short.entries), 1)

    def test_load_accepts_utf8_bom(self):
        with tempfile.TemporaryDirectory() as folder:
            project=Path(folder)
            (project/"Production.json").write_text(json.dumps(production().model_dump()),encoding="utf-8-sig")
            self.assertEqual(load(project).videoId,"IH-009")

    def test_rejects_unknown_schema_and_invalid_candidate(self):
        data = production().model_dump()
        data["schemaVersion"] = "2.0"
        with self.assertRaises(ValueError):
            Production(**data)
        with self.assertRaises(ValueError):
            Entry(scene=1, image=1, imagePrompt="Prompt", candidateId="https://evil.invalid")

    def test_non_ai_import_preserves_narration_and_unrelated_fields(self):
        original = production()
        patch = NonAIImport(**{
            "schemaVersion": "1.0",
            "videoId": "IH-009",
            "sourcePriorities": ["library", "commons", "met"],
            "entries": [{"scene": 1, "image": 1, "visualMethod": "historical_timeline", "visualData": {"items": [{"date": "1", "detail": "A"}, {"date": "2", "detail": "B"}]}}],
        })
        merged, preview = merge_visuals(original, patch)
        self.assertEqual(merged.entries[0].visualMethod, "historical_timeline")
        self.assertEqual(merged.entries[0].text, "Narration")
        self.assertEqual(merged.voice, "bm_george")
        self.assertEqual(merged.title, "Test")
        self.assertTrue(preview["unchangedNarration"])

    def test_non_ai_duplicate_unknown_and_extra_fields_rejected(self):
        with self.assertRaises(ValueError):
            merge_visuals(production(), NonAIImport(**{"schemaVersion": "1.0", "videoId": "IH-009", "entries": [{"scene": 1, "image": 1}, {"scene": 1, "image": 1}]}))
        with self.assertRaises(ValueError):
            merge_visuals(production(), NonAIImport(**{"schemaVersion": "1.0", "videoId": "IH-009", "entries": [{"scene": 9, "image": 1}]}))
        with self.assertRaises(ValueError):
            NonAIImport(**{"schemaVersion": "1.0", "videoId": "IH-009", "voice": "overwrite", "entries": [{"scene": 1, "image": 1}]})


if __name__ == "__main__":
    unittest.main()
