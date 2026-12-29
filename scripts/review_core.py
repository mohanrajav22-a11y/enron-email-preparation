"""
Shared Review Core for Enron Email Manual Verification

Provides:
- Non-destructive loading and atomic saving of review/email_classification_review.csv
- Preservation of all existing human_verified_category decisions unless explicitly reset
- Append-only audit trail at review/review_audit_trail.csv with review_duration_sec
- Confidence-based triage prioritization (for review ordering ONLY; never proof of correctness)
- Similarity grouping metadata (category, sender domain, subject stem)
- Safe verified-only export guarding against unreviewed records
"""

from __future__ import annotations

import csv
import datetime as dt
import os
import re
import shutil
from collections import Counter
from pathlib import Path

csv.field_size_limit(10**7)

BASE_DIR = Path(__file__).resolve().parent.parent
REVIEW_CSV = BASE_DIR / "review" / "email_classification_review.csv"
AUDIT_TRAIL_CSV = BASE_DIR / "review" / "review_audit_trail.csv"
VERIFIED_EXPORT_CSV = BASE_DIR / "review" / "email_classification_review_verified.csv"
CLIENT_EXCLUDED_EXPORT_CSV = BASE_DIR / "reports" / "stage3" / "verified_client_exclusions.csv"
PASS1_ARCHIVE_DIR = BASE_DIR / "reports" / "stage3" / "pass1_archive"
ANOMALY_CHECK_CSV = BASE_DIR / "reports" / "stage4_anomaly_check.csv"

EXPECTED_COLUMNS = [
    "key",
    "subject",
    "body",
    "from_address",
    "to_addresses",
    "suggested_category",
    "classification_reason",
    "human_verified_category",
    "verification_status",
    "unsure_note",
]

APPROVED_CATEGORIES = [
    "colleague_conversation",
    "vendor_or_partner_conversation",
    "personal_conversation",
    "mailing_list_discussion",
    "chain_forward_by_person",
    "institution_notice",
    "workflow_notification",
    "calendar_message",
    "auto_reply",
    "bounce",
    "promotion",
    "newsletter",
    "phishing_scam",
    "social_notification",
    "survey_request",
    "other_junk",
]

EXCLUDE_MARKER = "EXCLUDE_CLIENT"

RARE_OR_HIGH_RISK_CATS = {
    "bounce",
    "auto_reply",
    "phishing_scam",
    "survey_request",
    "mailing_list_discussion",
    "other_junk",
}

BORDERLINE_CATS = {
    "calendar_message",
    "workflow_notification",
    "chain_forward_by_person",
    "personal_conversation",
    "institution_notice",
    "promotion",
    "newsletter",
}

AUDIT_FIELDS = [
    "timestamp_utc",
    "key",
    "suggested_category",
    "previous_verified_category",
    "previous_status",
    "new_verified_category",
    "new_status",
    "unsure_note",
    "action",
    "reviewer_tool",
    "review_duration_sec",
]


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_review_rows() -> tuple[list[str], list[dict[str, str]]]:
    if not REVIEW_CSV.exists():
        raise FileNotFoundError(f"Missing review file: {REVIEW_CSV}")
    with open(REVIEW_CSV, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        if fieldnames != EXPECTED_COLUMNS:
            raise ValueError(f"Unexpected review CSV columns: {fieldnames}")
        rows = list(reader)
    return fieldnames, rows


def atomic_save_review_rows(fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    tmp_path = REVIEW_CSV.with_suffix(".csv.tmp")
    with open(tmp_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp_path, REVIEW_CSV)


def _upgrade_audit_schema_if_needed() -> None:
    if not AUDIT_TRAIL_CSV.exists() or AUDIT_TRAIL_CSV.stat().st_size == 0:
        return
    with open(AUDIT_TRAIL_CSV, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        existing_fields = list(reader.fieldnames or [])
        if existing_fields == AUDIT_FIELDS:
            return
        rows = list(reader)

    tmp_path = AUDIT_TRAIL_CSV.with_suffix(".csv.tmp")
    with open(tmp_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=AUDIT_FIELDS)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in AUDIT_FIELDS})
    os.replace(tmp_path, AUDIT_TRAIL_CSV)


def append_audit_event(
    key: str,
    suggested_category: str,
    prev_cat: str,
    prev_status: str,
    new_cat: str,
    new_status: str,
    unsure_note: str,
    action: str,
    reviewer_tool: str,
    review_duration_sec: float | None = None,
) -> None:
    AUDIT_TRAIL_CSV.parent.mkdir(parents=True, exist_ok=True)
    _upgrade_audit_schema_if_needed()
    write_header = not AUDIT_TRAIL_CSV.exists() or AUDIT_TRAIL_CSV.stat().st_size == 0
    dur_str = f"{review_duration_sec:.2f}" if review_duration_sec is not None else ""
    with open(AUDIT_TRAIL_CSV, "a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=AUDIT_FIELDS)
        if write_header:
            writer.writeheader()
        writer.writerow(
            {
                "timestamp_utc": utc_now_iso(),
                "key": key,
                "suggested_category": suggested_category,
                "previous_verified_category": prev_cat,
                "previous_status": prev_status,
                "new_verified_category": new_cat,
                "new_status": new_status,
                "unsure_note": unsure_note,
                "action": action,
                "reviewer_tool": reviewer_tool,
                "review_duration_sec": dur_str,
            }
        )


def ensure_preexisting_audit_entries(rows: list[dict[str, str]], reviewer_tool: str) -> int:
    logged_keys: set[str] = set()
    if AUDIT_TRAIL_CSV.exists():
        with open(AUDIT_TRAIL_CSV, "r", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                logged_keys.add(r["key"])

    added = 0
    for r in rows:
        hv = r["human_verified_category"].strip()
        if hv and r["key"] not in logged_keys:
            append_audit_event(
                key=r["key"],
                suggested_category=r["suggested_category"],
                prev_cat="",
                prev_status="preexisting",
                new_cat=hv,
                new_status=r["verification_status"],
                unsure_note=r["unsure_note"],
                action="preexisting_decision_preserved",
                reviewer_tool=reviewer_tool,
            )
            logged_keys.add(r["key"])
            added += 1
    return added


def archive_pass1_before_recheck() -> Path:
    PASS1_ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    for src in [
        REVIEW_CSV,
        AUDIT_TRAIL_CSV,
        BASE_DIR / "emails.csv",
        BASE_DIR / "reports" / "validation_report.csv",
        BASE_DIR / "reports" / "category_distribution.csv",
    ]:
        if src.exists():
            dst = PASS1_ARCHIVE_DIR / src.name
            if not dst.exists():
                shutil.copy2(src, dst)
    return PASS1_ARCHIVE_DIR


def extract_sender_domain(from_address: str) -> str:
    first = from_address.split(";")[0].strip().lower()
    if "@" in first:
        return first.split("@", 1)[1]
    return "(unknown)"


def extract_subject_stem(subject: str) -> str:
    stem = re.sub(r"^(?:re|fw|fwd)\s*:\s*", "", subject.strip(), flags=re.I)
    stem = re.sub(r"^(?:re|fw|fwd)\s*:\s*", "", stem, flags=re.I)
    return stem[:45].lower() or "(no subject)"


def compute_triage_metadata(row: dict[str, str]) -> dict[str, object]:
    cat = row["suggested_category"].strip()
    status = row["verification_status"].strip()
    unsure = row["unsure_note"].strip()
    subj = row["subject"].strip()
    body = row["body"].strip()
    dom = extract_sender_domain(row["from_address"])

    score = 0.88
    flags: list[str] = []

    if status == "needs_client_exclusion_check" or "CONFLICT B" in unsure:
        score = min(score, 0.35)
        flags.append("Conflict B client/customer check")
    if status == "needs_human_review_uncertain" or unsure:
        score -= 0.25
        flags.append("Flagged uncertain")
    if status == "recheck_required":
        score -= 0.12
        flags.append("Pass 2 re-verification required")
    if cat in RARE_OR_HIGH_RISK_CATS:
        score -= 0.15
        flags.append(f"Rare/high-risk category ({cat})")
    elif cat in BORDERLINE_CATS:
        score -= 0.08
        flags.append("Borderline context category")
    if not subj:
        score -= 0.08
        flags.append("Missing subject")
    if len(body) < 60:
        score -= 0.10
        flags.append("Very short body")
    if "-----original message-----" in body.lower() or "forwarded by" in body.lower():
        score -= 0.04
        flags.append("Threaded/forwarded content")

    score = max(0.20, min(0.92, round(score, 2)))

    if "Conflict B client/customer check" in flags or score < 0.65:
        tier = "P1_HIGH_RISK"
    elif score < 0.82:
        tier = "P2_MEDIUM_CHECK"
    else:
        tier = "P3_STANDARD"

    return {
        "triage_confidence": score,
        "priority_tier": tier,
        "suspicious_flags": flags,
        "sender_domain": dom,
        "subject_stem": extract_subject_stem(subj),
    }


def apply_decision(
    key: str,
    decision: str,
    unsure_note: str | None,
    reviewer_tool: str,
    review_duration_sec: float | None = None,
) -> dict[str, object]:
    decision_clean = decision.strip()
    valid_choices = set(APPROVED_CATEGORIES) | {EXCLUDE_MARKER, "__RESET__"}
    if decision_clean not in valid_choices:
        raise ValueError(f"Invalid verification decision: {decision_clean}")

    fieldnames, rows = load_review_rows()
    ensure_preexisting_audit_entries(rows, reviewer_tool)

    target = next((r for r in rows if r["key"] == key), None)
    if target is None:
        raise KeyError(f"Key not found in review CSV: {key}")

    prev_cat = target["human_verified_category"]
    prev_status = target["verification_status"]

    if decision_clean == "__RESET__":
        target["human_verified_category"] = ""
        note_val = unsure_note if unsure_note is not None else target["unsure_note"]
        if "CONFLICT B" in note_val:
            target["verification_status"] = "needs_client_exclusion_check"
        elif note_val.strip():
            target["verification_status"] = "needs_human_review_uncertain"
        else:
            target["verification_status"] = "pending_human_review"
        action = "reset_to_pending"
    elif decision_clean == EXCLUDE_MARKER:
        target["human_verified_category"] = EXCLUDE_MARKER
        target["verification_status"] = "excluded_confirmed_client"
        action = "exclude_client"
    else:
        target["human_verified_category"] = decision_clean
        target["verification_status"] = (
            "human_verified_approved"
            if decision_clean == target["suggested_category"]
            else "human_verified_changed"
        )
        action = "approve_suggested" if decision_clean == target["suggested_category"] else "change_category"

    if unsure_note is not None:
        target["unsure_note"] = unsure_note.strip()

    atomic_save_review_rows(fieldnames, rows)
    append_audit_event(
        key=target["key"],
        suggested_category=target["suggested_category"],
        prev_cat=prev_cat,
        prev_status=prev_status,
        new_cat=target["human_verified_category"],
        new_status=target["verification_status"],
        unsure_note=target["unsure_note"],
        action=action,
        reviewer_tool=reviewer_tool,
        review_duration_sec=review_duration_sec,
    )
    return {
        "row": target,
        "stats": compute_stats(rows),
    }


def is_row_human_verified(row: dict[str, str]) -> bool:
    hv = row["human_verified_category"].strip()
    vs = row["verification_status"].strip()
    if not hv:
        return False
    if hv == EXCLUDE_MARKER:
        return vs == "excluded_confirmed_client"
    return hv in APPROVED_CATEGORIES and vs in {"human_verified_approved", "human_verified_changed"}


def compute_duration_stats() -> dict[str, object]:
    if not AUDIT_TRAIL_CSV.exists():
        return {"timed_decisions": 0, "total_active_sec": 0.0, "avg_sec": 0.0}
    durations: list[float] = []
    with open(AUDIT_TRAIL_CSV, "r", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            val = (r.get("review_duration_sec") or "").strip()
            if val and r.get("action") in {"approve_suggested", "change_category", "exclude_client"}:
                try:
                    durations.append(float(val))
                except ValueError:
                    pass
    total_sec = round(sum(durations), 1)
    avg_sec = round(total_sec / len(durations), 1) if durations else 0.0
    return {
        "timed_decisions": len(durations),
        "total_active_sec": total_sec,
        "avg_sec": avg_sec,
    }


def compute_stats(rows: list[dict[str, str]]) -> dict[str, object]:
    total = len(rows)
    statuses = Counter(r["verification_status"] for r in rows)
    verified_rows = [r for r in rows if is_row_human_verified(r)]
    included_verified = [r for r in verified_rows if r["human_verified_category"] != EXCLUDE_MARKER]
    excluded_client = [r for r in verified_rows if r["human_verified_category"] == EXCLUDE_MARKER]
    unverified_rows = [r for r in rows if not is_row_human_verified(r)]

    tier_counts = Counter()
    tier_remaining = Counter()
    for r in rows:
        meta = compute_triage_metadata(r)
        tier = str(meta["priority_tier"])
        tier_counts[tier] += 1
        if not is_row_human_verified(r):
            tier_remaining[tier] += 1

    verified_by_cat = Counter(r["human_verified_category"] for r in included_verified)
    suggested_by_cat = Counter(r["suggested_category"] for r in rows)
    changed_count = sum(1 for r in included_verified if r["human_verified_category"] != r["suggested_category"])
    dur_stats = compute_duration_stats()

    return {
        "total": total,
        "verified_total": len(verified_rows),
        "verified_included": len(included_verified),
        "excluded_client": len(excluded_client),
        "remaining": len(unverified_rows),
        "approved_unchanged": len(included_verified) - changed_count,
        "changed_from_suggested": changed_count,
        "status_counts": dict(statuses),
        "tier_totals": dict(tier_counts),
        "tier_remaining": dict(tier_remaining),
        "verified_by_category": dict(verified_by_cat),
        "suggested_by_category": dict(suggested_by_cat),
        "duration_stats": dur_stats,
    }


def export_verified_review(require_complete: bool = False) -> dict[str, object]:
    fieldnames, rows = load_review_rows()
    unreviewed = [r for r in rows if not is_row_human_verified(r)]

    if require_complete and unreviewed:
        raise RuntimeError(
            f"Cannot export complete verified dataset: {len(unreviewed)} of {len(rows)} records are still unverified."
        )

    verified_included = [
        r for r in rows if is_row_human_verified(r) and r["human_verified_category"] != EXCLUDE_MARKER
    ]
    verified_excluded_client = [
        r for r in rows if is_row_human_verified(r) and r["human_verified_category"] == EXCLUDE_MARKER
    ]

    VERIFIED_EXPORT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(VERIFIED_EXPORT_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(verified_included)

    CLIENT_EXCLUDED_EXPORT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(CLIENT_EXCLUDED_EXPORT_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(verified_excluded_client)

    return {
        "exported_verified_path": str(VERIFIED_EXPORT_CSV),
        "exported_verified_count": len(verified_included),
        "excluded_client_path": str(CLIENT_EXCLUDED_EXPORT_CSV),
        "excluded_client_count": len(verified_excluded_client),
        "unreviewed_skipped_count": len(unreviewed),
        "is_complete": len(unreviewed) == 0,
    }


def load_anomaly_map() -> dict[str, dict[str, str]]:
    if not ANOMALY_CHECK_CSV.exists():
        return {}
    with open(ANOMALY_CHECK_CSV, "r", encoding="utf-8", newline="") as f:
        return {r["key"]: r for r in csv.DictReader(f)}
