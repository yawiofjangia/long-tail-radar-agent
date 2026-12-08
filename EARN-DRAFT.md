# Superteam Earn — draft submission answers (AI Agents track)

Owner submits on the listing page. Do not paste secrets.

1. **Public GitHub repository**  
   `https://github.com/yawiofjangia/long-tail-radar-agent`

2. **Demo video (≤3 min, public link)**  
   `https://youtu.be/<PLACEHOLDER>` *(record from VIDEO-SCRIPT.md: Board → Set-Aside rule → Memo citation table → wallet pin)*

   **Live demo (static recorded):** `https://yawiofjangia.github.io/long-tail-radar-agent/demo/`  
   (GitHub Pages from `/docs`; live scans need the local server.)

3. **Project name and one-line pitch**  
   Radar Agent — a Solana long-tail scout where every number has a receipt: deterministic scoring, cited due-diligence memos, and a Set-Aside board that publishes rejects with the exact rule that excluded them.

4. **What role does Coingecko API play in your project?**  
   CoinGecko Pro onchain data is the product substrate. Megafilter discovers Solana pools; token info supplies mint/freeze/honeypot and holder distribution; top holders drive LP-aware concentration. Every memo figure is a citation object `{claim, value, endpoint, params, as_of}` from those calls. Peer percentiles are computed against the live megafilter cohort. Offline mode replays recorded fixtures with an honesty banner. `gt_score` is shown only as CoinGecko/GeckoTerminal’s secondary context, never as Radar’s score.

5. **How does your project use Solana?**  
   All discovery is scoped to the Solana network (`networks=solana` / `/onchain/networks/solana/...`). The board connects Phantom (`window.solana`) or accepts a pasted Solana address; pins persist per wallet address in a local JSON store. No trading, no Squads — wallet = connect + personal watchlist.

6. **Team members' X handles**  
   @Jiangyongze

7. **Any feedback on building with Coingecko API?** *(optional)*  
   Analyst onchain endpoints (megafilter, token info, top holders) are exactly what a grounded scout needs. Documented field shapes for `mint_authority` / `is_honeypot` enums and a stable “captured_at” on responses would make citation-first agents even smoother. Pro base + `x-cg-pro-api-key` worked cleanly; 429 backoff was enough at light scan cadence.
