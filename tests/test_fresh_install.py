import json
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "StudioApp"))
import channels
import queue_store
import server
import storage
import worker


class FreshInstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.previous_db = queue_store.DB
        self.previous_storage_root = storage.ROOT
        self.previous_channels_root = channels.ROOT
        queue_store.DB = self.root / "runtime" / "studio.sqlite3"
        storage.ROOT = self.root / "projects"
        channels.ROOT = storage.ROOT
        self.client = TestClient(server.app)

    def tearDown(self):
        self.client.close()
        queue_store.DB = self.previous_db
        storage.ROOT = self.previous_storage_root
        channels.ROOT = self.previous_channels_root
        self.temp.cleanup()

    def seed_host(self, value):
        with queue_store.connect() as connection:
            connection.execute("INSERT OR REPLACE INTO host VALUES (1,?)", (value if isinstance(value, str) else json.dumps(value),))

    def queue(self, backend="windows", mode="immediate", job_id="job"):
        queue_store.put({"id": job_id, "status": "queued", "settings": {"backend": backend, "mode": mode}})

    def test_empty_runtime_host_and_project_endpoints(self):
        self.assertFalse(queue_store.DB.exists())
        response = self.client.get("/api/host")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "heartbeat_age_seconds": None,
            "online": False,
            "ready": False,
            "worker_available": False,
            "availability": "offline",
        })
        self.assertTrue(queue_store.DB.exists())
        self.assertEqual(self.client.get("/api/projects").json(), [])
        channels_response = self.client.get("/api/channels")
        self.assertEqual(channels_response.status_code, 200)
        self.assertEqual(channels_response.json()[0]["id"], channels.DEFAULT)

    def test_linux_claim_succeeds_without_windows_host(self):
        self.queue(backend="linux")
        response = self.client.post("/api/worker/claim", json={"backend": "linux"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "running")
        self.assertEqual(response.json()["backend"], "linux")

    def test_windows_claim_waits_for_first_heartbeat(self):
        self.queue(backend="windows")
        response = self.client.post("/api/worker/claim", json={"backend": "windows"})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json())
        self.assertEqual(queue_store.all_jobs()[0]["status"], "queued")

    def test_first_heartbeat_expiration_and_recovery(self):
        registered = self.client.post("/api/host", json={"ready": True, "available": True, "worker_pid": 10})
        self.assertEqual(registered.status_code, 200)
        live = self.client.get("/api/host").json()
        self.assertTrue(live["online"])
        self.assertTrue(live["ready"])
        self.assertTrue(live["worker_available"])
        self.seed_host({"seen": time.time() - 31, "ready": True, "available": True})
        expired = self.client.get("/api/host").json()
        self.assertFalse(expired["online"])
        self.assertFalse(expired["ready"])
        self.assertFalse(expired["worker_available"])
        self.assertGreaterEqual(expired["heartbeat_age_seconds"], 30)
        self.client.post("/api/host", json={"ready": False, "available": True, "worker_pid": 11})
        recovered = self.client.get("/api/host").json()
        self.assertTrue(recovered["online"])
        self.assertEqual(recovered["worker_pid"], 11)

    def test_missing_invalid_and_malformed_heartbeat_records_are_offline(self):
        invalid = [
            {},
            {"seen": None},
            {"seen": "not-a-number"},
            {"seen": True},
            {"seen": float("nan")},
            {"seen": float("inf")},
            {"seen": time.time() + 3600},
        ]
        for record in invalid:
            with self.subTest(record=record):
                self.seed_host(record)
                response = self.client.get("/api/host")
                self.assertEqual(response.status_code, 200)
                state = response.json()
                self.assertFalse(state["online"])
                self.assertFalse(state["ready"])
                self.assertFalse(state["worker_available"])
                self.assertIsNone(state["heartbeat_age_seconds"])
        self.seed_host("{not-json")
        self.assertEqual(self.client.get("/api/host").json()["availability"], "offline")

    def test_maintenance_and_low_memory_keep_windows_jobs_queued(self):
        for state, expected in [
            ({"maintenance": True, "available": True}, "maintenance"),
            ({"maintenance": False, "available": False}, "low_memory"),
        ]:
            with self.subTest(expected=expected):
                queue_store.DB.unlink(missing_ok=True)
                self.client.post("/api/host", json={"ready": True, **state})
                self.queue(job_id=expected)
                status = self.client.get("/api/host").json()
                self.assertEqual(status["availability"], expected)
                response = self.client.post("/api/worker/claim", json={"backend": "windows"})
                self.assertEqual(response.status_code, 200)
                self.assertIsNone(response.json())
                self.assertEqual(queue_store.all_jobs()[0]["status"], "queued")

    def test_upgraded_host_record_defaults_available(self):
        self.seed_host({"seen": time.time(), "ready": True, "qsv": True})
        state = self.client.get("/api/host").json()
        self.assertTrue(state["online"])
        self.assertTrue(state["worker_available"])
        self.assertTrue(state["qsv"])

    def test_upgraded_running_job_with_missing_heartbeat_is_interruptible(self):
        queue_store.put({"id": "legacy", "status": "running", "lines": [], "settings": {"backend": "linux", "mode": "immediate"}})
        response = self.client.post("/api/jobs/legacy/interrupt")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "failed")
        self.assertIn("Worker heartbeat timed out", response.json()["lines"])

    def test_qsv_probe_executes_encoder(self):
        completed = type("Completed", (), {"returncode": 0, "stderr": ""})()
        with patch("worker.subprocess.run", return_value=completed) as run:
            available, error = worker.qsv_probe(" V..... h264_qsv ")
        self.assertTrue(available)
        self.assertEqual(error, "")
        self.assertIn("h264_qsv", run.call_args.args[0])
        failed = type("Completed", (), {"returncode": 1, "stderr": "no device"})()
        with patch("worker.subprocess.run", return_value=failed):
            self.assertEqual(worker.qsv_probe("h264_qsv"), (False, "no device"))
        self.assertEqual(worker.qsv_probe("libx264"), (False, "encoder not listed"))


if __name__ == "__main__":
    unittest.main()
