# Radar Agent — demo video script (≤3:00)

Shootable cut. English narration. Never show an API key — `.env.example` only.

**Target length:** ~2:55  
**Capture:** 1440×900 or 1920×1080 browser window · dark terminal board · bookmarks bar hidden

---

## Pre-record checklist

- [ ] Fresh offline fixtures recorded (`python3 -m radar record-fixtures` if stale), then:
  ```bash
  python3 -m radar scout --once --offline
  python3 -m radar serve --port 8765
  ```
- [ ] Browser open at `http://127.0.0.1:8765/` — zoom 100–110%, bookmarks/extensions hidden
- [ ] Optional: static Pages tab ready as B-roll (`docs/demo/index.html` or live Pages URL)
- [ ] One Survivor/Watch mint and one Set-Aside with a named hard rule known on the board
- [ ] Phantom installed **or** a disposable Solana address ready to paste (no seed phrase on screen)
- [ ] Desktop clear of terminals that print `COINGECKO_API_KEY` / key files

**Fallback rule:** if a live scan is slow or rate-limited, cut to **Run offline scan** (or a pre-captured offline board). Never wait awkwardly; never open `.env` with a real key.

---

## Script

### 0:00 – 0:25 · Problem

**On screen:** Repo README hero line, or cold-open on empty/busy degen board chaos (optional 2s), then cut to Radar board loading with **Recorded data** banner.

**Narration:**  
“Solana long-tail moves fast — most scouts give you vibes. Radar Agent is a scout where every number has a receipt: deterministic scores, cited due-diligence memos, and a Set-Aside board that publishes rejects with the exact rule that excluded them. No LLM in the loop.”

---

### 0:25 – 0:50 · Board · three lanes

**On screen:** Full board. Hover Survivors → Watch → Set-Asides. Point at lane counts in the stats row.

**Actions:** Slow pan across the three columns; click into the Set-Asides column without opening a memo yet.

**Narration:**  
“The board is three lanes: Survivors, Watch, and Set-Asides. Sticky state means a token only promotes after consecutive passes — soft score dips don’t oscillate the board.”

---

### 0:50 – 1:20 · Set-Aside rule close-up

**On screen:** Open a Set-Aside card. Zoom/focus the red `excluded: <rule_name>` line (e.g. `liquidity_below_5k` or `mint_authority_live`).

**Actions:** Click the Set-Aside symbol → memo (or stay on card if rule is inline and readable). Hold 3–4 seconds on the named rule.

**Narration:**  
“Negative space is the product. Set-Asides aren’t hidden — each refusal publishes the hard rule that fired, so you can see why Radar walked away.”

---

### 1:20 – 2:05 · Survivor memo · bars · citation · one receipt

**On screen:** Open a Survivor (or strong Watch) memo.

**Actions:**
1. Show total score + band.
2. Scroll score bars — values sit inside the bar track.
3. Focus **Citation table**: Claim / Value / Endpoint / Params / as_of.
4. Pick one row (e.g. liquidity or mint authority). Read endpoint aloud; if Params include a mint, show it matches the memo mint.
5. Optional: open the endpoint path text clearly (no network tab required).

**Narration:**  
“Every figure is a citation object — endpoint, params, and as-of timestamp. Follow any receipt back to the CoinGecko onchain call that produced it. gt_score, if you see it, is CoinGecko’s context — not Radar’s score.”

---

### 2:05 – 2:30 · Wallet pin

**On screen:** Board or memo with wallet box.

**Actions:** Click **Connect Phantom** *or* paste address → **Use address** → **Pin** on a Survivor/Watch → open **Watchlist** to show the pin.

**Fallback:** If Phantom is unavailable, paste-only path; if pin UI fails, narrate over watchlist explainer and cut to rubric.

**Narration:**  
“Wallet is identity, not trading. Connect Phantom or paste a Solana address and pin tokens to a per-wallet watchlist stored locally.”

---

### 2:30 – 2:50 · Rubric + sticky state

**On screen:** `/rubric` page — hard rules list + sticky blurb.

**Actions:** Scroll hard set-aside rules; highlight “2 consecutive passes” / demotion-only-on-hard-rule sentence.

**Narration:**  
“The rubric is published and deterministic — liquidity, trade reality, holders, authority, momentum, maturity — with named hard set-asides. Promotion is sticky; demotion only on a hard rule.”

---

### 2:50 – 2:55 · Quickstart + close

**On screen:** Terminal (no secrets) running:

```bash
python3 -m radar scout --once --offline
python3 -m radar serve --port 8765
```

Then cut to board with **Recorded data** banner, or the GitHub Pages static demo.

**Narration:**  
“Stdlib only — two commands for an offline demo, or live with a CoinGecko key in the environment. Radar Agent: long-tail Solana scouting with receipts. Data by CoinGecko.”

**End card (2–3s):**  
Repo `github.com/yawiofjangia/long-tail-radar-agent` · static demo `/demo/` on GitHub Pages · “Data by CoinGecko”

---

## B-roll / cutaways (optional)

| Shot | Use when |
| --- | --- |
| Offline scan button → reload | Live scan too slow |
| Citation table horizontal scroll | Params/mint strings are long |
| `docs/screenshots/*.png` | Need stills under time pressure |
| Static Pages demo | Show judges a zero-setup link |

## Do not show

- Real `COINGECKO_API_KEY` values, `.env` with secrets, or `coingecko-api-key` file contents  
- Seed phrases / private keys  
- Unrelated wallet balances or phishing-looking popups  
