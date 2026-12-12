"""A realistic demo office, for showing the product before a pilot is connected.

The data is fictional but shaped like three months at an Iranian brokerage: files
with price histories, inquiries across every channel, replies with varied speed,
viewings, offers, one closed deal and one in progress. Seeding is opt-in, uses a
fixed random seed so the numbers are stable, and never touches a database that
already holds an office.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import pbkdf2_hmac, sha256
import random
import secrets
from pathlib import Path

from .service import HoshyarService
from .store import SqliteStore


DEMO_OFFICE = "املاک آفتاب"
DEMO_PASSWORD = "demo-hoshyar"
HISTORY_DAYS = 90

NEIGHBORHOODS = {
    "ونک": (95_000_000, 130_000_000), "سعادت‌آباد": (90_000_000, 125_000_000),
    "پونک": (65_000_000, 85_000_000), "جردن": (130_000_000, 180_000_000),
    "نیاوران": (140_000_000, 200_000_000), "زعفرانیه": (170_000_000, 240_000_000),
    "شهرک غرب": (100_000_000, 140_000_000), "صادقیه": (60_000_000, 80_000_000),
    "تهرانپارس": (55_000_000, 75_000_000), "نارمک": (60_000_000, 82_000_000),
    "یوسف‌آباد": (85_000_000, 115_000_000), "اکباتان": (62_000_000, 84_000_000),
}
TITLES = ("آپارتمان {area} متری {hood}", "واحد {bed}خوابه {hood}", "آپارتمان نوساز {hood}",
          "واحد کلیدنخورده {hood}", "آپارتمان بازسازی‌شده {hood}")
NAMES = ("علی محمدی", "مریم حسینی", "حسین رضایی", "زهرا کاظمی", "بابک شریفی", "نگار موسوی",
         "امیر تهرانی", "فاطمه کریمی", "سعید مرادی", "لیلا احمدی", "مهدی صادقی", "شیرین نوری",
         "رضا جعفری", "آزاده رستمی", "کامران عزیزی", "هانیه سلطانی", "پویا اکبری", "سحر موسوی",
         "بهنام قاسمی", "مینا شفیعی", "فرزاد بهرامی", "الهام داودی", "سینا ملکی", "مریم رجبی",
         "عباس حیدری", "نازنین کمالی", "یاسر فتحی", "پریسا امینی", "حامد قربانی", "سمیرا نجفی")
CHANNELS = ("divar", "sheypoor", "telegram", "whatsapp", "instagram", "sms", "manual")
AGENT_NAMES = ("سارا رضایی", "رضا کریمی", "مینا احمدی")
REPLY_DELAYS = (0.2, 0.4, 0.7, 1.5, 2.5, 4, 7, 12, 22, 30, 44)


def _password_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return f"pbkdf2_sha256$200000${salt.hex()}${digest.hex()}"


def _fa(number: int) -> str:
    return str(number).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


def _sale_inquiry(rng: random.Random) -> str:
    hood = rng.choice(list(NEIGHBORHOODS))
    budget = rng.choice((7, 8, 9, 10, 12, 15, 18, 22, 28))
    urgency = rng.choice(("", "", "فوری ", "برای سکونت ", "سرمایه‌گذاری "))
    return f"{urgency}خرید در {hood} تا {_fa(budget)} میلیارد"


def _rent_inquiry(rng: random.Random) -> str:
    hood = rng.choice(list(NEIGHBORHOODS))
    deposit = rng.choice((200, 300, 400, 500, 600, 800, 900, 1200))
    rent = rng.choice((8, 10, 12, 15, 18, 22, 25, 30, 35))
    return f"اجاره در {hood}، رهن {_fa(deposit)} میلیون و اجاره {_fa(rent)} میلیون"


def seed_demo(store: SqliteStore, now: datetime | None = None) -> dict | None:
    """Create the demo office once; return its credentials, or None if data already exists."""
    service = store.load()
    if service.tenants:
        return None
    now = (now or datetime.now(timezone.utc)).replace(microsecond=0)
    rng = random.Random(20261212)
    start = now - timedelta(days=HISTORY_DAYS)

    def moment(days_ago: float = 0, hours_ago: float = 0) -> datetime:
        return now - timedelta(days=days_ago, hours=hours_ago)

    tenant = service.create_tenant(DEMO_OFFICE)
    tid = tenant.id
    manager = service.add_agent(tid, "مدیر دفتر", "manager", _password_hash(DEMO_PASSWORD))
    agents = [service.add_agent(tid, name, "agent", _password_hash(DEMO_PASSWORD)) for name in AGENT_NAMES]

    # --- files -------------------------------------------------------------
    listings = []
    hoods = list(NEIGHBORHOODS)
    hood_weights = (11, 10, 9, 8, 6, 4, 7, 5, 4, 4, 4, 3)
    for index in range(56):
        hood = rng.choices(hoods, weights=hood_weights)[0]
        bedrooms = rng.choice((1, 1, 2, 2, 2, 3, 3, 4))
        area = rng.choice((55, 60, 68, 75, 80, 85, 90, 95, 105, 110, 120, 140, 165, 190, 210))
        deal_type = "sale" if index % 5 not in (2, 3) else "rent"
        age = rng.randint(1, HISTORY_DAYS - 2)
        low, high = NEIGHBORHOODS[hood]
        if deal_type == "sale":
            per_meter = rng.randint(low, high)
            listing = service.add_listing(tid, rng.choice(TITLES).format(area=area, bed=bedrooms, hood=hood),
                                          hood, bedrooms, price=per_meter * area, area=area)
            opening = round(listing.price * rng.uniform(1.04, 1.12) / 10_000_000) * 10_000_000
            listing.price_history = [{"at": moment(days_ago=age), "price": opening}]
            if rng.random() < 0.45:
                listing.price_history.append({"at": moment(days_ago=max(1, age // 2)), "price": listing.price})
        else:
            deposit = rng.choice((200, 300, 400, 500, 700, 900, 1_200)) * 1_000_000
            rent = rng.choice((8, 10, 12, 15, 18, 22, 28, 35)) * 1_000_000
            listing = service.add_listing(tid, rng.choice(TITLES).format(area=area, bed=bedrooms, hood=hood),
                                          hood, bedrooms, deal_type="rent", deposit=deposit, rent=rent, area=area)
            listing.price_history = [{"at": moment(days_ago=age), "deposit": deposit, "rent": rent}]
        listing.created_at = listing.updated_at = moment(days_ago=age)
        if rng.random() < 0.8:
            service.verify_listing(tid, listing.id, rng.choice(agents).id)
        listings.append(listing)

    # A stale file, a bait-priced file and three pre-market files.
    listings[0].updated_at = moment(days_ago=31)
    listings[0].verified_at = None
    # Pick a sale file from the busiest neighbourhood so it really has peers to be compared with.
    sale_groups = {}
    for listing in listings:
        if listing.deal_type == "sale" and listing.market_status == "active":
            sale_groups.setdefault(listing.neighborhood, []).append(listing)
    bait = max(sale_groups.values(), key=len)[0]
    bait.price = round(bait.price * 0.4 / 100_000_000) * 100_000_000
    pre_market = listings[5:8]
    for listing in pre_market:
        listing.market_status = "pre_market"
        listing.released_at = None
    active = [listing for listing in listings if listing.market_status == "active"]

    # --- inquiries over the last 90 days -----------------------------------
    leads = []
    day_weights = [1 + index / 10 for index in range(HISTORY_DAYS)]
    for offset in range(HISTORY_DAYS):
        for _ in range(rng.choices((0, 1, 2, 3, 4, 5), weights=(6, 24, 30, 20, 12, 4))[0]):
            days_ago = HISTORY_DAYS - offset - rng.random()
            when = moment(days_ago=days_ago, hours_ago=rng.randint(0, 12))
            if when < start:
                continue
            rent = rng.random() < 0.42
            body = _rent_inquiry(rng) if rent else _sale_inquiry(rng)
            channel = rng.choices(CHANNELS, weights=(30, 18, 14, 16, 10, 7, 5))[0]
            lead = service.ingest_message(tid, f"09{rng.randint(10_000_000, 99_999_999)}", body, channel,
                                          sent_at=when, name=rng.choice(NAMES))
            agent = rng.choice(agents) if rng.random() < 0.72 else None
            if agent:
                service.assign_agent(tid, lead.id, agent.id)
            if rng.random() < 0.72:
                delay = rng.choice(REPLY_DELAYS)
                reply_at = when + timedelta(hours=delay)
                if reply_at <= now:
                    service.ingest_message(tid, lead.contact,
                                           rng.choice(("سلام، چند فایل نزدیک بودجه‌تان دارم؛ کدام روز بازدید بیایید؟",
                                                       "سلام، دو گزینهٔ مناسب برایتان پیدا کردم؛ شماره‌تان را چک می‌کنم.",
                                                       "سلام، فایل خوبی در همین محله دارم؛ مشخصات دقیق‌تر بفرستید.",
                                                       "سلام، با بودجه‌تان گزینهٔ خوبی هست؛ برای بازدید هماهنگ کنم؟")),
                                           "manual", direction="outbound", sent_at=reply_at,
                                           agent_id=(agent or rng.choice(agents)).id)
                    if rng.random() < 0.35:
                        service.ingest_message(tid, lead.contact, rng.choice(("بله، لطفاً.", "ممنون، بفرستید.",
                                                                             "امروز تماس بگیرید.")),
                                               rng.choice(CHANNELS), sent_at=reply_at + timedelta(hours=rng.randint(1, 30)))
            leads.append(lead)

    for lead in leads:
        if lead.created_at < moment(days_ago=14) and rng.random() < 0.18:
            service.mark_cold(tid, lead.id)

    # --- viewings ----------------------------------------------------------
    viewing_leads = [lead for lead in leads if any(m.direction == "outbound" for m in lead.messages)]
    rng.shuffle(viewing_leads)
    for index, lead in enumerate(viewing_leads[:16]):
        listing = rng.choice(active)
        offset = rng.choice((-9, -6, -4, -2, -1, 0, 1, 2, 3, 5))
        starts = now + timedelta(days=offset, hours=rng.randint(-4, 6))
        if starts.minute % 30:
            starts = starts.replace(minute=0, second=0)
        viewing = None
        for attempt in range(4):
            try:
                starts = starts + timedelta(minutes=45 * attempt)
                viewing = service.schedule_viewing(tid, lead.id, listing.id, starts,
                                                   agent_id=lead.assigned_agent_id or rng.choice(agents).id)
                break
            except ValueError:
                continue
        if viewing is None:
            continue
        if starts < now:
            service.update_viewing(tid, viewing.id, rng.choice(("done", "done", "done", "no_show")))
        elif index % 3 == 0:
            service.update_viewing(tid, viewing.id, "confirmed")

    # --- offers and deals --------------------------------------------------
    offer_leads = [lead for lead in leads if lead.state not in {"cold"}]
    rng.shuffle(offer_leads)
    sale_files = [listing for listing in active if listing.deal_type == "sale"]
    for index, listing in enumerate(sale_files[:9]):
        lead = offer_leads[index]
        amount = round(listing.price * rng.uniform(0.9, 0.99) / 10_000_000) * 10_000_000
        result = service.record_offer(tid, listing.id, lead.id, price=amount,
                                      agent_id=lead.assigned_agent_id or rng.choice(agents).id,
                                      note=rng.choice((None, "خریدار نقدی است", "منتظر فروش ملک خودش است")))
        if index < 2:
            service.update_offer(tid, result["offer"].id, "accepted")
        elif index < 5:
            service.update_offer(tid, result["offer"].id, rng.choice(("countered", "open", "rejected")))

    accepted = [offer for offer in service.offers.values() if offer.status == "accepted"]
    if accepted:
        closed, running = accepted[0], accepted[-1]
        deal = service.deals[closed.id]
        for step in deal["steps"]:
            service.update_deal(tid, closed.id, "complete_step", step["id"])
        service.update_deal(tid, closed.id, "closed")
        if len(accepted) > 1:
            service.update_deal(tid, running.id, "complete_step", service.deals[running.id]["steps"][0]["id"])

    # --- pre-market sharing and client shortlists -------------------------
    for listing in pre_market:
        service.share_pre_market(tid, listing.id, [lead.id for lead in offer_leads[:3]], agent_id=manager.id)

    for lead, files in zip(offer_leads[:4], (active[0:3], active[4:7], active[8:10], active[11:14])):
        _, token = service.create_client_shortlist(tid, lead.id, [item.id for item in files], now=now)
        service.client_shortlist(token, {"action": "interested", "listing_id": files[0].id}, now=now)
        if rng.random() < 0.5:
            service.client_shortlist(token, {"action": "viewing_requested", "listing_id": files[-1].id}, now=now)

    # --- standing requests -------------------------------------------------
    for hood in rng.sample(hoods, 6):
        if rng.random() < 0.5:
            service.add_saved_search(tid, f"خرید {hood}", "sale", max_price=rng.randint(8, 25) * 1_000_000_000,
                                     neighborhood=hood, lead_id=rng.choice(leads).id)
        else:
            service.add_saved_search(tid, f"اجاره {hood}", "rent", max_deposit=rng.randint(300, 1_200) * 1_000_000,
                                     max_rent=rng.randint(10, 35) * 1_000_000, neighborhood=hood,
                                     lead_id=rng.choice(leads).id)

    api_key = secrets.token_urlsafe(32)
    store.save(service)
    store.save_api_key(sha256(api_key.encode()).hexdigest(), tid)
    store.mark_demo_tenant(tid)
    return {
        "tenant": tid,
        "office": DEMO_OFFICE,
        "api_key": api_key,
        "password": DEMO_PASSWORD,
        "members": ["مدیر دفتر", *AGENT_NAMES],
        "listings": len(service.listings),
        "leads": len(service.leads),
        "offers": len(service.offers),
        "viewings": len(service.viewings),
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
    print(f"  {result['listings']} files, {result['leads']} leads, {result['viewings']} viewings, {result['offers']} offers")


if __name__ == "__main__":
    main()
