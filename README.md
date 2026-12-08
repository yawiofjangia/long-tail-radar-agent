# Radar Agent

**Solana long-tail scout where every number has a receipt** — deterministic scoring, cited due-diligence memos, and a Set-Aside board that publishes rejects with the exact rule that excluded them. **No LLM in the loop.**

**Live demo:** [static recorded demo on GitHub Pages](https://yawiofjangia.github.io/long-tail-radar-agent/demo/) (read-only; live scans need the local server below).

## 3-minute demo arc

1. Open the board → three lanes: **Survivors / Watch / Set-Asides**.  
2. Click a Set-Aside → see the **named hard rule** that refused it (negative space is the product).  
3. Open a Survivor/Watch memo → **score bars + citation table** (`endpoint`, `params`, `as_of` per figure).  
4. Connect Phantom (or paste a Solana address) → **pin** a token to a per-wallet watchlist.  
5. Hit **Run live scan** (or offline) → sticky state updates without oscillation.

## Quickstart

Python 3 standard library only — **zero pip installs**.

### Live (needs Analyst/Pro key)

```bash
export COINGECKO_API_KEY=your_key   # or place coingecko-api-key next to this repo / parent
python3 -m radar scout --once
python3 -m radar serve --port 8765
```

Open http://127.0.0.1:8765/

### Offline (no key — recorded fixtures)

```bash
python3 -m radar scout --once --offline
python3 -m radar serve --port 8765
```

UI shows **Recorded data (captured &lt;date&gt;)** vs **Live CoinGecko data**.

### Other commands

```bash
python3 -m radar record-fixtures          # capture live → fixtures/ (new-pool intake)
python3 -m radar export-static --out docs/demo   # offline scan → static Pages demo
python3 -m radar memo <MINT>
python3 -m radar scout --loop --interval 900
python3 -m radar scout --once --max-age-days 14   # default
python3 -m radar scout --once --all-ages          # disable age filter
python3 -m unittest discover -s tests -v
```

## Screenshots

![Board — Survivors / Watch / Set-Asides](docs/screenshots/board.png)

Board: three sticky lanes with Set-Aside rules inline.

![Memo — score bars and citation table](docs/screenshots/memo.png)

Memo: score bars plus citation table (`endpoint`, `params`, `as_of`).

![Rubric — hard rules and sticky state](docs/screenshots/rubric.png)

Rubric: published deterministic curves, hard set-asides, sticky promotion.

## Sample outputs (recorded)

Judges skimming the repo can read product output without running a scan:

- [`docs/sample-memo.md`](docs/sample-memo.md) — one Survivor memo from recorded fixtures  
- [`docs/sample-brief.md`](docs/sample-brief.md) — daily brief from the same offline run  

## Architecture

```
megafilter + trending_pools ──► age filter (default ≤14d) ──► dedupe by mint
        │
        ▼
 rank by reserve_in_usd (tie-break h24 vol) ──► enrich top N (info + top_holders)
        │
        ▼
 deterministic rubric ──► claims[] ──► memo.md/json
        │
        ▼
 sticky state NEW→WATCH→SURVIVOR ──► board UI
```

```mermaid
flowchart LR
  MF[CoinGecko megafilter] --> Scout
  TR[trending_pools] --> Scout
  Scout --> Age[max-age filter]
  Age --> Rank[rank by reserve]
  Rank --> Info[token info]
  Rank --> Holders[top holders]
  Info --> Score[rubric]
  Holders --> Score
  Score --> Claims[claims list]
  Claims --> Memo[memo template]
  Score --> State[sticky state JSON]
  State --> Board[Survivors / Watch / Set-Asides]
```

| Module | Role |
| --- | --- |
| `radar/client.py` | Pro API client, citation capture, 429 backoff |
| `radar/scout.py` | Intake, age filter, ranked enrich cap |
| `radar/score.py` | Pure rubric + hard set-aside rules (`RUBRIC_DOC`) |
| `radar/memo.py` | Claims-first Markdown/JSON (cannot emit uncited numbers by construction) |
| `radar/state.py` | Sticky machine, persisted JSON |
| `radar/agent.py` | Scan loop + daily brief |
| `radar/server.py` | Board UI, memos, wallet pins |
| `radar/fixtures.py` | Record / replay |

## Intake & enrichment

- **Discovery:** megafilter (`networks=solana`, prefer `sort=pool_created_at_desc` when accepted) **merged** with `trending_pools`, deduped by mint.  
- **New-pool focus:** `--max-age-days` (default **14**) filters on `pool_created_at` at intake; `--all-ages` disables.  
- **Enrichment ranking:** after dedupe, sort by `reserve_in_usd` descending, tie-break `h24` volume; enrich the top N (`--enrich-cap`, default 12). Skipped-for-budget count is logged.

## How Coingecko API is used

Base: `https://pro-api.coingecko.com/api/v3` · header `x-cg-pro-api-key`.

| Endpoint | What it drives |
| --- | --- |
| `GET /onchain/pools/megafilter?networks=solana` | Discovery; liquidity, volume, tx windows, price changes, pool age, FDV |
| `GET /onchain/networks/solana/trending_pools` | Merged into intake so fresh trending pools are included |
| `GET /onchain/networks/solana/tokens/{mint}/info` | Mint/freeze authority, honeypot, holders distribution, gt_score (secondary) |
| `GET /onchain/networks/solana/tokens/{mint}/top_holders` | LP-aware top-10 concentration |
| `GET /onchain/networks/solana/tokens/{mint}/pools` | Single-mint memo path (best pool) |
| Peer layer | Percentiles vs current intake cohort (liquidity / volume / holders / unique traders) |

Attribution: **Data by [CoinGecko](https://www.coingecko.com)** on every data page and footer.

## How Solana is used

- All onchain discovery scoped to **Solana** network paths.  
- **Phantom** via `window.solana` when present; fallback: paste a Solana address.  
- **Watchlist pins** persisted per wallet address (`data/watchlists.json`).  
- No trading, no Squads, no payments — wallet = identity for pins.

## Scoring rubric

Source of truth: `radar.score.RUBRIC_DOC` (kept in sync on the `/rubric` page).

Subscores **0–10**, weighted total **0–100**:

| Component | Weight | Curve |
| --- | ---: | --- |
| Liquidity depth | 20% | log10 reserve: $5k≈2, $25k≈4, $100k≈6, **$500k≈8**, $1M≈9, $5M+=10 |
| Trade reality | 20% | vol/reserve + buy/sell; **unique traders vs cohort percentile** (absolute fallback does not max at ~2.5k) |
| Holder dispersion | 20% | top-10 non-LP; **10/10 only if top-10 &lt; 10% AND holders &gt; 5k**; top-10 &lt; 20% alone ≈7 |
| Authority & safety | 20% | Mint/freeze/honeypot; `gt_score` secondary only |
| Momentum sanity | 10% | multi-window coherence; **\|h24\| &gt; 100% penalized progressively** |
| Pool maturity | 10% | Age of best pool; very new capped |

**Bands:** ≥70 Survivor-eligible · 50–69 Watch · &lt;50 Set-Aside (score).

**Hard set-aside rules** (any one → Set-Asides with named rule):

- `mint_authority_live`
- `freeze_authority_live`
- `honeypot_yes`
- `liquidity_below_5k`
- `top10_non_lp_over_60`
- `zero_unique_traders_h24`

**Sticky state:** `NEW → WATCH → SURVIVOR` requires **2 consecutive** survivor-eligible scans to promote. Demotion **only** on a hard set-aside rule (soft score dips do not oscillate).

## Criteria mapping

| Judging criterion | Where satisfied |
| --- | --- |
| Usefulness | Long-tail DD board + Set-Aside reasons a degen would open next week |
| Coingecko data at work | Megafilter + trending + info + holders drive score, memo, and citations |
| Execution | Stdlib-only; 2-command live / offline; unittest suite |
| Solana integration | Solana-scoped onchain data + Phantom/paste wallet pins |
| Design & demo | 3-lane board → cited memo → pin; dark terminal board UX |
| Track lens | Autonomous scout loop; every figure cited; sticky state |

## What was built from 1 Dec

Everything in this repository is new hackathon work. **Token Radar** (make.fun) contributed only the *idea* of peer-relative scoring + set-aside board UX — reimplemented here on CoinGecko Solana onchain APIs with citation-first memos. Not a Builder Kit `market-agent` reskin.

## Limits & honesty

- Missing API fields → memo says **“not reported by CoinGecko”** with the citation of the call that lacked them.  
- Offline mode uses **recorded fixtures** and banners the capture time — never presented as live.  
- `gt_score` is **CoinGecko/GeckoTerminal’s** score, clearly labeled, not Radar’s.  
- Never commit API keys (see `.gitignore`, `.env.example`).  
- Citation mint integrity: every memo citation whose endpoint/params name a mint must equal that memo’s mint.

## License

MIT — see `LICENSE`.
