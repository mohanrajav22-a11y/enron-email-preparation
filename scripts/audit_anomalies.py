"""
Generates reports/stage4_anomaly_check.csv highlighting domain/category mismatches
across the 722 included verified records in review/email_classification_review.csv
for fast targeted human re-verification in review_ui.py.
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path

csv.field_size_limit(10**7)

BASE_DIR = Path(__file__).resolve().parent.parent
REVIEW_CSV = BASE_DIR / "review" / "email_classification_review.csv"
OUT_CSV = BASE_DIR / "reports" / "stage4_anomaly_check.csv"

HINT_MAP = {
    "institution_non_enron": "External sender labeled institution_notice — check survey_request / workflow_notification / newsletter / vendor_or_partner_conversation.",
    "vendor_from_enron": "Internal @enron.com sender labeled vendor_or_partner_conversation — check colleague_conversation or chain_forward_by_person.",
    "colleague_non_enron": "External sender labeled colleague_conversation — check vendor_or_partner_conversation or mailing_list_discussion.",
    "personal_enron_non_personal_folder": "@enron.com sender outside personal/myfriends folder labeled personal_conversation — check colleague_conversation.",
    "newsletter_from_enron": "Internal @enron.com sender labeled newsletter — check colleague_conversation or institution_notice.",
    "promo_from_enron": "Internal @enron.com sender labeled promotion — verify if external promo forward or institution_notice.",
    "forward_without_marker": "Labeled chain_forward_by_person without FW:/Fwd:/Forwarded marker — verify conversation vs forward.",
}


def main() -> None:
    with open(REVIEW_CSV, "r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    flagged: list[dict[str, str]] = []
    for r in rows:
        cat = r["human_verified_category"].strip()
        if not cat or cat == "EXCLUDE_CLIENT":
            continue
        frm = r["from_address"].lower()
        subj = r["subject"]
        sl = subj.lower()
        bl = r["body"][:1000].lower()
        is_enron = "@enron.com" in frm or ".enron.com" in frm

        anomaly_type = ""
        if cat == "colleague_conversation" and not is_enron:
            anomaly_type = "colleague_non_enron"
        elif cat == "vendor_or_partner_conversation" and is_enron:
            anomaly_type = "vendor_from_enron"
        elif cat == "personal_conversation" and is_enron and "/personal" not in r["key"] and "/myfriends" not in r["key"]:
            anomaly_type = "personal_enron_non_personal_folder"
        elif cat == "promotion" and is_enron and "announcements" not in frm:
            anomaly_type = "promo_from_enron"
        elif (
            cat == "newsletter"
            and is_enron
            and "announcements" not in frm
            and "no.address" not in frm
            and "40enron" not in frm
            and "update" not in sl
        ):
            anomaly_type = "newsletter_from_enron"
        elif cat == "institution_notice" and not is_enron:
            anomaly_type = "institution_non_enron"
        elif cat == "chain_forward_by_person" and not re.search(
            r"fw:|fwd:|forwarded by|-----original message", sl + "\n" + bl
        ):
            anomaly_type = "forward_without_marker"

        if anomaly_type:
            flagged.append(
                {
                    "key": r["key"],
                    "anomaly_type": anomaly_type,
                    "current_category": cat,
                    "from_address": r["from_address"],
                    "subject": subj[:120],
                    "check_hint": HINT_MAP[anomaly_type],
                }
            )

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=["key", "anomaly_type", "current_category", "from_address", "subject", "check_hint"],
        )
        w.writeheader()
        w.writerows(flagged)

    print(f"Wrote {len(flagged)} flagged rows to {OUT_CSV}")
    print("Breakdown:", dict(Counter(x["anomaly_type"] for x in flagged)))


if __name__ == "__main__":
    main()
