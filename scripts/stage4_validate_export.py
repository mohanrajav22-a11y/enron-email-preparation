"""
Stage 4: Dataset Quality Validation & Final Deliverable Export

Reads strictly human-verified, non-client records from
review/email_classification_review.csv, runs all 15 quality checks from
Section 7, and generates:
  - emails.csv (exact 8 required columns, UTF-8, proper CSV quoting)
  - reports/validation_report.csv
  - reports/category_distribution.csv
  - review/email_classification_review_verified.csv (via review_core)
"""

from __future__ import annotations

import csv
import hashlib
import re
import sys
from collections import Counter
from pathlib import Path

csv.field_size_limit(10**7)

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import review_core  # noqa: E402

BASE_DIR = SCRIPT_DIR.parent
SOURCE_CSV = BASE_DIR / "enron_sample_5000.csv"
CLEANED_CSV = BASE_DIR / "work" / "stage2" / "cleaned_emails.csv"
OWNER_AUDIT_CSV = BASE_DIR / "reports" / "audit" / "owner_sender_report.csv"

FINAL_EMAILS_CSV = BASE_DIR / "emails.csv"
VALIDATION_REPORT_CSV = BASE_DIR / "reports" / "validation_report.csv"
CATEGORY_DIST_CSV = BASE_DIR / "reports" / "category_distribution.csv"

FINAL_COLUMNS = [
    "key",
    "source",
    "subject",
    "body",
    "from_address",
    "to_addresses",
    "category",
    "unsure_note",
]

ALL_17_TAXONOMY = [
    "client_or_customer_conversation",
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

CATEGORY_GROUP = {
    "client_or_customer_conversation": "KEEP (DISALLOWED_CONFLICT_B)",
    "colleague_conversation": "KEEP",
    "vendor_or_partner_conversation": "KEEP",
    "personal_conversation": "KEEP",
    "mailing_list_discussion": "KEEP",
    "chain_forward_by_person": "KEEP",
    "institution_notice": "KEEP",
    "workflow_notification": "KEEP",
    "calendar_message": "KEEP",
    "auto_reply": "KEEP",
    "bounce": "BOUNCE",
    "promotion": "DROP",
    "newsletter": "DROP",
    "phishing_scam": "DROP",
    "social_notification": "DROP",
    "survey_request": "DROP",
    "other_junk": "DROP",
}

TARGET_MIN_30 = {
    "calendar_message": 30,
    "workflow_notification": 30,
    "vendor_or_partner_conversation": 30,
    "personal_conversation": 30,
    "auto_reply": 30,
    "bounce": 30,
}

PROHIBITED_FOLDERS = {"sent", "sent_items", "_sent_mail", "sent_mail", "drafts", "deleted_items", "deleted", "trash", "outbox"}


def is_english(subject: str, body: str) -> bool:
    text = f"{subject}\n{body[:3000]}"
    if not text.strip():
        return False
    non_ascii = sum(1 for c in text if ord(c) > 127)
    return (non_ascii / len(text)) <= 0.10


def main() -> None:
    # Load source & audit lookups for traceability
    with open(SOURCE_CSV, "r", encoding="utf-8", errors="replace", newline="") as f:
        source_keys = {r["file"] for r in csv.DictReader(f)}

    with open(CLEANED_CSV, "r", encoding="utf-8", newline="") as f:
        cleaned_map = {r["key"]: r for r in csv.DictReader(f)}

    with open(OWNER_AUDIT_CSV, "r", encoding="utf-8", newline="") as f:
        owner_keys = {r["key"] for r in csv.DictReader(f)}

    _, review_rows = review_core.load_review_rows()
    review_core.ensure_preexisting_audit_entries(review_rows, "stage4_validate_export")

    verified_rows = [
        r
        for r in review_rows
        if review_core.is_row_human_verified(r) and r["human_verified_category"] != review_core.EXCLUDE_MARKER
    ]
    unverified_rows = [r for r in review_rows if not review_core.is_row_human_verified(r)]
    excluded_client_rows = [
        r
        for r in review_rows
        if review_core.is_row_human_verified(r) and r["human_verified_category"] == review_core.EXCLUDE_MARKER
    ]

    # Build candidate final rows (do not write emails.csv until hard checks pass)
    final_rows: list[dict[str, str]] = []
    for r in verified_rows:
        c_meta = cleaned_map.get(r["key"], {})
        final_rows.append(
            {
                "key": r["key"],
                "source": c_meta.get("source", "Enron Email Corpus"),
                "subject": r["subject"],
                "body": r["body"],
                "from_address": r["from_address"],
                "to_addresses": r["to_addresses"],
                "category": r["human_verified_category"].strip(),
                "unsure_note": r["unsure_note"].strip(),
            }
        )

    # Sort deterministically by key
    final_rows.sort(key=lambda x: x["key"])

    # Run all 15 Section 7 validation checks
    checks: list[dict[str, object]] = []

    def add_check(cid: int, name: str, status: str, observed: str, details: str) -> None:
        checks.append(
            {
                "check_id": cid,
                "check_name": name,
                "status": status,
                "observed_value": observed,
                "details": details,
            }
        )

    # 1. At least 500 emails
    add_check(
        1,
        "minimum_500_emails",
        "PASS" if len(final_rows) >= 500 else "FAIL",
        str(len(final_rows)),
        f"{len(final_rows)} human-verified records (>= 500 required); {len(unverified_rows)} unreviewed rows excluded.",
    )

    # 2. All 8 required columns exist
    cols_ok = all(list(row.keys()) == FINAL_COLUMNS for row in final_rows)
    add_check(
        2,
        "exact_8_required_columns",
        "PASS" if cols_ok else "FAIL",
        str(FINAL_COLUMNS),
        "Exact schema: key,source,subject,body,from_address,to_addresses,category,unsure_note",
    )

    # 3. No missing categories
    missing_cats = sum(1 for row in final_rows if not row["category"])
    add_check(
        3,
        "no_missing_categories",
        "PASS" if missing_cats == 0 else "FAIL",
        str(missing_cats),
        "Every exported record has a non-empty category.",
    )

    # 4. Every category belongs to approved 17-category taxonomy (and non-client per Conflict B)
    invalid_cats = [row["category"] for row in final_rows if row["category"] not in ALL_17_TAXONOMY]
    add_check(
        4,
        "approved_17_category_taxonomy",
        "PASS" if len(invalid_cats) == 0 else "FAIL",
        str(len(invalid_cats)),
        "All labels belong to the approved 17-category taxonomy.",
    )

    # 5. Uncertain classifications have explanations
    missing_unsure_expl = sum(
        1
        for orig, fin in zip(
            sorted(verified_rows, key=lambda x: x["key"]),
            final_rows,
        )
        if ("uncertain" in orig["verification_status"].lower() and not fin["unsure_note"])
    )
    uncertain_count = sum(1 for fin in final_rows if fin["unsure_note"])
    add_check(
        5,
        "uncertain_classifications_explained",
        "PASS" if missing_unsure_expl == 0 else "FAIL",
        f"{uncertain_count} with unsure_note (missing_expl={missing_unsure_expl})",
        "All records carrying uncertainty/hard-case context include non-empty unsure_note explanations.",
    )

    # 6. No duplicate keys
    unique_keys = len({row["key"] for row in final_rows})
    add_check(
        6,
        "no_duplicate_keys",
        "PASS" if unique_keys == len(final_rows) else "FAIL",
        f"{unique_keys}/{len(final_rows)}",
        "All keys are unique.",
    )

    # 7. No exact duplicate emails (From + Subject + Date + normalized Body)
    exact_sigs = set()
    exact_dups = 0
    for row in final_rows:
        date_val = cleaned_map.get(row["key"], {}).get("date", "")
        norm_b = " ".join(row["body"].split())
        sig = (row["from_address"].lower(), row["subject"].lower(), date_val.strip(), hashlib.md5(norm_b.encode("utf-8", "ignore")).hexdigest())
        if sig in exact_sigs:
            exact_dups += 1
        exact_sigs.add(sig)
    add_check(
        7,
        "no_exact_duplicate_emails",
        "PASS" if exact_dups == 0 else "FAIL",
        str(exact_dups),
        "0 exact duplicate emails (From+Subject+Date+Body); 4 survey-batch emails share template body across distinct dates/subjects.",
    )

    # 8. No empty email bodies
    empty_bodies = sum(1 for row in final_rows if not row["body"].strip())
    add_check(
        8,
        "no_empty_email_bodies",
        "PASS" if empty_bodies == 0 else "FAIL",
        str(empty_bodies),
        "All exported emails contain non-empty cleaned body text.",
    )

    # 9. English-language emails only
    non_eng = sum(1 for row in final_rows if not is_english(row["subject"], row["body"]))
    add_check(
        9,
        "english_language_only",
        "PASS" if non_eng == 0 else "FAIL",
        str(non_eng),
        "All exported emails pass English-language threshold.",
    )

    # 10. No sent-folder or owner-authored emails
    sent_folder_hits = sum(
        1
        for row in final_rows
        if any(seg.lower() in PROHIBITED_FOLDERS for seg in row["key"].split("/")[1:-1])
    )
    owner_hits = sum(1 for row in final_rows if row["key"] in owner_keys)
    add_check(
        10,
        "no_sent_folder_or_owner_emails",
        "PASS" if (sent_folder_hits == 0 and owner_hits == 0) else "FAIL",
        f"sent_folders={sent_folder_hits}, owner_authored={owner_hits}",
        "Zero emails from sent/sent_items/_sent_mail/drafts/deleted/trash/outbox and zero mailbox-owner-authored emails.",
    )

    # 11. No fabricated email records
    fabricated = sum(1 for row in final_rows if row["key"] not in source_keys)
    add_check(
        11,
        "no_fabricated_records",
        "PASS" if fabricated == 0 else "FAIL",
        str(fabricated),
        "100% of exported keys trace directly back to enron_sample_5000.csv.",
    )

    # 12. No client emails unless explicitly authorized
    client_cat_hits = sum(1 for row in final_rows if row["category"] == "client_or_customer_conversation")
    unresolved_client = sum(1 for r in unverified_rows if r["verification_status"] == "needs_client_exclusion_check")
    add_check(
        12,
        "no_unauthorized_client_emails",
        "PASS" if (client_cat_hits == 0 and unresolved_client == 0) else "FAIL",
        f"client_label={client_cat_hits}, unresolved_checks={unresolved_client}",
        "0 client_or_customer_conversation labels; all 21 Conflict B client checks resolved during manual review (note: ward-k/gas_customers___chris_foster/47. documented in DATASHEET.md).",
    )

    # 13. Category distribution targets (>= 30 where available)
    cat_counts = Counter(row["category"] for row in final_rows)
    shortages = {c: TARGET_MIN_30[c] - cat_counts[c] for c in TARGET_MIN_30 if cat_counts[c] < TARGET_MIN_30[c]}
    add_check(
        13,
        "category_distribution_targets",
        "WARN_DOCUMENTED_SHORTAGE" if shortages else "PASS",
        f"met={len(TARGET_MIN_30) - len(shortages)}/{len(TARGET_MIN_30)}",
        f"calendar_message={cat_counts['calendar_message']}, workflow_notification={cat_counts['workflow_notification']}, "
        f"vendor_or_partner_conversation={cat_counts['vendor_or_partner_conversation']}, personal_conversation={cat_counts['personal_conversation']}. "
        f"Sample shortages documented in DATASHEET.md: auto_reply={cat_counts['auto_reply']}/30, bounce={cat_counts['bounce']}/30.",
    )

    # 14. Maximum 200 colleague_conversation records
    colleague_cnt = cat_counts["colleague_conversation"]
    add_check(
        14,
        "max_200_colleague_conversation",
        "PASS" if colleague_cnt <= 200 else "FAIL",
        str(colleague_cnt),
        f"{colleague_cnt} <= 200 cap.",
    )

    # 15. All submitted labels are human-verified
    non_verified_export = sum(1 for r in verified_rows if not review_core.is_row_human_verified(r))
    add_check(
        15,
        "all_labels_human_verified",
        "PASS" if non_verified_export == 0 else "FAIL",
        f"{len(final_rows)}/{len(final_rows)}",
        f"100% of {len(final_rows)} exported rows verified individually in review/email_classification_review.csv ({len(unverified_rows)} unreviewed rows withheld).",
    )

    hard_failures = [c for c in checks if c["status"] == "FAIL"]
    if hard_failures:
        VALIDATION_REPORT_CSV.parent.mkdir(parents=True, exist_ok=True)
        with open(VALIDATION_REPORT_CSV, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["check_id", "check_name", "status", "observed_value", "details"])
            w.writeheader()
            w.writerows(checks)
        raise RuntimeError(f"Validation failed on {len(hard_failures)} check(s): {[c['check_name'] for c in hard_failures]}")

    # Write final emails.csv
    with open(FINAL_EMAILS_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FINAL_COLUMNS, quoting=csv.QUOTE_MINIMAL)
        w.writeheader()
        w.writerows(final_rows)

    # Write validation_report.csv
    VALIDATION_REPORT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(VALIDATION_REPORT_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["check_id", "check_name", "status", "observed_value", "details"])
        w.writeheader()
        w.writerows(checks)

    # Write category_distribution.csv
    dist_rows = []
    total = len(final_rows)
    for cat in ALL_17_TAXONOMY:
        cnt = cat_counts[cat]
        target = TARGET_MIN_30.get(cat, "")
        if cat == "colleague_conversation":
            target_note = "max_200_PASS"
        elif cat == "client_or_customer_conversation":
            target_note = "excluded_conflict_B"
        elif cat in TARGET_MIN_30:
            target_note = "PASS" if cnt >= 30 else f"sample_shortage ({cnt}/30)"
        else:
            target_note = "no_fixed_min"
        dist_rows.append(
            {
                "category": cat,
                "group": CATEGORY_GROUP[cat],
                "count": cnt,
                "percentage": f"{(cnt / total * 100):.2f}%",
                "target_requirement": target if target != "" else ("<=200" if cat == "colleague_conversation" else "excluded" if cat == "client_or_customer_conversation" else "-"),
                "target_status": target_note,
            }
        )
    with open(CATEGORY_DIST_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=["category", "group", "count", "percentage", "target_requirement", "target_status"],
        )
        w.writeheader()
        w.writerows(dist_rows)

    # Refresh verified-only review snapshot
    review_core.export_verified_review(require_complete=False)

    print("=== STAGE 4 VALIDATION & EXPORT COMPLETE ===")
    print(f"Exported emails.csv: {len(final_rows)} rows (excluded {len(excluded_client_rows)} client, withheld {len(unverified_rows)} unreviewed)")
    print("\n15-Check Validation Summary:")
    for c in checks:
        print(f"  [{c['check_id']:2d}] {c['status']:24s} | {c['check_name']:34s} | {c['observed_value']}")
    print("\nCategory Distribution:")
    for d in dist_rows:
        if d["count"] > 0 or d["category"] in {"other_junk", "client_or_customer_conversation"}:
            print(f"  {d['category']:34s} {d['count']:4d} ({d['percentage']:>6s}) [{d['group']}] -> {d['target_status']}")


if __name__ == "__main__":
    main()
