from __future__ import annotations

from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from hashlib import pbkdf2_hmac, sha256
import hmac
import json
import secrets
from typing import Any
from urllib.parse import parse_qsl

from .channels import CHANNELS, ChannelPayloadError, normalize
from .service import HoshyarService
from .store import SqliteStore


class HoshyarApi:
    def __init__(self, store: SqliteStore, bootstrap_key: str) -> None:
        if not bootstrap_key:
            raise ValueError("bootstrap_key is required")
        self.store = store
        self.bootstrap_key = bootstrap_key

    def handle(self, method: str, path: str, headers: dict[str, str], body: bytes = b"") -> tuple[int, dict[str, Any]]:
        with self.store.transaction():
            return self._handle(method, path, headers, body)

    def _handle(self, method: str, path: str, headers: dict[str, str], body: bytes) -> tuple[int, dict[str, Any]]:
        try:
            payload = self._body(body)
            if method == "GET" and path == "/health":
                return 200, {"status": "ok"}
            if method == "POST" and path == "/v1/tenants":
                self._authorize_bootstrap(headers)
                service = self.store.load()
                tenant = service.create_tenant(self._required(payload, "name"))
                api_key = secrets.token_urlsafe(32)
                self.store.save(service)
                self.store.save_api_key(self._hash(api_key), tenant.id)
                return 201, {"tenant": self._json(tenant), "api_key": api_key}
            if method == "POST" and path == "/v1/sessions":
                service = self.store.load()
                agent = self._find_member(service, self._required(payload, "tenant"), self._required(payload, "name"))
                password = payload.get("password")
                if agent.password_hash is not None:
                    if not isinstance(password, str) or not self._verify_password(password, agent.password_hash):
                        raise PermissionError("wrong password")
                token = secrets.token_urlsafe(32)
                self.store.save_session(self._hash(token), agent.tenant_id, agent.id)
                return 201, {"token": token, "tenant_id": agent.tenant_id, "member": self._json(agent)}
            if method == "POST" and path.startswith("/v1/channels/"):
                return self._receive_channel(path, headers, payload)
            if method == "DELETE" and path == "/v1/sessions":
                token = headers.get("x-session-token", "")
                if token:
                    self.store.delete_session(self._hash(token))
                return 200, {"status": "signed out"}

            route = path.split("?", 1)[0]
            parts = route.strip("/").split("/")
            if len(parts) < 3 or parts[:2] != ["v1", "tenants"]:
                return 404, {"error": "not found"}
            tenant_id = parts[2]
            member_id = self._authorize_tenant(headers, tenant_id)
            service = self.store.load()
            service._tenant(tenant_id)
            member = service._agent(tenant_id, member_id) if member_id else None
            if member is not None and member.role != "manager":
                if parts[3:] in (["agents"], ["listings"], ["baselines"], ["referrals"]) or (
                    len(parts) == 5 and parts[3] in {"channels", "listings"}
                ):
                    raise PermissionError("manager role required")
                if len(parts) == 6 and parts[3] == "leads" and parts[5] == "assignment":
                    raise PermissionError("manager role required")
                if len(parts) == 6 and parts[3] == "listings" and parts[5] in {"market-status", "pre-market-share"}:
                    raise PermissionError("manager role required")

            if method == "GET" and parts[3:] == ["workspace"]:
                leads = service._tenant_leads(tenant_id)
                if member is not None and member.role != "manager":
                    leads = [lead for lead in leads if lead.assigned_agent_id == member.id]
                return 200, self._json({
                    "tenant": service._tenant(tenant_id),
                    "viewer": member,
                    "leads": leads,
                    "followups": service.followups(
                        tenant_id, None if member is None or member.role == "manager" else member.id
                    ),
                    "agents": [agent for agent in service.agents.values() if agent.tenant_id == tenant_id],
                    "listings": [listing for listing in service.listings.values() if listing.tenant_id == tenant_id],
                    "saved_searches": [search for search in service.saved_searches.values() if search.tenant_id == tenant_id],
                    "viewings": [viewing for viewing in service.viewings.values() if viewing.tenant_id == tenant_id],
                    "pre_market_shares": [
                        share for share in service.pre_market_shares.values() if share.tenant_id == tenant_id
                    ],
                    "offers": [offer for offer in service.offers.values() if offer.tenant_id == tenant_id],
                    "reminders": service.reminders(tenant_id),
                    "dashboard": service.dashboard(tenant_id),
                    "performance": service.agent_performance(tenant_id),
                    "measurement": service.measurement_report(tenant_id),
                })
            if method == "POST" and len(parts) == 6 and parts[3] == "leads" and parts[5] == "assignment":
                lead = service.assign_agent(tenant_id, parts[4], self._required(payload, "agent_id"))
                self.store.save(service)
                return 200, {"lead": self._json(lead)}
            if method == "POST" and parts[3:] == ["agents"]:
                password = payload.get("password")
                if password is not None and (not isinstance(password, str) or len(password) < 8):
                    raise ValueError("password must be at least 8 characters")
                agent = service.add_agent(
                    tenant_id, self._required(payload, "name"), payload.get("role", "agent"),
                    self._hash_password(password) if password else None,
                )
                self.store.save(service)
                return 201, {"agent": self._json(agent)}
            if method == "POST" and len(parts) == 6 and parts[3] == "agents" and parts[5] == "password":
                password = payload.get("password")
                if not isinstance(password, str) or len(password) < 8:
                    raise ValueError("password must be at least 8 characters")
                agent = service.set_password(tenant_id, parts[4], self._hash_password(password))
                self.store.save(service)
                return 200, {"agent": self._json(agent)}
            if method == "GET" and parts[3:] == ["followups"]:
                return 200, {"followups": self._json(service.followups(tenant_id))}
            if method == "POST" and len(parts) == 5 and parts[3] == "channels":
                channel = parts[4]
                if channel not in CHANNELS:
                    raise ValueError(f"channel must be one of {', '.join(CHANNELS)}")
                secret = secrets.token_urlsafe(32)
                self.store.save_channel_secret(tenant_id, channel, self._hash(secret))
                return 201, {"channel": channel, "secret": secret}
            if method == "GET" and parts[3:] == ["me"]:
                return 200, {"viewer": self._json(member)}
            if method == "POST" and parts[3:] == ["messages"]:
                lead = service.ingest_message(
                    tenant_id=tenant_id,
                    contact=self._required(payload, "contact"),
                    body=self._required(payload, "body"),
                    channel=self._required(payload, "channel"),
                    direction=payload.get("direction", "inbound"),
                    agent_id=payload.get("agent_id"),
                    name=payload.get("name"),
                )
                self.store.save(service)
                return 201, {"lead": self._json(lead)}
            if method == "POST" and len(parts) == 6 and parts[3] == "leads" and parts[5] == "cold":
                lead = service.mark_cold(tenant_id, parts[4])
                self.store.save(service)
                return 200, {"lead": self._json(lead)}
            if method == "GET" and parts[3:] == ["performance"]:
                query = self._query(path)
                return 200, self._json(service.performance_report(
                    tenant_id, since=self._moment(query.get("since")), until=self._moment(query.get("until")),
                ))
            if method == "GET" and parts[3:] == ["dashboard"]:
                return 200, self._json(service.dashboard(tenant_id))
            if method == "POST" and parts[3:] == ["listings"]:
                listing = service.add_listing(
                    tenant_id=tenant_id,
                    title=self._required(payload, "title"),
                    neighborhood=self._required(payload, "neighborhood"),
                    bedrooms=self._integer(payload, "bedrooms"),
                    deal_type=payload.get("deal_type", "sale"),
                    price=self._optional_integer(payload, "price"),
                    deposit=self._optional_integer(payload, "deposit"),
                    rent=self._optional_integer(payload, "rent"),
                    area=self._optional_number(payload, "area"),
                    market_status=payload.get("market_status", "active"),
                )
                alerts = service.new_listing_alerts(listing.id)
                self.store.save(service)
                return 201, {"listing": self._json(listing), "alerts": self._json(alerts)}
            if method == "POST" and len(parts) == 6 and parts[3] == "listings" and parts[5] == "touch":
                listing = service.touch_listing(tenant_id, parts[4])
                self.store.save(service)
                return 200, {"listing": self._json(listing)}
            if method == "POST" and len(parts) == 6 and parts[3] == "listings" and parts[5] == "verify":
                agent_id = self._required(payload, "agent_id") if "agent_id" in payload else member_id
                if not agent_id:
                    raise ValueError("agent_id is required for a manager key")
                listing = service.verify_listing(tenant_id, parts[4], agent_id)
                self.store.save(service)
                return 200, {"listing": self._json(listing)}
            if method == "GET" and parts[3:] == ["compare"]:
                ids = [item for item in self._query(path).get("ids", "").split(",") if item]
                return 200, {"listings": self._json(service.compare_listings(tenant_id, ids))}
            if method == "GET" and parts[3:] == ["market-trend"]:
                query = self._query(path)
                months = int(query.get("months", "6")) if query.get("months", "6").isdigit() else 0
                return 200, self._json(service.market_trend(
                    tenant_id, neighborhood=query.get("neighborhood") or None, months=months,
                ))
            if method == "GET" and parts[3:] == ["suspicious-listings"]:
                return 200, {"suspicious": self._json(service.suspicious_listings(tenant_id))}
            if method == "GET" and parts[3:] == ["source-health"]:
                return 200, self._json(service.source_health(tenant_id))
            if method == "GET" and parts[3:] == ["review-queue"]:
                query = self._query(path)
                days = int(query.get("days", "14")) if query.get("days", "14").isdigit() else 0
                return 200, {"queue": self._json(service.review_queue(tenant_id, days=days))}
            if method == "POST" and parts[3:] == ["budget"]:
                return 200, self._json(service.budget(
                    payload.get("deal_type", "sale"),
                    max_price=self._optional_integer(payload, "max_price"),
                    max_deposit=self._optional_integer(payload, "max_deposit"),
                    max_rent=self._optional_integer(payload, "max_rent"),
                    savings=self._optional_integer(payload, "savings") or 0,
                    monthly_income=self._optional_integer(payload, "monthly_income"),
                ))
            if method == "POST" and parts[3:] == ["commission"]:
                return 200, self._json(service.quote_commission(
                    payload.get("deal_type", "sale"),
                    price=self._optional_integer(payload, "price"),
                    deposit=self._optional_integer(payload, "deposit"),
                    rent=self._optional_integer(payload, "rent"),
                ))
            if method == "POST" and parts[3:] == ["convert-rahn"]:
                return 200, self._json(service.convert_rahn(
                    self._integer(payload, "deposit"), self._integer(payload, "rent"),
                    target_deposit=self._optional_integer(payload, "target_deposit"),
                    target_rent=self._optional_integer(payload, "target_rent"),
                ))
            if method == "GET" and parts[3:] == ["saved-searches"]:
                return 200, {"saved_searches": self._json([
                    search for search in service.saved_searches.values() if search.tenant_id == tenant_id
                ])}
            if method == "POST" and parts[3:] == ["saved-searches"]:
                search = service.add_saved_search(
                    tenant_id, self._required(payload, "name"), payload.get("deal_type", "sale"),
                    max_price=self._optional_integer(payload, "max_price"),
                    max_deposit=self._optional_integer(payload, "max_deposit"),
                    max_rent=self._optional_integer(payload, "max_rent"),
                    neighborhood=payload.get("neighborhood"), bedrooms=self._optional_integer(payload, "bedrooms"),
                    lead_id=payload.get("lead_id"),
                )
                self.store.save(service)
                return 201, {"saved_search": self._json(search)}
            if method == "GET" and len(parts) == 6 and parts[3] == "saved-searches" and parts[5] == "matches":
                return 200, {"matches": self._json(service.matches_for_search(tenant_id, parts[4]))}
            if method == "POST" and parts[3:] == ["viewings"]:
                viewing = service.schedule_viewing(
                    tenant_id, self._required(payload, "lead_id"), self._required(payload, "listing_id"),
                    self._moment(self._required(payload, "starts_at")),
                    agent_id=payload.get("agent_id", member_id), note=payload.get("note"),
                )
                self.store.save(service)
                return 201, {"viewing": self._json(viewing)}
            if method == "PATCH" and len(parts) == 5 and parts[3] == "viewings":
                viewing = service.update_viewing(tenant_id, parts[4], payload.get("status"))
                self.store.save(service)
                return 200, {"viewing": self._json(viewing)}
            if method == "GET" and len(parts) == 6 and parts[3] == "leads" and parts[5] == "draft":
                return 200, self._json(service.followup_draft(tenant_id, parts[4]))
            if method == "GET" and len(parts) == 6 and parts[3] == "leads" and parts[5] == "suggested-assignee":
                return 200, {"suggestions": self._json(service.suggest_assignee(tenant_id, parts[4]))}
            if method == "GET" and parts[3:] == ["listings", "search"]:
                query = self._query(path)
                if not query.get("q"):
                    raise ValueError("q is required")
                include_pre_market = query.get("include_pre_market", "").lower() in {"1", "true", "yes"}
                return 200, self._json(service.search_listings(
                    tenant_id, query["q"], include_pre_market=include_pre_market,
                ))
            if method == "POST" and len(parts) == 6 and parts[3] == "listings" and parts[5] == "market-status":
                listing = service.set_market_status(tenant_id, parts[4], self._required(payload, "status"))
                self.store.save(service)
                return 200, {"listing": self._json(listing)}
            if method == "GET" and len(parts) == 6 and parts[3] == "listings" and parts[5] == "pre-market-candidates":
                return 200, {"candidates": self._json(service.pre_market_candidates(tenant_id, parts[4]))}
            if method == "POST" and len(parts) == 6 and parts[3] == "listings" and parts[5] == "pre-market-share":
                lead_ids = payload.get("lead_ids")
                if not isinstance(lead_ids, list):
                    raise ValueError("lead_ids must be a list")
                shares = service.share_pre_market(tenant_id, parts[4], lead_ids, agent_id=member_id)
                self.store.save(service)
                return 201, {"shares": self._json(shares)}
            if method == "GET" and parts[3:] == ["neighborhood-insights"]:
                return 200, {"neighborhoods": self._json(service.neighborhood_insights(tenant_id))}
            if method == "POST" and parts[3:] == ["offers"]:
                result = service.record_offer(
                    tenant_id, self._required(payload, "listing_id"), self._required(payload, "lead_id"),
                    price=self._optional_integer(payload, "price"),
                    deposit=self._optional_integer(payload, "deposit"),
                    rent=self._optional_integer(payload, "rent"),
                    note=payload.get("note"), agent_id=payload.get("agent_id", member_id),
                )
                self.store.save(service)
                return 201, self._json(result)
            if method == "GET" and parts[3:] == ["offers"]:
                listing_id = self._query(path).get("listing_id")
                if listing_id:
                    return 200, self._json(service.offers_for_listing(tenant_id, listing_id))
                return 200, {"offers": self._json([
                    offer for offer in service.offers.values() if offer.tenant_id == tenant_id
                ])}
            if method == "PATCH" and len(parts) == 5 and parts[3] == "offers":
                offer = service.update_offer(tenant_id, parts[4], self._required(payload, "status"))
                self.store.save(service)
                return 200, {"offer": self._json(offer)}
            if len(parts) == 5 and parts[3] == "listings":
                if method == "PATCH":
                    listing = service.update_listing(tenant_id, parts[4], **self._listing_changes(payload))
                    self.store.save(service)
                    return 200, {"listing": self._json(listing)}
                if method == "DELETE":
                    service.delete_listing(tenant_id, parts[4])
                    self.store.save(service)
                    return 200, {"status": "deleted"}
            if method == "GET" and parts[3:] == ["stale-listings"]:
                return 200, {"stale": self._json(service.stale_listings(tenant_id))}
            if method == "GET" and len(parts) == 6 and parts[3] == "leads" and parts[5] == "matches":
                return 200, {"matches": self._json(service.matching_listings(tenant_id, parts[4]))}
            return 404, {"error": "not found"}
        except PermissionError as error:
            return 401, {"error": str(error)}
        except ChannelPayloadError as error:
            return 422, {"error": str(error)}
        except ValueError as error:
            return 400, {"error": str(error)}

    def _receive_channel(self, path: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        """Accept a channel webhook: /v1/channels/{tenant_id}/{channel}, authenticated by that channel's secret."""
        parts = path.strip("/").split("/")
        if len(parts) != 4:
            return 404, {"error": "not found"}
        _, _, tenant_id, channel = parts
        expected = self.store.channel_secret_hash(tenant_id, channel)
        supplied = headers.get("x-channel-secret", "")
        if expected is None or not supplied or not hmac.compare_digest(self._hash(supplied), expected):
            raise PermissionError("invalid channel secret")
        message = normalize(channel, payload)
        if message["external_id"]:
            existing = self.store.delivered_lead(tenant_id, channel, message["external_id"])
            if existing:
                return 200, {"lead_id": existing, "duplicate": True}
        service = self.store.load()
        lead = service.ingest_message(
            tenant_id=tenant_id, contact=message["contact"], body=message["body"], channel=channel,
            sent_at=message["sent_at"], name=message["name"],
        )
        self.store.save(service)
        if message["external_id"]:
            self.store.record_delivery(tenant_id, channel, message["external_id"], lead.id)
        return 201, {"lead_id": lead.id, "duplicate": False}

    @staticmethod
    def _find_member(service: HoshyarService, tenant_id: str, name: str) -> Any:
        service._tenant(tenant_id)
        wanted = " ".join(name.split())
        if not wanted:
            raise ValueError("name is required")
        matches = [
            agent for agent in service.agents.values()
            if agent.tenant_id == tenant_id and " ".join(agent.name.split()) == wanted
        ]
        if not matches:
            raise PermissionError("no team member with that name")
        if len(matches) > 1:
            raise ValueError("more than one team member has that name")
        return matches[0]

    def _authorize_bootstrap(self, headers: dict[str, str]) -> None:
        supplied = headers.get("x-bootstrap-key", "")
        if not hmac.compare_digest(supplied, self.bootstrap_key):
            raise PermissionError("invalid bootstrap key")

    def _authorize_tenant(self, headers: dict[str, str], tenant_id: str) -> str | None:
        """Return the member id behind a session token, or None for the office-wide key."""
        token = headers.get("x-session-token", "")
        if token:
            owner = self.store.session_owner(self._hash(token))
            if owner is None or owner[0] != tenant_id:
                raise PermissionError("invalid session")
            return owner[1]
        api_key = headers.get("x-api-key", "")
        if not api_key or self.store.tenant_for_api_key(self._hash(api_key)) != tenant_id:
            raise PermissionError("invalid API key")
        return None

    @staticmethod
    def _query(path: str) -> dict[str, str]:
        raw = path.split("?", 1)[1] if "?" in path else ""
        return {key: value for key, value in parse_qsl(raw, keep_blank_values=False)}

    @staticmethod
    def _moment(value: str | None) -> datetime | None:
        if not value:
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as error:
            raise ValueError("since and until must be ISO 8601 dates") from error
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)

    @staticmethod
    def _body(body: bytes) -> dict[str, Any]:
        if not body:
            return {}
        parsed = json.loads(body)
        if not isinstance(parsed, dict):
            raise ValueError("JSON body must be an object")
        return parsed

    @staticmethod
    def _required(payload: dict[str, Any], name: str) -> str:
        value = payload.get(name)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} is required")
        return value.strip()

    @staticmethod
    def _integer(payload: dict[str, Any], name: str) -> int:
        value = payload.get(name)
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{name} must be an integer")
        return value

    @classmethod
    def _listing_changes(cls, payload: dict[str, Any]) -> dict[str, Any]:
        """Only the keys the caller sent, so a PATCH never blanks an untouched field."""
        changes: dict[str, Any] = {}
        for name in ("title", "neighborhood", "deal_type"):
            if name in payload:
                changes[name] = cls._required(payload, name)
        if "bedrooms" in payload:
            changes["bedrooms"] = cls._integer(payload, "bedrooms")
        if "area" in payload:
            changes["area"] = cls._optional_number(payload, "area")
        for name in ("price", "deposit", "rent"):
            if name in payload:
                changes[name] = cls._optional_integer(payload, name)
        if not changes:
            raise ValueError("no listing fields to update")
        return changes

    @staticmethod
    def _optional_integer(payload: dict[str, Any], name: str) -> int | None:
        value = payload.get(name)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{name} must be an integer")
        return value

    @staticmethod
    def _optional_number(payload: dict[str, Any], name: str) -> float | None:
        value = payload.get(name)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} must be a number")
        return value

    @staticmethod
    def _hash(value: str) -> str:
        return sha256(value.encode()).hexdigest()

    @staticmethod
    def _hash_password(password: str) -> str:
        salt = secrets.token_bytes(16)
        digest = pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
        return f"pbkdf2_sha256$200000${salt.hex()}${digest.hex()}"

    @staticmethod
    def _verify_password(password: str, stored: str) -> bool:
        try:
            algorithm, rounds, salt, digest = stored.split("$")
            if algorithm != "pbkdf2_sha256":
                return False
            candidate = pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
        except (ValueError, TypeError):
            return False
        return hmac.compare_digest(candidate.hex(), digest)

    @classmethod
    def _json(cls, value: Any) -> Any:
        if is_dataclass(value):
            return cls._json(asdict(value))
        if isinstance(value, dict):
            return {key: cls._json(item) for key, item in value.items() if key != "password_hash"}
        if isinstance(value, list):
            return [cls._json(item) for item in value]
        if isinstance(value, datetime):
            return value.isoformat()
        return value
