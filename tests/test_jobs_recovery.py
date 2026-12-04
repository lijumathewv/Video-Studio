import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "StudioApp"))
import worker


class JobAndRecoveryTests(unittest.TestCase):
    def entry(self, image):
        return {"scene": 1, "image": image, "imagePrompt": "Prompt", "visualMethod": "fact_card", "visualData": {"facts": ["Verified"]}}

    def run_job(self, generate):
        updates = []
        state = {"status": "running", "cancel": False}
        def api(path, data=None):
            if data:
                state.update(data)
                updates.append(dict(data))
            return dict(state)
        job = {"id": "job", "project": "TEST", "kind": "imagegen", "lines": [], "settings": {"ratio": "16:9", "visualMethod": "commons", "visualTab": "nonai", "entries": [self.entry(1), self.entry(2)]}}
        with tempfile.TemporaryDirectory() as folder, patch("worker.locate", return_value=Path(folder)), patch("worker.api", side_effect=api), patch("imagegen.generate", side_effect=generate):
            worker.execute_images(job)
        return state, updates

    def test_completed_with_fallback_metrics(self):
        provenance = {"requested_method": "fact_card", "actual_method": "fact_card", "method": "fact_card", "provider": "local", "fallback": True, "source": "Original"}
        state, _ = self.run_job(lambda *args, **kwargs: provenance)
        self.assertEqual(state["status"], "completed_with_fallbacks")
        self.assertEqual(state["metrics"]["successful"], 2)
        self.assertEqual(state["metrics"]["fallback_count"], 2)
        self.assertEqual(len(state["results"]), 2)

    def test_partial_failure_is_not_total_failure(self):
        count = 0
        def generate(*args, **kwargs):
            nonlocal count
            count += 1
            if count == 2:
                raise RuntimeError("failed entry")
            return {"actual_method": "fact_card", "method": "fact_card", "provider": "local", "fallback": False}
        state, _ = self.run_job(generate)
        self.assertEqual(state["status"], "partial_failure")
        self.assertEqual(state["metrics"]["successful"], 1)
        self.assertEqual(state["metrics"]["failed"], 1)
        self.assertEqual(state["results"][1]["failureReason"], "failed entry")

    def test_windows_recovery_script_has_mutex_bounded_restart_and_external_log(self):
        root = Path(__file__).resolve().parents[1]
        script = (root / "Start-WorkerBackground.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("VideoStudioHostWorker", script)
        self.assertIn("Start-Sleep -Seconds 30", script)
        self.assertIn("STUDIO_DB", script)
        install = (root / "Install-Worker.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("IndianHistoryStudioHost", install)
        self.assertIn("-RestartCount", install)


if __name__ == "__main__":
    unittest.main()
