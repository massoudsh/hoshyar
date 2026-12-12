import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from hoshyar.api import HoshyarApi
from hoshyar.demo import DEMO_PASSWORD, seed_demo
from hoshyar.store import SqliteStore


class DemoSeedTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "demo.db"
        self.store = SqliteStore(self.path)
        self.demo = seed_demo(self.store)
        self.api = HoshyarApi(self.store, "test-bootstrap")
        self.base = f"/v1/tenants/{self.demo['tenant']}"

    def call(self, method, path, body=None, headers=None):
        return self.api.handle(method, path, headers or {"x-api-key": self.demo["api_key"]},
                               json.dumps(body).encode() if body is not None else b"")

    def test_seeding_is_once_and_survives_reload(self):
        self.assertIsNone(seed_demo(self.store))
        reloaded = SqliteStore(self.path).load()
        self.assertEqual(len(reloaded.tenants), 1)
        self.assertEqual(len(reloaded.listings), 8)
        self.assertEqual(len(reloaded.leads), 6)
        self.assertEqual(len(reloaded.offers), 1)

    def test_the_seeded_key_opens_a_full_workspace(self):
        status, workspace = self.call("GET", self.base + "/workspace")
        self.assertEqual(status, 200)
        self.assertEqual(workspace["tenant"]["name"], "املاک آفتاب")
        self.assertEqual(len(workspace["listings"]), 8)
        self.assertNotIn(self.demo["api_key"], json.dumps(workspace))
        self.assertTrue(workspace["reminders"])

    def test_the_demo_covers_every_workflow(self):
        workflows = self.call("GET", self.base + "/workflows")[1]
        actions = {row["lead_name"]: row["action"] for row in workflows["playbook"]}
        self.assertEqual(actions["مریم حسینی"], "respond")
        self.assertEqual(actions["علی محمدی"], "check_in")
        self.assertEqual(len(workflows["shortlists"]), 1)
        self.assertEqual(len(workflows["deals"]), 1)
        self.assertEqual(workflows["deals"][0]["steps"][0]["completed_at"] is not None, True)
        self.assertTrue(self.call("GET", self.base + "/suspicious-listings")[1]["suspicious"])
        self.assertTrue(self.call("GET", self.base + "/review-queue")[1]["queue"])

    def test_members_sign_in_with_the_documented_password(self):
        status, session = self.call("POST", "/v1/sessions", {"tenant": self.demo["tenant"], "name": "سارا رضایی",
                                                             "password": DEMO_PASSWORD}, {})
        self.assertEqual(status, 201)
        headers = {"x-session-token": session["token"]}
        workspace = self.call("GET", self.base + "/workspace", headers=headers)[1]
        self.assertEqual(workspace["viewer"]["name"], "سارا رضایی")
        self.assertTrue(all(lead["assigned_agent_id"] == session["member"]["id"] for lead in workspace["leads"]))
        status, _ = self.call("POST", "/v1/sessions", {"tenant": self.demo["tenant"], "name": "سارا رضایی",
                                                       "password": "wrong-password"}, {})
        self.assertEqual(status, 401)

    def test_an_existing_office_is_never_reseeded(self):
        other = SqliteStore(Path(self.path.parent) / "other.db")
        service = other.load()
        service.create_tenant("دفتر واقعی")
        other.save(service)
        self.assertIsNone(seed_demo(other))
        self.assertEqual([tenant.name for tenant in other.load().tenants.values()], ["دفتر واقعی"])
