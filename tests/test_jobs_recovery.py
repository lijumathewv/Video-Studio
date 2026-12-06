import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "StudioApp"))
import worker
import queue_store
import server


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

    def test_windows_recovery_scripts_cover_supervisor_watchdog_and_maintenance(self):
        root = Path(__file__).resolve().parents[1]
        script = (root / "Start-WorkerBackground.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("VideoStudioHostWorker", script)
        self.assertIn("AbandonedMutexException", script)
        self.assertIn("windows-worker-supervisor.pid", script)
        self.assertIn("python_resolved", script)
        self.assertIn("worker_restart_scheduled", script)
        self.assertIn("STUDIO_DB", script)
        install = (root / "Install-Worker.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("IndianHistoryStudioHost", install)
        self.assertIn("IndianHistoryStudioHostWatchdog", install)
        self.assertIn("RepetitionInterval", install)
        self.assertIn("-RestartCount", install)
        watchdog = (root / "Watch-Worker.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("Start-ScheduledTask", watchdog)
        self.assertIn("windows-worker.maintenance", watchdog)
        maintenance = (root / "Stop-WorkerForMaintenance.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("intentional maintenance", maintenance)

    def test_reconnect_delay_is_bounded(self):
        self.assertEqual([worker.retry_delay(i) for i in range(1, 7)], [5, 10, 20, 40, 60, 60])

    def test_low_memory_blocks_immediate_windows_job_without_dequeuing(self):
        previous = queue_store.DB
        try:
            with tempfile.TemporaryDirectory() as folder:
                queue_store.DB = Path(folder) / "queue.sqlite3"
                job = {"id": "low-memory", "status": "queued", "settings": {"backend": "windows", "mode": "immediate"}}
                queue_store.put(job)
                self.assertIsNone(queue_store.claim("windows", ready=False, available=False))
                self.assertEqual(queue_store.all_jobs()[0]["status"], "queued")
                claimed = queue_store.claim("windows", ready=False, available=True)
                self.assertEqual(claimed["status"], "running")
        finally:
            queue_store.DB = previous

    def test_host_status_reports_age_pids_and_availability_reason(self):
        previous = queue_store.DB
        try:
            with tempfile.TemporaryDirectory() as folder:
                queue_store.DB = Path(folder) / "host.sqlite3"
                server.host_update({"available": False, "ready": True, "worker_pid": 123, "supervisor_pid": 456})
                state = server.host_status()
                self.assertTrue(state["online"])
                self.assertFalse(state["worker_available"])
                self.assertEqual(state["availability"], "low_memory")
                self.assertEqual(state["worker_pid"], 123)
                self.assertLess(state["heartbeat_age_seconds"], 2)
                server.host_update({"maintenance": True})
                self.assertEqual(server.host_status()["availability"], "maintenance")
        finally:
            queue_store.DB = previous


if __name__ == "__main__":
    unittest.main()
