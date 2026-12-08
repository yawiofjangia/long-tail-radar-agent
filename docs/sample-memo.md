<!-- Sample output generated from recorded fixtures (offline scout).
     Not a live quote. Capture time is shown in the memo banner. -->

# Radar Memo — Suzy (`HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump`)

> **Recorded data** (captured 2026-12-08T01:58:13Z). Not a live quote.

**Name:** หมูชาซู  
**Symbol:** Suzy  
**Network:** solana  
**No LLM in the loop** — template over cited figures only.

## Verdict

- **Total score:** 72.28 / 100
- **Band:** survivor
- **Hard set-aside rules fired:** none
- **Sticky state:** WATCH (consecutive passes: 1)

## Peer context (today's megafilter cohort)

- top 14% of today's cohort by liquidity
- above median (78th percentile) of today's cohort by volume
- 7th percentile of today's cohort by holders

## Key figures

- **Best-pool liquidity (reserve_in_usd):** 44,569.93 USD
- **24h volume (USD):** 231,104.14 USD
- **Unique traders (h24):** 1,271
- **Buys (h24):** 2,339
- **Sells (h24):** 2,110
- **Holder count:** 1,141
- **Top-10 non-LP concentration (%):** 18.57%
- **LP share excluded from concentration (%):** 6.23%
- **Mint authority:** no
- **Freeze authority:** no
- **Honeypot flag:** unknown
- **CoinGecko/GeckoTerminal gt_score (not Radar's):** 66.34
- **Price change h24 (%):** 11.15%
- **Price change h1 (%):** -3.83%
- **Best pool created_at:** 2026-12-04T12:30:50Z
- **FDV (USD):** 364,142.13 USD

## Subscore breakdown

| Component | Score (0-10) | Weight | Reasons |
| --- | ---: | ---: | --- |
| liquidity | 4.89 | 20% | log-scaled reserve $44,570 |
| trade_reality | 8.50 | 20% | vol/reserve 5.19 within sane band; 1271 unique traders h24 (cohort p74); balanced flow buy_ratio=0.53 |
| holder_dispersion | 7.00 | 20% | top-10 non-LP 18.6% dispersed; 1141 holders |
| authority_safety | 8.00 | 20% | mint authority renounced/no; freeze authority renounced/no; honeypot flag unknown/not reported; CoinGecko gt_score=66.3 (secondary context) |
| momentum | 7.50 | 10% | moderate h24 change 11.1% |
| pool_maturity | 8.00 | 10% | pool age 85.5h (~3.6d) |

## Citation table

| Claim | Value | Endpoint | Params | as_of |
| --- | --- | --- | --- | --- |
| Radar total score | 72.28 | `radar://score` | `{"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump", "rubric": "v1"}` | 2026-12-08T01:58:13Z |
| Verdict band | survivor | `radar://score` | `{"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}` | 2026-12-08T01:58:13Z |
| Best-pool liquidity (reserve_in_usd) | 44,569.93 USD | `/onchain/pools/megafilter` | `{"derived": {"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}, "networks": "solana", "page": 1, "sort": "pool_created_at_desc"}` | 2026-12-08T01:58:13Z |
| 24h volume (USD) | 231,104.14 USD | `/onchain/pools/megafilter` | `{"derived": {"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}, "networks": "solana", "page": 1, "sort": "pool_created_at_desc"}` | 2026-12-08T01:58:13Z |
| Unique traders (h24) | 1,271 | `/onchain/pools/megafilter` | `{"derived": {"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}, "networks": "solana", "page": 1, "sort": "pool_created_at_desc"}` | 2026-12-08T01:58:13Z |
| Buys (h24) | 2,339 | `/onchain/pools/megafilter` | `{"derived": {"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}, "networks": "solana", "page": 1, "sort": "pool_created_at_desc"}` | 2026-12-08T01:58:13Z |
| Sells (h24) | 2,110 | `/onchain/pools/megafilter` | `{"derived": {"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}, "networks": "solana", "page": 1, "sort": "pool_created_at_desc"}` | 2026-12-08T01:58:13Z |
| Holder count | 1,141 | `/onchain/networks/solana/tokens/HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump/info` | `{"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}` | 2026-12-08T01:58:13Z |
| Top-10 non-LP concentration (%) | 18.57% | `/onchain/networks/solana/tokens/HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump/top_holders` | `{"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}` | 2026-12-08T01:58:13Z |
| LP share excluded from concentration (%) | 6.23% | `/onchain/networks/solana/tokens/HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump/top_holders` | `{"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}` | 2026-12-08T01:58:13Z |
| Mint authority | no | `/onchain/networks/solana/tokens/HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump/info` | `{"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump", "network": "solana"}` | 2026-12-08T01:58:23Z |
| Freeze authority | no | `/onchain/networks/solana/tokens/HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump/info` | `{"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump", "network": "solana"}` | 2026-12-08T01:58:23Z |
| Honeypot flag | unknown | `/onchain/networks/solana/tokens/HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump/info` | `{"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump", "network": "solana"}` | 2026-12-08T01:58:23Z |
| CoinGecko/GeckoTerminal gt_score (not Radar's) | 66.34 | `/onchain/networks/solana/tokens/HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump/info` | `{"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}` | 2026-12-08T01:58:13Z |
| Price change h24 (%) | 11.15% | `/onchain/pools/megafilter` | `{"derived": {"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}, "networks": "solana", "page": 1, "sort": "pool_created_at_desc"}` | 2026-12-08T01:58:13Z |
| Price change h1 (%) | -3.83% | `/onchain/pools/megafilter` | `{"derived": {"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}, "networks": "solana", "page": 1, "sort": "pool_created_at_desc"}` | 2026-12-08T01:58:13Z |
| Best pool created_at | 2026-12-04T12:30:50Z | `/onchain/pools/megafilter` | `{"derived": {"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}, "networks": "solana", "page": 1, "sort": "pool_created_at_desc"}` | 2026-12-08T01:58:13Z |
| FDV (USD) | 364,142.13 USD | `/onchain/pools/megafilter` | `{"derived": {"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}, "networks": "solana", "page": 1, "sort": "pool_created_at_desc"}` | 2026-12-08T01:58:13Z |
| Subscore: liquidity | 4.89 | `radar://score` | `{"component": "liquidity", "mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}` | 2026-12-08T01:58:13Z |
| Subscore: trade_reality | 8.50 | `radar://score` | `{"component": "trade_reality", "mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}` | 2026-12-08T01:58:13Z |
| Subscore: holder_dispersion | 7.00 | `radar://score` | `{"component": "holder_dispersion", "mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}` | 2026-12-08T01:58:13Z |
| Subscore: authority_safety | 8.00 | `radar://score` | `{"component": "authority_safety", "mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}` | 2026-12-08T01:58:13Z |
| Subscore: momentum | 7.50 | `radar://score` | `{"component": "momentum", "mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}` | 2026-12-08T01:58:13Z |
| Subscore: pool_maturity | 8.00 | `radar://score` | `{"component": "pool_maturity", "mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}` | 2026-12-08T01:58:13Z |
| Cohort percentile: liquidity | 86.00 | `radar://score/percentile` | `{"metric": "liquidity", "mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}` | 2026-12-08T01:58:13Z |
| Cohort percentile: volume | 78.00 | `radar://score/percentile` | `{"metric": "volume", "mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}` | 2026-12-08T01:58:13Z |
| Cohort percentile: holders | 7.10 | `radar://score/percentile` | `{"metric": "holders", "mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}` | 2026-12-08T01:58:13Z |
| Best pool name | Suzy / SOL | `/onchain/pools/megafilter` | `{"derived": {"mint": "HLXa8TgMpY2Q3FCHDRHuYteAgF12H2aeSeweSr72pump"}, "networks": "solana", "page": 1, "sort": "pool_created_at_desc"}` | 2026-12-08T01:58:13Z |

---
Data by [CoinGecko](https://www.coingecko.com).
