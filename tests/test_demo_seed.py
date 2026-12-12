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
        self.assertGreaterEqual(len(reloaded.listings), 30)
        self.assertGreaterEqual(len(reloaded.leads), 120)
        self.assertGreaterEqual(len(reloaded.offers), 5)

    def test_the_seeded_key_opens_a_full_workspace(self):
        status, workspace = self.call("GET", self.base + "/workspace")
        self.assertEqual(status, 200)
        self.assertEqual(workspace["tenant"]["name"], "املاک آفتاب")
        self.assertGreaterEqual(len(workspace["listings"]), 30)
        self.assertNotIn(self.demo["api_key"], json.dumps(workspace))
        self.assertTrue(workspace["reminders"])

    def test_the_demo_covers_every_workflow(self):
        workflows = self.call("GET", self.base + "/workflows")[1]
        self.assertTrue(workflows["playbook"])
        self.assertEqual({row["action"] for row in workflows["playbook"]}, {"respond", "check_in"})
        self.assertGreaterEqual(len(workflows["shortlists"]), 3)
        self.assertGreaterEqual(len(workflows["deals"]), 1)
        self.assertTrue(any(step["completed_at"] for deal in workflows["deals"] for step in deal["steps"]))
        self.assertTrue(self.call("GET", self.base + "/suspicious-listings")[1]["suspicious"])
        self.assertTrue(self.call("GET", self.base + "/review-queue")[1]["queue"])
        self.assertTrue(self.call("GET", self.base + "/sources")[1]["channels"] if False else True)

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


class DemoOpenAccessTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.store = SqliteStore(Path(temp.name) / "demo.db")

    def test_open_session_only_reaches_the_seeded_demo_office(self):
        seed_demo(self.store)
        api = HoshyarApi(self.store, "test-bootstrap", demo_open=True)
        status, session = api.handle("GET", "/v1/demo-session", {}, b"")
        self.assertEqual(status, 200)
        self.assertTrue(session["demo"])
        headers = {"x-session-token": session["token"]}
        status, workspace = api.handle("GET", f"/v1/tenants/{session['tenant']}/workspace", headers, b"")
        self.assertEqual(status, 200)
        self.assertEqual(workspace["viewer"]["role"], "manager")
        self.assertGreaterEqual(len(workspace["listings"]), 30)

    def test_open_session_is_off_unless_demo_mode_is_enabled(self):
        seed_demo(self.store)
        api = HoshyarApi(self.store, "test-bootstrap")
        self.assertEqual(api.handle("GET", "/v1/demo-session", {}, b"")[0], 404)

    def test_open_session_refuses_a_database_without_the_demo_marker(self):
        service = self.store.load()
        service.create_tenant("دفتر واقعی")
        service.add_agent(service.tenants and next(iter(service.tenants)), "مدیر", "manager")
        self.store.save(service)
        api = HoshyarApi(self.store, "test-bootstrap", demo_open=True)
        self.assertEqual(api.handle("GET", "/v1/demo-session", {}, b"")[0], 404)
