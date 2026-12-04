"""
API tests for the StegnoX backend.

Each test gets a fresh app with its own temporary data directory.
"""

import io
import json
import os
import shutil
import tempfile
import unittest

import numpy as np
from PIL import Image

from backend.app import create_app
from jobqueue.job_queue import JobQueue
from jobqueue.worker import Worker
from storage.storage_service import StorageService


def png_bytes(size=(64, 64), color=(120, 80, 200), noise=False):
    if noise:
        rng = np.random.default_rng(0)
        img = Image.fromarray(rng.integers(0, 256, (size[1], size[0], 3), dtype=np.uint8), "RGB")
    else:
        img = Image.new("RGB", size, color=color)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    return buf


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self.data_dir = tempfile.mkdtemp()
        self.app = create_app("testing", overrides={
            "DATA_DIR": self.data_dir,
            "JWT_SECRET_KEY": "x" * 40,
            "FRONTEND_DIST": os.path.join(self.data_dir, "no-frontend"),
        })
        self.client = self.app.test_client()

    def tearDown(self):
        shutil.rmtree(self.data_dir, ignore_errors=True)

    # helpers
    def register(self, username="alice", password="correct-horse", email=None):
        return self.client.post("/api/v1/auth/register", json={
            "username": username,
            "email": email or f"{username}@example.com",
            "password": password,
        })

    def token(self, username="alice"):
        resp = self.register(username)
        self.assertEqual(resp.status_code, 201, resp.get_json())
        return resp.get_json()["data"]["token"]

    def auth(self, token):
        return {"Authorization": f"Bearer {token}"}


class TestHealthAndFrontend(ApiTestCase):
    def test_health(self):
        resp = self.client.get("/api/v1/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["status"], "ok")

    def test_root_without_frontend_returns_api_info(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["name"], "StegnoX API")

    def test_unknown_api_route_is_json_404(self):
        resp = self.client.get("/api/v1/nope")
        self.assertEqual(resp.status_code, 404)
        self.assertFalse(resp.get_json()["success"])

    def test_security_headers(self):
        resp = self.client.get("/api/v1/health")
        self.assertIn("Content-Security-Policy", resp.headers)
        self.assertEqual(resp.headers["X-Content-Type-Options"], "nosniff")

    def test_serves_built_frontend_with_spa_fallback(self):
        dist = os.path.join(self.data_dir, "dist")
        os.makedirs(os.path.join(dist, "assets"))
        with open(os.path.join(dist, "index.html"), "w") as f:
            f.write("<html>app</html>")
        with open(os.path.join(dist, "assets", "app.js"), "w") as f:
            f.write("console.log(1)")
        app = create_app("testing", overrides={"DATA_DIR": self.data_dir, "FRONTEND_DIST": dist})
        client = app.test_client()
        self.assertIn(b"app", client.get("/").data)
        self.assertIn(b"app", client.get("/jobs/123").data)
        self.assertIn(b"console", client.get("/assets/app.js").data)


class TestAuth(ApiTestCase):
    def test_register_login_me(self):
        token = self.token()
        resp = self.client.post("/api/v1/auth/login", json={"username": "alice", "password": "correct-horse"})
        self.assertEqual(resp.status_code, 200)
        me = self.client.get("/api/v1/auth/me", headers=self.auth(token))
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.get_json()["data"]["user"]["username"], "alice")
        self.assertNotIn("password_hash", me.get_json()["data"]["user"])

    def test_wrong_password(self):
        self.token()
        resp = self.client.post("/api/v1/auth/login", json={"username": "alice", "password": "nope-nope"})
        self.assertEqual(resp.status_code, 401)

    def test_duplicate_username_case_insensitive(self):
        self.token("alice")
        resp = self.register("ALICE", email="other@example.com")
        self.assertEqual(resp.status_code, 409)

    def test_validation(self):
        self.assertEqual(self.register(password="short").status_code, 400)
        self.assertEqual(self.register(username="a").status_code, 400)
        self.assertEqual(self.register(email="not-an-email").status_code, 400)
        resp = self.client.post("/api/v1/auth/register", data="nope", content_type="text/plain")
        self.assertEqual(resp.status_code, 400)

    def test_protected_routes_need_token(self):
        self.assertEqual(self.client.get("/api/v1/jobs").status_code, 401)
        resp = self.client.get("/api/v1/jobs", headers={"Authorization": "Bearer garbage"})
        self.assertEqual(resp.status_code, 401)

    def test_admin_routes_need_admin(self):
        token = self.token()
        self.assertEqual(self.client.get("/api/v1/admin/metrics", headers=self.auth(token)).status_code, 403)

    def test_admin_usernames_bootstrap(self):
        self.app.config["ADMIN_USERNAMES"] = "root"
        token = self.token("root")
        resp = self.client.get("/api/v1/admin/queue", headers=self.auth(token))
        self.assertEqual(resp.status_code, 200)


class TestAnalysis(ApiTestCase):
    def test_analyze_all_methods_and_results_are_saved_as_valid_json(self):
        token = self.token()
        resp = self.client.post("/api/v1/analysis/analyze", headers=self.auth(token), data={
            "file": (png_bytes(noise=True), "noise.png"), "methods": "all"})
        self.assertEqual(resp.status_code, 200, resp.get_json())
        data = resp.get_json()["data"]
        self.assertIn("bit_plane_analysis", data)
        # Regression: numpy int64 used to break saving and leave corrupt JSON.
        results_dir = os.path.join(self.data_dir, "storage", "results")
        files = os.listdir(results_dir)
        self.assertEqual(len(files), 1)
        with open(os.path.join(results_dir, files[0])) as f:
            saved = json.load(f)
        self.assertIn("bit_plane_analysis", saved["results"])
        # Uploaded file is not kept after a one-off analysis
        self.assertEqual(os.listdir(os.path.join(self.data_dir, "uploads")), [])

    def test_analyze_rejects_unknown_methods(self):
        token = self.token()
        resp = self.client.post("/api/v1/analysis/analyze", headers=self.auth(token), data={
            "file": (png_bytes(), "a.png"), "methods": "lsb_extraction,__init__"})
        self.assertEqual(resp.status_code, 400)

    def test_analyze_rejects_non_images(self):
        token = self.token()
        resp = self.client.post("/api/v1/analysis/analyze", headers=self.auth(token), data={
            "file": (io.BytesIO(b"not really a png"), "fake.png")})
        self.assertEqual(resp.status_code, 400)

    def test_encode_download_decode_round_trip(self):
        token = self.token()
        for method in ("lsb_encoding", "parity_bit_encoding", "metadata_encoding"):
            secret = f"flag{{{method}}}"
            resp = self.client.post("/api/v1/analysis/encode", headers=self.auth(token), data={
                "file": (png_bytes(), "cover.png"), "message": secret, "method": method})
            self.assertEqual(resp.status_code, 200, resp.get_json())
            filename = resp.get_json()["data"]["filename"]

            img = self.client.get(f"/api/v1/analysis/images/{filename}", headers=self.auth(token))
            self.assertEqual(img.status_code, 200)
            self.assertEqual(img.mimetype, "image/png")

            resp = self.client.post("/api/v1/analysis/analyze", headers=self.auth(token), data={
                "file": (io.BytesIO(img.data), "stego.png")})
            results = resp.get_json()["data"]
            found = json.dumps(results)
            self.assertIn(secret, found, method)

    def test_encode_validation(self):
        token = self.token()
        resp = self.client.post("/api/v1/analysis/encode", headers=self.auth(token), data={
            "file": (png_bytes(), "c.png"), "message": "hi", "method": "extract_all_methods"})
        self.assertEqual(resp.status_code, 400)
        resp = self.client.post("/api/v1/analysis/encode", headers=self.auth(token), data={
            "file": (png_bytes(size=(4, 4)), "c.png"), "message": "x" * 500})
        self.assertEqual(resp.status_code, 400)

    def test_images_are_private_to_their_owner(self):
        alice = self.token("alice")
        bob = self.token("bobby")
        resp = self.client.post("/api/v1/analysis/encode", headers=self.auth(alice), data={
            "file": (png_bytes(), "cover.png"), "message": "secret"})
        filename = resp.get_json()["data"]["filename"]
        self.assertEqual(
            self.client.get(f"/api/v1/analysis/images/{filename}", headers=self.auth(bob)).status_code, 404)

    def test_image_path_traversal_is_rejected(self):
        token = self.token()
        resp = self.client.get("/api/v1/analysis/images/..%2F..%2Fusers.json", headers=self.auth(token))
        self.assertEqual(resp.status_code, 404)


class TestJobs(ApiTestCase):
    def _worker(self):
        return Worker(JobQueue(storage_dir=os.path.join(self.data_dir, "queue")),
                      StorageService(storage_dir=os.path.join(self.data_dir, "storage")))

    def test_job_lifecycle_processed_by_separate_worker(self):
        token = self.token()
        resp = self.client.post("/api/v1/jobs", headers=self.auth(token), data={
            "file": (png_bytes(noise=True), "n.png"), "priority": "high"})
        self.assertEqual(resp.status_code, 201, resp.get_json())
        job_id = resp.get_json()["data"]["job_id"]

        # A worker with its own JobQueue instance (as in another process)
        self.assertTrue(self._worker().process_one())

        resp = self.client.get(f"/api/v1/jobs/{job_id}", headers=self.auth(token))
        job = resp.get_json()["data"]
        self.assertEqual(job["status"], "completed")
        self.assertEqual(job["priority"], "high")
        self.assertIn("histogram_analysis", job["results"])

    def test_jobs_are_private_and_list_filters_before_paging(self):
        alice = self.token("alice")
        bob = self.token("bobby")
        for _ in range(3):
            self.client.post("/api/v1/jobs", headers=self.auth(bob), data={"file": (png_bytes(), "b.png")})
        resp = self.client.post("/api/v1/jobs", headers=self.auth(alice), data={"file": (png_bytes(), "a.png")})
        alice_job = resp.get_json()["data"]["job_id"]

        listed = self.client.get("/api/v1/jobs?limit=1", headers=self.auth(alice)).get_json()["data"]
        self.assertEqual([j["job_id"] for j in listed], [alice_job])
        self.assertEqual(len(self.client.get("/api/v1/jobs", headers=self.auth(bob)).get_json()["data"]), 3)
        self.assertEqual(self.client.get(f"/api/v1/jobs/{alice_job}", headers=self.auth(bob)).status_code, 404)

    def test_cancel(self):
        token = self.token()
        job_id = self.client.post("/api/v1/jobs", headers=self.auth(token), data={
            "file": (png_bytes(), "a.png")}).get_json()["data"]["job_id"]
        self.assertEqual(self.client.delete(f"/api/v1/jobs/{job_id}", headers=self.auth(token)).status_code, 200)
        self.assertEqual(self.client.delete(f"/api/v1/jobs/{job_id}", headers=self.auth(token)).status_code, 400)

    def test_bad_query_params(self):
        token = self.token()
        self.assertEqual(self.client.get("/api/v1/jobs?limit=abc", headers=self.auth(token)).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/jobs?status=bogus", headers=self.auth(token)).status_code, 400)


class TestProductionConfig(unittest.TestCase):
    def test_production_requires_secret_key(self):
        old = os.environ.pop("SECRET_KEY", None)
        try:
            with self.assertRaises(RuntimeError):
                create_app("production", overrides={"DATA_DIR": tempfile.mkdtemp(), "RUN_WORKER": False})
        finally:
            if old is not None:
                os.environ["SECRET_KEY"] = old


if __name__ == "__main__":
    unittest.main()
