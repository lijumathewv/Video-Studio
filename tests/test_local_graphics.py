import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "StudioApp"))
from imagegen import Entry, _commit_images, generate
from local_graphics import render
from visual_templates import merge, default_template, save_channel, resolve


class GraphicsTests(unittest.TestCase):
    def entry(self, method, data):
        return Entry(scene=1, image=1, imagePrompt="Local graphic", heading="Verified heading", visualMethod=method, visualData=data)

    def test_all_local_methods_landscape_and_portrait(self):
        cases = [
            ("historical_timeline", {"items": [{"date": "100 BCE", "detail": "Author supplied"}, {"date": "50 BCE", "detail": "Author supplied"}]}),
            ("comparison_graphic", {"items": [{"label": "Object A", "detail": "Author supplied"}, {"label": "Object B", "detail": "Author supplied"}]}),
            ("historical_map", {"locations": [{"name": "A", "lat": 10, "lon": 70}, {"name": "B", "lat": 20, "lon": 80}]}),
            ("fact_card", {"facts": ["First supplied fact", "Second supplied fact"]}),
        ]
        for method, data in cases:
            for ratio, size in (("16:9", (1920, 1080)), ("9:16", (1080, 1920))):
                raw, metadata = render(self.entry(method, data), ratio, method)
                self.assertEqual(Image.open(io.BytesIO(raw)).size, size)
                self.assertEqual(metadata["method"], method)

    def test_generation_and_attribution(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder) / "TEST-001"
            project.mkdir()
            entry = self.entry("fact_card", {"facts": ["Verified fact"]})
            metadata = generate(project, entry, "16:9", lambda: False, nonai=True)
            self.assertEqual(metadata["actual_method"], "fact_card")
            self.assertTrue((project / "Attribution.json").exists())

    def test_invalid_structured_data(self):
        with self.assertRaises(ValueError):
            render(self.entry("historical_map", {"locations": [{"name": "A", "lat": 100, "lon": 70}, {"name": "B", "lat": 20, "lon": 80}]}), "16:9", "historical_map")
        with self.assertRaises(ValueError):
            render(self.entry("fact_card", {"facts": [""]}), "16:9", "fact_card")

    def test_template_validation_and_override(self):
        template = merge(default_template(), {"backgroundColor": "#102030", "timelineStyle": {"lineWidth": 6}})
        self.assertEqual(template["backgroundColor"], "#102030")
        with self.assertRaises(ValueError):
            merge(default_template(), {"backgroundColor": "red"})

    def test_channel_template_inheritance_and_project_override(self):
        import queue_store
        with tempfile.TemporaryDirectory() as folder, patch.object(queue_store, "DB", Path(folder)/"studio.sqlite3"):
            project=Path(folder)/"kerala-history"/"Projects"/"KH-001";project.mkdir(parents=True)
            save_channel("kerala-history", {**default_template(), "accentColor": "#112233"})
            inherited=resolve(project, {"textColor": "#abcdef"}, "16:9")
            self.assertEqual(inherited["accentColor"], "#112233")
            self.assertEqual(inherited["textColor"], "#abcdef")

    def test_non_ai_never_calls_paid_provider(self):
        entry = self.entry("cloud", {})
        with tempfile.TemporaryDirectory() as folder, patch("providers.fetch") as paid:
            with self.assertRaises(RuntimeError):
                generate(Path(folder), entry, "16:9", lambda: False, nonai=True)
            paid.assert_not_called()

    def test_safe_file_replacement_rolls_back(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder)
            (project / "OriginalImages").mkdir()
            (project / "Images").mkdir()
            original_target = project / "OriginalImages" / "x.png"
            final_target = project / "Images" / "x.png"
            Image.new("RGB", (10, 10), "red").save(original_target)
            Image.new("RGB", (10, 10), "blue").save(final_target)
            old_original, old_final = original_target.read_bytes(), final_target.read_bytes()
            real_replace = __import__("os").replace
            calls = 0
            def fail_second(source, target):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError("simulated")
                return real_replace(source, target)
            with patch("imagegen.os.replace", side_effect=fail_second):
                with self.assertRaises(OSError):
                    _commit_images(project, Image.new("RGB", (10, 10), "green"), Image.new("RGB", (10, 10), "yellow"), "x.png")
            self.assertEqual(original_target.read_bytes(), old_original)
            self.assertEqual(final_target.read_bytes(), old_final)


if __name__ == "__main__":
    unittest.main()
