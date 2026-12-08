"""Radar board UI — stdlib http.server only."""

from __future__ import annotations

import json
import re
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, unquote, urlparse

from .state import CandidateState


ROOT = Path(__file__).resolve().parent.parent
MEMOS = ROOT / "data" / "memos"
WATCHLISTS = ROOT / "data" / "watchlists.json"
LAST_SCAN = ROOT / "data" / "last_scan.json"

_scan_lock = threading.Lock()
_scan_status: Dict[str, Any] = {"running": False, "last_error": None, "last_summary": None}


def _load_watchlists() -> Dict[str, List[str]]:
    if WATCHLISTS.is_file():
        try:
            data = json.loads(WATCHLISTS.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {k: list(v) for k, v in data.items() if isinstance(v, list)}
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def _save_watchlists(data: Dict[str, List[str]]) -> None:
    WATCHLISTS.parent.mkdir(parents=True, exist_ok=True)
    WATCHLISTS.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _last_scan() -> Dict[str, Any]:
    if LAST_SCAN.is_file():
        try:
            return json.loads(LAST_SCAN.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def _mode_banner(scan: Dict[str, Any], *, force_recorded: bool = False) -> str:
    mode = scan.get("mode") or "unknown"
    cap = scan.get("captured_at") or scan.get("as_of") or "unknown date"
    if force_recorded or mode == "offline":
        return f'<div class="banner offline">Recorded data (captured {cap})</div>'
    if mode == "live":
        return '<div class="banner live">Live CoinGecko data</div>'
    return '<div class="banner">No scan yet — run a live or offline scout</div>'


def _static_note() -> str:
    return (
        '<div class="static-note">'
        "Static recorded demo — run locally for live scans"
        "<code>python3 -m radar scout --once --offline\n"
        "python3 -m radar serve --port 8765</code>"
        "</div>"
    )


def _nav_links(static: bool, depth: int = 0) -> Dict[str, str]:
    if not static:
        return {"board": "/", "watchlist": "/watchlist", "rubric": "/rubric"}
    prefix = "../" * depth
    return {
        "board": f"{prefix}index.html",
        "watchlist": f"{prefix}watchlist.html",
        "rubric": f"{prefix}rubric.html",
    }


def _memo_href(mint: str, *, static: bool, depth: int = 0) -> str:
    if not static:
        return f"/memo/{mint}"
    if depth == 0:
        return f"memo/{mint}.html"
    return f"{mint}.html"


CSS = """
:root {
  --bg: #0b0f14;
  --panel: #121821;
  --panel2: #182131;
  --border: #243044;
  --text: #d7e0ea;
  --muted: #8b9bb0;
  --accent: #3dd6c6;
  --warn: #e6b84d;
  --danger: #e06c75;
  --ok: #7fd99a;
  --mono: "IBM Plex Mono", "JetBrains Mono", "SF Mono", ui-monospace, Menlo, Consolas, monospace;
  --sans: "IBM Plex Sans", "Segoe UI", system-ui, sans-serif;
}
* { box-sizing: border-box; }
html, body {
  margin: 0; padding: 0;
  background: var(--bg); color: var(--text);
  font-family: var(--sans); font-size: 14px;
  min-height: 100%;
}
body {
  background-image:
    radial-gradient(ellipse at top, #152033 0%, transparent 55%),
    linear-gradient(180deg, #0b0f14 0%, #0a1018 100%);
}
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
header {
  display: flex; flex-wrap: wrap; align-items: center; gap: 12px 20px;
  padding: 16px 20px; border-bottom: 1px solid var(--border);
  background: rgba(12,16,22,0.9); position: sticky; top: 0; z-index: 10;
}
.brand {
  font-family: var(--mono); font-weight: 700; letter-spacing: 0.04em;
  font-size: 18px; color: var(--accent);
}
.brand span { color: var(--muted); font-weight: 400; }
nav a {
  color: var(--muted); margin-right: 14px; font-family: var(--mono); font-size: 12px;
  text-transform: uppercase; letter-spacing: 0.06em;
}
nav a:hover, nav a.active { color: var(--text); }
.wallet-box {
  margin-left: auto; display: flex; gap: 8px; align-items: center; flex-wrap: wrap;
}
input[type=text] {
  background: var(--panel); border: 1px solid var(--border); color: var(--text);
  padding: 6px 10px; border-radius: 4px; font-family: var(--mono); font-size: 12px;
  min-width: 220px;
}
button, .btn {
  background: var(--panel2); border: 1px solid var(--border); color: var(--text);
  padding: 6px 12px; border-radius: 4px; font-family: var(--mono); font-size: 12px;
  cursor: pointer;
}
button.primary { border-color: var(--accent); color: var(--accent); }
button:hover, .btn:hover { background: #1e2a3d; }
main { padding: 20px; max-width: 1400px; margin: 0 auto; }
.banner {
  font-family: var(--mono); font-size: 12px; padding: 8px 12px;
  border: 1px solid var(--border); border-radius: 4px; margin-bottom: 16px;
}
.banner.live { border-color: #2a6b5a; color: var(--ok); background: #0f1f1a; }
.banner.offline { border-color: #6b5a2a; color: var(--warn); background: #1f1a0f; }
.stats {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 10px; margin-bottom: 18px;
}
.stat {
  background: var(--panel); border: 1px solid var(--border); padding: 12px;
  border-radius: 4px;
}
.stat .k { color: var(--muted); font-family: var(--mono); font-size: 11px; text-transform: uppercase; }
.stat .v { font-family: var(--mono); font-size: 22px; margin-top: 4px; }
.board {
  display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px;
}
@media (max-width: 960px) { .board { grid-template-columns: 1fr; } }
.lane {
  background: var(--panel); border: 1px solid var(--border); border-radius: 4px;
  min-height: 280px; display: flex; flex-direction: column;
}
.lane h2 {
  margin: 0; padding: 10px 12px; font-family: var(--mono); font-size: 13px;
  letter-spacing: 0.08em; text-transform: uppercase; border-bottom: 1px solid var(--border);
}
.lane.survivors h2 { color: var(--ok); }
.lane.watch h2 { color: var(--warn); }
.lane.set_asides h2 { color: var(--danger); }
.lane .hint {
  padding: 6px 12px; color: var(--muted); font-size: 11px; border-bottom: 1px solid var(--border);
}
.card {
  padding: 10px 12px; border-bottom: 1px solid var(--border);
}
.card:hover { background: var(--panel2); }
.card .sym { font-family: var(--mono); font-weight: 600; }
.card .mint { color: var(--muted); font-family: var(--mono); font-size: 11px; word-break: break-all; }
.card .meta { margin-top: 4px; font-family: var(--mono); font-size: 12px; color: var(--muted); }
.card .rule { color: var(--danger); font-size: 11px; margin-top: 4px; font-family: var(--mono); }
.card .age { color: var(--accent); font-family: var(--mono); font-size: 11px; margin-top: 2px; }
.score { color: var(--accent); }
.score.band-survivor { color: var(--ok); }
.score.band-watch { color: var(--warn); }
.score.band-set_aside { color: var(--danger); }
footer {
  margin: 28px 20px 40px; color: var(--muted); font-size: 12px;
  border-top: 1px solid var(--border); padding-top: 14px; max-width: 1400px;
}
.memo-wrap { display: grid; grid-template-columns: 1.2fr 0.8fr; gap: 16px; }
@media (max-width: 960px) { .memo-wrap { grid-template-columns: 1fr; } }
.panel {
  background: var(--panel); border: 1px solid var(--border); border-radius: 4px; padding: 16px;
}
.bar-row { margin: 8px 0; min-width: 0; }
.bar-label {
  font-family: var(--mono); font-size: 11px; margin-bottom: 4px; color: var(--muted);
}
.bar {
  position: relative; height: 18px; background: #1a2330; border-radius: 2px;
  overflow: hidden; min-width: 0;
}
.bar > i {
  display: block; height: 100%; background: linear-gradient(90deg, #2a8f7f, var(--accent));
}
.bar .bar-val {
  position: absolute; inset: 0 6px 0 6px; display: flex; align-items: center; justify-content: flex-end;
  font-family: var(--mono); font-size: 10px; color: var(--text); white-space: nowrap;
  pointer-events: none; text-shadow: 0 0 4px #0b0f14;
}
.panel { min-width: 0; overflow: hidden; }
.table-scroll {
  overflow-x: auto; -webkit-overflow-scrolling: touch; max-width: 100%;
  border: 1px solid var(--border); border-radius: 2px;
}
table { width: 100%; border-collapse: collapse; font-size: 11px; }
th, td {
  border-bottom: 1px solid var(--border); padding: 6px 8px; text-align: left;
  vertical-align: top; font-family: var(--mono);
}
th { color: var(--muted); font-weight: 500; white-space: nowrap; }
td.params, td.params code {
  font-size: 10px; word-break: break-all; overflow-wrap: anywhere; max-width: 280px;
}
td.endpoint code { word-break: break-all; overflow-wrap: anywhere; }
td.asof { white-space: nowrap; }
pre.memo {
  white-space: pre-wrap; font-family: var(--mono); font-size: 12px;
  line-height: 1.45; margin: 0; color: var(--text);
}
.empty { color: var(--muted); padding: 20px; font-family: var(--mono); font-size: 12px; }
.rubric {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 8px; margin: 12px 0 20px;
}
.rubric div {
  border: 1px solid var(--border); background: var(--panel); padding: 8px 10px;
  font-family: var(--mono); font-size: 11px; color: var(--muted);
}
.static-note {
  font-family: var(--mono); font-size: 12px; padding: 10px 12px; margin-bottom: 14px;
  border: 1px dashed var(--border); border-radius: 4px; color: var(--muted); background: var(--panel);
}
.static-note code {
  display: block; margin-top: 8px; color: var(--accent); white-space: pre-wrap;
}
"""

JS = """
async function connectWallet() {
  const status = document.getElementById('wallet-status');
  try {
    if (window.solana && window.solana.isPhantom) {
      const resp = await window.solana.connect();
      const addr = resp.publicKey.toString();
      setWallet(addr);
      status.textContent = 'Phantom: ' + short(addr);
      return;
    }
  } catch (e) {
    status.textContent = 'Phantom connect failed — paste address';
  }
  status.textContent = 'No Phantom — paste a Solana address';
}
function short(a) { return a.slice(0,4) + '…' + a.slice(-4); }
function setWallet(addr) {
  localStorage.setItem('radar_wallet', addr);
  const input = document.getElementById('wallet-input');
  if (input) input.value = addr;
  document.querySelectorAll('[data-needs-wallet]').forEach(el => {
    el.dataset.wallet = addr;
  });
}
function usePastedWallet() {
  const input = document.getElementById('wallet-input');
  const addr = (input.value || '').trim();
  if (addr.length < 32) { alert('Paste a Solana address'); return; }
  setWallet(addr);
  document.getElementById('wallet-status').textContent = 'Address: ' + short(addr);
}
async function pinMint(mint) {
  const wallet = localStorage.getItem('radar_wallet');
  if (!wallet) { alert('Connect wallet or paste address first'); return; }
  const r = await fetch('/api/watchlist/pin', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({wallet, mint})
  });
  const j = await r.json();
  alert(j.ok ? 'Pinned' : (j.error || 'Failed'));
}
async function unpinMint(mint) {
  const wallet = localStorage.getItem('radar_wallet');
  if (!wallet) { alert('Connect wallet or paste address first'); return; }
  const r = await fetch('/api/watchlist/unpin', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({wallet, mint})
  });
  const j = await r.json();
  alert(j.ok ? 'Unpinned' : (j.error || 'Failed'));
  if (j.ok) location.reload();
}
async function runScan(offline) {
  const btn = document.getElementById('scan-btn');
  if (btn) { btn.disabled = true; btn.textContent = 'Scanning…'; }
  const r = await fetch('/api/scan', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({offline: !!offline})
  });
  const j = await r.json();
  if (btn) { btn.disabled = false; btn.textContent = 'Run live scan'; }
  if (!j.ok) { alert('Scan failed: ' + (j.error || 'unknown')); return; }
  location.reload();
}
document.addEventListener('DOMContentLoaded', () => {
  const w = localStorage.getItem('radar_wallet');
  if (w) {
    setWallet(w);
    const s = document.getElementById('wallet-status');
    if (s) s.textContent = 'Saved: ' + short(w);
  }
  if (location.pathname === '/watchlist') {
    const params = new URLSearchParams(location.search);
    if (!params.get('wallet') && w) {
      location.replace('/watchlist?wallet=' + encodeURIComponent(w));
    }
  }
});
"""


def _layout(
    title: str,
    body: str,
    active: str = "board",
    *,
    static: bool = False,
    depth: int = 0,
) -> bytes:
    hrefs = _nav_links(static, depth)
    nav = [
        ("board", hrefs["board"], "Board"),
        ("watchlist", hrefs["watchlist"], "Watchlist"),
        ("rubric", hrefs["rubric"], "Rubric"),
    ]
    nav_html = "".join(
        f'<a href="{href}" class="{"active" if active == key else ""}">{label}</a>'
        for key, href, label in nav
    )
    if static:
        wallet = (
            '<div class="wallet-box">'
            '<span style="color:var(--muted);font-family:var(--mono);font-size:11px">'
            "Read-only static demo — wallet pins need the local server"
            "</span></div>"
        )
        script = ""
    else:
        wallet = """
  <div class="wallet-box">
    <span id="wallet-status" style="color:var(--muted);font-family:var(--mono);font-size:11px">Wallet disconnected</span>
    <button type="button" onclick="connectWallet()">Connect Phantom</button>
    <input id="wallet-input" type="text" placeholder="or paste Solana address"/>
    <button type="button" onclick="usePastedWallet()">Use address</button>
  </div>"""
        script = f"<script>{JS}</script>"
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{title} — Radar Agent</title>
<style>{CSS}</style>
</head>
<body>
<header>
  <div class="brand">RADAR <span>AGENT</span></div>
  <nav>{nav_html}</nav>
  {wallet}
</header>
<main>
{body}
</main>
<footer>
  Data by <a href="https://www.coingecko.com" target="_blank" rel="noopener">CoinGecko</a>.
  Every figure carries a citation. No LLM in the loop.
  Solana long-tail scout — Set-Aside board publishes rejects with the rule that excluded them.
</footer>
{script}
</body>
</html>
"""
    return html.encode("utf-8")


def _token_card(
    rec: Dict[str, Any],
    show_unpin: bool = False,
    *,
    static: bool = False,
    depth: int = 0,
) -> str:
    mint = rec.get("mint") or ""
    symbol = rec.get("symbol") or "?"
    score = rec.get("last_score")
    band = rec.get("last_band") or ""
    rules = rec.get("last_hard_rules") or []
    state = rec.get("state") or ""
    age = rec.get("pool_age") or ""
    # Set-Aside cards always show fired hard rule(s) inline (demo step 2)
    rule_html = ""
    if rules:
        rule_html = f'<div class="rule">excluded: {", ".join(rules)}</div>'
    elif band == "set_aside":
        rule_html = '<div class="rule">excluded: score_below_50</div>'
    age_html = f'<div class="age">pool age: {age}</div>' if age else '<div class="age">pool age: n/a</div>'
    if static:
        pin = ""
    elif show_unpin:
        pin = f'<div style="margin-top:6px"><button type="button" onclick="unpinMint(\'{mint}\')">Unpin</button></div>'
    else:
        pin = f'<div style="margin-top:6px"><button type="button" onclick="pinMint(\'{mint}\')">Pin</button></div>'
    score_s = f"{score:.1f}" if isinstance(score, (int, float)) else "—"
    band_class = f"band-{band}" if band in ("survivor", "watch", "set_aside") else ""
    href = _memo_href(mint, static=static, depth=depth)
    return f"""
    <div class="card">
      <div class="sym"><a href="{href}">{symbol}</a> <span class="score {band_class}">{score_s}</span></div>
      <div class="mint">{mint}</div>
      {age_html}
      <div class="meta">state={state} band={band} passes={rec.get('consecutive_passes', 0)}</div>
      {rule_html}
      {pin}
    </div>
    """


def render_board(*, static: bool = False) -> bytes:
    state = CandidateState()
    lanes = state.board_lanes()
    scan = _last_scan()
    banner = _mode_banner(scan, force_recorded=static)
    stats = f"""
    <div class="stats">
      <div class="stat"><div class="k">Pools last scan</div><div class="v">{scan.get('pools_raw', '—')}</div></div>
      <div class="stat"><div class="k">Scored</div><div class="v">{scan.get('scored', '—')}</div></div>
      <div class="stat"><div class="k">Survivors lane</div><div class="v">{len(lanes['survivors'])}</div></div>
      <div class="stat"><div class="k">Watch lane</div><div class="v">{len(lanes['watch'])}</div></div>
      <div class="stat"><div class="k">Set-Asides</div><div class="v">{len(lanes['set_asides'])}</div></div>
    </div>
    """
    if static:
        controls = _static_note()
    else:
        controls = """
    <div style="margin-bottom:14px;display:flex;gap:8px;flex-wrap:wrap">
      <button id="scan-btn" class="primary" type="button" onclick="runScan(false)">Run live scan</button>
      <button type="button" onclick="runScan(true)">Run offline scan</button>
      <span style="color:var(--muted);font-family:var(--mono);font-size:11px;align-self:center">
        Sticky promotion needs 2 consecutive passing scans. Demotion only on hard set-aside.
      </span>
    </div>
    """

    def lane_html(key: str, title: str, hint: str) -> str:
        cards = (
            "".join(_token_card(r, static=static) for r in lanes[key])
            or '<div class="empty">Empty</div>'
        )
        return f'<section class="lane {key}"><h2>{title}</h2><div class="hint">{hint}</div>{cards}</section>'

    board = (
        '<div class="board">'
        + lane_html("survivors", "Survivors", "2 consecutive passes; sticky until hard rule")
        + lane_html("watch", "Watch", "Passing but not yet promoted / mid band")
        + lane_html(
            "set_asides",
            "Set-Asides",
            "Negative space: refused with the exact rule",
        )
        + "</div>"
    )
    body = banner + controls + stats + board
    return _layout("Board", body, active="board", static=static)


def render_memo(mint: str, *, static: bool = False) -> bytes:
    mint = mint.strip()
    depth = 1 if static else 0
    json_path = MEMOS / f"{mint}.json"
    md_path = MEMOS / f"{mint}.md"
    hrefs = _nav_links(static, depth)
    if not json_path.is_file():
        body = f'<div class="banner">No memo for <code>{mint}</code>. Run a scan first.</div>'
        return _layout("Memo", body, active="board", static=static, depth=depth)

    payload = json.loads(json_path.read_text(encoding="utf-8"))
    score = payload.get("score") or {}
    claims = payload.get("claims") or []
    mode = payload.get("mode") or "live"
    cap = payload.get("captured_at") or "unknown date"
    if static or mode == "offline":
        banner = f'<div class="banner offline">Recorded data (captured {cap})</div>'
    else:
        banner = '<div class="banner live">Live CoinGecko data</div>'
    if static:
        banner = banner + _static_note()
    subs = score.get("subscores") or {}
    bars = ""
    for name, sub in subs.items():
        s = float(sub.get("score") or 0)
        pct = max(0, min(100, int(round(s * 10))))
        weight_pct = int(float(sub.get("weight", 0)) * 100)
        bars += f"""
        <div class="bar-row">
          <div class="bar-label">{name}</div>
          <div class="bar">
            <i style="width:{pct}%"></i>
            <span class="bar-val">{s:.2f}/10 · {weight_pct}%</span>
          </div>
        </div>
        """
    rows = ""
    for c in claims:
        params_s = _escape(json.dumps(c.get("params") or {}, sort_keys=True))
        rows += (
            f"<tr><td>{_escape(str(c.get('label') or ''))}</td>"
            f"<td>{_escape(str(c.get('display') or ''))}</td>"
            f'<td class="endpoint"><code>{_escape(str(c.get("endpoint") or ""))}</code></td>'
            f'<td class="params"><code>{params_s}</code></td>'
            f'<td class="asof">{_escape(str(c.get("as_of") or ""))}</td></tr>'
        )
    md = md_path.read_text(encoding="utf-8") if md_path.is_file() else ""
    hard = score.get("hard_rules") or []
    hard_s = ", ".join(hard) if hard else "none"
    if static:
        actions = f'<a class="btn" href="{hrefs["board"]}">← Board</a>'
    else:
        actions = (
            f'<button type="button" onclick="pinMint(\'{mint}\')">Pin to watchlist</button> '
            f'<a class="btn" href="/">← Board</a>'
        )
    body = f"""
    {banner}
    <div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:12px">
      <div>
        <div class="brand" style="font-size:22px">{score.get('symbol') or '?'} <span>{score.get('name') or ''}</span></div>
        <div class="mint" style="font-family:var(--mono);color:var(--muted)">{mint}</div>
      </div>
      <div style="font-family:var(--mono)">
        <div>Total <span class="score" style="font-size:28px">{score.get('total')}</span>/100</div>
        <div>Band: {score.get('band')} · Hard rules: {hard_s}</div>
        <div style="margin-top:8px">
          {actions}
        </div>
      </div>
    </div>
    <div class="memo-wrap">
      <div class="panel">
        <h2 style="font-family:var(--mono);font-size:13px;letter-spacing:0.06em;text-transform:uppercase;color:var(--muted)">Score bars</h2>
        {bars}
        <h2 style="font-family:var(--mono);font-size:13px;letter-spacing:0.06em;text-transform:uppercase;color:var(--muted);margin-top:18px">Citation table</h2>
        <div class="table-scroll">
          <table>
            <thead><tr><th>Claim</th><th>Value</th><th>Endpoint</th><th>Params</th><th>as_of</th></tr></thead>
            <tbody>{rows}</tbody>
          </table>
        </div>
      </div>
      <div class="panel">
        <h2 style="font-family:var(--mono);font-size:13px;letter-spacing:0.06em;text-transform:uppercase;color:var(--muted)">Memo</h2>
        <pre class="memo">{_escape(md)}</pre>
      </div>
    </div>
    <p style="color:var(--muted);font-size:12px;margin-top:12px">
      gt_score (if present) is CoinGecko/GeckoTerminal's own score — not Radar's.
      Data by <a href="https://www.coingecko.com">CoinGecko</a>.
    </p>
    """
    return _layout(
        f"Memo {score.get('symbol')}",
        body,
        active="board",
        static=static,
        depth=depth,
    )


def _escape(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def render_watchlist(wallet: Optional[str], *, static: bool = False) -> bytes:
    if static:
        scan = _last_scan()
        body = (
            _mode_banner(scan, force_recorded=True)
            + _static_note()
            + """
        <div class="panel">
          <h2 style="font-family:var(--mono);font-size:13px;letter-spacing:0.06em;text-transform:uppercase;color:var(--muted)">
            Watchlist (local server only)
          </h2>
          <p style="font-family:var(--mono);font-size:12px;line-height:1.6;color:var(--muted)">
            This static GitHub Pages demo is <strong style="color:var(--text)">read-only</strong>.
            Wallet pins (Phantom connect or pasted Solana address) need the local board server —
            they persist in <code>data/watchlists.json</code> on disk and are not exported here.
          </p>
          <p style="font-family:var(--mono);font-size:12px;color:var(--muted)">
            Quickstart: <code>python3 -m radar scout --once --offline &amp;&amp; python3 -m radar serve --port 8765</code>
            then open Watchlist after connecting a wallet.
          </p>
        </div>
        """
        )
        return _layout("Watchlist", body, active="watchlist", static=True)

    lists = _load_watchlists()
    state = CandidateState()
    all_c = state.all_candidates()
    if not wallet:
        body = """
        <div class="banner">Connect Phantom or paste a Solana address, then open Watchlist.</div>
        <p style="color:var(--muted)">Pins are stored locally per wallet address (JSON on disk).</p>
        """
        return _layout("Watchlist", body, active="watchlist")
    pins = lists.get(wallet) or []
    cards = ""
    for mint in pins:
        rec = all_c.get(mint) or {
            "mint": mint,
            "symbol": mint[:6],
            "last_score": None,
            "state": "?",
            "last_band": "?",
            "last_hard_rules": [],
            "consecutive_passes": 0,
        }
        cards += _token_card(rec, show_unpin=True)
    if not cards:
        cards = '<div class="empty">No pins yet. Pin survivors/watch tokens from the board.</div>'
    body = f"""
    <div class="banner live">Watchlist for <code>{wallet}</code></div>
    <div class="lane" style="max-width:520px">{cards}</div>
    """
    return _layout("Watchlist", body, active="watchlist")


def render_rubric(*, static: bool = False) -> bytes:
    from .score import RUBRIC_DOC

    curves = "".join(
        f"<div><strong>{title}</strong> — {_escape(desc)}</div>"
        for title, desc in RUBRIC_DOC["curves"]
    )
    rules = "".join(f"<li>{_escape(r)}</li>" for r in RUBRIC_DOC["hard_rules"])
    bands = _escape(RUBRIC_DOC["bands"])
    scan = _last_scan()
    parts = []
    if static:
        parts.append(_mode_banner(scan, force_recorded=True))
        parts.append(_static_note())
    parts.append(
        '<div class="banner">Published deterministic rubric — no LLM (source: radar.score.RUBRIC_DOC)</div>'
    )
    top = "".join(parts)
    body = f"""
    {top}
    <div class="rubric">
      {curves}
    </div>
    <div class="panel">
      <h2 style="font-family:var(--mono);font-size:13px;color:var(--danger)">Hard set-aside rules</h2>
      <ul style="font-family:var(--mono);font-size:12px;line-height:1.7">
        {rules}
      </ul>
      <p style="font-family:var(--mono);font-size:12px;color:var(--muted)">
        Bands: {bands}
        Sticky state: NEW→WATCH→SURVIVOR needs 2 consecutive passes; demotion only on hard rule.
      </p>
    </div>
    """
    return _layout("Rubric", body, active="rubric", static=static)


def export_static(out_dir: Path, *, run_pipeline: bool = True) -> Dict[str, Any]:
    """Run offline fixtures pipeline (optional) and write a static HTML demo tree."""
    out_dir = Path(out_dir)
    summary: Dict[str, Any] = {}
    if run_pipeline:
        from .agent import run_scan

        summary = run_scan(offline=True)

    out_dir.mkdir(parents=True, exist_ok=True)
    memo_dir = out_dir / "memo"
    memo_dir.mkdir(parents=True, exist_ok=True)

    written: List[str] = []
    (out_dir / "index.html").write_bytes(render_board(static=True))
    written.append("index.html")
    (out_dir / "rubric.html").write_bytes(render_rubric(static=True))
    written.append("rubric.html")
    (out_dir / "watchlist.html").write_bytes(render_watchlist(None, static=True))
    written.append("watchlist.html")

    memo_count = 0
    for json_path in sorted(MEMOS.glob("*.json")):
        mint = json_path.stem
        rel = f"memo/{mint}.html"
        (out_dir / rel).write_bytes(render_memo(mint, static=True))
        written.append(rel)
        memo_count += 1

    return {
        "out": str(out_dir),
        "files_written": len(written),
        "memo_pages": memo_count,
        "files": written,
        "scan": {
            k: summary[k]
            for k in ("mode", "captured_at", "scored", "lanes")
            if k in summary
        },
    }


class RadarHandler(BaseHTTPRequestHandler):
    server_version = "RadarAgent/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        # keep quiet-ish; still useful
        sys_stderr_write = getattr(self, "_quiet", False)
        if not sys_stderr_write:
            super().log_message(fmt, *args)

    def _send(self, code: int, body: bytes, content_type: str = "text/html; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj: Dict[str, Any]) -> None:
        raw = json.dumps(obj).encode("utf-8")
        self._send(code, raw, "application/json; charset=utf-8")

    def _read_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            return {}

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path in ("/", "/board"):
            return self._send(200, render_board())
        if path == "/rubric":
            return self._send(200, render_rubric())
        if path == "/watchlist":
            wallet = (qs.get("wallet") or [None])[0]
            # also accept cookie-less: client uses localStorage and may pass ?wallet=
            return self._send(200, render_watchlist(wallet))
        if path.startswith("/memo/"):
            mint = unquote(path[len("/memo/") :])
            if not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,48}", mint):
                return self._send(400, _layout("Bad mint", "<div class='banner'>Invalid mint</div>"))
            return self._send(200, render_memo(mint))
        if path == "/api/board":
            state = CandidateState()
            return self._json(200, {"ok": True, "lanes": state.board_lanes(), "scan": _last_scan()})
        if path == "/api/status":
            return self._json(200, {"ok": True, **_scan_status, "scan": _last_scan()})
        if path == "/health":
            return self._json(200, {"ok": True, "service": "radar-agent"})
        return self._send(404, _layout("404", "<div class='banner'>Not found</div>"))

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        data = self._read_json()

        if path == "/api/watchlist/pin":
            wallet = (data.get("wallet") or "").strip()
            mint = (data.get("mint") or "").strip()
            if not wallet or not mint:
                return self._json(400, {"ok": False, "error": "wallet and mint required"})
            lists = _load_watchlists()
            pins = lists.setdefault(wallet, [])
            if mint not in pins:
                pins.append(mint)
            _save_watchlists(lists)
            return self._json(200, {"ok": True, "pins": pins})

        if path == "/api/watchlist/unpin":
            wallet = (data.get("wallet") or "").strip()
            mint = (data.get("mint") or "").strip()
            lists = _load_watchlists()
            pins = lists.get(wallet) or []
            lists[wallet] = [p for p in pins if p != mint]
            _save_watchlists(lists)
            return self._json(200, {"ok": True, "pins": lists.get(wallet, [])})

        if path == "/api/scan":
            offline = bool(data.get("offline"))
            with _scan_lock:
                if _scan_status.get("running"):
                    return self._json(409, {"ok": False, "error": "scan already running"})
                _scan_status["running"] = True
                _scan_status["last_error"] = None
            try:
                from .agent import run_scan

                summary = run_scan(offline=offline)
                _scan_status["last_summary"] = {
                    k: summary[k]
                    for k in (
                        "mode",
                        "as_of",
                        "pools_raw",
                        "unique_mints",
                        "scored",
                        "survivors",
                        "watch",
                        "set_asides",
                        "hard_set_asides",
                        "lanes",
                    )
                    if k in summary
                }
                return self._json(200, {"ok": True, "summary": _scan_status["last_summary"]})
            except Exception as e:  # noqa: BLE001
                _scan_status["last_error"] = f"{type(e).__name__}: {e}"
                traceback.print_exc()
                return self._json(500, {"ok": False, "error": _scan_status["last_error"]})
            finally:
                _scan_status["running"] = False

        return self._json(404, {"ok": False, "error": "not found"})


def serve(host: str = "127.0.0.1", port: int = 8765) -> None:
    httpd = ThreadingHTTPServer((host, port), RadarHandler)
    print(f"Radar board at http://{host}:{port}/")
    print("Data by CoinGecko — Ctrl+C to stop")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping.")
    finally:
        httpd.server_close()
