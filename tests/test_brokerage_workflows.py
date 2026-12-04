from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.request import urlopen
from threading import Thread

from hoshyar.api import HoshyarApi
from hoshyar.server import create_server
from hoshyar.store import SqliteStore


class BrokerageWorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.store = SqliteStore(Path(temp.name) / "test.db")
        self.api = HoshyarApi(self.store, "test-bootstrap")
        _, office = self.call("POST", "/v1/tenants", {"name": "دفتر"}, {"x-bootstrap-key": "test-bootstrap"})
        self.tenant = office["tenant"]["id"]
        self.base = f"/v1/tenants/{self.tenant}"
        self.headers = {"x-api-key": office["api_key"]}
        self.agent = self.staff("سارا")
        self.manager = self.staff("مدیر", "manager")
        self.lead = self.post("/messages", {"contact": "sample-contact", "body": "خرید در ونک تا ۸ میلیارد",
                                             "channel": "manual"})["lead"]["id"]
        self.listing = self.post("/listings", {"title": "فایل ونک", "neighborhood": "ونک", "bedrooms": 2,
                                              "price": 7_000_000_000})["listing"]["id"]

    def call(self, method, path, body=None, headers=None):
        return self.api.handle(method, path, headers if headers is not None else self.headers,
                               json.dumps(body).encode() if body is not None else b"")

    def staff(self, name, role="agent"):
        return self.post("/agents", {"name": name, "role": role, "password": "synthetic-password"})["agent"]["id"]

    def post(self, path, body, expected=201):
        status, response = self.call("POST", self.base + path, body)
        self.assertEqual(status, expected, response)
        return response

    def shortlist(self):
        row = self.post(f"/leads/{self.lead}/shortlists", {"listing_ids": [self.listing]})
        return row["shortlist"]["id"], {"x-shortlist-token": row["token"]}

    def test_playbook_owner_escalation_and_reply_pause(self):
        service = self.store.load()
        lead = service.leads[self.lead]
        row = service.followup_playbook(self.tenant, now=lead.created_at)[0]
        self.assertEqual((row["owner_id"], row["action"], row["overdue"], row["escalated"]),
                         (self.manager, "respond", False, True))
        service.assign_agent(self.tenant, self.lead, self.agent)
        self.assertTrue(service.followup_playbook(self.tenant, now=lead.created_at + timedelta(hours=2))[0]["overdue"])
        self.store.save(service)
        self.post("/messages", {"contact": lead.contact, "body": "پاسخ", "channel": "manual", "direction": "outbound"})
        task = self.store.load().followup_playbook(self.tenant)[0]
        self.assertEqual(task["action"], "check_in")
        self.post(f"/leads/{self.lead}/check-in", {"message_id": task["message_id"]}, 200)
        self.assertEqual(self.store.load().followup_playbook(self.tenant), [])
        self.post("/messages", {"contact": lead.contact, "body": "ممنون", "channel": "manual"})
        self.assertEqual(self.store.load().followup_playbook(self.tenant)[0]["action"], "respond")
        self.post(f"/leads/{self.lead}/check-in", {"message_id": "stale"}, 400)

    def test_intake_waits_for_review_and_keeps_context_on_correction(self):
        path = self.base + f"/leads/{self.lead}/intake"
        old = self.call("GET", path)[1]
        self.post("/messages", {"contact": "sample-contact", "body": "۵۰۰ پیش، تا ۱۵", "channel": "manual"})
        preview = self.call("GET", path)[1]
        self.assertIsNotNone(preview["question"])
        self.assertEqual(preview["proposed"]["deposit"], 500_000_000)
        self.assertEqual(self.store.load().leads[self.lead].intent.purpose, "buy")
        params = {"message_id": old["message_id"], "purpose": "rent", "deposit": 500_000_000,
                  "rent": 15_000_000, "neighborhood": "ونک"}
        self.assertEqual(self.call("PATCH", path, params)[0], 400)
        params["message_id"] = preview["message_id"]
        self.assertEqual(self.call("PATCH", path, params)[0], 200)
        self.assertTrue(self.call("GET", path)[1]["reviewed"])
        self.post("/messages", {"contact": "sample-contact", "body": "نه، اجاره تا ۱۲ میلیون", "channel": "manual"})
        intent = self.store.load().leads[self.lead].intent
        self.assertEqual((intent.deposit, intent.rent, intent.neighborhood), (500_000_000, 12_000_000, "ونک"))

    def test_shortlist_feedback_revocation_expiry_and_projection(self):
        shortlist_id, headers = self.shortlist()
        path = "/v1/client-shortlist"
        self.assertEqual(self.call("GET", path)[0], 404)
        status, response = self.call("GET", path, headers=headers)
        self.assertEqual(status, 200)
        self.assertNotIn("lead_id", response)
        self.assertNotIn("tenant_id", response["listings"][0])
        self.assertNotIn("price_history", response["listings"][0])
        self.assertEqual(self.call("POST", path, {"action": "interested", "listing_id": "unshared"}, headers)[0], 400)
        status, response = self.call("POST", path, {"action": "viewing_requested", "listing_id": self.listing}, headers)
        self.assertEqual((status, response["listings"][0]["feedback"]), (200, "viewing_requested"))
        row = self.call("GET", self.base + "/workflows")[1]["shortlists"][0]
        self.assertEqual(row["feedback"][self.listing], "viewing_requested")
        self.assertNotIn("token", row)
        self.assertIsNone(self.store.load().client_shortlist(headers["x-shortlist-token"],
                                                            now=datetime.fromisoformat(row["expires_at"])))
        self.assertEqual(self.call("DELETE", self.base + f"/leads/{self.lead}/shortlists",
                                   {"shortlist_id": shortlist_id})[0], 200)
        self.assertEqual(self.call("GET", path, headers=headers)[0], 404)

    def test_premarket_is_not_shareable(self):
        private = self.post("/listings", {"title": "محرمانه", "neighborhood": "ونک", "bedrooms": 2,
                                           "price": 7_000_000_000, "market_status": "pre_market"})["listing"]["id"]
        self.post(f"/leads/{self.lead}/shortlists", {"listing_ids": [self.listing, private]}, 400)

    def test_viewing_conflicts_and_stale_confirmations(self):
        _, headers = self.shortlist()
        start = datetime.now(timezone.utc) + timedelta(days=1)
        slot = {"lead_id": self.lead, "listing_id": self.listing, "agent_id": self.agent, "starts_at": start.isoformat()}
        viewing = self.post("/viewings", slot)["viewing"]
        self.assertEqual(viewing["status"], "proposed")
        self.post("/viewings", slot, 400)
        other = self.post("/messages", {"contact": "other-contact", "body": "خرید", "channel": "manual"})["lead"]["id"]
        self.post("/viewings", {**slot, "lead_id": other}, 400)
        client_path = "/v1/client-shortlist"
        client_action = {"action": "request_reschedule", "viewing_id": viewing["id"], "revision": 1}
        self.assertEqual(self.call("POST", client_path, client_action, headers)[0], 200)
        persisted = self.store.load().viewings[viewing["id"]]
        self.assertIsNotNone(persisted.requested_at)
        path = self.base + f"/viewings/{viewing['id']}"
        revised = self.call("PATCH", path, {"status": "rescheduled", "starts_at": (start + timedelta(hours=1)).isoformat()})
        self.assertEqual(revised[0], 200)
        self.assertEqual(self.call("POST", client_path, {**client_action, "action": "confirm"}, headers)[0], 400)
        result = self.call("POST", client_path, {**client_action, "action": "confirm", "revision": 2}, headers)
        self.assertEqual(result[1]["viewings"][0]["status"], "confirmed")
        self.assertEqual(self.call("PATCH", path, {"status": "no_show"})[0], 200)
        self.assertEqual(self.call("GET", client_path, headers=headers)[1]["viewings"], [])

    def test_acceptance_creates_idempotent_checklist_and_closing_converts(self):
        offer = self.post("/offers", {"lead_id": self.lead, "listing_id": self.listing, "price": 7_000_000_000,
                                      "agent_id": self.agent})["offer"]["id"]
        path = f"{self.base}/offers/{offer}"
        for _ in range(2):
            self.assertEqual(self.call("PATCH", path, {"status": "accepted"})[0], 200)
        deals = self.call("GET", self.base + "/workflows")[1]["deals"]
        self.assertEqual(len(deals), 1)
        self.assertEqual(deals[0]["deal_type"], "sale")
        self.assertEqual(self.call("PATCH", path + "/deal", {"action": "closed"})[0], 400)
        for step in deals[0]["steps"]:
            self.assertEqual(step["owner_id"], self.agent)
            self.assertEqual(self.call("PATCH", path + "/deal", {"action": "complete_step", "step_id": step["id"]})[0], 200)
        self.assertEqual(self.call("PATCH", path + "/deal", {"action": "closed"})[0], 200)
        self.assertEqual(self.store.load().leads[self.lead].state, "converted")

    def test_advisors_only_access_their_assigned_workflows(self):
        self.shortlist()
        _, session = self.call("POST", "/v1/sessions", {"tenant": self.tenant, "name": "سارا",
                                                        "password": "synthetic-password"}, {})
        headers = {"x-session-token": session["token"]}
        data = self.call("GET", self.base + "/workflows", headers=headers)[1]
        self.assertEqual(data, {"playbook": [], "shortlists": [], "viewings": [], "deals": []})
        self.assertEqual(self.call("POST", self.base + f"/leads/{self.lead}/shortlists",
                                   {"listing_ids": [self.listing]}, headers)[0], 401)
        self.post(f"/leads/{self.lead}/assignment", {"agent_id": self.agent}, 200)
        data = self.call("GET", self.base + "/workflows", headers=headers)[1]
        self.assertEqual(len(data["shortlists"]), 1)

    def test_client_page_is_served_over_http_without_caching(self):
        server = create_server(self.store.database_path, "test-bootstrap", port=0)
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            with urlopen(f"http://127.0.0.1:{server.server_port}/shortlist", timeout=3) as response:
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")
                self.assertIn(b'/shortlist.js', response.read())
        finally:
            server.shutdown()
            thread.join(timeout=3)
            server.server_close()
