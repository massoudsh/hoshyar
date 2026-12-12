import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from hoshyar.api import HoshyarApi
from hoshyar.demo import seed_demo
from hoshyar.service import HoshyarService
from hoshyar.store import SqliteStore


NOW = datetime.now(timezone.utc).replace(microsecond=0)


class AnalyticsUnitTests(unittest.TestCase):
    def setUp(self):
        self.service = HoshyarService()
        self.tenant = self.service.create_tenant("دفتر")

    def test_an_empty_office_reports_no_median_instead_of_zero(self):
        result = self.service.analytics(self.tenant.id, days=7)
        self.assertEqual(len(result["series"]), 7)
        self.assertIsNone(result["response"]["median_hours"])
        self.assertEqual(result["totals"]["leads"], 0)
        self.assertEqual(result["funnel"][0]["count"], 0)

    def test_series_funnel_and_channels_agree_with_the_records(self):
        lead = self.service.ingest_message(self.tenant.id, "1", "خرید در ونک", "divar",
                                           sent_at=NOW - timedelta(hours=30))
        self.service.ingest_message(self.tenant.id, "1", "پاسخ", "manual", direction="outbound",
                                    sent_at=NOW - timedelta(hours=29))
        self.service.ingest_message(self.tenant.id, "2", "اجاره در پونک", "telegram",
                                    sent_at=NOW - timedelta(days=1))
        listing = self.service.add_listing(self.tenant.id, "ونک", "ونک", 2, price=9_000_000_000, area=90)
        self.service.schedule_viewing(self.tenant.id, lead.id, listing.id, NOW + timedelta(days=1))

        result = self.service.analytics(self.tenant.id, days=30)
        self.assertEqual(result["totals"]["leads"], 2)
        self.assertEqual(sum(row["leads"] for row in result["channels"]), 2)
        stages = {row["stage"]: row["count"] for row in result["funnel"]}
        self.assertEqual(stages["inquiry"], 2)
        self.assertEqual(stages["replied"], 1)
        self.assertEqual(stages["viewing"], 1)
        self.assertEqual(result["response"]["answered"], 1)
        self.assertEqual(result["response"]["median_hours"], 1.0)
        self.assertEqual(sum(bucket["count"] for bucket in result["response"]["buckets"]), 1)
        self.assertEqual(result["inventory"]["sale"], 1)

    def test_out_of_range_days_are_rejected(self):
        with self.assertRaises(ValueError):
            self.service.analytics(self.tenant.id, days=0)
        with self.assertRaises(ValueError):
            self.service.analytics(self.tenant.id, days=400)


class AnalyticsDemoTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.store = SqliteStore(Path(temp.name) / "demo.db")
        self.demo = seed_demo(self.store)
        self.api = HoshyarApi(self.store, "test-bootstrap")
        self.base = f"/v1/tenants/{self.demo['tenant']}"

    def call(self, method, path):
        return self.api.handle(method, path, {"x-api-key": self.demo["api_key"]}, b"")

    def test_every_chart_has_material_in_the_demo(self):
        status, data = self.call("GET", self.base + "/analytics?days=90")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["series"]), 90)
        self.assertGreaterEqual(len(data["channels"]), 4)
        self.assertGreaterEqual(len(data["neighborhoods"]), 8)
        self.assertTrue(any(point["inbound"] for point in data["series"]))
        self.assertTrue(any(point["replies"] for point in data["series"]))
        self.assertIsNotNone(data["response"]["median_hours"])
        stages = [row["count"] for row in data["funnel"]]
        self.assertEqual(stages, sorted(stages, reverse=True), "funnel must narrow at every step")
        self.assertGreater(stages[-1], 0, "the demo should include one closed deal")
        self.assertGreater(data["inventory"]["pre_market"], 0)

    def test_bad_days_is_a_400(self):
        self.assertEqual(self.call("GET", self.base + "/analytics?days=abc")[0], 400)
        self.assertEqual(self.call("GET", self.base + "/analytics?days=0")[0], 400)


class PerMeterSuspicionTests(unittest.TestCase):
    def test_a_small_flat_is_not_bait_when_its_price_per_meter_matches(self):
        service = HoshyarService()
        tenant = service.create_tenant("دفتر")
        # Same price per metre, very different totals: the small flat must not be flagged.
        for area in (60, 120, 160):
            service.add_listing(tenant.id, "ونک", "ونک", 2, price=area * 100_000_000, area=area)
        self.assertEqual(service.suspicious_listings(tenant.id), [])

    def test_a_real_bait_price_is_still_flagged_on_price_per_meter(self):
        service = HoshyarService()
        tenant = service.create_tenant("دفتر")
        for area in (100, 110, 120):
            service.add_listing(tenant.id, "ونک", "ونک", 2, price=area * 100_000_000, area=area)
        bait = service.add_listing(tenant.id, "ونک", "ونک", 2, price=100 * 40_000_000, area=100)
        findings = service.suspicious_listings(tenant.id)
        self.assertEqual([finding["listing"].id for finding in findings], [bait.id])
        self.assertGreaterEqual(findings[0]["discount_percent"], 55)


if __name__ == "__main__":
    unittest.main()
