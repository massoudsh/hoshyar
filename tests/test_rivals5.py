import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from hoshyar import features
from hoshyar.api import HoshyarApi
from hoshyar.service import HoshyarService
from hoshyar.store import SqliteStore


class PreMarketTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = HoshyarService()
        self.tenant = self.service.create_tenant("دفتر")
        self.buyer = self.service.ingest_message(
            self.tenant.id, "0912", "خرید در ونک تا ۹ میلیارد", "manual", name="رضا"
        )
        self.other = self.service.ingest_message(self.tenant.id, "0913", "خرید در پونک تا ۵ میلیارد", "manual")
        self.listing = self.service.add_listing(
            self.tenant.id, "ونک ۱۰۰ متری", "ونک", 2, price=8_500_000_000, market_status="pre_market"
        )

    def test_a_pre_market_file_is_invisible_until_shared(self) -> None:
        self.assertEqual(self.service.matching_listings(self.tenant.id, self.buyer.id), [])

        self.service.share_pre_market(self.tenant.id, self.listing.id, [self.buyer.id])
        matches = self.service.matching_listings(self.tenant.id, self.buyer.id)
        self.assertEqual([match["listing"].id for match in matches], [self.listing.id])
        # Sharing is per lead, not per office.
        self.assertEqual(self.service.matching_listings(self.tenant.id, self.other.id), [])

    def test_candidates_are_the_buyers_who_fit_and_are_not_yet_shared(self) -> None:
        candidates = self.service.pre_market_candidates(self.tenant.id, self.listing.id)
        self.assertEqual([item["lead"].id for item in candidates], [self.buyer.id])
        self.assertIn("same neighbourhood", candidates[0]["reasons"])

        self.service.share_pre_market(self.tenant.id, self.listing.id, [self.buyer.id])
        self.assertEqual(self.service.pre_market_candidates(self.tenant.id, self.listing.id), [])

    def test_release_makes_the_file_public_and_it_cannot_be_hidden_again(self) -> None:
        released = self.service.set_market_status(self.tenant.id, self.listing.id, "active")
        self.assertIsNotNone(released.released_at)
        self.assertEqual(len(self.service.matching_listings(self.tenant.id, self.other.id)), 0)
        self.assertEqual(len(self.service.matching_listings(self.tenant.id, self.buyer.id)), 1)
        with self.assertRaises(ValueError):
            self.service.set_market_status(self.tenant.id, self.listing.id, "pre_market")

    def test_only_a_pre_market_file_can_be_shared(self) -> None:
        public = self.service.add_listing(self.tenant.id, "پونک", "پونک", 1, price=4_000_000_000)
        with self.assertRaisesRegex(ValueError, "pre-market"):
            self.service.share_pre_market(self.tenant.id, public.id, [self.buyer.id])

    def test_a_standing_search_is_not_alerted_by_a_pre_market_file(self) -> None:
        self.service.add_saved_search(self.tenant.id, "ونک", "sale", max_price=10_000_000_000)
        self.assertEqual(self.service.new_listing_alerts(self.listing.id), [])
        self.service.set_market_status(self.tenant.id, self.listing.id, "active")
        self.assertEqual(len(self.service.new_listing_alerts(self.listing.id)), 1)


class PersianSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = HoshyarService()
        self.tenant = self.service.create_tenant("دفتر")
        self.service.add_listing(self.tenant.id, "ونک دوخواب", "ونک", 2, price=8_000_000_000, area=100)
        self.service.add_listing(self.tenant.id, "ونک سه‌خواب", "ونک", 3, price=12_000_000_000, area=130)
        self.service.add_listing(self.tenant.id, "پونک دوخواب", "پونک", 2, price=7_000_000_000, area=95)
        self.service.add_listing(
            self.tenant.id, "ونک اجاره", "ونک", 2, deal_type="rent",
            deposit=400_000_000, rent=20_000_000, area=100,
        )

    def test_a_sale_query_filters_on_budget_rooms_and_neighbourhood(self) -> None:
        result = self.service.search_listings(self.tenant.id, "دوخوابه تا ۹ میلیارد در ونک")
        self.assertEqual(result["filters"]["bedrooms"], 2)
        self.assertEqual(result["filters"]["max_price"], 9_000_000_000)
        self.assertEqual([item["listing"].title for item in result["results"]], ["ونک دوخواب"])
        self.assertIn("same neighborhood as the request", result["results"][0]["reasons"])

    def test_a_rental_query_uses_the_rent_and_area_it_names(self) -> None:
        result = self.service.search_listings(self.tenant.id, "اجاره دوخوابه تا ۲۵ میلیون در ونک ۱۰۰ متر")
        self.assertEqual(result["filters"]["deal_type"], "rent")
        self.assertEqual([item["listing"].title for item in result["results"]], ["ونک اجاره"])

    def test_pre_market_files_need_the_flag_to_appear(self) -> None:
        self.service.add_listing(
            self.tenant.id, "ونک مخفی", "ونک", 2, price=8_500_000_000, market_status="pre_market"
        )
        hidden = self.service.search_listings(self.tenant.id, "دوخوابه تا ۹ میلیارد در ونک")
        self.assertEqual([item["listing"].title for item in hidden["results"]], ["ونک دوخواب"])
        shown = self.service.search_listings(self.tenant.id, "دوخوابه تا ۹ میلیارد در ونک", include_pre_market=True)
        self.assertEqual(len(shown["results"]), 2)

    def test_an_empty_query_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            self.service.search_listings(self.tenant.id, "  ")


class AssigneeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = HoshyarService()
        self.tenant = self.service.create_tenant("دفتر")
        self.free = self.service.add_agent(self.tenant.id, "سارا")
        self.busy = self.service.add_agent(self.tenant.id, "مینا")
        for index in range(4):
            lead = self.service.ingest_message(self.tenant.id, f"09{index}", "خرید در ونک", "manual")
            self.service.assign_agent(self.tenant.id, lead.id, self.busy.id)
        self.lead = self.service.ingest_message(self.tenant.id, "0912", "خرید در ونک تا ۹ میلیارد", "manual")

    def test_the_advisor_without_open_leads_is_suggested_first(self) -> None:
        suggestions = self.service.suggest_assignee(self.tenant.id, self.lead.id)
        self.assertEqual(suggestions[0]["agent"].id, self.free.id)
        self.assertEqual(suggestions[0]["open_leads"], 0)
        self.assertIn("no open leads right now", suggestions[0]["reasons"])

    def test_neighbourhood_experience_is_a_reason(self) -> None:
        suggestions = {item["agent"].id: item for item in self.service.suggest_assignee(self.tenant.id, self.lead.id)}
        self.assertIn("has worked this neighbourhood", suggestions[self.busy.id]["reasons"])

    def test_a_suggestion_is_per_tenant(self) -> None:
        other = self.service.create_tenant("دفتر دیگر")
        with self.assertRaises(ValueError):
            self.service.suggest_assignee(other.id, self.lead.id)


class NeighborhoodInsightTests(unittest.TestCase):
    def test_files_are_grouped_with_price_per_meter_and_days_on_market(self) -> None:
        service = HoshyarService()
        tenant = service.create_tenant("دفتر")
        first = service.add_listing(tenant.id, "ونک ۱", "ونک", 2, price=8_000_000_000, area=100)
        service.add_listing(tenant.id, "ونک ۲", "ونک", 3, price=12_000_000_000, area=150)
        service.add_listing(tenant.id, "پونک", "پونک", 1, deal_type="rent", deposit=300_000_000, rent=15_000_000)
        first.created_at = datetime.now(timezone.utc) - timedelta(days=10)

        rows = {row["neighborhood"]: row for row in service.neighborhood_insights(tenant.id)}
        self.assertEqual(rows["ونک"]["listing_count"], 2)
        self.assertEqual(rows["ونک"]["average_price_per_meter"], 80_000_000)
        self.assertEqual(rows["ونک"]["average_days_on_market"], 5.0)
        self.assertEqual(rows["پونک"]["average_rent"], 15_000_000)
        self.assertEqual(rows["پونک"]["sale_count"], 0)


class OfferTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = HoshyarService()
        self.tenant = self.service.create_tenant("دفتر")
        self.lead = self.service.ingest_message(self.tenant.id, "0912", "خرید در ونک", "manual", name="رضا")
        self.rival = self.service.ingest_message(self.tenant.id, "0913", "خرید در ونک", "manual", name="مینا")
        self.listing = self.service.add_listing(self.tenant.id, "ونک", "ونک", 2, price=10_000_000_000)

    def test_an_offer_records_the_gap_to_the_asking_price(self) -> None:
        result = self.service.record_offer(self.tenant.id, self.listing.id, self.lead.id, price=9_500_000_000)
        self.assertEqual(result["gap"]["gap"], -500_000_000)
        self.assertEqual(result["gap"]["gap_percent"], -5.0)

    def test_a_sale_offer_cannot_carry_rent_and_a_rental_offer_needs_a_rent(self) -> None:
        with self.assertRaises(ValueError):
            self.service.record_offer(self.tenant.id, self.listing.id, self.lead.id, price=9_000_000_000, rent=1)
        with self.assertRaises(ValueError):
            self.service.record_offer(self.tenant.id, self.listing.id, self.lead.id)
        rental = self.service.add_listing(
            self.tenant.id, "ونک اجاره", "ونک", 2, deal_type="rent", deposit=400_000_000, rent=20_000_000
        )
        with self.assertRaises(ValueError):
            self.service.record_offer(self.tenant.id, rental.id, self.lead.id, price=5_000_000)
        self.assertEqual(
            self.service.record_offer(self.tenant.id, rental.id, self.lead.id, rent=19_000_000)["gap"]["gap"], -1_000_000
        )

    def test_accepting_one_offer_rejects_the_others(self) -> None:
        first = self.service.record_offer(self.tenant.id, self.listing.id, self.lead.id, price=9_000_000_000)["offer"]
        second = self.service.record_offer(self.tenant.id, self.listing.id, self.rival.id, price=9_600_000_000)["offer"]
        summary = self.service.offers_for_listing(self.tenant.id, self.listing.id)
        self.assertEqual(summary["best_offer"]["offer"].id, second.id)

        self.service.update_offer(self.tenant.id, second.id, "accepted")
        self.assertEqual(first.status, "rejected")
        self.assertEqual(self.service.offers_for_listing(self.tenant.id, self.listing.id)["open_count"], 0)

    def test_an_offer_on_an_unshared_pre_market_file_is_refused(self) -> None:
        hidden = self.service.add_listing(
            self.tenant.id, "مخفی", "ونک", 2, price=9_000_000_000, market_status="pre_market"
        )
        with self.assertRaisesRegex(ValueError, "pre-market"):
            self.service.record_offer(self.tenant.id, hidden.id, self.lead.id, price=8_000_000_000)
        self.service.share_pre_market(self.tenant.id, hidden.id, [self.lead.id])
        self.assertEqual(
            self.service.record_offer(self.tenant.id, hidden.id, self.lead.id, price=8_000_000_000)["offer"].price,
            8_000_000_000,
        )

    def test_an_unknown_status_is_refused(self) -> None:
        offer = self.service.record_offer(self.tenant.id, self.listing.id, self.lead.id, price=9_000_000_000)["offer"]
        with self.assertRaises(ValueError):
            self.service.update_offer(self.tenant.id, offer.id, "maybe")


class RoundTwoApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = TemporaryDirectory()
        self.store = SqliteStore(Path(self.temp.name) / "hoshyar.sqlite3")
        self.api = HoshyarApi(self.store, bootstrap_key="bootstrap-secret")
        _, created = self.api.handle(
            "POST", "/v1/tenants", {"x-bootstrap-key": "bootstrap-secret"}, json.dumps({"name": "دفتر"}).encode()
        )
        self.tenant_id = created["tenant"]["id"]
        self.headers = {"x-api-key": created["api_key"]}
        self.base = f"/v1/tenants/{self.tenant_id}"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def call(self, method: str, path: str, payload: dict | None = None, headers: dict | None = None):
        return self.api.handle(method, path, headers or self.headers, json.dumps(payload or {}).encode())

    def test_the_round_two_tools_round_trip_and_survive_a_reload(self) -> None:
        _, lead = self.call("POST", f"{self.base}/messages", {"contact": "0912", "body": "خرید در ونک تا ۹ میلیارد", "channel": "manual", "name": "رضا"})
        lead_id = lead["lead"]["id"]
        self.call("POST", f"{self.base}/agents", {"name": "سارا"})
        status, listing = self.call("POST", f"{self.base}/listings", {
            "title": "ونک", "neighborhood": "ونک", "bedrooms": 2, "price": 8_500_000_000,
            "area": 100, "market_status": "pre_market",
        })
        self.assertEqual(status, 201)
        listing_id = listing["listing"]["id"]

        status, candidates = self.call("GET", f"{self.base}/listings/{listing_id}/pre-market-candidates")
        self.assertEqual([item["lead"]["id"] for item in candidates["candidates"]], [lead_id])
        self.assertEqual(self.call("POST", f"{self.base}/listings/{listing_id}/pre-market-share", {"lead_ids": [lead_id]})[0], 201)
        self.assertEqual(self.call("POST", f"{self.base}/listings/{listing_id}/market-status", {"status": "active"})[0], 200)

        self.assertEqual(self.call("GET", f"{self.base}/listings/search?q=%D8%AF%D9%88%D8%AE%D9%88%D8%A7%D8%A8%D9%87")[1]["results"][0]["listing"]["id"], listing_id)
        self.assertEqual(len(self.call("GET", f"{self.base}/leads/{lead_id}/suggested-assignee")[1]["suggestions"]), 1)
        self.assertEqual(self.call("GET", f"{self.base}/neighborhood-insights")[1]["neighborhoods"][0]["neighborhood"], "ونک")

        status, offer = self.call("POST", f"{self.base}/offers", {
            "listing_id": listing_id, "lead_id": lead_id, "price": 8_000_000_000,
        })
        self.assertEqual(status, 201)
        self.assertEqual(offer["gap"]["gap_percent"], -5.9)
        self.assertEqual(self.call("GET", f"{self.base}/offers?listing_id={listing_id}")[1]["open_count"], 1)

        # A fresh API over the same database must see the pre-market share and the offer.
        reloaded = HoshyarApi(SqliteStore(Path(self.temp.name) / "hoshyar.sqlite3"), bootstrap_key="bootstrap-secret")
        _, workspace = reloaded.handle("GET", f"{self.base}/workspace", self.headers, b"")
        self.assertEqual(len(workspace["pre_market_shares"]), 1)
        self.assertEqual(len(workspace["offers"]), 1)

    def test_an_agent_cannot_change_the_market_status(self) -> None:
        self.call("POST", f"{self.base}/agents", {"name": "سارا"})
        _, session = self.call("POST", "/v1/sessions", {"tenant": self.tenant_id, "name": "سارا"})
        agent = {"x-session-token": session["token"]}
        _, listing = self.call("POST", f"{self.base}/listings", {"title": "ونک", "neighborhood": "ونک", "bedrooms": 2, "price": 9_000_000_000})
        status, _ = self.call("POST", f"{self.base}/listings/{listing['listing']['id']}/market-status", {"status": "active"}, agent)
        self.assertEqual(status, 401)

    def test_search_without_a_query_is_a_400(self) -> None:
        self.assertEqual(self.call("GET", f"{self.base}/listings/search")[0], 400)


if __name__ == "__main__":
    unittest.main()
