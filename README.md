# Hoshyar (هوشیار)

**AI brokerage command center** for multi-platform real estate in Iran — unified conversation hub, Persian intent extraction, and lead tracking so no buyer waits unanswered in WhatsApp, Divar, or DMs.

> تگ‌لاین: هوشیار — هیچ مشتری‌ای در پیام‌های بی‌پاسخ گم نمی‌شود.

## Problem

Brokerages lose revenue in **unanswered messages**, not only in closed deals: leads from Divar, WhatsApp, Instagram, and referrals sit for hours while competitors respond first.

## Solution (wedge)

1. **Unified conversation inbox** across channels brokers already use  
2. **Persian conversational NLU** — budget, neighborhood, buy vs rent, urgency  
3. **Lead SLA tracking** — who is waiting, how long, which advisor must act now  
4. **File–buyer matching signals** for managers (not just post-hoc CRM records)

## Quickstart

Requires Python 3.10+ and nothing else — no third-party Python packages, no frontend build.

Use `python3` on systems where `python` is not on the PATH.

```sh
git clone https://github.com/massoudsh/hoshyar.git
cd hoshyar
cp .env.example .env          # then set HOSHYAR_BOOTSTRAP_KEY to a random value
python3 -c "import secrets; print(secrets.token_urlsafe(32))"   # generate one
set -a; . ./.env; set +a
python3 -m hoshyar.server     # http://127.0.0.1:8000
python3 -m unittest discover -s tests -v
```

Create an office with the bootstrap key, then sign in:

```sh
curl -s localhost:8000/v1/tenants -H "X-Bootstrap-Key: $HOSHYAR_BOOTSTRAP_KEY" \
  -H 'Content-Type: application/json' -d '{"name": "املاک آفتاب"}'
```

The response contains the office `id` and an `api_key`. Use the id and either the key (manager view) or a team member's name and password (advisor view) in the web UI.

## Product one-pager

Full narrative (Persian): [`outputs/hoshyar-one-pager.md`](outputs/hoshyar-one-pager.md)

## Run with Docker

Run these from the repository root — `docker compose` reads `docker-compose.yml` from the current directory.

```sh
export HOSHYAR_BOOTSTRAP_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
docker compose up --build
```

Or without Compose:

```sh
docker build -t hoshyar .
docker rm -f hoshyar 2>/dev/null || true   # drop a container left from an earlier run
docker run -d --name hoshyar -p 127.0.0.1:8000:8000 \
  -e HOSHYAR_BOOTSTRAP_KEY="$HOSHYAR_BOOTSTRAP_KEY" \
  -v hoshyar-data:/data hoshyar
```

Re-running `docker run --name hoshyar` fails while a container of that name exists: `Conflict. The container name "/hoshyar" is already in use`. The `docker rm -f` line clears it. It removes only the container, not the `hoshyar-data` volume, so offices and leads survive.

The image is `python:3.12-slim` with no third-party packages, runs as UID 10001, and keeps state in the `/data` volume (`HOSHYAR_DATABASE_PATH=/data/hoshyar.sqlite3`). It listens on `0.0.0.0:8000` inside the container; Compose publishes it on loopback only, so put a TLS-terminating proxy in front before exposing it. The container handles `SIGTERM` and shuts down cleanly, and its `HEALTHCHECK` calls `/health`.

CI builds the image on every push, starts it, and checks the health endpoint, the frontend, office creation, the persisted database file and the unprivileged user id.

### Demo data

Set `HOSHYAR_DEMO_DATA=1` on an empty database to load a fictional office (`املاک آفتاب`) with three months of activity: 56 files across 12 neighbourhoods (including three pre-market files, one stale file and one bait-priced file), about 190 inquiries from seven channels with replies of varied speed, saved searches, 16 viewings, nine offers, one closed deal and one still in progress, and four private client shortlists with feedback. Seeding uses a fixed random seed, so the numbers are stable, and it never runs on a database that already holds an office, so a restart does not duplicate or overwrite anything.

```sh
HOSHYAR_DEMO_DATA=1 docker compose up -d --build
docker compose logs hoshyar | head -5   # office id, manager key, member password
```

In demo mode the page opens the demo office directly — there is no sign-in step, and the credentials above are only needed for API calls. The open access is limited to the office the seeder created, recorded in the database; a database holding any other office returns 404 from `/v1/demo-session`, and turning `HOSHYAR_DEMO_DATA` off restores normal sign-in. Do not enable demo mode on a database with real office records.

To reset the demo, remove the volume (`docker compose down -v`) and start again. Outside Docker, `python3 -m hoshyar.demo --database hoshyar.sqlite3` seeds a local file and prints the same credentials. The data is entirely fictional; do not seed it into a database that holds real office records.

## Dashboard and analytics

The interface is organised into seven tabs, each showing data from the office's own records:

| Tab | What it shows |
|---|---|
| نمای کلی | KPI cards with a sparkline, daily inbound/reply chart, channel share donut, conversion funnel and response-speed distribution, plus the at-risk and cold lists |
| پیگیری‌ها | The follow-up playbook (owner, deadline, overdue flag), the reply queue and tomorrow's viewings |
| مکالمات | Lead list and the full conversation with matching, drafts, intake review, shortlists, viewings and the closing checklist |
| فایل‌ها | File form, Persian search, file table, review queue, pre-market sharing, offers and channel keys |
| بازار | Price trend chart, price-per-metre bar chart by neighbourhood, suspicious prices, stale files, saved searches and the budget/commission/rent-conversion calculators |
| مشاوران | Response-time bar chart per advisor and the performance table |
| گزارش | Pilot measurement and channel health chart |

All charts are drawn by [`frontend/charts.js`](frontend/charts.js) as plain SVG — no chart library, no external requests. The overview, funnel and channel charts read `GET /v1/tenants/{id}/analytics?days=7|30|90`, which aggregates leads, messages, files, viewings, offers and deals; a metric with nothing to measure returns `null` and is shown as «داده‌ای نیست» rather than zero. Suspicious-price detection compares price per square metre when an area is recorded, so a small flat is not mistaken for bait.

## Architecture

[`ARCHITECTURE.md`](ARCHITECTURE.md) documents the data flow, layer boundaries, consistency model and threat model.

## Current implementation

Application code lives in this repository:

- [`hoshyar/`](hoshyar/) — Python domain services, rule-based Persian intent extraction, SQLite persistence, and an HTTP API.
- [`frontend/`](frontend/) — a Persian RTL interface served by the Python server, using plain HTML, CSS, and JavaScript.
- [`Dockerfile`](Dockerfile) / [`docker-compose.yml`](docker-compose.yml) — a hardened image and a one-command local stack.
- [`tests/`](tests/) — standard-library `unittest` coverage for services, API authentication and tenant isolation, channel ingestion, and HTTP endpoints.

The prototype includes member sessions and role-aware views, lead assignment and follow-up queues, listing management, and explained lead–listing matches. Channel adapters normalize Telegram, WhatsApp, Divar, and Sheypoor payloads behind authenticated webhook endpoints; configuring providers and production deployment remains separate work.

The 2026 feature set adds ten tools benchmarked against Divar, Kilid, Zillow and Redfin ([`outputs/hoshyar-rivals-2026.md`](outputs/hoshyar-rivals-2026.md)):

1. **Rahn/rent converter** — turns a deposit + rent mix into a single figure and back, one sixth per 1ت free rent.
2. **Commission quote** — sale and rental office fees, split per side, in one call.
3. **Affordability engine** — cash, income and a bank profit rate become a monthly payment; for rentals it shows the gap and the rent the cash actually affords.
4. **Saved searches with instant alerts** — a standing buyer request; every new file that fits raises an alert with the buyer's name.
5. **Viewing scheduling and 24-hour reminders** — a booking is tied to a real lead and a real file, and appears on the follow-up desk.
6. **Response drafting** — a Persian reply built only from the extracted intent and real matches, editable before it is recorded.
7. **Neighbourhood price trend** — monthly average sale price reconstructed from each file's price history.
8. **Suspicious-price detection** — files far under their peers, or with a sale price below their own deposit.
9. **Freshness, in-person verification and a review queue** — "still available" refreshes the date; a verified stamp has an owner.
10. **Listing comparison and channel health** — 2–4 files side by side with price per meter, plus unanswered and conversion rates per source channel.

A second research pass ([`outputs/hoshyar-rivals-2026-round2.md`](outputs/hoshyar-rivals-2026-round2.md)) added five more:

11. **Pre-market shortlists** — a file is shown only to chosen buyers until it is released; it stays out of matching, saved-search alerts and offers from anyone it was not shared with.
12. **Persian natural-language file search** — "دوخوابه تا ۹ میلیارد در ونک" becomes filters, and the UI says what it understood.
13. **Advisor routing suggestions** — who should take a lead, ranked by open load, conversion, reply speed and neighbourhood history.
14. **Neighbourhood comparison** — inventory, price per meter, average rent, days on market and verification share side by side.
15. **Offer tracker** — bids with their gap to the asking amount; accepting one closes the other live offers.



### Run locally

Requires Python 3.10 or newer; no third-party Python packages or frontend build step are required. Set `HOSHYAR_BOOTSTRAP_KEY` to a private value in your environment before starting the server. It authorizes office creation and must not be committed or exposed in frontend code.

From the repository root:

```sh
python3 -m hoshyar.server
```

The server binds to `127.0.0.1:8000` and serves both the frontend and API. `GET /health` is an unauthenticated health check. SQLite data defaults to `hoshyar.sqlite3`; set `HOSHYAR_DATABASE_PATH` to override its location. The current prototype is not a production deployment.

### Configuration

All settings are environment variables; see [`.env.example`](.env.example).

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `HOSHYAR_BOOTSTRAP_KEY` | yes | — | Authorizes office creation |
| `HOSHYAR_DATABASE_PATH` | no | `hoshyar.sqlite3` | SQLite file |
| `HOSHYAR_HOST` / `HOSHYAR_PORT` | no | `127.0.0.1` / `8000` | Bind address |
| `HOSHYAR_LOG_LEVEL` | no | `info` | `debug`, `info`, `warning`, `error` |

### Run tests

```sh
python3 -m unittest discover -s tests -v
```

The suite covers the domain service, SQLite persistence, API authentication and tenant isolation, channel webhooks, HTTP endpoints and a golden-set regression check for Persian intent extraction.

The pre-market privacy contract has its own regression suite (issue #18); run it alone with:

```sh
python3 -m unittest tests.test_pre_market_privacy -v
```

It proves an unreleased file stays out of Persian search, matching, follow-up match counts, reply drafts, saved-search alerts and matches, offers, price trends and neighbourhood insights, that sharing exposes it only to the named buyer, and that release is manager-only, idempotent and irreversible.

## Security

- **Tenant isolation:** every domain read and write validates that the lead, agent or listing belongs to the authenticated tenant; cross-tenant access raises before any mutation.
- **Credentials at rest:** office API keys and session tokens are SHA-256 digests; member passwords are PBKDF2-SHA256 (200 000 rounds, per-user salt). Nothing is compared with `==`.
- **Roles:** an advisor sees only their assigned leads and cannot manage the team, listings or channel secrets; those actions require a manager session or the office key.
- **Pre-market files:** an unreleased file is excluded from buyer search, matching, saved-search alerts and matches, offers from unshared buyers, price trends and neighbourhood insights; a manager releases it, and a released file cannot be hidden again.
- **Channel webhooks:** each channel gets its own secret, hashed at rest, supplied in `X-Channel-Secret`; deliveries are deduplicated by provider message id.
- **Request handling:** 1 MB body cap, rejected `Transfer-Encoding` and malformed lengths, `nosniff` on responses, `no-store` on JSON.
- **Secrets hygiene:** `.env` is gitignored, [`.env.example`](.env.example) lists every variable with no real values, and `gitleaks` runs on every push and pull request.

Known gaps are listed in the threat model: no TLS termination, no rate limiting, no provider signature verification, passwords optional, sessions never expire, and SQLite is a single-process store.

## Quality gates

CI (`.github/workflows/ci.yml`) byte-compiles the package, runs the full test suite, syntax-checks the frontend, scans for committed secrets with gitleaks and publishes a CycloneDX SBOM. CodeQL runs on `main` and weekly; Dependabot watches pip and GitHub Actions.

## Persian intent evaluation

The rule-based extractor is scored against a checked-in golden set, [`outputs/evals/intent-golden.json`](outputs/evals/intent-golden.json), by `tests/test_intent_eval.py`. Purpose accuracy and per-field accuracy must stay above the thresholds in that file, so a change that regresses extraction fails CI instead of degrading silently. The set covers buy/rent/sell phrasing, Persian and Arabic digits, رهن and اجاره separation, neighborhoods and urgency.

This is a regression gate over hand-written cases, **not** evidence of accuracy on real office conversations.

## Suggested stack (future roadmap, not implemented)

| Layer | Proposed direction |
| --- | --- |
| Ingestion | Webhooks + queue (Redis/BullMQ or SQS); idempotent message IDs per channel |
| NLU | Fine-tuned small model or structured extraction via **JSON schema** + validator; eval set of real Farsi chat snippets |
| Routing | [Routapse](https://github.com/massoudsh/Routapse) for cheap triage vs heavy reasoning |
| Storage | Postgres + pgvector for lead/file similarity; audit log for compliance |
| Observability | OpenTelemetry traces on ingestion → intent → assignment |
| Frontend | Next.js App Router + RTL; real-time inbox (SSE or WebSocket) |

## Status

A runnable prototype is implemented in this repository; production hardening and validation with real offices remain future work. The proposed stack above is a roadmap, not a description of the current runtime. Track build-out via GitHub Issues on this repository.

## License

See [LICENSE](LICENSE).

## Brokerage workflows

- **Follow-up:** New inquiries appear in the follow-up playbook with a one-hour response deadline. Unassigned leads go to the manager queue. Recording a reply starts a 24-hour check-in; a subsequent inbound message replaces it with a new response task. Deadlines are elapsed time, not office hours, and no messages are sent automatically.
- **Private shortlist:** From a lead, choose up to 12 active listings and copy the seven-day link. Anyone with the link can see that shortlist and respond, so share it privately over HTTPS. The advisor can revoke it; Hoshyar stores only the token hash. Pre-market files are excluded.
- **Persian intake:** Review or correct the interpreted deal type, neighborhood and amounts before applying an ambiguous request to matching. Amounts are in toman; the clarification is shown to the advisor, not sent automatically.
- **Viewings:** Propose a time, then share a shortlist containing the listing so the client can confirm or request a new time. Advisors can record cancellation, completion or a no-show. Conflicts are checked against the lead and assigned advisor for the appointment duration (30 minutes by default).
- **Closing:** Accepting an offer opens a sale or rental checklist in the lead detail. Complete the steps before marking the deal closed, or mark it as fallen through. There is no SMS, document upload or e-signature integration.

Focused regression command: `python3 -m unittest tests.test_brokerage_workflows -v`.
