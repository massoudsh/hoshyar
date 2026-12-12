"""Aggregations behind the dashboard charts.

Everything here is derived from the office's own leads, messages, files, viewings,
offers and deals. Missing data stays missing: a day with no inquiries is a zero in
a series, but a metric with nothing to measure returns ``None`` rather than 0.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median


RESPONSE_BUCKETS = (
    ("under_1h", "کمتر از یک ساعت", 0.0, 1.0),
    ("under_6h", "یک تا شش ساعت", 1.0, 6.0),
    ("under_24h", "شش تا ۲۴ ساعت", 6.0, 24.0),
    ("over_24h", "بیش از ۲۴ ساعت", 24.0, None),
)

DEAL_STAGES = ("inquiry", "replied", "viewing", "offer", "closed")


def _day(value: datetime) -> str:
    return value.astimezone(timezone.utc).date().isoformat()


def _response_hours(lead) -> float | None:
    """Hours from the first inbound message to the first outbound reply after it."""
    inbound = sorted((m for m in lead.messages if m.direction == "inbound"), key=lambda m: m.sent_at)
    outbound = sorted((m for m in lead.messages if m.direction == "outbound"), key=lambda m: m.sent_at)
    if not inbound:
        return None
    for message in outbound:
        if message.sent_at >= inbound[0].sent_at:
            return round((message.sent_at - inbound[0].sent_at).total_seconds() / 3600, 1)
    return None


def analytics(service, tenant_id: str, days: int = 30, now: datetime | None = None) -> dict:
    if not 1 <= days <= 365:
        raise ValueError("days must be between 1 and 365")
    now = now or datetime.now(timezone.utc)
    start = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    leads = [lead for lead in service._tenant_leads(tenant_id) if lead.created_at >= start]
    lead_ids = {lead.id for lead in leads}
    listings = [listing for listing in service.listings.values() if listing.tenant_id == tenant_id]
    active = [listing for listing in listings if listing.market_status == "active"]
    viewings = [v for v in service.viewings.values() if v.tenant_id == tenant_id]
    offers = [o for o in service.offers.values() if o.tenant_id == tenant_id]
    deals = [d for d in service.deals.values() if d["tenant_id"] == tenant_id]

    days_index = [(start + timedelta(days=offset)).date().isoformat() for offset in range(days)]
    new_leads = Counter(_day(lead.created_at) for lead in leads)
    inbound = Counter(_day(m.sent_at) for lead in leads for m in lead.messages
                      if m.direction == "inbound" and m.sent_at >= start)
    replies = Counter(_day(m.sent_at) for lead in leads for m in lead.messages
                      if m.direction == "outbound" and m.sent_at >= start)
    series = [{"date": day, "leads": new_leads.get(day, 0), "inbound": inbound.get(day, 0),
               "replies": replies.get(day, 0)} for day in days_index]

    channels = defaultdict(lambda: {"leads": 0, "answered": 0, "converted": 0})
    for lead in leads:
        first = next((m.channel for m in sorted(lead.messages, key=lambda m: m.sent_at)), "manual")
        row = channels[first]
        row["leads"] += 1
        row["answered"] += int(any(m.direction == "outbound" for m in lead.messages))
        row["converted"] += int(lead.state == "converted")
    channel_rows = sorted(({"channel": channel, **values} for channel, values in channels.items()),
                          key=lambda row: (-row["leads"], row["channel"]))

    purposes = Counter((lead.intent.purpose or "unknown") for lead in leads)
    purpose_rows = sorted(({"purpose": purpose, "count": count} for purpose, count in purposes.items()),
                          key=lambda row: (-row["count"], row["purpose"]))

    neighborhood_rows = []
    by_neighborhood = defaultdict(list)
    for listing in active:
        by_neighborhood[listing.neighborhood].append(listing)
    for neighborhood, items in by_neighborhood.items():
        sale = [item.price / item.area for item in items
                if item.deal_type == "sale" and item.price and item.area]
        rent = [item.rent for item in items if item.deal_type == "rent" and item.rent]
        neighborhood_rows.append({
            "neighborhood": neighborhood, "count": len(items),
            "sale": sum(1 for item in items if item.deal_type == "sale"),
            "rent": sum(1 for item in items if item.deal_type == "rent"),
            "price_per_meter": round(sum(sale) / len(sale)) if sale else None,
            "average_rent": round(sum(rent) / len(rent)) if rent else None,
        })
    neighborhood_rows.sort(key=lambda row: (-row["count"], row["neighborhood"]))

    def reached(ids) -> int:
        return len(lead_ids & set(ids))

    funnel = [
        {"stage": "inquiry", "count": len(leads)},
        {"stage": "replied", "count": sum(1 for lead in leads if any(m.direction == "outbound" for m in lead.messages))},
        {"stage": "viewing", "count": reached(v.lead_id for v in viewings)},
        {"stage": "offer", "count": reached(o.lead_id for o in offers)},
        {"stage": "closed", "count": sum(1 for deal in deals if deal["status"] == "closed" and deal["lead_id"] in lead_ids)},
    ]

    response_times = [hours for lead in leads if (hours := _response_hours(lead)) is not None]
    buckets = [{"key": key, "label": label,
                "count": sum(1 for hours in response_times if hours >= low and (high is None or hours < high))}
               for key, label, low, high in RESPONSE_BUCKETS]
    unanswered = sum(1 for lead in leads if _response_hours(lead) is None)

    return {
        "days": days,
        "series": series,
        "channels": channel_rows,
        "purposes": purpose_rows,
        "inventory": {
            "sale": sum(1 for item in active if item.deal_type == "sale"),
            "rent": sum(1 for item in active if item.deal_type == "rent"),
            "pre_market": sum(1 for item in listings if item.market_status == "pre_market"),
            "verified": sum(1 for item in active if item.verified_at),
            "stale": len(service.stale_listings(tenant_id)),
        },
        "neighborhoods": neighborhood_rows,
        "funnel": funnel,
        "response": {
            "median_hours": median(response_times) if response_times else None,
            "answered": len(response_times),
            "unanswered": unanswered,
            "buckets": buckets,
        },
        "totals": {
            "leads": len(leads),
            "open_offers": sum(1 for offer in offers if offer.status in {"open", "countered"}),
            "accepted_offers": sum(1 for offer in offers if offer.status == "accepted"),
            "viewings": len(viewings),
            "open_deals": sum(1 for deal in deals if deal["status"] == "open"),
            "closed_deals": sum(1 for deal in deals if deal["status"] == "closed"),
            "converted_leads": sum(1 for lead in leads if lead.state == "converted"),
        },
    }
