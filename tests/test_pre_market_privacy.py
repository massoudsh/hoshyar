"""Privacy contract for pre-market files (issue #18).

A pre-market file is invisible to buyers until an advisor shares it with them, and invisible
to every buyer-facing surface until a manager releases it. These tests are the regression net:
each surface below fails loudly if a future change starts leaking an unreleased file.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from hoshyar.api import HoshyarApi
from hoshyar.service import HoshyarService
from hoshyar.store import SqliteStore


class PrivacyFixture(unittest.TestCase):
    """One office with a pre-market file, a released file, two buyers and a rival office."""

    def setUp(self) -> None:
        self.service = HoshyarService()
        self.tenant = self.service.create_tenant("دفتر")
        self.rival_tenant = self.service.create_tenant("دفتر رقیب")
        self.buyer = self.service.ingest_message(
            self.tenant.id, "0912", "خرید در ونک تا ۹ میلیارد", "manual", name="رضا"
        )
        self.other_buyer = self.service.ingest_message(
            self.tenant.id, "0913", "خرید در ونک تا ۹ میلیارد", "manual", name="مینا"
        )
        self.hidden = self.service.add_listing(
            self.tenant.id, "ونک زیرمینی", "ونک", 2, price=8_500_000_000, area=100,
            market_status="pre_market",
        )
        self.public = self.service.add_listing(
            self.tenant.id, "ونک منتشرشده", "ونک", 2, price=8_800_000_000, area=100,
        )
        self.rival_file = self.service.add_listing(
            self.rival_tenant.id, "ونک رقیب", "ونک", 2, price=8_000_000_000, area=100,
        )

    def titles(self, results: list[dict]) -> set[str]:
        return {item["listing"].title for item in results}


class BuyerSearchTests(PrivacyFixture):
    def test_persian_search_hides_the_unreleased_file(self) -> None:
        result = self.service.search_listings(self.tenant.id, "دوخوابه تا ۹ میلیارد در ونک")
        self.assertEqual(self.titles(result["results"]), {"ونک منتشرشده"})

    def test_persian_search_never_crosses_offices(self) -> None:
        result = self.service.search_listings(self.tenant.id, "دوخوابه تا ۹ میلیارد در ونک")
        self.assertNotIn("ونک رقیب", self.titles(result["results"]))

    def test_search_returns_empty_not_an_error_when_nothing_matches(self) -> None:
        result = self.service.search_listings(self.tenant.id, "پنج‌خوابه تا ۲ میلیارد در دروس")
        self.assertEqual(result["results"], [])

    def test_include_pre_market_opt_in_shows_the_file_only_on_request(self) -> None:
        default = self.service.search_listings(self.tenant.id, "دوخوابه در ونک")
        opted_in = self.service.search_listings(self.tenant.id, "دوخوابه در ونک", include_pre_market=True)
        self.assertNotIn("ونک زیرمینی", self.titles(default["results"]))
        self.assertIn("ونک زیرمینی", self.titles(opted_in["results"]))


class MatchingTests(PrivacyFixture):
    def test_matching_hides_the_unreleased_file(self) -> None:
        self.assertEqual(self.titles(self.service.matching_listings(self.tenant.id, self.buyer.id)), {"ونک منتشرشده"})

    def test_sharing_exposes_it_to_that_buyer_only(self) -> None:
        self.service.share_pre_market(self.tenant.id, self.hidden.id, [self.buyer.id])
        self.assertIn("ونک زیرمینی", self.titles(self.service.matching_listings(self.tenant.id, self.buyer.id)))
        self.assertNotIn("ونک زیرمینی", self.titles(self.service.matching_listings(self.tenant.id, self.other_buyer.id)))

    def test_followup_queue_and_draft_do_not_count_hidden_matches(self) -> None:
        queue = self.service.followups(self.tenant.id)
        buyer_row = next(item for item in queue if item["lead"]["id"] == self.buyer.id)
        self.assertEqual(buyer_row["match_count"], 1)  # the released file only

        draft = self.service.followup_draft(self.tenant.id, self.buyer.id)["text"]
        self.assertIn("یک فایل مناسب", draft)
        self.assertNotIn("دو فایل", draft)

    def test_advisor_suggestions_never_carry_listing_data(self) -> None:
        self.service.add_agent(self.tenant.id, "سارا")
        suggestions = self.service.suggest_assignee(self.tenant.id, self.buyer.id)
        blob = json.dumps(suggestions, default=str)
        self.assertNotIn("ونک زیرمینی", blob)
        self.assertNotIn(str(self.hidden.price), blob)

    def test_matching_is_per_office(self) -> None:
        rival_buyer = self.service.ingest_message(
            self.rival_tenant.id, "0912", "خرید در ونک تا ۹ میلیارد", "manual"
        )
        matches = self.service.matching_listings(self.rival_tenant.id, rival_buyer.id)
        self.assertNotIn("ونک زیرمینی", self.titles(matches))
        self.assertNotIn("ونک منتشرشده", self.titles(matches))


class SavedSearchTests(PrivacyFixture):
    def setUp(self) -> None:
        super().setUp()
        self.search = self.service.add_saved_search(
            self.tenant.id, "خرید ونک", "sale", max_price=10_000_000_000,
            neighborhood="ونک", lead_id=self.buyer.id,
        )

    def test_a_new_pre_market_file_raises_no_saved_search_alert(self) -> None:
        self.assertEqual(self.service.new_listing_alerts(self.hidden.id), [])

    def test_saved_search_matches_hide_the_unreleased_file(self) -> None:
        results = self.service.matches_for_search(self.tenant.id, self.search.id)
        self.assertEqual(self.titles(results), {"ونک منتشرشده"})

    def test_release_makes_the_file_alert_and_match(self) -> None:
        self.service.set_market_status(self.tenant.id, self.hidden.id, "active")
        alerts = self.service.new_listing_alerts(self.hidden.id)
        self.assertEqual([alert["lead_id"] for alert in alerts], [self.buyer.id])
        self.assertIn("ونک زیرمینی", self.titles(self.service.matches_for_search(self.tenant.id, self.search.id)))


class OfferTests(PrivacyFixture):
    def test_an_unshared_buyer_cannot_offer_on_a_hidden_file(self) -> None:
        with self.assertRaisesRegex(ValueError, "pre-market"):
            self.service.record_offer(self.tenant.id, self.hidden.id, self.other_buyer.id, price=8_000_000_000)

    def test_a_shared_buyer_can_offer_and_the_offer_stays_on_that_file(self) -> None:
        self.service.share_pre_market(self.tenant.id, self.hidden.id, [self.buyer.id])
        offer = self.service.record_offer(self.tenant.id, self.hidden.id, self.buyer.id, price=8_000_000_000)["offer"]
        summary = self.service.offers_for_listing(self.tenant.id, self.hidden.id)
        self.assertEqual(summary["open_count"], 1)
        self.assertEqual(summary["best_offer"]["offer"].id, offer.id)
        self.assertEqual(self.service.offers_for_listing(self.tenant.id, self.public.id)["offers"], [])

    def test_another_office_cannot_offer_on_this_file_at_all(self) -> None:
        # Tenant isolation refuses the request before the pre-market rule is even reached.
        rival_buyer = self.service.ingest_message(
            self.rival_tenant.id, "0912", "خرید در ونک تا ۹ میلیارد", "manual"
        )
        with self.assertRaisesRegex(ValueError, "cross-tenant"):
            self.service.record_offer(self.rival_tenant.id, self.hidden.id, rival_buyer.id, price=1)


class ShortlistTests(PrivacyFixture):
    def test_candidates_for_a_hidden_file_stay_inside_the_office(self) -> None:
        candidates = self.service.pre_market_candidates(self.tenant.id, self.hidden.id)
        self.assertEqual({item["lead"].id for item in candidates}, {self.buyer.id, self.other_buyer.id})

    def test_a_shared_buyer_drops_off_the_shortlist(self) -> None:
        self.service.share_pre_market(self.tenant.id, self.hidden.id, [self.buyer.id])
        candidates = self.service.pre_market_candidates(self.tenant.id, self.hidden.id)
        self.assertEqual([item["lead"].id for item in candidates], [self.other_buyer.id])


class DerivedMarketDataTests(PrivacyFixture):
    """A hidden file must not move a number a buyer can read back out of the office's tools."""

    def test_price_trend_ignores_the_unreleased_file(self) -> None:
        self.hidden.created_at = self.hidden.updated_at = datetime.now(timezone.utc)
        trend = self.service.market_trend(self.tenant.id, months=1)
        self.assertEqual(trend["points"][0]["average"], 8_800_000_000)
        self.assertEqual(trend["points"][0]["count"], 1)

    def test_neighbourhood_insights_ignore_the_unreleased_file(self) -> None:
        rows = self.service.neighborhood_insights(self.tenant.id)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["listing_count"], 1)
        self.assertEqual(rows[0]["average_price"], 8_800_000_000)

    def test_release_adds_the_file_back_to_the_market_numbers(self) -> None:
        self.service.set_market_status(self.tenant.id, self.hidden.id, "active")
        self.assertEqual(self.service.neighborhood_insights(self.tenant.id)[0]["listing_count"], 2)


class ReleaseTests(PrivacyFixture):
    def test_release_is_visible_in_every_buyer_flow(self) -> None:
        self.service.set_market_status(self.tenant.id, self.hidden.id, "active")
        self.assertIn("ونک زیرمینی", self.titles(self.service.matching_listings(self.tenant.id, self.other_buyer.id)))
        self.assertIn("ونک زیرمینی", self.titles(
            self.service.search_listings(self.tenant.id, "دوخوابه در ونک")["results"]
        ))

    def test_release_is_idempotent(self) -> None:
        first = self.service.set_market_status(self.tenant.id, self.hidden.id, "active")
        released_at = first.released_at
        second = self.service.set_market_status(self.tenant.id, self.hidden.id, "active")
        self.assertEqual(second.released_at, released_at)

    def test_a_released_file_cannot_be_hidden_again(self) -> None:
        self.service.set_market_status(self.tenant.id, self.hidden.id, "active")
        with self.assertRaisesRegex(ValueError, "pre-market"):
            self.service.set_market_status(self.tenant.id, self.hidden.id, "pre_market")

    def test_release_does_not_touch_another_office(self) -> None:
        self.service.set_market_status(self.tenant.id, self.hidden.id, "active")
        self.assertEqual(self.service.neighborhood_insights(self.rival_tenant.id)[0]["listing_count"], 1)

    def test_an_unknown_status_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            self.service.set_market_status(self.tenant.id, self.hidden.id, "published")


class HttpPrivacyTests(unittest.TestCase):
    """The same contract over the real HTTP surface, including role enforcement."""

    def setUp(self) -> None:
        self.temp = TemporaryDirectory()
        self.database = Path(self.temp.name) / "hoshyar.sqlite3"
        self.api = HoshyarApi(SqliteStore(self.database), bootstrap_key="bootstrap-secret")
        _, created = self.api.handle(
            "POST", "/v1/tenants", {"x-bootstrap-key": "bootstrap-secret"}, json.dumps({"name": "دفتر"}).encode()
        )
        self.tenant_id = created["tenant"]["id"]
        self.manager = {"x-api-key": created["api_key"]}
        self.base = f"/v1/tenants/{self.tenant_id}"

        _, lead = self.call("POST", f"{self.base}/messages", {
            "contact": "0912", "body": "خرید در ونک تا ۹ میلیارد", "channel": "manual", "name": "رضا",
        })
        self.lead_id = lead["lead"]["id"]
        _, hidden = self.call("POST", f"{self.base}/listings", {
            "title": "ونک زیرمینی", "neighborhood": "ونک", "bedrooms": 2,
            "price": 8_500_000_000, "area": 100, "market_status": "pre_market",
        })
        self.hidden_id = hidden["listing"]["id"]
        self.call("POST", f"{self.base}/listings", {
            "title": "ونک منتشرشده", "neighborhood": "ونک", "bedrooms": 2, "price": 8_800_000_000, "area": 100,
        })
        _, search = self.call("POST", f"{self.base}/saved-searches", {
            "name": "ونک", "deal_type": "sale", "max_price": 10_000_000_000, "lead_id": self.lead_id,
        })
        self.search_id = search["saved_search"]["id"]

    def tearDown(self) -> None:
        self.temp.cleanup()

    def call(self, method: str, path: str, payload: dict | None = None, headers: dict | None = None):
        return self.api.handle(method, path, headers or self.manager, json.dumps(payload or {}).encode())

    def agent_headers(self) -> dict:
        self.call("POST", f"{self.base}/agents", {"name": "سارا"})
        _, session = self.call("POST", "/v1/sessions", {"tenant": self.tenant_id, "name": "سارا"})
        return {"x-session-token": session["token"]}

    def titles(self, payload: dict, key: str = "results") -> set[str]:
        return {item["listing"]["title"] for item in payload[key]}

    def test_search_endpoint_hides_the_file_by_default(self) -> None:
        status, body = self.call("GET", f"{self.base}/listings/search?q=%D8%AF%D9%88%D8%AE%D9%88%D8%A7%D8%A8%D9%87%20%D9%88%D9%86%DA%A9")
        self.assertEqual(status, 200)
        self.assertEqual(self.titles(body), {"ونک منتشرشده"})

    def test_matches_endpoint_hides_the_file(self) -> None:
        _, body = self.call("GET", f"{self.base}/leads/{self.lead_id}/matches")
        self.assertEqual(self.titles(body, "matches"), {"ونک منتشرشده"})

    def test_saved_search_matches_endpoint_hides_the_file(self) -> None:
        _, body = self.call("GET", f"{self.base}/saved-searches/{self.search_id}/matches")
        self.assertEqual(self.titles(body, "matches"), {"ونک منتشرشده"})

    def test_offer_endpoint_refuses_an_unshared_buyer(self) -> None:
        status, body = self.call("POST", f"{self.base}/offers", {
            "listing_id": self.hidden_id, "lead_id": self.lead_id, "price": 8_000_000_000,
        })
        self.assertEqual(status, 400)
        self.assertIn("pre-market", body["error"])

    def test_market_trend_and_insights_ignore_the_file(self) -> None:
        _, trend = self.call("GET", f"{self.base}/market-trend?months=1")
        self.assertEqual(trend["points"][0]["count"], 1)
        _, insights = self.call("GET", f"{self.base}/neighborhood-insights")
        self.assertEqual(insights["neighborhoods"][0]["listing_count"], 1)

    def test_only_a_manager_can_release(self) -> None:
        status, _ = self.call(
            "POST", f"{self.base}/listings/{self.hidden_id}/market-status", {"status": "active"}, self.agent_headers()
        )
        self.assertEqual(status, 401)

    def test_only_a_manager_can_ask_for_pre_market_search_results(self) -> None:
        path = f"{self.base}/listings/search?q=%D9%88%D9%86%DA%A9&include_pre_market=true"
        self.assertEqual(self.call("GET", path, headers=self.agent_headers())[0], 401)

    def test_manager_release_survives_a_reload(self) -> None:
        self.assertEqual(self.call("POST", f"{self.base}/listings/{self.hidden_id}/market-status", {"status": "active"})[0], 200)
        reloaded = HoshyarApi(SqliteStore(self.database), bootstrap_key="bootstrap-secret")
        _, body = reloaded.handle(
            "GET", f"{self.base}/listings/search?q=%D8%AF%D9%88%D8%AE%D9%88%D8%A7%D8%A8%D9%87%20%D9%88%D9%86%DA%A9",
            self.manager, b"",
        )
        self.assertEqual(self.titles(body), {"ونک زیرمینی", "ونک منتشرشده"})


if __name__ == "__main__":
    unittest.main()
