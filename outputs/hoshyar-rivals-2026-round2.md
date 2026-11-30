# Rival features, round 2 (Nov 2026)

Second pass over the same five reference groups — Divar, Sheypoor, Kilid, Zoomila, Mr. Estate
(Iran) and Zillow, Redfin, Realtor.com (international) — looking for what they shipped *after*
the first ten features were adopted. Each item below was checked against what Hoshyar already
had, so nothing repeats the first round.

| # | Feature in Hoshyar | Rival signal | Rival behaviour | Hoshyar's version |
|---|---|---|---|---|
| 1 | Pre-market shortlist | Zillow Preview (Sep–Nov 2026); the Iranian "فایل زیرمینی" practice | Sellers get early exposure to engaged buyers before a listing goes public; sellers choose the agent shortlist | A file can be created as pre-market, offered to named buyers with a reason, then released. Until release it is invisible to matching, saved searches and offers from unshared buyers |
| 2 | Persian natural-language file search | Zillow AI mode (Mar 2026); Kilid's specialised filters | Describe the home in a sentence and get matches | One sentence → budget, deal type, bedrooms, neighbourhood, area; the UI states what it understood |
| 3 | Advisor routing suggestion | Zillow listing-agent matching (Fall 2026) | Sellers get a shortlist of local agents with proven track records | Ranks advisors by open load, conversion, reply speed and neighbourhood history, with the reason shown |
| 4 | Neighbourhood comparison | Zillow Region insights (Fall 2026) | Compare areas on price, inventory and demand | Side-by-side neighbourhood rows: file count, price per meter, average rent, days on market, verification share |
| 5 | Offer and negotiation tracker | Divar's AI sales assistant with haggling (Oct 2025) | The assistant negotiates early price offers on the seller's behalf | Every offer is recorded with its gap to the asking amount; accepting one closes the others, and pre-market files only take offers from buyers they were shared with |

## Sources

- Zillow Preview on RealScout (12 Nov 2026): <https://www.zillow.com/news/zillow-preview-is-coming-to-realscout/>
- Zillow Preview live on Realtor.com (17 Sep 2026): <https://www.zillow.com/news/zillow-preview-listings-are-now-live-on-realtor-com-offering-the-same-early-access-on-the-two-most-visited-real-estate-platforms-in-the-country/>
- Zillow AI mode (25 Mar 2026): <https://www.zillow.com/news/zillow-debuts-ai-mode/>
- Zillow Fall 2026 launch — compare homes, listing-agent matching, monthly BuyAbility, region insights: <https://www.zillow.com/product-releases/fall-2026/>
- Divar AI sales assistant with automatic haggling (Oct 2025): <https://ictna.ir/id/204877/>
- Iranian pricing guidance for Divar and Sheypoor listings: <https://www.khabaronline.ir/news/1259985/>
- Iranian filing/CRM tools with strong filters and file categories: <https://virgool.io/samanefile/بررسی-بهترین-فایلینگ-های-املاک-مزایا-و-معایب-wedbn0n958nr>

## Deliberate non-goals

- **Automatic haggling inside the marketplace.** Divar can negotiate on a listing it owns; an
  office negotiating on an owner's file needs its advisor in the loop, so Hoshyar records offers
  and lets a person answer them.
- **Syndicating files to Divar/Sheypoor on the office's behalf.** That needs partner agreements
  and provider-specific rules; the channel webhooks only take messages in.
- **A public buyer-facing storefront.** Round 2 is still an office tool; preview access is
  granted by advisors, not self-served.
