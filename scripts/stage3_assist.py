"""
Stage 3: Strategic Candidate Selection & Ollama (qwen3.5:4b) Classification Assistance

Uses local Ollama model qwen3.5:4b (http://127.0.0.1:11434/api/chat, think=False,
format="json", temperature=0.0) reading full email context (From, To, Subject, Body)
to produce suggested_category, classification_reason, and uncertainty/Conflict-B flags.

Leaves human_verified_category 100% blank until genuine manual human verification.

Modes:
  --mode reclassify-existing   Archive Pass 1 and re-classify all rows in
                               review/email_classification_review.csv using qwen3.5:4b.
  --mode select                Select ~727 strategic candidates from cleaned_emails.csv
                               and classify them using qwen3.5:4b.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

csv.field_size_limit(10**7)

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import review_core  # noqa: E402

BASE_DIR = SCRIPT_DIR.parent
CLEANED_CSV = BASE_DIR / "work" / "stage2" / "cleaned_emails.csv"
REVIEW_CSV = BASE_DIR / "review" / "email_classification_review.csv"
CACHE_JSONL = BASE_DIR / "work" / "stage3" / "qwen35_4b_cache.jsonl"
REPORT_DIR = BASE_DIR / "reports" / "stage3"

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
OLLAMA_MODEL = "qwen3.5:4b"
SEED = 42

ALLOWED_SET = set(review_core.APPROVED_CATEGORIES)

SYSTEM_PROMPT = """You are an expert email classification analyst for the Enron Email Corpus.
Classify each received email into EXACTLY ONE category from this 16-category list (client_or_customer_conversation is disallowed per project policy; instead set client_check=true if the sender appears to be an Enron retail/gas client or customer):

KEEP categories:
- colleague_conversation: Internal @enron.com person-to-person work discussion.
- vendor_or_partner_conversation: External person-to-person business email with a vendor, partner, broker, lawyer, or regulator (NOT automated alerts, NOT ads, NOT newsletters).
- personal_conversation: Personal/family/friends correspondence (NOT newsletters or work emails sent from personal domains).
- mailing_list_discussion: Human discussion/replies on a mailing list (e.g. yahoogroups, listserv).
- chain_forward_by_person: Person forwarding an article, joke, or email chain.
- institution_notice: Official company-wide HR, facilities, executive, or corporate announcement.
- workflow_notification: Automated system/IT/SAP/Concur expense/access approval/order receipt/account alert (e.g. concureworkplace.com, arsystem, ipayit, datek, register.com; NEVER use for mail delivery bounces).
- calendar_message: Real meeting invite, schedule update, cancellation, or calendar entry.
- auto_reply: Automated out-of-office / vacation reply.

BOUNCE:
- bounce: ANY mail delivery failure, Delivery Status Notification (DSN, including Delay warnings), undeliverable notice, returned mail transcript, or postmaster/mailer-daemon error.

DROP categories:
- promotion: Commercial sales offer, airline/retail promo, discount, or event advertisement (e.g. Southwest Airlines offers).
- newsletter: External or list-distributed news digest, daily market report, or bulletin (e.g. PowerMarketers, Enerfax, NYTimes, Rigzone, Carrfut), even if sent via personal ISP domains.
- phishing_scam: Deceptive credential, banking, or prize-claim scam lure.
- social_notification: Dating site, social network, or e-card notification.
- survey_request: Request asking the recipient to fill out a survey or questionnaire.
- other_junk: Other unsolicited bulk junk/spam.

Rules:
1. Read From, To, Subject, and Body carefully — never classify from domain or subject alone.
2. Return ONLY valid JSON with exact keys:
   {"category": "<one of the 16 categories>", "reason": "<1-2 concise sentences citing email evidence>", "uncertain": true/false, "unsure_note": "<short note if uncertain or borderline, else empty string>", "client_check": true/false}"""

_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call_ollama_qwen(row: dict[str, str], folder_hint: str = "") -> dict[str, object]:
    from_excerpt = (row.get("from_address") or "").strip()[:300]
    raw_to = (row.get("to_addresses") or "").strip()
    to_count = len([x for x in raw_to.split(";") if x.strip()]) if raw_to else 0
    to_excerpt = raw_to[:400] + (f" ... [total {to_count} recipients]" if len(raw_to) > 400 else "")
    subj_excerpt = (row.get("subject") or "").strip()[:300]
    body_excerpt = (row.get("body") or "").strip()[:2000]
    user_prompt = (
        f"Key: {row.get('key', '')}\n"
        f"Folder hint: {folder_hint}\n"
        f"From: {from_excerpt}\n"
        f"To: {to_excerpt}\n"
        f"Subject: {subj_excerpt}\n"
        f"Body:\n{body_excerpt}"
    )
    payload = {
        "model": OLLAMA_MODEL,
        "keep_alive": "30m",
        "stream": False,
        "think": False,
        "format": "json",
        "options": {"temperature": 0.0, "num_predict": 160, "num_ctx": 8192},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }

    last_err = ""
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                OLLAMA_URL,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with _NO_PROXY_OPENER.open(req, timeout=120) as resp:
                outer = json.loads(resp.read().decode("utf-8"))
            raw_content = (outer.get("message") or {}).get("content", "").strip()
            parsed = json.loads(raw_content)

            cat = str(parsed.get("category", "")).strip()
            if cat == "client_or_customer_conversation":
                cat = "vendor_or_partner_conversation"
                parsed["client_check"] = True
            if cat not in ALLOWED_SET:
                raise ValueError(f"Invalid category returned by model: {cat!r}")

            reason = " ".join(str(parsed.get("reason", "")).split())
            if not reason:
                reason = f"Classified as {cat} by {OLLAMA_MODEL} from email context."
            uncertain = bool(parsed.get("uncertain", False))
            unsure_note = " ".join(str(parsed.get("unsure_note", "")).split())
            client_check = bool(parsed.get("client_check", False))
            if uncertain and not unsure_note:
                unsure_note = "Model flagged borderline context for human review."
            if client_check and "CONFLICT B" not in unsure_note:
                unsure_note = (
                    "CONFLICT B CHECK: Model flagged possible client/customer context; verify vendor/partner/regulator vs client."
                )

            return {
                "key": row["key"],
                "category": cat,
                "reason": reason,
                "uncertain": uncertain,
                "unsure_note": unsure_note,
                "client_check": client_check,
                "model": OLLAMA_MODEL,
            }
        except Exception as exc:
            last_err = str(exc)
            time.sleep(0.5)

    raise RuntimeError(f"Ollama classification failed for {row.get('key')}: {last_err}")


def load_cache() -> dict[str, dict[str, object]]:
    cache: dict[str, dict[str, object]] = {}
    if CACHE_JSONL.exists():
        with open(CACHE_JSONL, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                cache[obj["key"]] = obj
    return cache


def append_cache(entry: dict[str, object]) -> None:
    CACHE_JSONL.parent.mkdir(parents=True, exist_ok=True)
    with open(CACHE_JSONL, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def reclassify_existing(limit: int | None, reset_verified: bool) -> None:
    archive_dir = review_core.archive_pass1_before_recheck()
    print(f"Pass 1 archive preserved at: {archive_dir}")

    fieldnames, rows = review_core.load_review_rows()
    cleaned_hints: dict[str, dict[str, str]] = {}
    if CLEANED_CSV.exists():
        with open(CLEANED_CSV, "r", encoding="utf-8", newline="") as f:
            cleaned_hints = {r["key"]: r for r in csv.DictReader(f)}

    cache = load_cache()
    target_rows = rows[:limit] if limit is not None else rows
    total = len(target_rows)
    start_t = time.monotonic()
    new_calls = 0

    for idx, r in enumerate(target_rows, 1):
        key = r["key"]
        if key not in cache:
            c_meta = cleaned_hints.get(key, {})
            hint = f"{c_meta.get('folder_group', '')}/{c_meta.get('subpath', '')}".strip("/")
            res = call_ollama_qwen(r, folder_hint=hint)
            append_cache(res)
            cache[key] = res
            new_calls += 1

        if idx % 20 == 0 or idx == total:
            elapsed = time.monotonic() - start_t
            rate = new_calls / elapsed if (elapsed > 0 and new_calls > 0) else 0.0
            rem_calls = sum(1 for x in target_rows[idx:] if x["key"] not in cache)
            eta_min = (rem_calls / rate / 60) if rate > 0 else 0.0
            print(f"[{idx}/{total}] cached={len(cache)} new={new_calls} elapsed={elapsed:.1f}s eta={eta_min:.1f}m")

    if limit is not None and limit < len(rows):
        print(f"Dry-run limit={limit} finished without overwriting full review CSV.")
        for r in target_rows:
            c = cache[r["key"]]
            print(f"  {r['key']} | old={r['suggested_category']} -> qwen={c['category']} | {c['reason'][:80]}")
        return

    # Apply Qwen predictions to all 727 rows and reset verification for genuine Pass 2 review
    for r in rows:
        c = cache[r["key"]]
        c_meta = cleaned_hints.get(r["key"], {})
        flag_client = bool(c["client_check"]) or c_meta.get("client_review_flag") == "needs_client_exclusion_check"

        r["suggested_category"] = str(c["category"])
        r["classification_reason"] = str(c["reason"])
        unsure = str(c["unsure_note"]).strip()
        if flag_client and "CONFLICT B" not in unsure:
            unsure = "CONFLICT B CHECK: Verify whether external sender is vendor/partner/regulator/counsel (KEEP) or client/customer (EXCLUDE)."
        r["unsure_note"] = unsure

        if reset_verified:
            r["human_verified_category"] = ""
            if flag_client:
                r["verification_status"] = "needs_client_exclusion_check"
            elif bool(c["uncertain"]) or unsure:
                r["verification_status"] = "needs_human_review_uncertain"
            else:
                r["verification_status"] = "recheck_required"

    review_core.atomic_save_review_rows(fieldnames, rows)
    if reset_verified:
        review_core.append_audit_event(
            key="__PASS2_RESET__",
            suggested_category="",
            prev_cat="pass1_archived",
            prev_status="pass1_complete",
            new_cat="",
            new_status="recheck_required",
            unsure_note=f"Reset {len(rows)} rows with {OLLAMA_MODEL} suggestions for genuine Pass 2 verification.",
            action="pass2_reset_for_qwen_recheck",
            reviewer_tool=f"stage3_assist ({OLLAMA_MODEL})",
        )

    write_reports(rows, cleaned_hints, elapsed_total=time.monotonic() - start_t)


def write_reports(
    review_rows: list[dict[str, str]],
    cleaned_hints: dict[str, dict[str, str]],
    elapsed_total: float,
) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    sel_counts = Counter(r["suggested_category"] for r in review_rows)
    status_counts = Counter(r["verification_status"] for r in review_rows)

    all_17 = ["client_or_customer_conversation"] + review_core.APPROVED_CATEGORIES
    cand_summary = [
        {
            "category": c,
            "deduped_eligible_pool_count": len(cleaned_hints) if cleaned_hints else "",
            "selected_for_human_review": sel_counts[c],
        }
        for c in all_17
    ]
    with open(REPORT_DIR / "stage3_candidate_summary.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["category", "deduped_eligible_pool_count", "selected_for_human_review"])
        w.writeheader()
        w.writerows(cand_summary)

    summary_md = f"""# Stage 3 Summary (Pass 2): Ollama `{OLLAMA_MODEL}` Classification Assistance

- **Model**: `{OLLAMA_MODEL}` via local Ollama (`{OLLAMA_URL}`, `think=False`, `format="json"`, `temperature=0.0`).
- **Review file**: `review/email_classification_review.csv` (**{len(review_rows)}** rows).
- **Human verification status**: `human_verified_category` reset to **0 / {len(review_rows)}** pending genuine Pass 2 manual review.
- **Elapsed inference runtime**: `{elapsed_total:.1f}s` (cached at `work/stage3/qwen35_4b_cache.jsonl`).
- **Verification queue breakdown**:
  - `recheck_required`: {status_counts.get('recheck_required', 0)}
  - `needs_human_review_uncertain`: {status_counts.get('needs_human_review_uncertain', 0)}
  - `needs_client_exclusion_check`: {status_counts.get('needs_client_exclusion_check', 0)}

## Suggested Category Distribution (`{OLLAMA_MODEL}`)
| Category | Suggested Count |
| :--- | ---: |
""" + "\n".join(f"| `{c}` | {sel_counts[c]} |" for c in all_17)
    (REPORT_DIR / "stage3_summary.md").write_text(summary_md, encoding="utf-8")

    print("\n=== STAGE 3 (OLLAMA qwen3.5:4b) COMPLETE ===")
    print("Verification statuses:", dict(status_counts))
    for c in all_17:
        print(f"  {c:34s} {sel_counts[c]:4d}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 3 Ollama qwen3.5:4b email classification assistant")
    parser.add_argument(
        "--mode",
        choices=["reclassify-existing"],
        default="reclassify-existing",
        help="Reclassify existing 727 review rows with Ollama qwen3.5:4b",
    )
    parser.add_argument("--limit", type=int, default=None, help="Dry-run limit on number of rows")
    parser.add_argument(
        "--reset-verified",
        action="store_true",
        help="Archive Pass 1 and reset human_verified_category for genuine Pass 2 manual verification",
    )
    args = parser.parse_args()

    if args.mode == "reclassify-existing":
        reclassify_existing(limit=args.limit, reset_verified=args.reset_verified)


if __name__ == "__main__":
    main()
