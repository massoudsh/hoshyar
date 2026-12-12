from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean

from . import analytics as analytics_module
from . import features
from .intent import intake_preview
from .models import Agent, Lead, Listing, Message, Offer, PreMarketShare, SavedSearch, Tenant, Viewing, new_id

from .workflows import BrokerageWorkflows, LIVE_VIEWINGS


PILOT_LIMIT = 5


class HoshyarService(BrokerageWorkflows):
    """In-memory product core; persistence and channel adapters belong at the boundary."""

    def __init__(self) -> None:
        self.tenants: dict[str, Tenant] = {}
        self.agents: dict[str, Agent] = {}
        self.leads: dict[str, Lead] = {}
        self.listings: dict[str, Listing] = {}
        self.saved_searches: dict[str, SavedSearch] = {}
        self.viewings: dict[str, Viewing] = {}
        self.pre_market_shares: dict[str, PreMarketShare] = {}
        self.offers: dict[str, Offer] = {}
        self.client_shortlists: dict[str, dict] = {}
        self.deals: dict[str, dict] = {}
        self.baselines: dict[str, dict[str, float]] = {}
        self.referrals: dict[str, set[str]] = defaultdict(set)
        self.pilot_tenants: set[str] = set()

    def create_tenant(self, name: str) -> Tenant:
        tenant = Tenant(id=new_id("tenant"), name=name)
        self.tenants[tenant.id] = tenant
        return tenant

    def add_saved_search(self, tenant_id: str, name: str, deal_type: str, max_price: int | None = None,
                         max_deposit: int | None = None, max_rent: int | None = None,
                         neighborhood: str | None = None, bedrooms: int | None = None,
                         lead_id: str | None = None) -> SavedSearch:
        """A standing request; a new فایل that fits it alerts the office instead of waiting for a call."""
        self._tenant(tenant_id)
        if not isinstance(name, str) or not name.strip():
            raise ValueError("name is required")
        if deal_type not in {"sale", "rent"}:
            raise ValueError("deal_type must be sale or rent")
        for value in (max_price, max_deposit, max_rent):
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value <= 0):
                raise ValueError("search amounts must be positive integers")
        if bedrooms is not None and (isinstance(bedrooms, bool) or not isinstance(bedrooms, int) or bedrooms < 0):
            raise ValueError("bedrooms cannot be negative")
        if deal_type == "sale" and (max_deposit is not None or max_rent is not None):
            raise ValueError("a sale search only takes a maximum price")
        if deal_type == "rent" and max_price is not None:
            raise ValueError("a rental search takes a deposit and a rent, not a price")
        if deal_type == "sale" and max_price is None:
            raise ValueError("a sale search needs a maximum price")
        if deal_type == "rent" and max_deposit is None and max_rent is None:
            raise ValueError("a rental search needs a maximum deposit or rent")
        if lead_id is not None:
            self._lead(tenant_id, lead_id)
        search = SavedSearch(
            id=new_id("search"), tenant_id=tenant_id, name=name.strip(), deal_type=deal_type,
            max_price=max_price, max_deposit=max_deposit, max_rent=max_rent,
            neighborhood=neighborhood.strip() if isinstance(neighborhood, str) and neighborhood.strip() else None,
            bedrooms=bedrooms, lead_id=lead_id, created_at=datetime.now(timezone.utc),
        )
        self.saved_searches[search.id] = search
        return search

    def matches_for_search(self, tenant_id: str, search_id: str) -> list[dict]:
        search = self._search(tenant_id, search_id)
        # A saved search is buyer-facing demand; a pre-market file is released to it only after the owner agrees.
        listings = [
            listing for listing in self.listings.values()
            if listing.tenant_id == tenant_id and listing.market_status == "active"
        ]
        return [{"listing": listing, "reasons": ["fits the saved search"]} for listing in features.saved_search_matches(search, listings)]

    def new_listing_alerts(self, listing_id: str) -> list[dict]:
        """Every saved search a freshly added فایل satisfies, ready for the office to call out."""
        listing = self.listings.get(listing_id)
        if listing is None:
            return []
        alerts = []
        for search in self.saved_searches.values():
            # A standing request is public demand; a pre-market file is released to it only after the owner agrees.
            if listing.market_status == "pre_market":
                continue
            if search.tenant_id == listing.tenant_id and features.listing_matches(listing, {
                "deal_type": search.deal_type, "neighborhood": search.neighborhood,
                "bedrooms": search.bedrooms, "max_price": search.max_price,
                "max_deposit": search.max_deposit, "max_rent": search.max_rent,
            }):
                lead = self.leads.get(search.lead_id) if search.lead_id else None
                alerts.append({
                    "search": search,
                    "lead_id": search.lead_id,
                    "lead_name": lead.name if lead else None,
                    "lead_contact": lead.contact if lead else None,
                })
        return alerts

    def _viewing(self, tenant_id: str, viewing_id: str) -> Viewing:
        viewing = self.viewings.get(viewing_id)
        if viewing is None or viewing.tenant_id != tenant_id:
            raise ValueError("unknown viewing")
        return viewing

    def _check_viewing_slot(self, tenant_id, lead_id, agent_id, starts_at, duration, skip_id=None):
        if not isinstance(starts_at, datetime) or starts_at.utcoffset() is None:
            raise ValueError("starts_at must be a date and time with a timezone")
        ends_at = starts_at + timedelta(minutes=duration)
        for other in self.viewings.values():
            if (other.id != skip_id and other.tenant_id == tenant_id and other.status in LIVE_VIEWINGS
                    and (other.lead_id == lead_id or (agent_id is not None and other.agent_id == agent_id))
                    and starts_at < other.starts_at + timedelta(minutes=other.duration_minutes)
                    and other.starts_at < ends_at):
                raise ValueError("viewing conflicts with an existing appointment")

    def schedule_viewing(self, tenant_id: str, lead_id: str, listing_id: str, starts_at: datetime,
                         agent_id: str | None = None, note: str | None = None,
                         duration_minutes: int = 30) -> Viewing:
        lead = self._lead(tenant_id, lead_id)
        self._listing(tenant_id, listing_id)
        agent_id = agent_id or lead.assigned_agent_id
        if agent_id is not None:
            self._agent(tenant_id, agent_id)
        if type(duration_minutes) is not int or not 5 <= duration_minutes <= 240:
            raise ValueError("duration must be 5 to 240 minutes")
        self._check_viewing_slot(tenant_id, lead_id, agent_id, starts_at, duration_minutes)
        viewing = Viewing(
            id=new_id("viewing"), tenant_id=tenant_id, lead_id=lead_id, listing_id=listing_id,
            starts_at=starts_at, agent_id=agent_id, note=note, status="proposed",
            duration_minutes=duration_minutes,
        )
        self.viewings[viewing.id] = viewing
        return viewing

    def update_viewing(self, tenant_id: str, viewing_id: str, status: str, starts_at=None) -> Viewing:
        viewing = self._viewing(tenant_id, viewing_id)
        if status not in ("confirmed", "rescheduled", "done", "cancelled", "no_show", "scheduled"):
            raise ValueError("invalid viewing status")
        if viewing.status not in LIVE_VIEWINGS:
            if viewing.status == status:
                return viewing
            raise ValueError("viewing already finished")
        if status == "rescheduled":
            self._check_viewing_slot(tenant_id, viewing.lead_id, viewing.agent_id, starts_at,
                                     viewing.duration_minutes, viewing.id)
            viewing.starts_at = starts_at
            viewing.revision += 1
        elif starts_at is not None:
            raise ValueError("use rescheduled to change the viewing time")
        viewing.status = status
        viewing.requested_at = None
        return viewing

    def reminders(self, tenant_id: str, now: datetime | None = None, within_hours: int = 24) -> list[dict]:
        self._tenant(tenant_id)
        if within_hours <= 0:
            raise ValueError("within_hours must be positive")
        viewings = [viewing for viewing in self.viewings.values() if viewing.tenant_id == tenant_id]
        return features.viewing_reminders(
            viewings,
            {agent.id: agent.name for agent in self.agents.values() if agent.tenant_id == tenant_id},
            {lead.id: lead.name or lead.contact for lead in self._tenant_leads(tenant_id)},
            now=now, within_hours=within_hours,
        )

    def followup_draft(self, tenant_id: str, lead_id: str) -> dict:
        """A quotable Persian reply the advisor can edit; it never invents a file the office lacks."""
        lead = self._lead(tenant_id, lead_id)
        return {
            "lead_id": lead.id,
            "text": features.followup_draft(lead, max_matches=len(self.matching_listings(tenant_id, lead_id))),
        }

    def market_trend(self, tenant_id: str, neighborhood: str | None = None, months: int = 6) -> dict:
        self._tenant(tenant_id)
        if months < 1 or months > 36:
            raise ValueError("months must be between 1 and 36")
        trend = features.price_trend(self.listings.values(), tenant_id, neighborhood=neighborhood, months=months)
        return {**trend, "neighborhood": neighborhood}

    def budget(self, deal_type: str, max_price: int | None = None, max_deposit: int | None = None,
               max_rent: int | None = None, savings: int = 0, monthly_income: int | None = None) -> dict:
        if deal_type not in {"sale", "rent"}:
            raise ValueError("deal_type must be sale or rent")
        if deal_type == "sale" and max_price is None:
            raise ValueError("a sale budget needs a maximum price")
        if deal_type == "rent" and max_deposit is None and max_rent is None:
            raise ValueError("a rental budget needs a deposit or a rent")
        return features.affordability(
            max_price=max_price, max_deposit=max_deposit, max_rent=max_rent,
            deal_type=deal_type, savings=savings, monthly_income=monthly_income,
        )

    def quote_commission(self, deal_type: str, price: int | None = None, deposit: int | None = None,
                         rent: int | None = None) -> dict:
        return features.commission(deal_type, price=price, deposit=deposit, rent=rent)

    def convert_rahn(self, deposit: int, rent: int, target_deposit: int | None = None,
                     target_rent: int | None = None) -> dict:
        return features.convert_rahn(deposit, rent, target_deposit=target_deposit, target_rent=target_rent)

    def compare_listings(self, tenant_id: str, listing_ids: list[str]) -> list[dict]:
        if not 2 <= len(listing_ids) <= 4:
            raise ValueError("compare between 2 and 4 listings")
        listings = [self._listing(tenant_id, listing_id) for listing_id in dict.fromkeys(listing_ids)]
        return features.compare(listings)

    def suspicious_listings(self, tenant_id: str) -> list[dict]:
        self._tenant(tenant_id)
        return features.suspicious_prices(self.listings.values(), tenant_id)

    def search_listings(self, tenant_id: str, query: str, include_pre_market: bool = False) -> dict:
        """One Persian sentence in, matching files out — the advisor's search box."""
        self._tenant(tenant_id)
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query is required")
        results = features.search_listings(
            self.listings.values(), tenant_id, query.strip(), include_pre_market=include_pre_market
        )
        return {"filters": features.parse_listing_query(query.strip()), "results": results}

    def set_market_status(self, tenant_id: str, listing_id: str, status: str) -> Listing:
        """A file starts as pre-market and is released to the office pool when the owner agrees."""
        listing = self._listing(tenant_id, listing_id)
        if status not in {"pre_market", "active"}:
            raise ValueError("status must be pre_market or active")
        if status == "pre_market" and listing.market_status == "active":
            # Re-hiding a released file would erase the fact that buyers already saw it.
            raise ValueError("a released file cannot go back to pre-market")
        listing.market_status = status
        if status == "active" and listing.released_at is None:
            # Repeating the release must not rewrite the moment the file became public.
            listing.released_at = datetime.now(timezone.utc)
        return listing

    def share_pre_market(self, tenant_id: str, listing_id: str, lead_ids: list[str],
                         agent_id: str | None = None) -> list[PreMarketShare]:
        """Offer a pre-market file to chosen buyers before it is published anywhere."""
        listing = self._listing(tenant_id, listing_id)
        if listing.market_status != "pre_market":
            raise ValueError("only a pre-market file can be shared privately")
        if agent_id is not None:
            self._agent(tenant_id, agent_id)
        if not isinstance(lead_ids, list) or not lead_ids:
            raise ValueError("lead_ids must be a non-empty list")
        shared: list[PreMarketShare] = []
        for lead_id in dict.fromkeys(lead_ids):
            self._lead(tenant_id, lead_id)
            if self._shared_with(listing_id, lead_id):
                continue
            share = PreMarketShare(
                id=new_id("share"), tenant_id=tenant_id, listing_id=listing_id, lead_id=lead_id,
                shared_at=datetime.now(timezone.utc), agent_id=agent_id,
            )
            self.pre_market_shares[share.id] = share
            shared.append(share)
        return shared

    def pre_market_candidates(self, tenant_id: str, listing_id: str) -> list[dict]:
        """Which of the office's known buyers fit this file, and why — the private shortlist."""
        listing = self._listing(tenant_id, listing_id)
        candidates = []
        for lead in self._tenant_leads(tenant_id):
            if not self._lead_fits_listing(lead, listing) or self._shared_with(listing_id, lead.id):
                continue
            reasons = ["needs the same deal type"]
            if lead.intent.neighborhood and lead.intent.neighborhood == listing.neighborhood:
                reasons.append("same neighbourhood")
            if lead.intent.price and listing.price:
                reasons.append("price within budget")
            candidates.append({"lead": lead, "reasons": reasons})
        return sorted(candidates, key=lambda item: -len(item["reasons"]))

    def suggest_assignee(self, tenant_id: str, lead_id: str) -> list[dict]:
        """Who should take this lead, with the numbers behind the recommendation.

        Load dominates: a good advisor with fifteen open leads is the wrong person today.
        """
        lead = self._lead(tenant_id, lead_id)
        leads = self._tenant_leads(tenant_id)
        reports = {row["agent"].id: row for row in self.agent_performance(tenant_id)}
        suggestions = []
        for agent in self.agents.values():
            if agent.tenant_id != tenant_id:
                continue
            assigned = [
                item for item in leads
                if item.assigned_agent_id == agent.id and item.state not in {"cold", "converted"}
            ]
            report = reports.get(agent.id, {})
            score = 0.0
            reasons = []
            score -= len(assigned) * 2
            if not assigned:
                reasons.append("no open leads right now")
            conversion = report.get("conversion_rate") or 0.0
            score += conversion * 10
            if conversion >= 0.2:
                reasons.append("strong conversion rate")
            hours = report.get("response_hours")
            if hours is not None:
                score += max(0.0, 24 - hours) / 24 * 3
                if hours <= 4:
                    reasons.append("replies within hours")
            same_area = sum(
                1 for item in leads
                if item.assigned_agent_id == agent.id and lead.intent.neighborhood
                and item.intent.neighborhood == lead.intent.neighborhood
            )
            score += min(same_area, 3) * 1.5
            if same_area:
                reasons.append("has worked this neighbourhood")
            suggestions.append({
                "agent": agent, "score": round(score, 2), "open_leads": len(assigned),
                "conversion_rate": conversion, "response_hours": hours, "reasons": reasons,
            })
        return sorted(suggestions, key=lambda item: (-item["score"], item["open_leads"], item["agent"].name))

    def neighborhood_insights(self, tenant_id: str) -> list[dict]:
        self._tenant(tenant_id)
        return features.neighborhood_insights(self.listings.values(), tenant_id)

    def record_offer(self, tenant_id: str, listing_id: str, lead_id: str, price: int | None = None,
                     deposit: int | None = None, rent: int | None = None,
                     note: str | None = None, agent_id: str | None = None) -> dict:
        listing = self._listing(tenant_id, listing_id)
        self._lead(tenant_id, lead_id)
        if agent_id is not None:
            self._agent(tenant_id, agent_id)
        if listing.deal_type == "sale":
            if price is None or isinstance(price, bool) or not isinstance(price, int) or price <= 0:
                raise ValueError("a sale offer needs an offered price")
            if deposit is not None or rent is not None:
                raise ValueError("a sale offer cannot carry a deposit or rent")
        else:
            if rent is None or isinstance(rent, bool) or not isinstance(rent, int) or rent <= 0:
                raise ValueError("a rental offer needs a monthly rent")
            if price is not None:
                raise ValueError("a rental offer cannot carry a sale price")
            if deposit is not None and (isinstance(deposit, bool) or not isinstance(deposit, int) or deposit < 0):
                raise ValueError("deposit must be a positive integer")
        if listing.market_status == "pre_market" and not self._shared_with(listing_id, lead_id):
            raise ValueError("this pre-market file was not shared with that lead")
        now = datetime.now(timezone.utc)
        offer = Offer(
            id=new_id("offer"), tenant_id=tenant_id, listing_id=listing_id, lead_id=lead_id,
            price=price, deposit=deposit, rent=rent, note=note, agent_id=agent_id,
            created_at=now, updated_at=now,
        )
        self.offers[offer.id] = offer
        return {"offer": offer, "gap": features.offer_gap(offer, listing)}

    def _offer(self, tenant_id: str, offer_id: str) -> Offer:
        offer = self.offers.get(offer_id)
        if offer is None or offer.tenant_id != tenant_id:
            raise ValueError("unknown offer")
        return offer

    def update_offer(self, tenant_id: str, offer_id: str, status: str) -> Offer:
        """Accepting an offer closes every other live bid on the same file."""
        if status not in ("open", "countered", "accepted", "rejected", "withdrawn"):
            raise ValueError("status must be open, countered, accepted, rejected or withdrawn")
        offer = self._offer(tenant_id, offer_id)
        deal = self.deals.get(offer.id)
        if offer.status == "accepted" and status != "accepted" and (not deal or deal["status"] != "fallen_through"):
            raise ValueError("finish the closing checklist before changing an accepted offer")
        if status == "accepted":
            if deal and deal["status"] == "fallen_through" and offer.status != "accepted":
                raise ValueError("record a new offer after a deal falls through")
            if any(other.tenant_id == tenant_id and other.listing_id == offer.listing_id
                   and other.id != offer.id and other.status == "accepted"
                   and self.deals.get(other.id, {}).get("status") != "fallen_through"
                   for other in self.offers.values()):
                raise ValueError("listing already has an accepted offer")
            self.ensure_deal(offer, offer.updated_at if offer.status == "accepted" else None)
        now = datetime.now(timezone.utc)
        offer.status = status
        offer.updated_at = now
        if status == "accepted":
            for other in self.offers.values():
                if (other.tenant_id == tenant_id and other.listing_id == offer.listing_id
                        and other.id != offer.id and other.status in {"open", "countered"}):
                    other.status = "rejected"
                    other.updated_at = now
        return offer

    def offers_for_listing(self, tenant_id: str, listing_id: str) -> dict:
        listing = self._listing(tenant_id, listing_id)
        rows = []
        for offer in self.offers.values():
            if offer.tenant_id != tenant_id or offer.listing_id != listing_id:
                continue
            lead = self.leads.get(offer.lead_id)
            rows.append({
                "offer": offer,
                "lead_name": (lead.name or lead.contact) if lead else None,
                "gap": features.offer_gap(offer, listing),
            })
        live = [row for row in rows if row["offer"].status in {"open", "countered"}]
        amount_key = "price" if listing.deal_type == "sale" else "rent"
        best = max(live, key=lambda row: getattr(row["offer"], amount_key) or 0, default=None)
        return {
            "listing": listing,
            "offers": sorted(rows, key=lambda row: -(getattr(row["offer"], amount_key) or 0)),
            "open_count": len(live),
            "best_offer": best,
        }

    def analytics(self, tenant_id: str, days: int = 30) -> dict:
        """Aggregated series for the dashboard charts; see hoshyar/analytics.py."""
        self._tenant(tenant_id)
        return analytics_module.analytics(self, tenant_id, days=days)

    def source_health(self, tenant_id: str) -> dict:
        self._tenant(tenant_id)
        return features.source_health(self._tenant_leads(tenant_id))

    def review_queue(self, tenant_id: str, days: int = 14) -> list[dict]:
        """Verification and freshness in one list: what an advisor should confirm before the next call."""
        self._tenant(tenant_id)
        queue = []
        for item in self.stale_listings(tenant_id, days=days):
            listing = item["listing"]
            queue.append({
                "listing": listing, "age_days": item["age_days"],
                "needs": ["mark as still available"] + ([] if listing.verified_at else ["verify in person"]),
            })
        return queue

    def add_agent(self, tenant_id: str, name: str, role: str = "agent", password_hash: str | None = None) -> Agent:
        self._tenant(tenant_id)
        if role not in {"manager", "agent"}:
            raise ValueError("role must be manager or agent")
        agent = Agent(id=new_id("agent"), tenant_id=tenant_id, name=name, role=role, password_hash=password_hash)
        self.agents[agent.id] = agent
        return agent

    def set_password(self, tenant_id: str, agent_id: str, password_hash: str) -> Agent:
        agent = self._agent(tenant_id, agent_id)
        agent.password_hash = password_hash
        return agent

    def manager_count(self, tenant_id: str) -> int:
        self._tenant(tenant_id)
        return sum(1 for agent in self.agents.values() if agent.tenant_id == tenant_id and agent.role == "manager")

    def ingest_message(
        self,
        tenant_id: str,
        contact: str,
        body: str,
        channel: str,
        direction: str = "inbound",
        sent_at: datetime | None = None,
        agent_id: str | None = None,
        name: str | None = None,
    ) -> Lead:
        self._tenant(tenant_id)
        if direction not in {"inbound", "outbound"}:
            raise ValueError("direction must be inbound or outbound")
        if agent_id is not None:
            self._agent(tenant_id, agent_id)
        sent_at = sent_at or datetime.now(timezone.utc)
        lead = self._lead_by_contact(tenant_id, contact)
        if lead is None:
            lead = Lead(
                id=new_id("lead"), tenant_id=tenant_id, contact=contact, name=name,
                state="new", assigned_agent_id=agent_id, created_at=sent_at,
            )
            self.leads[lead.id] = lead
        elif name and not lead.name:
            lead.name = name

        message = Message(
            id=new_id("message"), tenant_id=tenant_id, lead_id=lead.id, channel=channel,
            direction=direction, body=body, sent_at=sent_at, agent_id=agent_id,
        )
        older = any(existing.sent_at > sent_at for existing in lead.messages)
        lead.messages.append(message)
        if older or any(deal["lead_id"] == lead.id and deal["status"] == "closed" for deal in self.deals.values()):
            return lead
        if direction == "inbound":
            candidate, question = intake_preview(lead.intent, body)
            if question is None:
                lead.intent = candidate
            lead.state = "unanswered"
        else:
            lead.assigned_agent_id = agent_id or lead.assigned_agent_id
            lead.state = "in_progress"
        return lead

    def assign_agent(self, tenant_id: str, lead_id: str, agent_id: str) -> Lead:
        lead = self._lead(tenant_id, lead_id)
        self._agent(tenant_id, agent_id)
        lead.assigned_agent_id = agent_id
        return lead

    def add_listing(
        self,
        tenant_id: str,
        title: str,
        neighborhood: str,
        bedrooms: int,
        deal_type: str = "sale",
        price: int | None = None,
        deposit: int | None = None,
        rent: int | None = None,
        area: float | None = None,
        market_status: str = "active",
    ) -> Listing:
        self._tenant(tenant_id)
        if bedrooms < 0:
            raise ValueError("bedrooms cannot be negative")
        if area is not None and area <= 0:
            raise ValueError("area must be positive")
        if market_status not in {"pre_market", "active"}:
            raise ValueError("market_status must be pre_market or active")
        if deal_type not in {"sale", "rent"}:
            raise ValueError("deal_type must be sale or rent")
        amounts = {"price": price, "deposit": deposit, "rent": rent}
        if any(value is not None and value <= 0 for value in amounts.values()):
            raise ValueError("listing amounts must be positive")
        if deal_type == "sale":
            if not price or deposit or rent:
                raise ValueError("a sale listing needs only a sale price")
            deposit = rent = None
        elif not deposit and not rent:
            raise ValueError("a rental listing needs a deposit or a monthly rent")
        else:
            price = None
        now = datetime.now(timezone.utc)
        listing = Listing(
            id=new_id("listing"), tenant_id=tenant_id, title=title, neighborhood=neighborhood,
            deal_type=deal_type, bedrooms=bedrooms, price=price, deposit=deposit, rent=rent,
            area=area, created_at=now, updated_at=now,
            price_history=[self._moment_entry(now, price=price, deposit=deposit, rent=rent)],
            market_status=market_status,
        )
        self.listings[listing.id] = listing
        return listing

    def update_listing(self, tenant_id: str, listing_id: str, **changes) -> Listing:
        """Apply only the fields the caller sent; re-validate the merged result like a new listing."""
        listing = self._listing(tenant_id, listing_id)
        merged = {
            "title": changes.get("title", listing.title),
            "neighborhood": changes.get("neighborhood", listing.neighborhood),
            "bedrooms": changes.get("bedrooms", listing.bedrooms),
            "deal_type": changes.get("deal_type", listing.deal_type),
            "price": changes.get("price", listing.price),
            "deposit": changes.get("deposit", listing.deposit),
            "rent": changes.get("rent", listing.rent),
            "area": changes.get("area", listing.area),
        }
        if not isinstance(merged["title"], str) or not merged["title"].strip():
            raise ValueError("title is required")
        if not isinstance(merged["neighborhood"], str) or not merged["neighborhood"].strip():
            raise ValueError("neighborhood is required")
        if merged["area"] is not None and (
            isinstance(merged["area"], bool) or not isinstance(merged["area"], (int, float)) or merged["area"] <= 0
        ):
            raise ValueError("area must be positive")
        if isinstance(merged["bedrooms"], bool) or not isinstance(merged["bedrooms"], int) or merged["bedrooms"] < 0:
            raise ValueError("bedrooms cannot be negative")
        if merged["deal_type"] not in {"sale", "rent"}:
            raise ValueError("deal_type must be sale or rent")
        amounts = {name: merged[name] for name in ("price", "deposit", "rent")}
        if any(value is not None and (isinstance(value, bool) or not isinstance(value, int) or value <= 0)
               for value in amounts.values()):
            raise ValueError("listing amounts must be positive")
        if merged["deal_type"] == "sale":
            if not merged["price"] or merged["deposit"] or merged["rent"]:
                raise ValueError("a sale listing needs only a sale price")
            merged["deposit"] = merged["rent"] = None
        elif not merged["deposit"] and not merged["rent"]:
            raise ValueError("a rental listing needs a deposit or a monthly rent")
        else:
            merged["price"] = None
        for name, value in merged.items():
            setattr(listing, name, value.strip() if isinstance(value, str) else value)
        listing.updated_at = datetime.now(timezone.utc)
        # Only a change in an amount is history; renaming a title would flood the trend chart.
        if any(changes.get(name) is not None for name in ("price", "deposit", "rent")):
            listing.price_history.append(self._moment_entry(
                listing.updated_at, price=listing.price, deposit=listing.deposit, rent=listing.rent,
            ))
        return listing

    @staticmethod
    def _moment_entry(moment: datetime, **amounts: int | None) -> dict:
        entry = {"at": moment}
        entry.update({name: value for name, value in amounts.items() if value is not None})
        return entry

    def touch_listing(self, tenant_id: str, listing_id: str) -> Listing:
        """Confirm the file is still on the market without pretending its price changed."""
        listing = self._listing(tenant_id, listing_id)
        listing.updated_at = datetime.now(timezone.utc)
        return listing

    def verify_listing(self, tenant_id: str, listing_id: str, agent_id: str) -> Listing:
        """An in-person visit stamp, the answer Divar gives to bait listings."""
        listing = self._listing(tenant_id, listing_id)
        self._agent(tenant_id, agent_id)
        listing.verified_at = datetime.now(timezone.utc)
        listing.verified_by = agent_id
        listing.updated_at = listing.verified_at
        return listing

    def delete_listing(self, tenant_id: str, listing_id: str) -> None:
        self._listing(tenant_id, listing_id)
        del self.listings[listing_id]

    def stale_listings(self, tenant_id: str, days: int = 14, now: datetime | None = None) -> list[dict]:
        """فایلs nobody has touched for a while; an old فایل is usually sold or rented already."""
        self._tenant(tenant_id)
        if days <= 0:
            raise ValueError("days must be positive")
        now = now or datetime.now(timezone.utc)
        stale = []
        for listing in self.listings.values():
            if listing.tenant_id != tenant_id:
                continue
            touched = listing.updated_at or listing.created_at
            if touched is None:
                continue
            age_days = (now - touched).total_seconds() / 86400
            if age_days >= days:
                stale.append({"listing": listing, "age_days": round(age_days, 1)})
        return sorted(stale, key=lambda item: -item["age_days"])

    def dashboard(self, tenant_id: str, now: datetime | None = None, overdue_hours: int = 24,
                  cold_after_days: int = 14) -> dict:
        self._tenant(tenant_id)
        now = now or datetime.now(timezone.utc)
        leads = self._tenant_leads(tenant_id)
        at_risk = [lead for lead in leads if self._is_overdue(lead, now, overdue_hours)]
        cold = [lead for lead in leads if self._is_cold(lead, now, cold_after_days)]
        listings = [listing for listing in self.listings.values() if listing.tenant_id == tenant_id]
        stale = self.stale_listings(tenant_id, days=cold_after_days, now=now)
        return {
            "active_lead_count": sum(lead.state not in {"cold", "converted"} for lead in leads),
            "at_risk_leads": [self._lead_summary(lead) for lead in at_risk],
            "unassigned_leads": [self._lead_summary(lead) for lead in leads if lead.assigned_agent_id is None],
            "cold_leads": [self._lead_summary(lead) for lead in cold],
            "listing_count": len(listings),
            "stale_listing_count": len(stale),
            "unverified_listing_count": sum(listing.verified_at is None for listing in listings),
            "upcoming_viewings": len(self.reminders(tenant_id, now=now)),
            "saved_search_count": sum(search.tenant_id == tenant_id for search in self.saved_searches.values()),
            "pre_market_count": sum(
                listing.market_status == "pre_market" for listing in listings
            ),
            "open_offer_count": sum(
                offer.tenant_id == tenant_id and offer.status in {"open", "countered"}
                for offer in self.offers.values()
            ),
        }

    def mark_cold(self, tenant_id: str, lead_id: str) -> Lead:
        lead = self._lead(tenant_id, lead_id)
        lead.state = "cold"
        return lead

    def followups(self, tenant_id: str, agent_id: str | None = None, now: datetime | None = None,
                  overdue_hours: int = 24) -> list[dict]:
        """Every lead waiting on us, soonest deadline first.

        Only a lead whose last message is inbound is waiting; the age is measured from that message.
        """
        self._tenant(tenant_id)
        if agent_id is not None:
            self._agent(tenant_id, agent_id)
        now = now or datetime.now(timezone.utc)
        queue = []
        for lead in self._tenant_leads(tenant_id):
            if agent_id is not None and lead.assigned_agent_id != agent_id:
                continue
            if lead.state in {"cold", "converted"}:
                continue
            if not lead.messages or lead.messages[-1].direction != "inbound":
                continue
            waiting_hours = (now - lead.messages[-1].sent_at).total_seconds() / 3600
            if waiting_hours >= overdue_hours * 3:
                bucket = "critical"
            elif waiting_hours >= overdue_hours:
                bucket = "overdue"
            elif lead.assigned_agent_id is None:
                bucket = "unassigned"
            else:
                bucket = "waiting"
            matches = len(self.matching_listings(tenant_id, lead.id))
            owner = self.agents.get(lead.assigned_agent_id) if lead.assigned_agent_id else None
            queue.append({
                "lead": self._lead_summary(lead),
                "waiting_hours": round(waiting_hours, 1),
                "bucket": bucket,
                "match_count": matches,
                "owner_name": owner.name if owner else None,
                "score": self._followup_score(bucket, waiting_hours, matches),
            })
        return sorted(queue, key=lambda item: (-item["score"], -item["waiting_hours"]))

    @staticmethod
    def _followup_score(bucket: str, waiting_hours: float, match_count: int) -> float:
        # Being late dominates; an answerable lead with real فایلs matters more than one without.
        weight = {"critical": 30, "overdue": 20, "unassigned": 10, "waiting": 0}[bucket]
        return weight + min(waiting_hours, 72) * 0.5 + min(match_count, 5) * 2

    def matching_listings(self, tenant_id: str, lead_id: str) -> list[dict]:
        lead = self._lead(tenant_id, lead_id)
        if lead.intent.purpose not in {"buy", "rent"}:
            return []
        deal_type = "rent" if lead.intent.purpose == "rent" else "sale"
        matches = []
        for listing in self.listings.values():
            if listing.tenant_id != tenant_id or listing.deal_type != deal_type:
                continue
            # A pre-market file is invisible to a buyer until an advisor shares it with them.
            if listing.market_status == "pre_market" and not self._shared_with(listing.id, lead.id):
                continue
            # A known budget is a hard constraint: an unaffordable listing is not a match, however close it is.
            if deal_type == "sale":
                budget, amount = lead.intent.price, listing.price
                if budget and (amount is None or amount > budget):
                    continue
            elif not self._rent_fits(lead.intent.deposit, lead.intent.rent, listing):
                continue
            score = 0
            reasons = []
            if lead.intent.neighborhood and listing.neighborhood == lead.intent.neighborhood:
                score += 2
                reasons.append(f"same neighborhood: {listing.neighborhood}")
            if deal_type == "sale" and lead.intent.price and listing.price:
                # Closer to the ceiling is a better fit; a فایل at half the budget is rarely what was asked for.
                headroom = 1 - listing.price / lead.intent.price
                if headroom <= 0.2:
                    score += 1
                    reasons.append("price close to the stated budget")
            elif deal_type == "rent":
                if lead.intent.deposit and listing.deposit:
                    reasons.append("deposit within budget")
                if lead.intent.rent and listing.rent:
                    reasons.append("monthly rent within budget")
            if score:
                matches.append({"listing": listing, "score": score, "reasons": reasons})
        return sorted(matches, key=lambda match: -match["score"])

    @staticmethod
    def _rent_fits(deposit: int | None, rent: int | None, listing: Listing) -> bool:
        deposit_fits = not deposit or (listing.deposit is not None and listing.deposit <= deposit)
        rent_fits = not rent or (listing.rent is not None and listing.rent <= rent)
        return deposit_fits and rent_fits and bool(deposit or rent)

    @staticmethod
    def _lead_fits_listing(lead: Lead, listing: Listing) -> bool:
        """The reverse of matching: does this buyer's stated need fit this file at all?"""
        if lead.intent.purpose not in {"buy", "rent"}:
            return False
        deal_type = "rent" if lead.intent.purpose == "rent" else "sale"
        if listing.deal_type != deal_type:
            return False
        if deal_type == "sale":
            return not lead.intent.price or bool(listing.price and listing.price <= lead.intent.price)
        return HoshyarService._rent_fits(lead.intent.deposit, lead.intent.rent, listing)

    def _shared_with(self, listing_id: str, lead_id: str) -> bool:
        return any(
            share.listing_id == listing_id and share.lead_id == lead_id
            for share in self.pre_market_shares.values()
        )

    def pricing_alerts(self, tenant_id: str, under_market_ratio: float = 0.85) -> list[dict]:
        self._tenant(tenant_id)
        alerts = []
        listings = [listing for listing in self.listings.values() if listing.tenant_id == tenant_id]
        for listing in listings:
            peers = [
                other.price for other in listings
                if other.id != listing.id and other.neighborhood == listing.neighborhood
                and other.deal_type == listing.deal_type and other.price is not None
            ]
            if listing.price is not None and peers and listing.price < mean(peers) * under_market_ratio:
                alerts.append({"listing": listing, "market_average": int(mean(peers))})
        return alerts

    def set_baseline(self, tenant_id: str, response_hours: float, conversion_rate: float) -> None:
        self._tenant(tenant_id)
        self.baselines[tenant_id] = {"response_hours": response_hours, "conversion_rate": conversion_rate}

    def agent_performance(self, tenant_id: str, since: datetime | None = None,
                          until: datetime | None = None) -> list[dict]:
        """Per-advisor numbers for a period; a reply counts for the advisor who sent it."""
        self._tenant(tenant_id)
        if since and until and since > until:
            raise ValueError("since must be before until")
        reports = []
        tenant_leads = self._tenant_leads(tenant_id)
        for agent in self.agents.values():
            if agent.tenant_id != tenant_id:
                continue
            leads = [lead for lead in tenant_leads if lead.assigned_agent_id == agent.id]
            # Scan every lead, not just the ones assigned now: a reassigned lead still credits
            # the advisor who actually sent each reply.
            delays = [
                delay for lead in tenant_leads
                for delay in self._response_delays(lead, since=since, until=until, agent_id=agent.id)
            ]
            converted = sum(lead.state == "converted" for lead in leads)
            reports.append({
                "agent": agent,
                "lead_count": len(leads),
                "unanswered_count": sum(lead.state == "unanswered" for lead in leads),
                "conversion_rate": converted / len(leads) if leads else 0.0,
                "response_hours": mean(delays) if delays else None,
                "replies": len(delays),
            })
        return reports

    def performance_report(self, tenant_id: str, since: datetime | None = None,
                           until: datetime | None = None) -> dict:
        """A period report a manager can hand over: office totals plus one row per advisor."""
        self._tenant(tenant_id)
        rows = self.agent_performance(tenant_id, since=since, until=until)
        office_delays = [
            delay for lead in self._tenant_leads(tenant_id)
            for delay in self._response_delays(lead, since=since, until=until)
        ]
        return {
            "since": since,
            "until": until,
            "office": {
                "response_hours": mean(office_delays) if office_delays else None,
                "replies": len(office_delays),
            },
            "agents": rows,
        }

    def enroll_pilot(self, tenant_id: str) -> None:
        self._tenant(tenant_id)
        if tenant_id not in self.pilot_tenants and len(self.pilot_tenants) >= PILOT_LIMIT:
            raise ValueError(f"pilot is limited to {PILOT_LIMIT} offices")
        self.pilot_tenants.add(tenant_id)

    def mark_converted(self, tenant_id: str, lead_id: str) -> Lead:
        lead = self._lead(tenant_id, lead_id)
        lead.state = "converted"
        return lead

    def measurement_report(self, tenant_id: str) -> dict:
        self._tenant(tenant_id)
        leads = self._tenant_leads(tenant_id)
        delays = [delay for lead in leads for delay in self._response_delays(lead)]
        current = {
            "response_hours": mean(delays) if delays else None,
            "conversion_rate": (sum(lead.state == "converted" for lead in leads) / len(leads)) if leads else 0.0,
        }
        baseline = self.baselines.get(tenant_id)
        change = None
        if baseline and current["response_hours"] is not None:
            change = {
                "response_hours": current["response_hours"] - baseline["response_hours"],
                "conversion_rate": current["conversion_rate"] - baseline["conversion_rate"],
            }
        return {"baseline": baseline, "current": current, "change": change}

    def record_referral(self, tenant_id: str, referred_tenant_id: str) -> None:
        self._tenant(tenant_id)
        self._tenant(referred_tenant_id)
        if tenant_id == referred_tenant_id:
            raise ValueError("a tenant cannot refer itself")
        self.referrals[tenant_id].add(referred_tenant_id)

    def _tenant(self, tenant_id: str) -> Tenant:
        try:
            return self.tenants[tenant_id]
        except KeyError as error:
            raise ValueError("unknown tenant") from error

    def _agent(self, tenant_id: str, agent_id: str) -> Agent:
        try:
            agent = self.agents[agent_id]
        except KeyError as error:
            raise ValueError("unknown agent") from error
        if agent.tenant_id != tenant_id:
            raise ValueError("cross-tenant access denied")
        return agent

    def _listing(self, tenant_id: str, listing_id: str) -> Listing:
        try:
            listing = self.listings[listing_id]
        except KeyError as error:
            raise ValueError("unknown listing") from error
        if listing.tenant_id != tenant_id:
            raise ValueError("cross-tenant access denied")
        return listing

    def _lead(self, tenant_id: str, lead_id: str) -> Lead:
        try:
            lead = self.leads[lead_id]
        except KeyError as error:
            raise ValueError("unknown lead") from error
        if lead.tenant_id != tenant_id:
            raise ValueError("cross-tenant access denied")
        return lead

    def _search(self, tenant_id: str, search_id: str) -> SavedSearch:
        try:
            search = self.saved_searches[search_id]
        except KeyError as error:
            raise ValueError("unknown saved search") from error
        if search.tenant_id != tenant_id:
            raise ValueError("cross-tenant access denied")
        return search

    def _lead_by_contact(self, tenant_id: str, contact: str) -> Lead | None:
        return next((lead for lead in self._tenant_leads(tenant_id) if lead.contact == contact), None)

    def _tenant_leads(self, tenant_id: str) -> list[Lead]:
        return [lead for lead in self.leads.values() if lead.tenant_id == tenant_id]

    @staticmethod
    def _response_delays(lead: Lead, since: datetime | None = None, until: datetime | None = None,
                         agent_id: str | None = None) -> list[float]:
        """Hours between an inbound message and the reply that answered it.

        A reply is attributed to the advisor who sent it, so a lead reassigned mid-conversation
        credits each reply to the right person. `since`/`until` filter on the reply time.
        """
        delays: list[float] = []
        waiting_since: datetime | None = None
        for message in lead.messages:
            if message.direction == "inbound":
                waiting_since = waiting_since or message.sent_at
            elif waiting_since is not None:
                if agent_id is not None and message.agent_id != agent_id:
                    waiting_since = None
                    continue
                if since is not None and message.sent_at < since:
                    waiting_since = None
                    continue
                if until is not None and message.sent_at > until:
                    waiting_since = None
                    continue
                delays.append((message.sent_at - waiting_since).total_seconds() / 3600)
                waiting_since = None
        return delays

    @staticmethod
    def _is_cold(lead: Lead, now: datetime, cold_after_days: int) -> bool:
        """A lead nobody has heard from for weeks is cold; a converted one is never cold."""
        if lead.state in {"cold", "converted"} or not lead.messages:
            return False
        return lead.messages[-1].sent_at <= now - timedelta(days=cold_after_days)

    @staticmethod
    def _is_overdue(lead: Lead, now: datetime, overdue_hours: int) -> bool:
        if not lead.messages or lead.messages[-1].direction != "inbound":
            return False
        return lead.messages[-1].sent_at <= now - timedelta(hours=overdue_hours)

    @staticmethod
    def _lead_summary(lead: Lead) -> dict:
        return {
            "id": lead.id,
            "name": lead.name,
            "contact": lead.contact,
            "state": lead.state,
            "assigned_agent_id": lead.assigned_agent_id,
            "intent": lead.intent,
        }
