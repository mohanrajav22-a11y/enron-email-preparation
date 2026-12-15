"""
Batch-Based Local Web Review Interface for Enron Email Classification

Uses Python's built-in http.server (zero external dependencies) and shares
scripts/review_core.py for atomic persistence, confidence-based triage
prioritization, similarity grouping, audit trail logging, and safe export.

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

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Enron Email Batch Verification Workbench</title>
<style>
  :root {
    --bg: #0f172a;
    --panel: #1e293b;
    --panel-2: #162032;
    --border: #334155;
    --text: #e2e8f0;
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
    background: var(--bg); color: var(--text); line-height: 1.45;
  }
  header {
    background: var(--panel-2); border-bottom: 1px solid var(--border);
    padding: 12px 20px; display: flex; flex-wrap: wrap; gap: 14px;
    align-items: center; justify-content: space-between;
  }
  .title-block h1 { margin: 0; font-size: 18px; font-weight: 700; }
  .title-block .sub { font-size: 12px; color: var(--muted); }
  .stats-strip {
    display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
  }
  .stat-pill {
    background: var(--panel); border: 1px solid var(--border);
    padding: 5px 10px; border-radius: 8px; font-size: 12px;
  }
  .stat-pill b { color: var(--accent); }
  .progress-wrap {
    width: 100%; height: 6px; background: #0b1220;
  }
  .progress-fill {
    height: 100%; background: linear-gradient(90deg, var(--ok), var(--accent));
    width: 0%; transition: width 0.25s ease;
  }
  .toolbar {
    background: var(--panel); border-bottom: 1px solid var(--border);
    padding: 10px 20px; display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
  }
  .toolbar label { font-size: 12px; color: var(--muted); display: flex; align-items: center; gap: 6px; }
  select, input[type="text"], textarea {
    background: #0f172a; color: var(--text); border: 1px solid var(--border);
    border-radius: 6px; padding: 6px 8px; font-size: 13px;
  }
  button {
    cursor: pointer; border: 1px solid var(--border); border-radius: 6px;
    padding: 7px 12px; font-size: 13px; font-weight: 600;
    background: var(--panel-2); color: var(--text);
  }
  button:hover { border-color: var(--accent); }
  button.primary { background: #166534; border-color: #22c55e; color: #fff; }
  button.primary:hover { background: #15803d; }
  button.danger { background: #7f1d1d; border-color: #ef4444; color: #fff; }
  button.danger:hover { background: #991b1b; }
  button.warn { background: #78350f; border-color: #f59e0b; color: #fff; }
  button.accent { background: #075985; border-color: #38bdf8; color: #fff; }

  .main {
    display: grid; grid-template-columns: 330px 1fr; height: calc(100vh - 132px);
  }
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
    margin-bottom: 6px; cursor: pointer; background: var(--panel);
    font-size: 12px;
  }
  .batch-item.active { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }
  .batch-item.verified { border-left: 4px solid var(--ok); opacity: 0.85; }
  .batch-item.excluded { border-left: 4px solid var(--danger); opacity: 0.82; }
  .batch-item.p1 { border-left: 4px solid var(--warn); }
  .batch-item .row-top { display: flex; justify-content: space-between; gap: 6px; font-weight: 600; }
  .batch-item .subj {
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 2px;
  }
  .batch-item .meta { color: var(--muted); font-size: 11px; margin-top: 2px; }

  .workspace {
    overflow-y: auto; padding: 16px 22px; display: flex; flex-direction: column; gap: 14px;
  }
  .banner {
    padding: 10px 14px; border-radius: 8px; font-size: 13px; border: 1px solid;
  }
  .banner.client { background: rgba(239, 68, 68, 0.14); border-color: var(--danger); color: #fecaca; }
  .banner.uncertain { background: rgba(245, 158, 11, 0.14); border-color: var(--warn); color: #fde68a; }
  .banner.info { background: rgba(56, 189, 248, 0.10); border-color: var(--accent); color: #bae6fd; }

  .card {
    background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px;
  }
  .kv-grid {
    display: grid; grid-template-columns: 110px 1fr; gap: 6px 12px; font-size: 13px;
  }
  .kv-grid .k { color: var(--muted); font-weight: 600; }
  .kv-grid .v { word-break: break-word; }

  .tag {
    display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px;
    font-weight: 700; margin-right: 6px;
  }
  .tag.p1 { background: #78350f; color: #fde68a; }
  .tag.p2 { background: #1e3a8a; color: #bfdbfe; }
  .tag.p3 { background: #1f2937; color: #cbd5e1; }
  .tag.cat { background: #312e81; color: #ddd6fe; }
  .tag.verified { background: #14532d; color: #bbf7d0; }
  .tag.excl { background: #7f1d1d; color: #fecaca; }

  .body-box {
    background: #0b1220; border: 1px solid var(--border); border-radius: 8px;
    padding: 14px; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 12.5px; white-space: pre-wrap; max-height: 330px; overflow-y: auto;
    color: #e2e8f0;
  }
  .action-panel {
    display: flex; flex-direction: column; gap: 10px;
  }
  .action-row {
    display: flex; flex-wrap: wrap; gap: 8px; align-items: center;
  }
  .cat-pills {
    display: flex; flex-wrap: wrap; gap: 6px;
  }
  .cat-pill {
    padding: 5px 9px; font-size: 12px; border-radius: 6px; border: 1px solid var(--border);
    background: #0f172a; color: var(--text); cursor: pointer;
  }
  .cat-pill:hover { border-color: var(--accent); }
  .cat-pill.suggested { border-color: var(--purple); }
  .cat-pill.chosen { background: #166534; border-color: #22c55e; color: #fff; }
  .shortcuts { font-size: 11.5px; color: var(--muted); }
  kbd {
    background: #0f172a; border: 1px solid var(--border); border-radius: 4px;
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
    <h1>Enron Email Batch Verification Workbench</h1>
    <div class="sub">Individual human confirmation required for every record • Auto-saved + audit-logged</div>
  </div>
  <div class="stats-strip" id="statsStrip">Loading...</div>
</header>
<div class="progress-wrap"><div class="progress-fill" id="progressFill"></div></div>

<div class="toolbar">
  <label>Queue:
    <select id="filterMode">
      <option value="unverified">Unverified Only</option>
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
  <button class="accent" onclick="exportVerified()" title="Export strictly human-verified rows only">Export Verified CSV</button>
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
const CATEGORIES = __CATEGORIES_JSON__;
let ALL_ROWS = [];
let STATS = {};
let FILTERED = [];
let currentBatch = 0;
let currentKey = null;

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({
    '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'
  }[c]));
}

function showToast(msg, ms=2600) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.style.display = 'block';
  clearTimeout(t._timer);
  t._timer = setTimeout(() => { t.style.display = 'none'; }, ms);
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
  const pct = s.total ? Math.round((s.verified_total / s.total) * 1000) / 10 : 0;
  document.getElementById('progressFill').style.width = pct + '%';
  document.getElementById('statsStrip').innerHTML = `
    <span class="stat-pill">Verified: <b>${s.verified_total}/${s.total}</b> (${pct}%)</span>
    <span class="stat-pill">Included: <b>${s.verified_included}</b></span>
    <span class="stat-pill">Excluded Client: <b>${s.excluded_client}</b></span>
    <span class="stat-pill">Remaining: <b>${s.remaining}</b></span>
    <span class="stat-pill">P1 Left: <b>${(s.tier_remaining||{}).P1_HIGH_RISK || 0}</b></span>
    <span class="stat-pill">Changed: <b>${s.changed_from_suggested}</b></span>
  `;
}

function applyFilters(resetBatch=true) {
  const fm = document.getElementById('filterMode').value;
  const gm = document.getElementById('groupMode').value;
  const q = document.getElementById('searchBox').value.trim().toLowerCase();

  let list = ALL_ROWS.filter(r => {
    if (fm === 'unverified' && r.is_verified) return false;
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
    return;
  }

  if (!slice.some(r => r.key === currentKey)) {
    const firstUnverified = slice.find(r => !r.is_verified);
    currentKey = (firstUnverified || slice[0]).key;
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

  renderWorkspace();
}

function selectKey(k) {
  currentKey = k;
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

function renderWorkspace() {
  const r = ALL_ROWS.find(x => x.key === currentKey);
  if (!r) return;

  const isClientCheck = r.verification_status === 'needs_client_exclusion_check' || r.unsure_note.includes('CONFLICT B');
  const isUncertain = r.priority_tier === 'P1_HIGH_RISK' || r.verification_status === 'needs_human_review_uncertain' || r.unsure_note;

  let banners = '';
  if (isClientCheck) {
    banners += `<div class="banner client"><b>CONFLICT B CLIENT CHECK:</b> Verify whether this external email is a true customer/client (press <b>X</b> / <code>EXCLUDE_CLIENT</code>) or an eligible vendor/partner/regulator/counsel.</div>`;
  } else if (isUncertain) {
    banners += `<div class="banner uncertain"><b>UNCERTAIN / HIGH-PRIORITY REVIEW:</b> ${esc(r.suspicious_flags.join(' • ') || r.unsure_note || 'Check full context carefully.')}</div>`;
  }
  banners += `<div class="banner info"><b>Triage Priority:</b> ${esc(r.priority_tier)} (triage score ${r.triage_confidence} — <i>triage ordering only, NOT proof of correctness</i>) • Grouped by domain <b>${esc(r.sender_domain)}</b></div>`;

  const tierTagCls = r.priority_tier === 'P1_HIGH_RISK' ? 'p1' : (r.priority_tier === 'P2_MEDIUM_CHECK' ? 'p2' : 'p3');
  const statusBadge = r.is_verified
    ? (r.human_verified_category === 'EXCLUDE_CLIENT'
      ? `<span class="tag excl">VERIFIED: EXCLUDE_CLIENT</span>`
      : `<span class="tag verified">VERIFIED: ${esc(r.human_verified_category)}</span>`)
    : `<span class="tag ${tierTagCls}">${esc(r.verification_status)}</span>`;

  const pillsHtml = CATEGORIES.map((c, idx) => {
    const cls = [
      'cat-pill',
      c === r.suggested_category ? 'suggested' : '',
      c === r.human_verified_category ? 'chosen' : ''
    ].join(' ');
    const hk = idx < 9 ? `[${idx+1}] ` : '';
    return `<button class="${cls}" onclick="submitDecision('${esc(c)}')">${hk}${esc(c)}</button>`;
  }).join('');

  document.getElementById('workspace').innerHTML = `
    ${banners}
    <div class="card">
      <div style="margin-bottom:8px">${statusBadge}<span class="tag cat">Suggested: ${esc(r.suggested_category)}</span></div>
      <div class="kv-grid">
        <div class="k">Key</div><div class="v"><code>${esc(r.key)}</code></div>
        <div class="k">From</div><div class="v">${esc(r.from_address || '(missing)')}</div>
        <div class="k">To</div><div class="v">${esc(r.to_addresses || '(missing)')}</div>
        <div class="k">Subject</div><div class="v"><b>${esc(r.subject || '(no subject)')}</b></div>
        <div class="k">AI Reason</div><div class="v">${esc(r.classification_reason)}</div>
      </div>
    </div>

    <div class="card">
      <div style="font-size:12px;color:var(--muted);margin-bottom:6px;font-weight:600">FULL EMAIL BODY</div>
      <div class="body-box">${esc(r.body)}</div>
    </div>

    <div class="card action-panel">
      <div class="action-row">
        <label style="font-size:12px;color:var(--muted);flex:1">Unsure / Review Note:
          <input type="text" id="unsureInput" value="${esc(r.unsure_note)}" style="width:100%;margin-top:4px" placeholder="Optional explanation or uncertainty note..." />
        </label>
      </div>
      <div class="action-row">
        <button class="primary" onclick="submitDecision('${esc(r.suggested_category)}')">✓ Approve Suggested (${esc(r.suggested_category)}) [A / Enter]</button>
        <button class="danger" onclick="submitDecision('EXCLUDE_CLIENT')">✖ EXCLUDE_CLIENT [X]</button>
        <button class="warn" onclick="moveStep(1)">Skip / Next [J / →]</button>
        <button onclick="moveStep(-1)">◀ Prev [K / ←]</button>
        ${r.is_verified ? `<button onclick="submitDecision('__RESET__')">↺ Reset Pending [R]</button>` : ''}
      </div>
      <div style="font-size:12px;color:var(--muted);margin-top:4px">Or click any category to assign & confirm individually:</div>
      <div class="cat-pills">${pillsHtml}</div>
      <div class="shortcuts">
        Shortcuts: <kbd>A</kbd> / <kbd>Enter</kbd> Approve • <kbd>1</kbd>-<kbd>9</kbd> Change to category 1-9 • <kbd>X</kbd> EXCLUDE_CLIENT • <kbd>J</kbd>/<kbd>→</kbd> Next • <kbd>K</kbd>/<kbd>←</kbd> Prev • <kbd>U</kbd> Edit Note • <kbd>R</kbd> Reset
      </div>
    </div>
  `;
}

function moveStep(delta) {
  const slice = getBatchSlice();
  if (!slice.length) return;
  const idx = slice.findIndex(r => r.key === currentKey);
  const nextIdx = idx + delta;
  if (nextIdx >= 0 && nextIdx < slice.length) {
    currentKey = slice[nextIdx].key;
    renderBatch();
  } else if (delta > 0) {
    nextBatch();
  } else {
    prevBatch();
  }
}

async function submitDecision(decision) {
  if (!currentKey) return;
  const noteEl = document.getElementById('unsureInput');
  const note = noteEl ? noteEl.value : null;

  // Determine next target BEFORE updating list (in case filter is 'unverified')
  const slice = getBatchSlice();
  const curIdx = slice.findIndex(r => r.key === currentKey);
  const nextCandidate = slice.slice(curIdx + 1).find(r => !r.is_verified) || slice[curIdx + 1] || slice[0];
  const nextKeyHint = nextCandidate && nextCandidate.key !== currentKey ? nextCandidate.key : null;

  const res = await fetch('/api/decide', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ key: currentKey, decision, unsure_note: note })
  });
  const data = await res.json();
  if (!res.ok) {
    showToast('Error: ' + (data.error || 'Failed to save'));
    return;
  }

  // Update local row in ALL_ROWS preserving order
  const updated = data.row;
  const idx = ALL_ROWS.findIndex(x => x.key === updated.key);
  if (idx >= 0) ALL_ROWS[idx] = updated;
  STATS = data.stats;
  renderStats();
  if (nextKeyHint) currentKey = nextKeyHint;
  applyFilters(false);
  showToast(`Saved ${updated.key} → ${updated.human_verified_category || 'pending'}`);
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
    : `Exported ${data.exported_verified_count} verified rows ONLY (${data.unreviewed_skipped_count} unreviewed skipped—never auto-verified).`;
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
  if (k === 'a' || e.key === 'Enter') {
    e.preventDefault();
    submitDecision(r.suggested_category);
  } else if (k === 'x') {
    e.preventDefault();
    submitDecision('EXCLUDE_CLIENT');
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
  } else if (/^[1-9]$/.test(e.key)) {
    e.preventDefault();
    const idx = parseInt(e.key, 10) - 1;
    if (idx < CATEGORIES.length) submitDecision(CATEGORIES[idx]);
  }
});

fetchState();
</script>
</body>
</html>
"""


def enrich_row(row: dict[str, str]) -> dict[str, object]:
    meta = review_core.compute_triage_metadata(row)
    enriched: dict[str, object] = dict(row)
    enriched.update(meta)
    enriched["is_verified"] = review_core.is_row_human_verified(row)
    return enriched


class ReviewHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return  # Keep terminal clean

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
                "__CATEGORIES_JSON__", json.dumps(review_core.APPROVED_CATEGORIES)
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
            self._send_json(
                HTTPStatus.OK,
                {
                    "rows": [enrich_row(r) for r in rows],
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
                res = review_core.apply_decision(
                    key=str(payload["key"]),
                    decision=str(payload["decision"]),
                    unsure_note=payload.get("unsure_note"),
                    reviewer_tool="review_ui_web",
                )
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "row": enrich_row(res["row"]),  # type: ignore[arg-type]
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
    print(f"Loaded {stats['total']} rows | Already verified: {stats['verified_total']} | Remaining: {stats['remaining']}")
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
