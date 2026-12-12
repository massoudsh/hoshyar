"""A realistic demo office, for showing the product before a pilot is connected.

The data is fictional but shaped like a working day at an Iranian brokerage: mixed
sale and rental files, an unassigned inquiry, a stale file, a pre-market shortlist
and a deal in progress. Seeding is opt-in and never touches a database that already
holds an office.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import pbkdf2_hmac, sha256
import secrets
from pathlib import Path

from .service import HoshyarService
from .store import SqliteStore


DEMO_OFFICE = "املاک آفتاب"
DEMO_PASSWORD = "demo-hoshyar"
DAY = 86400


def _password_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return f"pbkdf2_sha256$200000${salt.hex()}${digest.hex()}"


def seed_demo(store: SqliteStore, now: datetime | None = None) -> dict | None:
    """Create the demo office once; return its credentials, or None if data already exists."""
    service = store.load()
    if service.tenants:
        return None
    now = (now or datetime.now(timezone.utc)).replace(microsecond=0)
    ago = lambda **kwargs: now - timedelta(**kwargs)

    tenant = service.create_tenant(DEMO_OFFICE)
    tid = tenant.id
    manager = service.add_agent(tid, "مدیر دفتر", "manager", _password_hash(DEMO_PASSWORD))
    sara = service.add_agent(tid, "سارا رضایی", "agent", _password_hash(DEMO_PASSWORD))
    reza = service.add_agent(tid, "رضا کریمی", "agent", _password_hash(DEMO_PASSWORD))
    mina = service.add_agent(tid, "مینا احمدی", "agent", _password_hash(DEMO_PASSWORD))

    def listing(title, neighborhood, bedrooms, **changes):
        return service.add_listing(tid, title, neighborhood, bedrooms, **changes)

    vanak = listing("آپارتمان ۹۵ متری ونک", "ونک", 2, price=9_800_000_000, area=95)
    saadat = listing("آپارتمان ۱۲۰ متری سعادت‌آباد", "سعادت‌آباد", 3, price=14_500_000_000, area=120)
    ponak = listing("اجارهٔ ۷۵ متری پونک", "پونک", 2, deal_type="rent", deposit=500_000_000, rent=18_000_000, area=75)
    jordan = listing("اجارهٔ ۱۰۵ متری جردن", "جردن", 2, deal_type="rent", deposit=900_000_000, rent=32_000_000, area=105)
    niavaran = listing("پنت‌هاوس ۲۱۰ متری نیاوران", "نیاوران", 4, price=32_000_000_000, area=210,
                       market_status="pre_market")
    stale = listing("آپارتمان ۸۰ متری ونک", "ونک", 2, price=7_200_000_000, area=80)
    bait = listing("آپارتمان ۹۰ متری ونک", "ونک", 2, price=3_000_000_000, area=90)
    shahrak = listing("اجارهٔ ۶۰ متری شهرک غرب", "شهرک غرب", 1, deal_type="rent",
                      deposit=300_000_000, rent=12_000_000, area=60)

    # Age the files so freshness, price history and the review queue have real material.
    vanak.created_at = vanak.updated_at = ago(days=40)
    vanak.price_history = [{"at": ago(days=40), "price": 10_500_000_000},
                           {"at": ago(days=25), "price": 9_800_000_000}]
    saadat.created_at = saadat.updated_at = ago(days=12)
    stale.created_at = stale.updated_at = ago(days=32)
    bait.created_at = bait.updated_at = ago(days=9)
    for item in (ponak, jordan, niavaran, shahrak):
        item.created_at = item.updated_at = ago(days=5)
    for item in (vanak, saadat, ponak, jordan):
        service.verify_listing(tid, item.id, sara.id)

    def inquiry(contact, name, body, channel, when, agent=None):
        lead = service.ingest_message(tid, contact, body, channel, sent_at=when, name=name)
        if agent is not None:
            service.assign_agent(tid, lead.id, agent.id)
        return lead

    ali = inquiry("۰۹۱۲۳۴۵۶۷۸۹", "علی محمدی", "خرید فوری در ونک تا ۱۰ میلیارد", "divar", ago(hours=3), sara)
    service.ingest_message(tid, ali.contact, "سلام آقای محمدی، دو فایل ونک دارم که بودجه‌تان را می‌پوشاند؛ فردا صبح تماس می‌گیرم.",
                           "manual", direction="outbound", sent_at=ago(hours=2), agent_id=sara.id)
    maryam = inquiry("۰۹۱۲۹۸۷۶۵۴۳", "مریم حسینی", "اجاره در پونک، رهن ۵۰۰ میلیون و اجاره ۱۸ میلیون", "telegram",
                     ago(hours=30))
    hossein = inquiry("۰۹۳۵۱۱۱۲۲۳۳", "حسین رضایی", "خرید در سعادت‌آباد تا ۱۵ میلیارد", "sheypoor", ago(days=2), reza)
    service.ingest_message(tid, hossein.contact, "سلام آقای رضایی، دو فایل خوب در سعادت‌آباد دارم؛ کدام روز بازدید بیایید؟",
                           "manual", direction="outbound", sent_at=ago(days=1, hours=20), agent_id=reza.id)
    service.ingest_message(tid, hossein.contact, "ممنون، بازدید آخر هفته ممکن است؟", "whatsapp",
                           sent_at=ago(hours=5))
    zohreh = inquiry("۰۹۱۲۱۱۱۲۲۳۳", "زهرا کاظمی", "خرید در نیاوران", "manual", ago(days=21), mina)
    babak = inquiry("۰۹۱۲۵۵۵۶۶۷۷", "بابک شریفی", "خرید در سعادت‌آباد، حدود ۱۴ میلیارد", "divar", ago(days=6), reza)
    negar = inquiry("۰۹۳۶۴۴۴۵۵۶۶", "نگار موسوی", "اجاره در جردن، رهن تا ۹۰۰ میلیون و اجاره تا ۳۵ میلیون",
                    "instagram", ago(days=1), mina)
    service.ingest_message(tid, negar.contact, "سلام خانم موسوی، یک فایل جردن با همین شرایط دارم؛ برای بازدید فردا هماهنگ کنم؟",
                           "manual", direction="outbound", sent_at=ago(hours=20), agent_id=mina.id)

    service.add_saved_search(tid, "خرید ونک تا ۱۰ میلیارد", "sale", max_price=10_000_000_000,
                             neighborhood="ونک", lead_id=ali.id)
    service.add_saved_search(tid, "اجاره پونک", "rent", max_deposit=600_000_000, max_rent=20_000_000,
                             neighborhood="پونک", lead_id=maryam.id)
    service.add_saved_search(tid, "خرید سعادت‌آباد", "sale", max_price=15_000_000_000,
                             neighborhood="سعادت‌آباد", lead_id=babak.id)

    service.share_pre_market(tid, niavaran.id, [ali.id, babak.id], agent_id=manager.id)
    viewing = service.schedule_viewing(tid, negar.id, jordan.id, now + timedelta(hours=20), agent_id=mina.id,
                                       note="کلید از دفتر گرفته شود")
    service.update_viewing(tid, viewing.id, "confirmed")
    service.schedule_viewing(tid, hossein.id, saadat.id, now + timedelta(days=3), agent_id=reza.id)

    _, token = service.create_client_shortlist(tid, hossein.id, [vanak.id, saadat.id], now=now)
    service.client_shortlist(token, {"action": "interested", "listing_id": saadat.id}, now=now)
    service.client_shortlist(token, {"action": "viewing_requested", "listing_id": vanak.id}, now=now)

    offer = service.record_offer(tid, saadat.id, babak.id, price=14_200_000_000, agent_id=reza.id,
                                 note="خریدار نقدی است")["offer"]
    service.update_offer(tid, offer.id, "accepted")
    deal = service.deals[offer.id]
    service.update_deal(tid, offer.id, "complete_step", deal["steps"][0]["id"])

    service.mark_cold(tid, zohreh.id)

    api_key = secrets.token_urlsafe(32)
    store.save(service)
    store.save_api_key(sha256(api_key.encode()).hexdigest(), tid)
    store.mark_demo_tenant(tid)
    return {
        "tenant": tid,
        "office": DEMO_OFFICE,
        "api_key": api_key,
        "password": DEMO_PASSWORD,
        "members": ["مدیر دفتر", "سارا رضایی", "رضا کریمی", "مینا احمدی"],
        "listings": len(service.listings),
        "leads": len(service.leads),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed a local Hoshyar database with the demo office.")
    parser.add_argument("--database", default="hoshyar.sqlite3", help="SQLite file to seed")
    args = parser.parse_args()
    path = Path(args.database)
    result = seed_demo(SqliteStore(path))
    if result is None:
        raise SystemExit(f"{path} already holds an office; nothing was changed.")
    print(f"Demo office seeded in {path}")
    print(f"  office id: {result['tenant']}")
    print(f"  manager key: {result['api_key']}")
    print(f"  member password: {result['password']} (for {', '.join(result['members'])})")
    print(f"  {result['listings']} files and {result['leads']} leads")


if __name__ == "__main__":
    main()
