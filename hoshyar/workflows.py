from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import secrets

from .intent import intake_preview
from .models import Intent, new_id


LIVE_VIEWINGS = {"scheduled", "proposed", "confirmed", "rescheduled"}
FEEDBACK = {"interested", "not_interested", "viewing_requested"}
DEAL_STEPS = {
    "sale": (("terms", "تأیید مبلغ و شرایط فروش", 1), ("signing", "هماهنگی امضای قرارداد فروش", 3),
             ("handover", "ثبت تحویل ملک", 7)),
    "rent": (("terms", "تأیید ودیعه و اجاره ماهانه", 1), ("signing", "هماهنگی امضای اجاره‌نامه", 2),
             ("handover", "ثبت تحویل کلید", 3)),
}


def now_utc():
    return datetime.now(timezone.utc)


class BrokerageWorkflows:
    def followup_playbook(self, tenant_id, agent_id=None, now=None):
        now = now or now_utc()
        managers = sorted((agent for agent in self.agents.values()
                           if agent.tenant_id == tenant_id and agent.role == "manager"), key=lambda agent: agent.id)
        rows = []
        closed = {deal["lead_id"] for deal in self.deals.values()
                  if deal["tenant_id"] == tenant_id and deal["status"] == "open"}
        for lead in self._tenant_leads(tenant_id):
            if lead.state in {"cold", "converted"} or lead.id in closed or (agent_id and lead.assigned_agent_id != agent_id):
                continue
            latest = max(enumerate(lead.messages), key=lambda pair: (pair[1].sent_at, pair[0]), default=None)
            if latest is None:
                continue
            message = latest[1]
            # Anything older than the cold threshold belongs in the cold list, not the work queue.
            if now - message.sent_at > timedelta(days=14):
                continue
            reply = message.direction == "inbound"
            if not reply and (not any(item.direction == "inbound" for item in lead.messages)
                              or lead.completed_followup_id == message.id):
                continue
            due = message.sent_at + timedelta(hours=1 if reply else 24)
            owner = self.agents.get(lead.assigned_agent_id) or (managers[0] if managers else None)
            rows.append({"lead_id": lead.id, "message_id": message.id, "lead_name": lead.name or lead.contact,
                         "action": "respond" if reply else "check_in", "due_at": due,
                         "owner_id": owner.id if owner else None, "owner_name": owner.name if owner else None,
                         "overdue": now >= due, "escalated": now >= due or not lead.assigned_agent_id})
        return sorted(rows, key=lambda row: row["due_at"])

    def complete_check_in(self, tenant_id, lead_id, message_id):
        lead = self._lead(tenant_id, lead_id)
        if lead.completed_followup_id == message_id:
            return
        if not any(row["lead_id"] == lead_id and row["message_id"] == message_id and row["action"] == "check_in"
                   for row in self.followup_playbook(tenant_id)):
            raise ValueError("check-in is no longer current")
        lead.completed_followup_id = message_id

    def review_intake(self, tenant_id, lead_id):
        lead = self._lead(tenant_id, lead_id)
        latest = max((item for item in lead.messages if item.direction == "inbound"),
                     key=lambda item: item.sent_at, default=None)
        if latest is None:
            raise ValueError("no inbound message to review")
        # For equal timestamps use the most recently received message.
        latest = next(item for item in reversed(lead.messages)
                      if item.direction == "inbound" and item.sent_at == latest.sent_at)
        candidate, question = intake_preview(lead.intent, latest.body)
        if lead.reviewed_intake_id == latest.id:
            candidate, question = lead.intent, None
        return {"message_id": latest.id, "proposed": candidate, "question": question,
                "reviewed": lead.reviewed_intake_id == latest.id}

    def apply_intake(self, tenant_id, lead_id, message_id, values):
        lead = self._lead(tenant_id, lead_id)
        if self.review_intake(tenant_id, lead_id)["message_id"] != message_id:
            raise ValueError("a newer inquiry needs review")
        purpose = values.get("purpose")
        if purpose not in ("rent", "buy", "sell"):
            raise ValueError("choose a deal type")
        price, deposit, rent = (values.get(key) for key in ("price", "deposit", "rent"))
        if any(value is not None and (type(value) is not int or not 0 <= value <= 10**15)
               for value in (price, deposit, rent)):
            raise ValueError("amounts must be non-negative whole toman")
        if (purpose == "rent" and price is not None) or (purpose != "rent" and (deposit is not None or rent is not None)):
            raise ValueError("amounts must match the deal type")
        neighborhood = values.get("neighborhood")
        if neighborhood is not None and (not isinstance(neighborhood, str) or len(neighborhood) > 100):
            raise ValueError("invalid neighborhood")
        lead.intent = Intent(purpose=purpose, price=price, deposit=deposit, rent=rent,
                             neighborhood=neighborhood.strip() or None if neighborhood else None,
                             urgency=lead.intent.urgency, confidence=1.0)
        lead.reviewed_intake_id = message_id
        return lead.intent

    def create_client_shortlist(self, tenant_id, lead_id, listing_ids, now=None):
        self._lead(tenant_id, lead_id)
        if (not isinstance(listing_ids, list) or not 1 <= len(listing_ids) <= 12
                or not all(isinstance(item, str) for item in listing_ids)
                or len(set(listing_ids)) != len(listing_ids)):
            raise ValueError("choose 1 to 12 distinct listings")
        for listing_id in listing_ids:
            if self._listing(tenant_id, listing_id).market_status != "active":
                raise ValueError("only active listings can be shared with clients")
        token = secrets.token_urlsafe(32)
        row = {"id": new_id("shortlist"), "tenant_id": tenant_id, "lead_id": lead_id,
               "listing_ids": listing_ids, "feedback": {}, "revoked": False,
               "expires_at": ((now or now_utc()) + timedelta(days=7)).isoformat()}
        self.client_shortlists[sha256(token.encode()).hexdigest()] = row
        return row, token

    def revoke_client_shortlist(self, tenant_id, lead_id, shortlist_id):
        for row in self.client_shortlists.values():
            if (row["tenant_id"], row["lead_id"], row["id"]) == (tenant_id, lead_id, shortlist_id):
                row["revoked"] = True
                return
        raise ValueError("unknown shortlist")

    def client_shortlist(self, token, payload=None, now=None):
        now = now or now_utc()
        row = self.client_shortlists.get(sha256(token.encode()).hexdigest())
        if not row or row["revoked"] or datetime.fromisoformat(row["expires_at"]) <= now:
            return None
        listings = {listing.id: listing for listing in (self.listings.get(key) for key in row["listing_ids"])
                    if listing and listing.tenant_id == row["tenant_id"] and listing.market_status == "active"}
        viewings = {viewing.id: viewing for viewing in self.viewings.values()
                    if viewing.tenant_id == row["tenant_id"] and viewing.lead_id == row["lead_id"]
                    and viewing.listing_id in listings and viewing.starts_at > now
                    and viewing.status in LIVE_VIEWINGS}
        if payload is not None:
            action = payload.get("action")
            listing_id = payload.get("listing_id")
            viewing_id = payload.get("viewing_id")
            if isinstance(action, str) and action in FEEDBACK and isinstance(listing_id, str) and listing_id in listings:
                row["feedback"][listing_id] = action
            elif action in ("confirm", "request_reschedule") and isinstance(viewing_id, str) and viewing_id in viewings:
                viewing = viewings[viewing_id]
                if type(payload.get("revision")) is not int or viewing.revision != payload["revision"]:
                    raise ValueError("viewing time changed; reload the shortlist")
                if action == "confirm":
                    viewing.status = "confirmed"
                    viewing.requested_at = None
                else:
                    viewing.requested_at = now
            else:
                raise ValueError("invalid shortlist action")
        return {"expires_at": row["expires_at"], "listings": [
            {**{field: getattr(listing, field) for field in
                ("id", "title", "neighborhood", "deal_type", "bedrooms", "price", "deposit", "rent", "area")},
             "feedback": row["feedback"].get(listing.id)} for listing in listings.values()],
            "viewings": [{"id": viewing.id, "listing_id": viewing.listing_id, "starts_at": viewing.starts_at,
                          "status": viewing.status, "revision": viewing.revision,
                          "reschedule_requested": viewing.requested_at is not None} for viewing in viewings.values()]}

    def ensure_deal(self, offer, now=None):
        if offer.id in self.deals:
            return self.deals[offer.id]
        listing = self._listing(offer.tenant_id, offer.listing_id)
        now = now or now_utc()
        lead = self._lead(offer.tenant_id, offer.lead_id)
        manager = min((agent.id for agent in self.agents.values()
                       if agent.tenant_id == offer.tenant_id and agent.role == "manager"), default=None)
        deal = {"offer_id": offer.id, "lead_id": lead.id, "tenant_id": offer.tenant_id,
                "deal_type": listing.deal_type, "status": "open", "created_at": now.isoformat(),
                "finished_at": None, "steps": [
                    {"id": key, "label": label, "owner_id": offer.agent_id or lead.assigned_agent_id or manager,
                     "due_at": (now + timedelta(days=days)).isoformat(), "completed_at": None}
                    for key, label, days in DEAL_STEPS[listing.deal_type]]}
        self.deals[offer.id] = deal
        return deal

    def update_deal(self, tenant_id, offer_id, action, step_id=None, owner_id=None, due_at=None):
        offer = self._offer(tenant_id, offer_id)
        if offer.status != "accepted":
            raise ValueError("only an accepted offer has a closing checklist")
        deal = self.ensure_deal(offer)
        if deal["status"] != "open":
            if action == deal["status"]:
                return deal
            raise ValueError("deal already finished")
        now = now_utc().isoformat()
        if action in ("complete_step", "plan_step"):
            step = next((item for item in deal["steps"] if item["id"] == step_id), None)
            if step is None:
                raise ValueError("unknown checklist step")
            if action == "complete_step":
                step["completed_at"] = step["completed_at"] or now
            else:
                if step["completed_at"] or not owner_id or not due_at:
                    raise ValueError("an open step needs an owner and deadline")
                self._agent(tenant_id, owner_id)
                step.update(owner_id=owner_id, due_at=due_at.isoformat())
        elif action in ("closed", "fallen_through"):
            if action == "closed" and any(not item["completed_at"] for item in deal["steps"]):
                raise ValueError("complete the checklist before closing")
            deal.update(status=action, finished_at=now)
            if action == "closed":
                self._lead(tenant_id, offer.lead_id).state = "converted"
        else:
            raise ValueError("unknown deal action")
        return deal
