"""Integration checks for the merged route table and frontend deployment."""

import os
import re
import tempfile
import unittest
from pathlib import Path

from dotenv import dotenv_values

# Keep smoke tests independent of local services and real account data.
for key, value in dotenv_values(
    Path(__file__).resolve().parents[1] / ".env.example"
).items():
    os.environ.setdefault(key, value or "")
test_database = tempfile.TemporaryDirectory()
os.environ["LEGACY_DATABASE_PATH"] = str(Path(test_database.name) / "accounts.db")

from app.main import app
from fastapi.testclient import TestClient
from legacy.database import engine as account_engine


def tearDownModule():
    account_engine.dispose()
    test_database.cleanup()


class UnifiedAppTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_both_api_families_in_one_schema(self):
        paths = self.client.get("/openapi.json").json()["paths"]
        self.assertIn("/api/login", paths)
        self.assertIn("/api/optimize", paths)
        self.assertIn("/api/v1/health", paths)
        self.assertEqual(self.client.get("/api/health").json(), {"status": "up"})

    def test_accounts_work_through_unified_app(self):
        account = {"username": "merge-smoke-test", "password": "test-password"}
        self.assertEqual(
            self.client.post("/api/register", json=account).status_code, 200
        )
        self.assertEqual(self.client.post("/api/login", json=account).status_code, 200)
        self.assertEqual(
            self.client.post(
                "/api/login", json={**account, "password": "wrong"}
            ).status_code,
            401,
        )

    def test_built_frontends_and_api_404(self):
        self.assertEqual(self.client.get("/style.css").status_code, 200)
        for url in ["/", "/analysis/"]:
            page = self.client.get(url)
            self.assertEqual(page.status_code, 200, url)
            scripts = re.findall(r'<script[^>]*type="module"[^>]*src="(/assets/[^"]+\.js)"', page.text)
            self.assertTrue(scripts, url)
            for src in scripts:
                script = self.client.get(src)
                self.assertEqual(script.status_code, 200, src)
                self.assertIn("javascript", script.headers["content-type"])
        self.assertIn("charging-module-frame", self.client.get("/").text)
        for url in ("/analysis/", "/analysis/index.html"):
            response = self.client.get(url)
            self.assertIn('id="app"', response.text)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(self.client.get("/api/does-not-exist").status_code, 404)
