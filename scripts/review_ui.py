"""
Batch-Based Local Web Review Interface (Pass 2 Safer Workbench)

Upgrades:
- Per-email active reading duration logging (review_duration_sec -> review_audit_trail.csv)
- Clear email display (prominent Subject/Sender/Recipient, Qwen 3.5 4B reason,
  sans/mono body toggle, visual quoted-reply/forward separator highlighting,
  grouped KEEP/BOUNCE/DROP category guide)
- Safer approval controls:
  * 3-second dwell lock before Approve / Confirm / Exclude activates
  * Enter key disabled from blind submission
  * Two-step category selection (select pill -> Confirm Selection [S]) to prevent mis-clicks

Run from workspace root:
  python scripts/review_ui.py
Then open: http://127.0.0.1:8765
"""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import review_core  # noqa: E402

CATEGORY_GROUPS = [
    ("KEEP", "colleague_conversation", "Internal Enron person-to-person work email"),
    ("KEEP", "vendor_or_partner_conversation", "External vendor, partner, counsel, or regulator"),
    ("KEEP", "personal_conversation", "Personal/family/friends email (not newsletters or work)"),
    ("KEEP", "mailing_list_discussion", "Human replies/discussion on a mailing list"),
    ("KEEP", "chain_forward_by_person", "Person forwarding an email/joke/info chain"),
    ("KEEP", "institution_notice", "Official company-wide / HR / executive notice"),
    ("KEEP", "workflow_notification", "Automated system/Concur/IT/approval/receipt alert"),
    ("KEEP", "calendar_message", "Real meeting invite, update, or calendar entry"),
    ("KEEP", "auto_reply", "Automated out-of-office / vacation responder"),
    ("BOUNCE", "bounce", "Delivery failure / DSN / returned mail"),
    ("DROP", "promotion", "Commercial sales offer, airline/retail promo, event ad"),
    ("DROP", "newsletter", "External/list news digest, market report, bulletin"),
    ("DROP", "phishing_scam", "Fake security/bank/award/credential scam lure"),
    ("DROP", "social_notification", "Dating site, social network, or e-card alert"),
    ("DROP", "survey_request", "Request asking recipient to complete a survey"),
    ("DROP", "other_junk", "Other unsolicited bulk junk/spam"),
]

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Enron Email Verification Workbench (Pass 2)</title>
<style>
  :root {
    --bg: #0b1220;
    --panel: #172133;
    --panel-2: #111a2a;
    --border: #2c3b55;
    --text: #e5ecf6;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --ok: #22c55e;
    --warn: #f59e0b;
    --danger: #ef4444;
    --purple: #a78bfa;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    background: var(--bg); color: var(--text); line-height: 1.5;
  }
  header {
    background: var(--panel-2); border-bottom: 1px solid var(--border);
    padding: 12px 20px; display: flex; flex-wrap: wrap; gap: 12px;
    align-items: center; justify-content: space-between;
  }
  .title-block h1 { margin: 0; font-size: 18px; font-weight: 700; }
  .title-block .sub { font-size: 12px; color: var(--muted); }
  .stats-strip { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .stat-pill {
    background: var(--panel); border: 1px solid var(--border);
    padding: 5px 10px; border-radius: 8px; font-size: 12px;
  }
  .stat-pill b { color: var(--accent); }
  .progress-wrap { width: 100%; height: 6px; background: #070d18; }
  .progress-fill {
    height: 100%; background: linear-gradient(90deg, var(--ok), var(--accent));
    width: 0%; transition: width 0.25s ease;
  }
  .toolbar {
    background: var(--panel); border-bottom: 1px solid var(--border);
    padding: 10px 20px; display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
  }
  .toolbar label { font-size: 12px; color: var(--muted); display: flex; align-items: center; gap: 6px; }
  select, input[type="text"] {
    background: #0b1220; color: var(--text); border: 1px solid var(--border);
    border-radius: 6px; padding: 6px 8px; font-size: 13px;
  }
  button {
    cursor: pointer; border: 1px solid var(--border); border-radius: 6px;
    padding: 7px 12px; font-size: 13px; font-weight: 600;
    background: var(--panel-2); color: var(--text);
  }
  button:hover:not(:disabled) { border-color: var(--accent); }
  button:disabled { opacity: 0.48; cursor: not-allowed; }
  button.primary { background: #166534; border-color: #22c55e; color: #fff; }
  button.primary:hover:not(:disabled) { background: #15803d; }
  button.confirm-btn { background: #1d4ed8; border-color: #60a5fa; color: #fff; }
  button.confirm-btn:hover:not(:disabled) { background: #2563eb; }
  button.danger { background: #7f1d1d; border-color: #ef4444; color: #fff; }
  button.danger:hover:not(:disabled) { background: #991b1b; }
  button.warn { background: #78350f; border-color: #f59e0b; color: #fff; }
  button.accent { background: #075985; border-color: #38bdf8; color: #fff; }

  .main { display: grid; grid-template-columns: 330px 1fr; height: calc(100vh - 134px); }
  .sidebar {
    border-right: 1px solid var(--border); background: var(--panel-2);
    overflow-y: auto; padding: 10px;
  }
  .batch-header {
    display: flex; justify-content: space-between; align-items: center;
    padding: 6px 4px 10px; font-size: 12px; color: var(--muted);
    border-bottom: 1px solid var(--border); margin-bottom: 8px;
  }
  .batch-item {
    padding: 8px 10px; border: 1px solid var(--border); border-radius: 8px;
    margin-bottom: 6px; cursor: pointer; background: var(--panel); font-size: 12px;
  }
  .batch-item.active { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
  .batch-item.verified { border-left: 4px solid var(--ok); opacity: 0.85; }
  .batch-item.excluded { border-left: 4px solid var(--danger); opacity: 0.82; }
  .batch-item.p1 { border-left: 4px solid var(--warn); }
  .batch-item .row-top { display: flex; justify-content: space-between; gap: 6px; font-weight: 600; }
  .batch-item .subj { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 2px; }
  .batch-item .meta { color: var(--muted); font-size: 11px; margin-top: 2px; }

  .workspace { overflow-y: auto; padding: 16px 22px; display: flex; flex-direction: column; gap: 14px; }
  .banner { padding: 10px 14px; border-radius: 8px; font-size: 13px; border: 1px solid; }
  .banner.client { background: rgba(239, 68, 68, 0.14); border-color: var(--danger); color: #fecaca; }
  .banner.uncertain { background: rgba(245, 158, 11, 0.14); border-color: var(--warn); color: #fde68a; }
  .banner.info {
    background: rgba(56, 189, 248, 0.10); border-color: var(--accent); color: #bae6fd;
    display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap;
  }

  .card { background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; }
  .email-subject-hero { font-size: 17px; font-weight: 700; color: #f8fafc; margin: 6px 0 10px; }
  .kv-grid { display: grid; grid-template-columns: 120px 1fr; gap: 6px 12px; font-size: 13.5px; }
  .kv-grid .k { color: var(--muted); font-weight: 600; }
  .kv-grid .v { word-break: break-word; }

  .tag {
    display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 11px;
    font-weight: 700; margin-right: 6px;
  }
  .tag.p1 { background: #78350f; color: #fde68a; }
  .tag.p2 { background: #1e3a8a; color: #bfdbfe; }
  .tag.p3 { background: #1f2937; color: #cbd5e1; }
  .tag.cat { background: #312e81; color: #ddd6fe; }
  .tag.verified { background: #14532d; color: #bbf7d0; }
  .tag.excl { background: #7f1d1d; color: #fecaca; }
  .tag.timer { background: #0f172a; border: 1px solid var(--accent); color: var(--accent); }

  .body-header {
    display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;
  }
  .body-box {
    background: #080f1c; border: 1px solid var(--border); border-radius: 8px;
    padding: 16px; font-size: 14px; line-height: 1.62; max-height: 360px;
    overflow-y: auto; color: #eef3fa; white-space: pre-wrap; word-break: break-word;
  }
  .body-box.mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 13px; }
  .quote-sep {
    display: block; margin: 10px 0 4px; padding-top: 6px;
    border-top: 1px dashed #334155; color: #93c5fd; font-weight: 600;
  }

  .action-panel { display: flex; flex-direction: column; gap: 12px; }
  .action-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  .cat-group { margin-top: 4px; }
  .cat-group-title { font-size: 11px; font-weight: 700; color: var(--muted); letter-spacing: 0.05em; margin-bottom: 5px; }
  .cat-pills { display: flex; flex-wrap: wrap; gap: 6px; }
  .cat-pill {
    padding: 6px 10px; font-size: 12px; border-radius: 6px; border: 1px solid var(--border);
    background: #0b1220; color: var(--text); cursor: pointer;
  }
  .cat-pill:hover { border-color: var(--accent); }
  .cat-pill.suggested { border-color: var(--purple); }
  .cat-pill.pending-pick { background: #1e3a8a; border-color: #60a5fa; color: #fff; box-shadow: 0 0 0 1px #60a5fa; }
  .cat-pill.chosen { background: #166534; border-color: #22c55e; color: #fff; }

  .pending-bar {
    background: rgba(37, 99, 235, 0.16); border: 1px solid #60a5fa; border-radius: 8px;
    padding: 8px 12px; display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between;
  }
  .shortcuts { font-size: 11.5px; color: var(--muted); }
  kbd {
    background: #0b1220; border: 1px solid var(--border); border-radius: 4px;
    padding: 1px 5px; font-size: 11px; color: var(--text);
  }
  .toast {
    position: fixed; bottom: 16px; right: 20px; background: #0f172a;
    border: 1px solid var(--accent); padding: 10px 14px; border-radius: 8px;
    font-size: 13px; display: none; z-index: 50;
  }
</style>
</head>
<body>
<header>
  <div class="title-block">
    <h1>Enron Email Verification Workbench (Pass 2)</h1>
    <div class="sub">3s dwell guard • Per-email review duration logged • Two-step category selection</div>
  </div>
  <div class="stats-strip" id="statsStrip">Loading...</div>
</header>
<div class="progress-wrap"><div class="progress-fill" id="progressFill"></div></div>

<div class="toolbar">
  <label>Queue:
    <select id="filterMode">
      <option value="unverified">Unverified / Recheck Queue</option>
      <option value="anomalies" selected>Flagged Anomalies (Spot Check)</option>
      <option value="p1">P1 High-Risk / Uncertain / Client</option>
      <option value="client">Conflict B Client Checks</option>
      <option value="all">All 727 Records</option>
      <option value="verified">Already Verified</option>
    </select>
  </label>
  <label>Group / Sort:
    <select id="groupMode">
      <option value="priority_cat">Priority Tier → Suggested Category</option>
      <option value="category_domain">Suggested Category → Sender Domain</option>
      <option value="domain">Sender Domain → Subject</option>
      <option value="status">Verification Status → Key</option>
    </select>
  </label>
  <label>Batch Size:
    <select id="batchSize">
      <option value="10">10</option>
      <option value="20" selected>20</option>
      <option value="25">25</option>
      <option value="50">50</option>
    </select>
  </label>
  <label>Search:
    <input type="text" id="searchBox" placeholder="key, sender, subject..." style="width:180px" />
  </label>
  <button onclick="prevBatch()">◀ Prev Batch</button>
  <span id="batchLabel" style="font-size:12px;color:var(--muted)">Batch 1/1</span>
  <button onclick="nextBatch()">Next Batch ▶</button>
  <button class="accent" onclick="exportVerified()">Export Verified CSV</button>
</div>

<div class="main">
  <aside class="sidebar">
    <div class="batch-header">
      <span id="sidebarTitle">Current Batch</span>
      <span id="batchDoneCount">0/0 done</span>
    </div>
    <div id="batchList"></div>
  </aside>

  <section class="workspace" id="workspace">
    <div class="card">Loading review records...</div>
  </section>
</div>

<div class="toast" id="toast"></div>

<script>
const CATEGORY_GROUPS = __CATEGORY_GROUPS_JSON__;
const MIN_DWELL_SEC = 3;
let ALL_ROWS = [];
let STATS = {};
let FILTERED = [];
let currentBatch = 0;
let currentKey = null;
let pendingSelection = null;
let emailOpenedAtMs = Date.now();
let dwellTicker = null;
let monoMode = false;

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({
    '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'
  }[c]));
}

function formatBodyHtml(bodyText) {
  const lines = String(bodyText ?? '').split(/\r?\n/);
  return lines.map(ln => {
    const escaped = esc(ln);
    if (/^\s*-{4,}\s*(?:Original Message|Forwarded by)/i.test(ln)) {
      return `<span class="quote-sep">${escaped}</span>`;
    }
    return escaped;
  }).join('\n');
}

function showToast(msg, ms=2800) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.style.display = 'block';
  clearTimeout(t._timer);
  t._timer = setTimeout(() => { t.style.display = 'none'; }, ms);
}

function elapsedSec() {
  return Math.max(0, (Date.now() - emailOpenedAtMs) / 1000);
}

function formatDuration(sec) {
  const m = Math.floor(sec / 60);
  const s = Math.round(sec % 60);
  return m > 0 ? `${m}m ${s}s` : `${s}s`;
}

async function fetchState() {
  const res = await fetch('/api/state');
  const data = await res.json();
  ALL_ROWS = data.rows;
  STATS = data.stats;
  renderStats();
  applyFilters(false);
}

function renderStats() {
  const s = STATS;
  const ds = s.duration_stats || { timed_decisions: 0, total_active_sec: 0, avg_sec: 0 };
  const pct = s.total ? Math.round((s.verified_total / s.total) * 1000) / 10 : 0;
  document.getElementById('progressFill').style.width = pct + '%';
  document.getElementById('statsStrip').innerHTML = `
    <span class="stat-pill">Verified: <b>${s.verified_total}/${s.total}</b> (${pct}%)</span>
    <span class="stat-pill">Included: <b>${s.verified_included}</b></span>
    <span class="stat-pill">Client Excl: <b>${s.excluded_client}</b></span>
    <span class="stat-pill">Remaining: <b>${s.remaining}</b></span>
    <span class="stat-pill">Changed: <b>${s.changed_from_suggested}</b></span>
    <span class="stat-pill">Timed: <b>${ds.timed_decisions}</b> (avg <b>${ds.avg_sec}s</b>, total <b>${formatDuration(ds.total_active_sec)}</b>)</span>
  `;
}

function applyFilters(resetBatch=true) {
  const fm = document.getElementById('filterMode').value;
  const gm = document.getElementById('groupMode').value;
  const q = document.getElementById('searchBox').value.trim().toLowerCase();

  let list = ALL_ROWS.filter(r => {
    if (fm === 'unverified' && r.is_verified) return false;
    if (fm === 'anomalies' && !r.is_anomaly) return false;
    if (fm === 'verified' && !r.is_verified) return false;
    if (fm === 'p1' && (r.is_verified || r.priority_tier !== 'P1_HIGH_RISK')) return false;
    if (fm === 'client' && r.verification_status !== 'needs_client_exclusion_check') return false;
    if (q) {
      const hay = (r.key + ' ' + r.from_address + ' ' + r.subject + ' ' + r.suggested_category).toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const tierRank = { P1_HIGH_RISK: 0, P2_MEDIUM_CHECK: 1, P3_STANDARD: 2 };
  list.sort((a, b) => {
    if (gm === 'priority_cat') {
      return (tierRank[a.priority_tier] - tierRank[b.priority_tier])
        || a.suggested_category.localeCompare(b.suggested_category)
        || a.sender_domain.localeCompare(b.sender_domain)
        || a.key.localeCompare(b.key);
    }
    if (gm === 'category_domain') {
      return a.suggested_category.localeCompare(b.suggested_category)
        || a.sender_domain.localeCompare(b.sender_domain)
        || a.subject_stem.localeCompare(b.subject_stem)
        || a.key.localeCompare(b.key);
    }
    if (gm === 'domain') {
      return a.sender_domain.localeCompare(b.sender_domain)
        || a.subject_stem.localeCompare(b.subject_stem)
        || a.key.localeCompare(b.key);
    }
    return a.verification_status.localeCompare(b.verification_status) || a.key.localeCompare(b.key);
  });

  FILTERED = list;
  if (resetBatch) currentBatch = 0;
  const bs = parseInt(document.getElementById('batchSize').value, 10);
  const maxBatch = Math.max(0, Math.ceil(FILTERED.length / bs) - 1);
  if (currentBatch > maxBatch) currentBatch = maxBatch;
  renderBatch();
}

function getBatchSlice() {
  const bs = parseInt(document.getElementById('batchSize').value, 10);
  const start = currentBatch * bs;
  return FILTERED.slice(start, start + bs);
}

function renderBatch() {
  const bs = parseInt(document.getElementById('batchSize').value, 10);
  const totalBatches = Math.max(1, Math.ceil(FILTERED.length / bs));
  document.getElementById('batchLabel').textContent = `Batch ${currentBatch + 1}/${totalBatches} (${FILTERED.length} matching)`;

  const slice = getBatchSlice();
  const doneInBatch = slice.filter(r => r.is_verified).length;
  document.getElementById('sidebarTitle').textContent = `Batch ${currentBatch + 1} (${slice.length} items)`;
  document.getElementById('batchDoneCount').textContent = `${doneInBatch}/${slice.length} verified`;

  if (!slice.length) {
    document.getElementById('batchList').innerHTML = '<div style="color:var(--muted);font-size:13px;padding:12px">No matching records in this view.</div>';
    document.getElementById('workspace').innerHTML = '<div class="card">No records to display for the current filter.</div>';
    currentKey = null;
    clearInterval(dwellTicker);
    return;
  }

  let changedKey = false;
  if (!slice.some(r => r.key === currentKey)) {
    const firstUnverified = slice.find(r => !r.is_verified);
    currentKey = (firstUnverified || slice[0]).key;
    changedKey = true;
  }

  document.getElementById('batchList').innerHTML = slice.map((r, i) => {
    const cls = [
      'batch-item',
      r.key === currentKey ? 'active' : '',
      r.is_verified ? (r.human_verified_category === 'EXCLUDE_CLIENT' ? 'excluded' : 'verified') : (r.priority_tier === 'P1_HIGH_RISK' ? 'p1' : '')
    ].join(' ');
    const badge = r.is_verified
      ? (r.human_verified_category === 'EXCLUDE_CLIENT' ? '✖ EXCLUDE' : '✓ ' + r.human_verified_category)
      : (r.priority_tier === 'P1_HIGH_RISK' ? '⚠ P1' : '• ' + r.triage_confidence);
    return `<div class="${cls}" onclick="selectKey('${esc(r.key)}')">
      <div class="row-top"><span>#${i+1} ${esc(r.suggested_category)}</span><span>${esc(badge)}</span></div>
      <div class="subj">${esc(r.subject || '(no subject)')}</div>
      <div class="meta">${esc(r.from_address || '(unknown)')} • ${esc(r.key)}</div>
    </div>`;
  }).join('');

  if (changedKey || !dwellTicker) {
    resetDwellTimer();
  }
  renderWorkspace();
}

function resetDwellTimer() {
  emailOpenedAtMs = Date.now();
  pendingSelection = null;
  clearInterval(dwellTicker);
  dwellTicker = setInterval(updateDwellUI, 250);
}

function updateDwellUI() {
  const el = elapsedSec();
  const rem = Math.max(0, Math.ceil(MIN_DWELL_SEC - el));
  const timerEl = document.getElementById('dwellBadge');
  if (timerEl) timerEl.textContent = `Reading time: ${el.toFixed(1)}s`;

  const locked = el < MIN_DWELL_SEC;
  const approveBtn = document.getElementById('approveBtn');
  const confirmBtn = document.getElementById('confirmBtn');
  const exclBtn = document.getElementById('exclBtn');
  const r = ALL_ROWS.find(x => x.key === currentKey);

  if (approveBtn && r) {
    approveBtn.disabled = locked;
    approveBtn.textContent = locked
      ? `Read email... (${rem}s)`
      : `✓ Approve Suggested (${r.suggested_category}) [A]`;
  }
  if (confirmBtn) {
    confirmBtn.disabled = locked;
    confirmBtn.textContent = locked
      ? `Confirm (${rem}s)...`
      : `✓ Confirm "${pendingSelection}" [S]`;
  }
  if (exclBtn) {
    exclBtn.disabled = locked;
  }
}

function selectKey(k) {
  if (k !== currentKey) {
    currentKey = k;
    resetDwellTimer();
  }
  renderBatch();
}

function prevBatch() {
  if (currentBatch > 0) { currentBatch--; currentKey = null; renderBatch(); }
}
function nextBatch() {
  const bs = parseInt(document.getElementById('batchSize').value, 10);
  const maxBatch = Math.max(0, Math.ceil(FILTERED.length / bs) - 1);
  if (currentBatch < maxBatch) { currentBatch++; currentKey = null; renderBatch(); }
}

function pickCategory(cat) {
  pendingSelection = cat;
  renderWorkspace();
}

function toggleMono() {
  monoMode = !monoMode;
  renderWorkspace();
}

function renderWorkspace() {
  const r = ALL_ROWS.find(x => x.key === currentKey);
  if (!r) return;

  const isClientCheck = r.verification_status === 'needs_client_exclusion_check' || r.unsure_note.includes('CONFLICT B');
  const isUncertain = r.priority_tier === 'P1_HIGH_RISK' || r.verification_status === 'needs_human_review_uncertain' || r.unsure_note;

  let banners = '';
  if (r.is_anomaly) {
    banners += `<div class="banner uncertain"><b>ANOMALY CHECK [${esc(r.anomaly_type)}]:</b> ${esc(r.anomaly_hint)}</div>`;
  }
  if (isClientCheck) {
    banners += `<div class="banner client"><b>CONFLICT B CLIENT CHECK:</b> Verify whether this external email is a true customer/client (select <code>EXCLUDE_CLIENT</code>) or an eligible vendor/partner/regulator/counsel.</div>`;
  } else if (isUncertain) {
    banners += `<div class="banner uncertain"><b>REVIEW FOCUS:</b> ${esc(r.suspicious_flags.join(' • ') || r.unsure_note || 'Read full email body before verifying.')}</div>`;
  }
  banners += `<div class="banner info">
    <span><b>Triage Priority:</b> ${esc(r.priority_tier)} (score ${r.triage_confidence} — <i>ordering only, NOT proof of correctness</i>) • Domain <b>${esc(r.sender_domain)}</b></span>
    <span class="tag timer" id="dwellBadge">Reading time: ${elapsedSec().toFixed(1)}s</span>
  </div>`;

  const tierTagCls = r.priority_tier === 'P1_HIGH_RISK' ? 'p1' : (r.priority_tier === 'P2_MEDIUM_CHECK' ? 'p2' : 'p3');
  const statusBadge = r.is_verified
    ? (r.human_verified_category === 'EXCLUDE_CLIENT'
      ? `<span class="tag excl">VERIFIED: EXCLUDE_CLIENT</span>`
      : `<span class="tag verified">VERIFIED: ${esc(r.human_verified_category)}</span>`)
    : `<span class="tag ${tierTagCls}">${esc(r.verification_status)}</span>`;

  const groupsHtml = ['KEEP', 'BOUNCE', 'DROP'].map(grp => {
    const items = CATEGORY_GROUPS.filter(x => x[0] === grp);
    const pills = items.map(([_, cat, hint]) => {
      const cls = [
        'cat-pill',
        cat === r.suggested_category ? 'suggested' : '',
        cat === pendingSelection ? 'pending-pick' : '',
        cat === r.human_verified_category ? 'chosen' : ''
      ].join(' ');
      return `<button class="${cls}" title="${esc(hint)}" onclick="pickCategory('${esc(cat)}')">${esc(cat)}</button>`;
    }).join('');
    return `<div class="cat-group"><div class="cat-group-title">${grp}</div><div class="cat-pills">${pills}</div></div>`;
  }).join('');

  const pendingBarHtml = pendingSelection ? `
    <div class="pending-bar">
      <span>Selected category: <b>${esc(pendingSelection)}</b> (not saved until confirmed)</span>
      <div style="display:flex;gap:8px">
        <button class="confirm-btn" id="confirmBtn" onclick="submitDecision('${esc(pendingSelection)}')">✓ Confirm "${esc(pendingSelection)}" [S]</button>
        <button onclick="pendingSelection=null;renderWorkspace()">Cancel</button>
      </div>
    </div>
  ` : '';

  document.getElementById('workspace').innerHTML = `
    ${banners}
    <div class="card">
      <div>${statusBadge}<span class="tag cat">Qwen 3.5 4B Suggestion: ${esc(r.suggested_category)}</span></div>
      <div class="email-subject-hero">${esc(r.subject || '(no subject)')}</div>
      <div class="kv-grid">
        <div class="k">Key</div><div class="v"><code>${esc(r.key)}</code></div>
        <div class="k">From</div><div class="v"><b>${esc(r.from_address || '(missing)')}</b></div>
        <div class="k">To</div><div class="v">${esc(r.to_addresses || '(missing)')}</div>
        <div class="k">Model Reason</div><div class="v">${esc(r.classification_reason)}</div>
      </div>
    </div>

    <div class="card">
      <div class="body-header">
        <span style="font-size:12px;color:var(--muted);font-weight:700">FULL EMAIL BODY (${r.body.length} chars)</span>
        <button style="padding:3px 9px;font-size:11.5px" onclick="toggleMono()">${monoMode ? 'Switch to Readable Sans' : 'Switch to Monospace'}</button>
      </div>
      <div class="body-box ${monoMode ? 'mono' : ''}">${formatBodyHtml(r.body)}</div>
    </div>

    <div class="card action-panel">
      <div class="action-row">
        <label style="font-size:12px;color:var(--muted);flex:1">Unsure / Review Note:
          <input type="text" id="unsureInput" value="${esc(r.unsure_note)}" style="width:100%;margin-top:4px" placeholder="Optional explanation or uncertainty note..." />
        </label>
      </div>
      ${pendingBarHtml}
      <div class="action-row">
        <button class="primary" id="approveBtn" onclick="submitDecision('${esc(r.suggested_category)}')">✓ Approve Suggested (${esc(r.suggested_category)}) [A]</button>
        <button class="danger" id="exclBtn" onclick="pickCategory('EXCLUDE_CLIENT')">✖ Select EXCLUDE_CLIENT [X]</button>
        <button class="warn" onclick="moveStep(1)">Skip / Next [J / →]</button>
        <button onclick="moveStep(-1)">◀ Prev [K / ←]</button>
        ${r.is_verified ? `<button onclick="submitDecision('__RESET__')">↺ Reset Pending [R]</button>` : ''}
      </div>
      <div style="font-size:12px;color:var(--muted)">Step 1: Click a category below (hover for definition) → Step 2: Click <b>Confirm</b> (or press <kbd>S</kbd>):</div>
      ${groupsHtml}
      <div class="shortcuts">
        Safe Shortcuts (after ${MIN_DWELL_SEC}s reading dwell; <b>Enter disabled</b>): <kbd>A</kbd> Approve Suggested • <kbd>S</kbd> Confirm Selected Category • <kbd>X</kbd> Select EXCLUDE_CLIENT • <kbd>J</kbd>/<kbd>→</kbd> Next • <kbd>K</kbd>/<kbd>←</kbd> Prev • <kbd>U</kbd> Edit Note • <kbd>R</kbd> Reset
      </div>
    </div>
  `;
  updateDwellUI();
}

function moveStep(delta) {
  const slice = getBatchSlice();
  if (!slice.length) return;
  const idx = slice.findIndex(r => r.key === currentKey);
  const nextIdx = idx + delta;
  if (nextIdx >= 0 && nextIdx < slice.length) {
    currentKey = slice[nextIdx].key;
    resetDwellTimer();
    renderBatch();
  } else if (delta > 0) {
    nextBatch();
  } else {
    prevBatch();
  }
}

async function submitDecision(decision) {
  if (!currentKey) return;
  const dur = Number(elapsedSec().toFixed(2));
  if (decision !== '__RESET__' && dur < MIN_DWELL_SEC) {
    showToast(`Please read email for at least ${MIN_DWELL_SEC}s before verifying (${dur.toFixed(1)}s elapsed).`);
    return;
  }
  const noteEl = document.getElementById('unsureInput');
  const note = noteEl ? noteEl.value : null;

  const slice = getBatchSlice();
  const curIdx = slice.findIndex(r => r.key === currentKey);
  const nextCandidate = slice.slice(curIdx + 1).find(r => !r.is_verified) || slice[curIdx + 1] || slice[0];
  const nextKeyHint = nextCandidate && nextCandidate.key !== currentKey ? nextCandidate.key : null;

  const res = await fetch('/api/decide', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ key: currentKey, decision, unsure_note: note, review_duration_sec: dur })
  });
  const data = await res.json();
  if (!res.ok) {
    showToast('Error: ' + (data.error || 'Failed to save'));
    return;
  }

  const updated = data.row;
  const idx = ALL_ROWS.findIndex(x => x.key === updated.key);
  if (idx >= 0) ALL_ROWS[idx] = updated;
  STATS = data.stats;
  renderStats();
  if (nextKeyHint) {
    currentKey = nextKeyHint;
    resetDwellTimer();
  }
  pendingSelection = null;
  applyFilters(false);
  showToast(`Saved ${updated.key} → ${updated.human_verified_category || 'pending'} (${dur.toFixed(1)}s)`);
}

async function exportVerified() {
  const res = await fetch('/api/export', { method: 'POST' });
  const data = await res.json();
  if (!res.ok) {
    showToast('Export error: ' + (data.error || 'failed'), 4000);
    return;
  }
  const msg = data.is_complete
    ? `Exported ALL ${data.exported_verified_count} verified rows (+ ${data.excluded_client_count} client exclusions).`
    : `Exported ${data.exported_verified_count} verified rows ONLY (${data.unreviewed_skipped_count} unreviewed skipped).`;
  showToast(msg, 4500);
}

document.getElementById('filterMode').addEventListener('change', () => applyFilters(true));
document.getElementById('groupMode').addEventListener('change', () => applyFilters(true));
document.getElementById('batchSize').addEventListener('change', () => applyFilters(true));
document.getElementById('searchBox').addEventListener('input', () => applyFilters(true));

document.addEventListener('keydown', (e) => {
  const tag = (e.target && e.target.tagName) || '';
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') {
    if (e.key === 'Escape') e.target.blur();
    return;
  }
  if (!currentKey) return;
  const r = ALL_ROWS.find(x => x.key === currentKey);
  if (!r) return;

  const k = e.key.toLowerCase();
  if (k === 'a') {
    e.preventDefault();
    submitDecision(r.suggested_category);
  } else if (k === 's' && pendingSelection) {
    e.preventDefault();
    submitDecision(pendingSelection);
  } else if (k === 'x') {
    e.preventDefault();
    pickCategory('EXCLUDE_CLIENT');
  } else if (k === 'j' || e.key === 'ArrowRight' || e.key === 'ArrowDown') {
    e.preventDefault();
    moveStep(1);
  } else if (k === 'k' || e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
    e.preventDefault();
    moveStep(-1);
  } else if (k === 'u') {
    e.preventDefault();
    const el = document.getElementById('unsureInput');
    if (el) el.focus();
  } else if (k === 'r' && r.is_verified) {
    e.preventDefault();
    submitDecision('__RESET__');
  }
});

fetchState();
</script>
</body>
</html>
"""


def enrich_row(row: dict[str, str], anomaly_map: dict[str, dict[str, str]] | None = None) -> dict[str, object]:
    meta = review_core.compute_triage_metadata(row)
    enriched: dict[str, object] = dict(row)
    enriched.update(meta)
    enriched["is_verified"] = review_core.is_row_human_verified(row)
    anom = (anomaly_map or {}).get(row["key"])
    enriched["is_anomaly"] = bool(anom)
    enriched["anomaly_type"] = anom["anomaly_type"] if anom else ""
    enriched["anomaly_hint"] = anom["check_hint"] if anom else ""
    return enriched


class ReviewHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return

    def _send_json(self, status: int, payload: object) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            html_bytes = HTML_PAGE.replace(
                "__CATEGORY_GROUPS_JSON__", json.dumps(CATEGORY_GROUPS)
            ).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html_bytes)))
            self.end_headers()
            self.wfile.write(html_bytes)
            return

        if parsed.path == "/api/state":
            _, rows = review_core.load_review_rows()
            review_core.ensure_preexisting_audit_entries(rows, "review_ui_web")
            anomaly_map = review_core.load_anomaly_map()
            self._send_json(
                HTTPStatus.OK,
                {
                    "rows": [enrich_row(r, anomaly_map) for r in rows],
                    "stats": review_core.compute_stats(rows),
                },
            )
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON"})
            return

        if parsed.path == "/api/decide":
            try:
                dur = payload.get("review_duration_sec")
                dur_val = float(dur) if dur is not None else None
                res = review_core.apply_decision(
                    key=str(payload["key"]),
                    decision=str(payload["decision"]),
                    unsure_note=payload.get("unsure_note"),
                    reviewer_tool="review_ui_web",
                    review_duration_sec=dur_val,
                )
                anomaly_map = review_core.load_anomaly_map()
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "row": enrich_row(res["row"], anomaly_map),  # type: ignore[arg-type]
                        "stats": res["stats"],
                    },
                )
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        if parsed.path == "/api/export":
            try:
                res = review_core.export_verified_review(require_complete=False)
                self._send_json(HTTPStatus.OK, res)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})


def main() -> None:
    parser = argparse.ArgumentParser(description="Batch-based web UI for Enron email verification")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    _, rows = review_core.load_review_rows()
    review_core.ensure_preexisting_audit_entries(rows, "review_ui_web")
    stats = review_core.compute_stats(rows)

    server = ThreadingHTTPServer((args.host, args.port), ReviewHandler)
    url = f"http://{args.host}:{args.port}"
    print(f"Batch Review UI running at {url}")
    print(f"Loaded {stats['total']} rows | Verified: {stats['verified_total']} | Remaining: {stats['remaining']}")
    print("Press Ctrl+C to stop.")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
