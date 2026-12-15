"""
Stage 3: Strategic Candidate Selection & Context-Aware Classification Assistance

Reads work/stage2/cleaned_emails.csv (3,866 eligible emails) and selects a
mailbox-diverse, strategically balanced review batch (~740-780 emails) covering:
  - Full recall of rare categories (bounce, auto_reply, phishing_scam, survey_request,
    social_notification, mailing_list_discussion, other_junk)
  - >= 60 candidates each for calendar_message, workflow_notification,
    vendor_or_partner_conversation, personal_conversation, chain_forward_by_person,
    institution_notice, promotion, newsletter
  - <= 165 colleague_conversation (leaving comfortable margin below 200 cap)
  - A curated sample of Option-A client-check emails flagged for Conflict B review

Generates:
  review/email_classification_review.csv (human_verified_category left blank!)
  reports/stage3/stage3_candidate_summary.csv
  reports/stage3/stage3_summary.md
"""

from __future__ import annotations

import csv
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

csv.field_size_limit(10**7)

BASE_DIR = Path(__file__).resolve().parent.parent
CLEANED_CSV = BASE_DIR / "work" / "stage2" / "cleaned_emails.csv"
REVIEW_CSV = BASE_DIR / "review" / "email_classification_review.csv"
REPORT_DIR = BASE_DIR / "reports" / "stage3"

SEED = 42

PERSONAL_DOMAINS = {
    "hotmail.com",
    "aol.com",
    "yahoo.com",
    "earthlink.net",
    "msn.com",
    "flash.net",
    "swbell.net",
    "houston.rr.com",
    "compuserve.com",
    "prodigy.net",
    "att.net",
    "juno.com",
    "mindspring.com",
    "worldnet.att.net",
    "sprynet.com",
    "texas.net",
    "wt.net",
    "lycos.com",
    "cs.com",
    "verizon.net",
    "zdnetonebox.com",
    "stanford.edu",
    "netscape.net",
}

RE_MAILING_LIST_ADDR = re.compile(
    r"listserv|yahoogroups|egroups|majordomo|lists\.|mailman\.", re.I
)
RE_CALENDAR_BODY = re.compile(
    r"calendar entry:|appointment|when:\s*\S+.*where:\s*\S+|please mark your calendar|"
    r"there will be a meeting\b",
    re.I | re.S,
)
RE_CALENDAR_SUBJ = re.compile(
    r"^(?:accepted|declined|tentative|invitation|canceled|cancelled|rescheduled|updated):",
    re.I,
)
RE_MEETING_NON_INVITE = re.compile(
    r"\b(?:minutes|notes|summary|follow[- ]?up|comments|action items|agenda items|recap)\b",
    re.I,
)
RE_WORKFLOW_FROM = re.compile(
    r"arsystem@|sap\.hotline|registrar\.isc|ipayit@|enron\.it@|it\.security|"
    r"nyadmin@intcx|administration\.enron|citibank\.m0\.net|fsddatasvc|confirmit@|"
    r"enron\.payroll|hr\.online|clickpaper|eol\.admin|enrononline",
    re.I,
)
RE_WORKFLOW_BODY = re.compile(
    r"(?:your approval is overdue|request submitted:\s*access request|"
    r"action requested:\s*past due invoice|you have been successfully enrolled|"
    r"system outage notification|password reset|access request for |"
    r"scheduled.*outage|outlook email notification|scheduled outlook migration date)",
    re.I,
)
RE_INSTITUTION_FROM = re.compile(
    r"announcements\.enron|enron\.announcements|office\.of\.the\.chairman|public\.relations|"
    r"enron\.communications|enron\.security|corporate\.communications|"
    r"parking\.transportation|transportation\.parking|40enron|no\.address|chairman\.ets",
    re.I,
)
RE_SURVEY = re.compile(
    r"(?:\bsurvey\b|\bquestionnaire\b|rate your experience|take a few minutes.*(?:survey|feedback)|"
    r"complete this short survey|opinions wanted|fill out this survey)",
    re.I,
)
RE_SOCIAL = re.compile(
    r"match\.com|talkmatch|eharmony|classmates\.com|evite|greeting-cards\.com|"
    r"greetings@reply\.yahoo\.com|kiss\.com|friend request|yahoo! greeting|e-?card",
    re.I,
)
RE_PROMO = re.compile(
    r"(?:\bsave \d+%|special offer|free trial|register now|buy now|limited time|"
    r"early bird|clearance|sweepstakes|win a\b|exclusive offer|order now|"
    r"earn double points|reduced by \d+%|tuition|seminar.*register|conference.*register|"
    r"subscribe today|special savings)",
    re.I,
)
RE_NEWSLETTER = re.compile(
    r"(?:daily news|weekly update|newsletter|morning call|market commentary|"
    r"monthly briefing|issue #|vol\.|unsubscribe|to be removed from|click here to unsubscribe|"
    r"news release|press release|industry news|word of the day|daily blessing|"
    r"enerfaxdaily|gpcm news|rigzone|commissioner\.com|fantasy football|fantasy basketball)",
    re.I,
)
RE_PHISH = re.compile(
    r"(?:verify your account|confirm your identity|account suspended|update your password|"
    r"wire transfer.*urgent|nigeria|beneficiary|next of kin|million (?:us )?dollars|"
    r"unauthorized login|award #[a-z0-9]+.*selected your name)",
    re.I | re.S,
)


def is_enron_domain(addr: str) -> bool:
    if "@" not in addr:
        return False
    dom = addr.split("@", 1)[1].lower().strip()
    return dom == "enron.com" or dom.endswith(".enron.com")


def classify_with_context(row: dict[str, str]) -> tuple[str, str, bool, str]:
    frm = row["from_address"].strip().lower()
    to = row["to_addresses"].strip().lower()
    subj = row["subject"].strip()
    body = row["body"].strip()
    body_head = body[:2500]
    body_lower = body_head.lower()
    subj_lower = subj.lower()
    folder_group = row["folder_group"]
    subpath = row["subpath"].lower()
    client_flag = row["client_review_flag"]

    primary_from = frm.split(";")[0].strip()
    from_dom = primary_from.partition("@")[2]
    enron_sender = is_enron_domain(primary_from)
    combined = f"{subj}\n{body_head}"

    # 1. Bounce
    if "postmaster@" in primary_from or "mailer-daemon" in primary_from:
        return ("bounce", f"Automated Delivery Status Notification from {primary_from}.", False, "")
    if re.search(r"^(?:fw:|fwd:)?\s*(?:returned mail:|undeliverable:|delivery status|failure notice)", subj_lower):
        if subj_lower.startswith(("fw:", "fwd:")):
            return (
                "bounce",
                f"Forwarded non-delivery / returned-mail transcript ('{subj[:60]}').",
                True,
                "Forwarded bounce report: verify bounce vs chain_forward_by_person.",
            )
        if not subj_lower.startswith("re:"):
            return ("bounce", f"Non-delivery report ('{subj[:60]}').", True, "Verify DSN/bounce payload.")

    # 2. Auto-reply (automated OOO)
    if (
        subj_lower.startswith(("out of office autoreply", "autoreply", "automatic reply"))
        or "is out of the office." in subj_lower
        or ("resposta autom" in body_lower and "automatic reply" in body_lower)
    ):
        return ("auto_reply", f"Automated out-of-office / auto-reply message ('{subj[:60]}').", False, "")

    # 3. Social notification
    if RE_SOCIAL.search(primary_from + "\n" + combined):
        return ("social_notification", f"Dating, social network, or e-card notification from {primary_from}.", False, "")

    # 4. Calendar message (prioritize before workflow for outlook.team CALENDAR ENTRY items)
    if "calendar entry:" in body_lower or RE_CALENDAR_SUBJ.search(subj) or (
        subpath == "calendar" and not RE_MEETING_NON_INVITE.search(subj_lower)
    ):
        return (
            "calendar_message",
            f"Meeting invitation, calendar entry, or scheduling update ('{subj[:60]}').",
            False if ("calendar entry:" in body_lower or RE_CALENDAR_SUBJ.search(subj)) else True,
            "" if ("calendar entry:" in body_lower or RE_CALENDAR_SUBJ.search(subj)) else "Filed in calendar folder; verify calendar_message vs colleague note.",
        )
    if (
        ("please mark your calendar" in body_lower or "there will be a meeting" in body_lower)
        and not RE_MEETING_NON_INVITE.search(subj_lower)
    ):
        return (
            "calendar_message",
            f"Meeting announcement/scheduling notice ('{subj[:60]}').",
            True,
            "Scheduling email without formal ICS/Notes wrapper; verify calendar_message vs colleague_conversation.",
        )

    # 5. Survey request (exclude market-survey result reports and results memos)
    if RE_SURVEY.search(combined) and not any(
        w in subj_lower for w in ("results", "clarification", "pulse survey memo", "eia survey", "gas storage")
    ):
        if "outlook.team" in primary_from or "confirmit@" in primary_from or "fsddatasvc" in primary_from or "expedia" in primary_from or "ic@enron" in primary_from or "adversend" in primary_from or "questionnaire" in subj_lower:
            return (
                "survey_request",
                f"Message asking recipient to complete a survey or questionnaire ('{subj[:60]}').",
                True,
                "Verify survey_request vs promotion/workflow_notification.",
            )

    # 6. Workflow notification (automated IT, access approvals, invoices, outages, reminders)
    if RE_WORKFLOW_FROM.search(primary_from) or RE_WORKFLOW_BODY.search(combined):
        if "outlook.team" in primary_from and "survey" in subj_lower:
            return ("survey_request", "Outlook migration survey/information request.", True, "Verify survey_request.")
        return (
            "workflow_notification",
            f"Automated system/workflow alert or approval notice from {primary_from}.",
            False if ("arsystem@" in primary_from or "ipayit@" in primary_from or "registrar.isc@" in primary_from) else True,
            "" if ("arsystem@" in primary_from or "ipayit@" in primary_from or "registrar.isc@" in primary_from) else "Verify automated workflow_notification vs institution_notice.",
        )

    # 7. Phishing / scam (exclude legitimate industry newsletters like rigzone)
    if RE_PHISH.search(combined) and not enron_sender and "newsletter@" not in primary_from and "rigzone" not in primary_from:
        return (
            "phishing_scam",
            f"Suspicious external award/credential/scam lure from {primary_from}.",
            True,
            "Verify phishing_scam vs promotion/other_junk.",
        )

    # 8. Newsletter / sports-fantasy digest / market report (check before institution & promo)
    if not enron_sender and RE_NEWSLETTER.search(combined):
        if RE_PROMO.search(subj_lower) and not any(w in subj_lower for w in ("news", "daily", "weekly", "report", "gpcm", "enerfax", "rigzone")):
            return ("promotion", f"Commercial promotional offer from {primary_from}.", False, "")
        return ("newsletter", f"External newsletter, market bulletin, or digest from {primary_from}.", False, "")

    # 9. Institution notice
    if RE_INSTITUTION_FROM.search(primary_from) or "dl-ga-all_enron" in to:
        if "enron in action" in subj_lower:
            return (
                "newsletter",
                "Recurring internal employee bulletin ('Enron in Action').",
                True,
                "Borderline internal newsletter vs institution_notice; verify convention.",
            )
        if "pay advice" in subj_lower:
            return (
                "workflow_notification",
                "Automated Enron payroll statement availability notification.",
                True,
                "Borderline workflow_notification vs institution_notice.",
            )
        return (
            "institution_notice",
            f"Official organization-wide announcement from {primary_from} ('{subj[:60]}').",
            False,
            "",
        )

    # 10. Mailing list discussion vs list newsletter/promo (exclude ad-spam lists like lists.adversend.com)
    if (RE_MAILING_LIST_ADDR.search(primary_from) or RE_MAILING_LIST_ADDR.search(to)) and "adversend" not in primary_from:
        if subj_lower.startswith(("re:", "fw:", "fwd:")) or (
            ("yahoogroups" in to or "egroups" in to or "listserv" in to)
            and not RE_NEWSLETTER.search(subj_lower)
            and not RE_PROMO.search(body_lower)
        ):
            return (
                "mailing_list_discussion",
                f"Participant message/reply on mailing list ({to or primary_from}).",
                True,
                "Verify human mailing_list_discussion vs automated list digest.",
            )
        if RE_PROMO.search(combined) and not ("news" in subj_lower or "digest" in subj_lower):
            return ("promotion", f"Promotional message via list address {primary_from}.", False, "")
        return ("newsletter", f"List-distributed news digest or bulletin from {primary_from}.", False, "")

    # 11. Promotion
    if not enron_sender and (RE_PROMO.search(combined) or "clickaction.net" in primary_from):
        return ("promotion", f"External commercial promotion or event ad from {primary_from}.", False, "")

    # 12. Chain forward by person
    if re.match(r"^(?:fw|fwd):", subj_lower) or (
        "---------------------- forwarded by" in body_lower
        and len(body_lower.split("forwarded by")[0].strip()) < 150
    ):
        return (
            "chain_forward_by_person",
            f"Person-to-person forwarded message ('{subj[:60]}') from {primary_from}.",
            False if re.match(r"^(?:fw|fwd):", subj_lower) else True,
            "" if re.match(r"^(?:fw|fwd):", subj_lower) else "Forwarded body without FW:/Fwd: prefix; verify chain_forward_by_person vs conversation.",
        )

    # 13. Other junk (only genuinely unsolicited/spam/noise leftovers in junk folders)
    if folder_group == "junk_received" and not enron_sender and (
        "adversend" in primary_from or "bcentral" in primary_from or "unsubscribe" in body_lower
    ):
        return (
            "other_junk",
            f"Unsolicited bulk email in {subpath} from {primary_from}.",
            True,
            "Verify other_junk vs promotion/newsletter.",
        )

    # 14. Personal vs Vendor/Partner vs Colleague
    if not enron_sender:
        if from_dom in PERSONAL_DOMAINS or subpath in {"personal", "myfriends", "family"}:
            return (
                "personal_conversation",
                f"Personal correspondence from {primary_from}.",
                True if client_flag == "needs_client_exclusion_check" else False,
                "Matched client keyword despite personal domain; verify personal vs business." if client_flag == "needs_client_exclusion_check" else "",
            )
        if client_flag == "needs_client_exclusion_check":
            return (
                "vendor_or_partner_conversation",
                f"External business email from {primary_from}; flagged for Conflict B client/customer check.",
                True,
                "CONFLICT B CHECK: Matched client/customer cues—verify whether vendor/partner/regulator/counsel (KEEP) or client/customer (EXCLUDE).",
            )
        return ("vendor_or_partner_conversation", f"Direct external business communication from {primary_from}.", False, "")

    if subpath in {"personal", "myfriends"}:
        return (
            "personal_conversation",
            f"Internal personal email filed under '{subpath}' from {primary_from}.",
            True,
            "Enron sender in personal folder; verify personal_conversation vs colleague_conversation.",
        )

    return (
        "colleague_conversation",
        f"Direct internal Enron colleague communication from {primary_from}.",
        True if client_flag == "internal_or_mixed_mention_review" else False,
        "Internal email mentions client/customer terms; verify colleague_conversation (KEEP)." if client_flag == "internal_or_mixed_mention_review" else "",
    )


def pick_diverse_across_mailboxes(items: list[dict[str, str]], limit: int, rng: random.Random) -> list[dict[str, str]]:
    by_mbox: dict[str, list[dict[str, str]]] = defaultdict(list)
    for it in items:
        by_mbox[it["mailbox"]].append(it)
    mboxes = list(by_mbox.keys())
    rng.shuffle(mboxes)
    for m in mboxes:
        rng.shuffle(by_mbox[m])

    picked: list[dict[str, str]] = []
    idx = 0
    while len(picked) < limit:
        added = False
        for m in mboxes:
            if idx < len(by_mbox[m]):
                picked.append(by_mbox[m][idx])
                added = True
                if len(picked) >= limit:
                    break
        if not added:
            break
        idx += 1
    return picked


def main() -> None:
    if not CLEANED_CSV.exists():
        raise FileNotFoundError(f"Missing {CLEANED_CSV}")

    REVIEW_CSV.parent.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)

    with open(CLEANED_CSV, "r", encoding="utf-8", newline="") as f:
        cleaned_rows = list(csv.DictReader(f))

    pool = [
        r
        for r in cleaned_rows
        if not r["duplicate_body_note"].startswith(("same_from_subject_body_diff_date", "same_subject_body_diff_sender"))
    ]

    classified_pool: list[tuple[dict[str, str], str, str, bool, str]] = []
    by_cat: dict[str, list[tuple[dict[str, str], str, str, bool, str]]] = defaultdict(list)

    for r in pool:
        cat, reason, needs_rev, unsure = classify_with_context(r)
        entry = (r, cat, reason, needs_rev, unsure)
        classified_pool.append(entry)
        by_cat[cat].append(entry)

    quotas = {
        "bounce": None,
        "auto_reply": None,
        "phishing_scam": None,
        "survey_request": None,
        "social_notification": None,
        "mailing_list_discussion": None,
        "other_junk": None,
        "calendar_message": 65,
        "workflow_notification": 65,
        "personal_conversation": 65,
        "vendor_or_partner_conversation": 80,
        "chain_forward_by_person": 60,
        "institution_notice": 55,
        "promotion": 55,
        "newsletter": 60,
        "colleague_conversation": 165,
    }

    selected_entries: list[tuple[dict[str, str], str, str, bool, str]] = []
    selected_keys: set[str] = set()

    for cat, cap in quotas.items():
        entries = by_cat.get(cat, [])
        if cap is None or len(entries) <= cap:
            chosen = list(entries)
        else:
            if cat == "vendor_or_partner_conversation":
                non_client = [e for e in entries if e[0]["client_review_flag"] != "needs_client_exclusion_check"]
                client_check = [e for e in entries if e[0]["client_review_flag"] == "needs_client_exclusion_check"]
                chosen_rows = pick_diverse_across_mailboxes([e[0] for e in non_client], cap - 15, rng)
                chosen_rows += pick_diverse_across_mailboxes([e[0] for e in client_check], 15, rng)
                row_map = {e[0]["key"]: e for e in entries}
                chosen = [row_map[r["key"]] for r in chosen_rows]
            else:
                chosen_rows = pick_diverse_across_mailboxes([e[0] for e in entries], cap, rng)
                row_map = {e[0]["key"]: e for e in entries}
                chosen = [row_map[r["key"]] for r in chosen_rows]

        for e in chosen:
            if e[0]["key"] not in selected_keys:
                selected_keys.add(e[0]["key"])
                selected_entries.append(e)

    selected_entries.sort(key=lambda e: (e[1], e[0]["key"]))

    review_rows: list[dict[str, object]] = []
    for r, cat, reason, needs_rev, unsure in selected_entries:
        if r["client_review_flag"] == "needs_client_exclusion_check":
            v_status = "needs_client_exclusion_check"
        elif needs_rev:
            v_status = "needs_human_review_uncertain"
        else:
            v_status = "pending_human_review"

        review_rows.append(
            {
                "key": r["key"],
                "subject": r["subject"],
                "body": r["body"],
                "from_address": r["from_address"],
                "to_addresses": r["to_addresses"],
                "suggested_category": cat,
                "classification_reason": reason,
                "human_verified_category": "",
                "verification_status": v_status,
                "unsure_note": unsure,
            }
        )

    review_fields = [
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
    with open(REVIEW_CSV, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=review_fields)
        w.writeheader()
        w.writerows(review_rows)

    pool_counts = Counter(e[1] for e in classified_pool)
    sel_counts = Counter(r["suggested_category"] for r in review_rows)
    status_counts = Counter(r["verification_status"] for r in review_rows)
    unique_mailboxes = len({e[0]["mailbox"] for e in selected_entries})

    all_17 = [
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
    cand_summary = [
        {
            "category": c,
            "deduped_eligible_pool_count": pool_counts[c],
            "selected_for_human_review": sel_counts[c],
        }
        for c in all_17
    ]
    with open(REPORT_DIR / "stage3_candidate_summary.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["category", "deduped_eligible_pool_count", "selected_for_human_review"])
        w.writeheader()
        w.writerows(cand_summary)

    summary_md = f"""# Stage 3 Summary: Candidate Selection & Classification Assistance

- Source cleaned pool: `{len(cleaned_rows)}` rows (`{len(pool)}` after excluding secondary mass-blast timestamp copies from sampling).
- Review file generated: `review/email_classification_review.csv` (**{len(review_rows)}** emails across **{unique_mailboxes}** employee mailboxes).
- `human_verified_category` left **100% blank** pending manual human verification.
- Verification status breakdown:
  - `pending_human_review`: {status_counts['pending_human_review']}
  - `needs_human_review_uncertain`: {status_counts['needs_human_review_uncertain']}
  - `needs_client_exclusion_check`: {status_counts['needs_client_exclusion_check']}

## Selected Review Distribution by Suggested Category
| Category | Eligible Pool (No Mass-Blast Copies) | Selected for Review |
| :--- | ---: | ---: |
""" + "\n".join(
        f"| `{row['category']}` | {row['deduped_eligible_pool_count']} | {row['selected_for_human_review']} |"
        for row in cand_summary
    )
    (REPORT_DIR / "stage3_summary.md").write_text(summary_md, encoding="utf-8")

    print("=== STAGE 3 ASSISTANCE COMPLETE ===")
    print(f"Pool (excl secondary mass-blast copies): {len(pool)} / {len(cleaned_rows)}")
    print(f"Selected for review: {len(review_rows)} across {unique_mailboxes} mailboxes")
    print("Verification statuses:", dict(status_counts))
    print("Suggested category breakdown in review CSV:")
    for row in cand_summary:
        print(f"  {row['category']:34s} pool={row['deduped_eligible_pool_count']:4d}  selected={row['selected_for_human_review']:4d}")


if __name__ == "__main__":
    main()
