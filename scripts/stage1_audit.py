"""
Stage 1: Non-Destructive Audit of enron_sample_5000.csv

Produces all seven required audit reports under reports/audit/ without modifying
the source 5,000-email sample or generating final labels.
"""

from __future__ import annotations

import csv
import email
import hashlib
import html
import os
import re
from collections import Counter, defaultdict
from email import policy
from email.header import decode_header
from html.parser import HTMLParser
from pathlib import Path

csv.field_size_limit(10**7)

BASE_DIR = Path(__file__).resolve().parent.parent
INPUT_CSV = BASE_DIR / "enron_sample_5000.csv"
AUDIT_DIR = BASE_DIR / "reports" / "audit"

PROHIBITED_FOLDER_TOKENS = {
    "sent",
    "sent_items",
    "_sent_mail",
    "sent_mail",
    "drafts",
    "deleted_items",
    "deleted",
    "trash",
    "outbox",
}

INBOX_FOLDERS = {"inbox", "notes_inbox", "old_inbox"}
CATCHALL_FOLDERS = {"all_documents", "discussion_threads"}
JUNK_RECEIVED_SUBPATHS = {"inbox/junk", "inbox/junk_file", "e_mail_bin", "junk_e_mail", "junk"}

RE_HTML_TAG = re.compile(r"<(?:html|head|body|div|p|br|table|tr|td|span|font|a\s+href)\b", re.I)
RE_MIME_HDR = re.compile(r"=\?[^?]+\?[bqBQ]\?[^?]*\?=")

# Clue regexes (preliminary candidate screening only, NOT final labels)
RE_BOUNCE = re.compile(
    r"undeliverable|mail delivery|delivery status|returned mail|failure notice|"
    r"postmaster|mailer-daemon|could not be delivered|recipient address rejected|user unknown|"
    r"delivery has failed|permanent fatal errors",
    re.I,
)
RE_AUTO_REPLY = re.compile(
    r"out of (?:the )?office|\booo\b|away from (?:my |the )?office|"
    r"auto.?reply|automatic reply|currently out of (?:the )?office|i will be out of the office",
    re.I,
)
RE_CALENDAR = re.compile(
    r"\b(?:accepted|declined|tentative):|invitation:|meeting\b|calendar\b|"
    r"\bwebex\b|conference call|rescheduled:|canceled:|cancelled:",
    re.I,
)
RE_WORKFLOW = re.compile(
    r"\b(?:approval|approved|approve|notification|reminder|password|request|"
    r"ticket|alert|reset|report ready|expense report|time report|action required|"
    r"it help|sap|system notice|scheduled outage|isc)\b",
    re.I,
)
RE_NEWSLETTER = re.compile(
    r"\b(?:newsletter|digest|daily report|weekly update|market commentary|"
    r"morning call|briefing|issue #|vol\.|unsubscribe|to be removed from this list|"
    r"subscribe|edition|press release|news alert)\b",
    re.I,
)
RE_PROMOTION = re.compile(
    r"\b(?:special offer|discount|free trial|register now|save \d+%|buy now|"
    r"limited time|webinar|conference.*register|seminar|click here to|"
    r"order now|win a|sweepstakes|promotion|act now|exclusive offer)\b",
    re.I,
)
RE_PHISHING = re.compile(
    r"\b(?:verify your account|update your password|confirm your identity|"
    r"account suspended|urgent security|click below to verify|ssn|social security|"
    r"bank account.*confirm|wire transfer.*urgent|nigeria|beneficiary)\b",
    re.I,
)
RE_SOCIAL = re.compile(
    r"\b(?:friend request|invited you to join|match\.com|talkmatch|eharmony|"
    r"classmates\.com|evite|greetings card|e-card|ecard|birthday reminder)\b",
    re.I,
)
RE_SURVEY = re.compile(
    r"\b(?:survey|questionnaire|feedback requested|take a few minutes|"
    r"rate your experience|poll|focus group)\b",
    re.I,
)
RE_CLIENT = re.compile(
    r"\b(?:client|customer|account holder|ratepayer|retail customer|"
    r"ees customer|service agreement|commodity sales|power purchase|"
    r"customer service|billing inquiry|meter|tariff|enrononline customer)\b",
    re.I,
)
RE_PERSONAL_DOMAINS = {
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
}
RE_MAILING_LIST = re.compile(
    r"mailman\.enron\.com|listserv|yahoogroups|egroups|majordomo|lists\.",
    re.I,
)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._chunks: list[str] = []
        self._skip = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in {"script", "style"}:
            self._skip = True
        elif t in {"br", "p", "div", "tr", "li", "h1", "h2", "h3", "h4"}:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"script", "style"}:
            self._skip = False
        elif t in {"p", "div", "tr", "li", "table"}:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._chunks.append(data)

    def get_text(self) -> str:
        text = html.unescape("".join(self._chunks))
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()


def html_to_text(raw_body: str) -> str:
    parser = _TextExtractor()
    parser.feed(raw_body)
    parser.close()
    return parser.get_text()


def decode_mime_header(value: str | None) -> str:
    if not value:
        return ""
    parts = []
    for chunk, charset in decode_header(value):
        if isinstance(chunk, bytes):
            enc = charset or "utf-8"
            try:
                parts.append(chunk.decode(enc, errors="replace"))
            except LookupError:
                parts.append(chunk.decode("utf-8", errors="replace"))
        else:
            parts.append(chunk)
    return " ".join("".join(parts).split())


def extract_email_addresses(header_val: str) -> list[str]:
    return [m.lower() for m in re.findall(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}", header_val)]


def parse_mailbox_pattern(mailbox: str) -> tuple[str, str]:
    """Return (surname, first_initial) from Enron mailbox name like 'williams-w3'."""
    parts = mailbox.lower().split("-")
    if len(parts) == 1:
        return parts[0], ""
    # Handle hyphenated surnames like mims-thurston-p -> surname 'mims' or 'thurston', initial 'p'
    first_init = re.sub(r"\d+", "", parts[-1])[:1]
    surname = parts[0]
    return surname, first_init


def classify_owner_sender(
    mailbox: str,
    from_addrs: list[str],
    x_from: str,
    to_addrs: list[str],
) -> tuple[str, str]:
    """
    Determine whether From belongs to the mailbox owner.
    Returns (status, reason) where status in:
      - 'owner_enron_exact'
      - 'owner_self_external'
      - 'not_owner'
    """
    if not from_addrs:
        return "not_owner", "missing_from"

    surname, first_init = parse_mailbox_pattern(mailbox)
    xf_lower = x_from.lower()

    for addr in from_addrs:
        local, _, domain = addr.partition("@")
        is_enron = domain == "enron.com" or domain.endswith(".enron.com")
        if is_enron:
            # Typical Enron format: first.last@enron.com or first.m.last@enron.com
            tokens = [t for t in re.split(r"[._-]+", local) if t]
            surname_match = surname in tokens or local.endswith(surname)
            if surname_match:
                first_tok = tokens[0] if tokens else ""
                # Handle edge cases: e.g. williams-w3 (Bill Williams), lay-k, etc.
                init_match = (
                    not first_init
                    or first_tok.startswith(first_init)
                    or (mailbox == "williams-w3" and "bill" in local)
                    or (mailbox == "lucci-p" and "luchi" in local)
                    or (mailbox == "lavorato-j" and "lavorado" in local)
                )
                # Guard against different person sharing surname (e.g. trey.cash in cash-m)
                if init_match:
                    return "owner_enron_exact", f"from={addr} matches mailbox={mailbox}"
                # Also check X-From in case alias differs from email local part
                if first_init and re.search(rf"\b{re.escape(first_init)}[a-z]*\b.*{re.escape(surname)}", xf_lower):
                    return "owner_enron_exact", f"x_from={x_from} matches mailbox={mailbox}"
        else:
            # Personal external account owned by mailbox user (e.g., pallen70@hotmail.com in allen-p)
            if (
                surname in local
                and first_init
                and (local.startswith(first_init) or f".{first_init}" in local or addr in to_addrs)
                and surname in xf_lower
            ):
                return "owner_self_external", f"external_self={addr} matches mailbox={mailbox}"

    return "not_owner", ""


def classify_folder(key: str) -> tuple[str, str]:
    """Return (folder_group, subpath) for an Enron file key."""
    parts = key.split("/")
    subpath = "/".join(parts[1:-1]).lower() if len(parts) > 2 else "(root)"
    top_folder = parts[1].lower() if len(parts) > 2 else "(root)"
    segments = set(parts[1:-1])

    if any(seg.lower() in PROHIBITED_FOLDER_TOKENS for seg in segments):
        return "prohibited_non_received", subpath
    if subpath in JUNK_RECEIVED_SUBPATHS or top_folder == "junk":
        return "junk_received", subpath
    if top_folder in INBOX_FOLDERS:
        return "inbox", subpath
    if top_folder in CATCHALL_FOLDERS:
        return "catch_all_thread", subpath
    return "filing_received", subpath


def is_likely_english(text: str) -> bool:
    sample = text[:2000]
    if not sample.strip():
        return False
    non_ascii = sum(1 for c in sample if ord(c) > 127)
    if non_ascii / len(sample) > 0.10:
        return False
    return True


def guess_candidate_category(
    from_raw: str,
    from_addrs: list[str],
    to_addrs: list[str],
    subj: str,
    body: str,
    folder_group: str,
    is_client_flagged: bool,
) -> str:
    """Preliminary clue-based bucket for audit availability only (NOT final classification)."""
    combined = f"{subj}\n{body[:2000]}"
    from_lower = from_raw.lower()
    primary_from = from_addrs[0] if from_addrs else ""
    from_domain = primary_from.partition("@")[2]
    is_enron_from = from_domain == "enron.com" or from_domain.endswith(".enron.com")

    if RE_BOUNCE.search(combined) or "mailer-daemon" in from_lower or "postmaster" in from_lower:
        return "bounce"
    if RE_AUTO_REPLY.search(subj) or RE_AUTO_REPLY.search(body[:500]):
        return "auto_reply"
    if RE_PHISHING.search(combined):
        return "phishing_scam"
    if RE_SOCIAL.search(combined):
        return "social_notification"
    if RE_SURVEY.search(combined) and not is_enron_from:
        return "survey_request"
    if RE_PROMOTION.search(combined) and not is_enron_from:
        return "promotion"
    if RE_CALENDAR.search(subj):
        return "calendar_message"
    if RE_WORKFLOW.search(subj) or any(
        k in primary_from for k in ("helpdesk", "it.", "isc", "sap", "admin", "system", "notify", "no-reply", "noreply")
    ):
        return "workflow_notification"
    if RE_MAILING_LIST.search(from_lower) or RE_MAILING_LIST.search(" ".join(to_addrs)):
        if re.search(r"^(?:re:|fw:|fwd:)", subj.strip(), re.I):
            return "mailing_list_discussion"
        return "newsletter"
    if RE_NEWSLETTER.search(combined) and not is_enron_from:
        return "newsletter"
    if any(k in primary_from for k in ("announcements", "office.of.the.chairman", "public.relations", "corporate")):
        return "institution_notice"
    if re.match(r"^(?:fw:|fwd:)", subj.strip(), re.I) or "-----original message-----" in body[:800].lower():
        if re.match(r"^(?:fw:|fwd:)", subj.strip(), re.I):
            return "chain_forward_by_person"
    if is_client_flagged:
        return "client_or_customer_conversation"
    if not is_enron_from:
        if from_domain in RE_PERSONAL_DOMAINS:
            return "personal_conversation"
        return "vendor_or_partner_conversation"
    if folder_group == "junk_received":
        return "other_junk"
    return "colleague_conversation"


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    if not INPUT_CSV.exists():
        raise FileNotFoundError(f"Missing input dataset: {INPUT_CSV}")

    AUDIT_DIR.mkdir(parents=True, exist_ok=True)

    with open(INPUT_CSV, "r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        raw_rows = list(reader)

    folder_counts = Counter()
    folder_group_counts = Counter()
    owner_rows: list[dict[str, object]] = []
    client_rows: list[dict[str, object]] = []

    cleaning_stats = Counter()
    seen_body_hashes: dict[str, str] = {}
    seen_msg_ids: dict[str, str] = {}

    eligible_records: list[dict[str, object]] = []
    excluded_counts = Counter()

    for row in raw_rows:
        key = row["file"]
        raw_msg = row["message"]
        mailbox = key.split("/")[0]
        folder_group, subpath = classify_folder(key)
        folder_counts[(folder_group, subpath)] += 1
        folder_group_counts[folder_group] += 1

        # Parse email
        msg = email.message_from_string(raw_msg, policy=policy.compat32)
        msg_id = decode_mime_header(msg.get("Message-ID"))
        date_str = decode_mime_header(msg.get("Date"))
        from_raw = decode_mime_header(msg.get("From"))
        to_raw = decode_mime_header(msg.get("To"))
        cc_raw = decode_mime_header(msg.get("Cc"))
        subj_raw = msg.get("Subject") or ""
        subj = decode_mime_header(subj_raw)
        x_from = decode_mime_header(msg.get("X-From"))
        x_origin = decode_mime_header(msg.get("X-Origin"))

        # Audit header anomalies
        if RE_MIME_HDR.search(raw_msg[:3000]):
            cleaning_stats["mime_encoded_headers"] += 1
        if "\n " in raw_msg[:3000] or "\n\t" in raw_msg[:3000]:
            cleaning_stats["folded_multiline_headers"] += 1
        if not to_raw:
            cleaning_stats["missing_to_header"] += 1
        if not subj:
            cleaning_stats["missing_subject_header"] += 1
        if not from_raw:
            cleaning_stats["missing_from_header"] += 1

        # Extract & inspect body
        payload = msg.get_payload()
        raw_body = payload if isinstance(payload, str) else str(payload)
        has_html = bool(RE_HTML_TAG.search(raw_body))
        if has_html:
            cleaning_stats["html_bodies_detected"] += 1
            clean_body = html_to_text(raw_body)
        else:
            clean_body = raw_body.strip()

        if not clean_body:
            cleaning_stats["empty_body_after_cleaning"] += 1

        english_ok = is_likely_english(f"{subj}\n{clean_body}")
        if not english_ok:
            cleaning_stats["non_english_detected"] += 1

        norm_body = " ".join(clean_body.split())
        body_hash = hashlib.md5(norm_body.encode("utf-8", errors="ignore")).hexdigest()
        is_dup_body = body_hash in seen_body_hashes
        if not is_dup_body and norm_body:
            seen_body_hashes[body_hash] = key
        elif is_dup_body:
            cleaning_stats["duplicate_normalized_bodies"] += 1

        if msg_id in seen_msg_ids:
            cleaning_stats["duplicate_message_ids"] += 1
        elif msg_id:
            seen_msg_ids[msg_id] = key

        from_addrs = extract_email_addresses(from_raw)
        to_addrs = extract_email_addresses(to_raw) + extract_email_addresses(cc_raw)

        # Owner-sender check
        owner_status, owner_reason = classify_owner_sender(mailbox, from_addrs, x_from, to_addrs)
        if owner_status != "not_owner":
            owner_rows.append(
                {
                    "key": key,
                    "mailbox": mailbox,
                    "folder_group": folder_group,
                    "subpath": subpath,
                    "owner_status": owner_status,
                    "from_address": "; ".join(from_addrs) or from_raw,
                    "x_from": x_from,
                    "x_origin": x_origin,
                    "subject": subj[:120],
                    "reason": owner_reason,
                }
            )

        # Client-email identification audit (separating real client/customer candidates from promo/social/newsletter boilerplate)
        primary_from = from_addrs[0] if from_addrs else ""
        from_domain = primary_from.partition("@")[2]
        is_external = bool(from_domain) and not (from_domain == "enron.com" or from_domain.endswith(".enron.com"))
        is_automated_drop = bool(
            RE_PROMOTION.search(f"{subj}\n{clean_body[:2000]}")
            or RE_SOCIAL.search(f"{subj}\n{clean_body[:2000]}")
            or RE_NEWSLETTER.search(f"{subj}\n{clean_body[:2000]}")
            or RE_SURVEY.search(f"{subj}\n{clean_body[:2000]}")
            or RE_PHISHING.search(f"{subj}\n{clean_body[:2000]}")
        )
        client_match = RE_CLIENT.search(f"{subj}\n{clean_body[:2000]}")
        is_client_flagged = False
        client_flag_type = ""
        if client_match and (is_external or "ees" in key.lower() or "customer" in subj.lower() or "client" in subj.lower()):
            is_client_flagged = True
            if is_external and is_automated_drop:
                client_flag_type = "false_positive_automated_or_junk"
            elif is_external and from_domain not in RE_PERSONAL_DOMAINS:
                client_flag_type = "external_client_or_customer_candidate"
            else:
                client_flag_type = "internal_or_mixed_client_mention_review"
            client_rows.append(
                {
                    "key": key,
                    "folder_group": folder_group,
                    "owner_status": owner_status,
                    "from_address": primary_from or from_raw,
                    "from_domain": from_domain,
                    "subject": subj[:120],
                    "matched_term": client_match.group(0),
                    "client_flag_type": client_flag_type,
                }
            )

        # Apply sequential eligibility decision (audit only - non-destructive)
        exclusion_reason = ""
        if folder_group == "prohibited_non_received":
            exclusion_reason = "prohibited_folder"
        elif owner_status != "not_owner":
            exclusion_reason = f"mailbox_owner_sender ({owner_status})"
        elif not clean_body:
            exclusion_reason = "empty_body"
        elif not english_ok:
            exclusion_reason = "non_english"
        elif is_dup_body:
            exclusion_reason = f"duplicate_body (first={seen_body_hashes[body_hash]})"
        elif client_flag_type == "external_client_or_customer_candidate":
            exclusion_reason = "excluded_potential_client_email"

        if exclusion_reason:
            excluded_counts[exclusion_reason.split(" ")[0]] += 1
        else:
            cand = guess_candidate_category(
                from_raw,
                from_addrs,
                to_addrs,
                subj,
                clean_body,
                folder_group,
                client_flag_type == "internal_or_mixed_client_mention_review",
            )
            eligible_records.append(
                {
                    "key": key,
                    "folder_group": folder_group,
                    "subpath": subpath,
                    "from_address": primary_from or from_raw,
                    "subject": subj,
                    "candidate_category": cand,
                }
            )

    # 1. Folder distribution report
    folder_report = [
        {"folder_group": fg, "subpath": sp, "email_count": cnt}
        for (fg, sp), cnt in sorted(folder_counts.items(), key=lambda x: (-x[1], x[0]))
    ]
    write_csv(AUDIT_DIR / "folder_distribution.csv", ["folder_group", "subpath", "email_count"], folder_report)

    # 2. Owner-sender exclusion report
    write_csv(
        AUDIT_DIR / "owner_sender_report.csv",
        ["key", "mailbox", "folder_group", "subpath", "owner_status", "from_address", "x_from", "x_origin", "subject", "reason"],
        owner_rows,
    )

    # 3. Client email identification report
    write_csv(
        AUDIT_DIR / "client_email_audit.csv",
        ["key", "folder_group", "owner_status", "from_address", "from_domain", "subject", "matched_term", "client_flag_type"],
        client_rows,
    )

    # 4. Eligible email count summary
    eligible_summary = [
        {"stage_step": "01_raw_sample_rows", "count": len(raw_rows), "notes": "enron_sample_5000.csv"},
        {"stage_step": "02_excluded_prohibited_folders", "count": -excluded_counts["prohibited_folder"], "notes": "sent, sent_items, _sent_mail, drafts, deleted, trash, outbox"},
        {"stage_step": "03_excluded_owner_sender", "count": -excluded_counts["mailbox_owner_sender"], "notes": "From matches mailbox owner (received-only interpretation)"},
        {"stage_step": "04_excluded_empty_body", "count": -excluded_counts["empty_body"], "notes": "No body text after HTML/header parsing"},
        {"stage_step": "05_excluded_non_english", "count": -excluded_counts["non_english"], "notes": "Non-English filter"},
        {"stage_step": "06_excluded_duplicate_body", "count": -excluded_counts["duplicate_body"], "notes": "Exact whitespace-normalized body duplicates"},
        {"stage_step": "07_excluded_potential_client", "count": -excluded_counts["excluded_potential_client_email"], "notes": "External emails matching client/customer cues (flagged for review)"},
        {"stage_step": "08_net_eligible_emails", "count": len(eligible_records), "notes": "Remaining eligible pool for classification"},
    ]
    write_csv(AUDIT_DIR / "eligible_summary.csv", ["stage_step", "count", "notes"], eligible_summary)

    # 5. Category candidate distribution (preliminary heuristic on eligible pool)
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
    cand_counts = Counter(r["candidate_category"] for r in eligible_records)
    cand_rows = [{"category": c, "preliminary_candidate_count": cand_counts[c]} for c in all_17]
    write_csv(AUDIT_DIR / "category_candidate_distribution.csv", ["category", "preliminary_candidate_count"], cand_rows)

    # 6. Rare-category availability report (target >= 30)
    targets = {
        "calendar_message": 30,
        "workflow_notification": 30,
        "vendor_or_partner_conversation": 30,
        "personal_conversation": 30,
        "auto_reply": 30,
        "bounce": 30,
    }
    rare_rows = []
    for cat, target in targets.items():
        cnt = cand_counts[cat]
        rare_rows.append(
            {
                "category": cat,
                "target_minimum": target,
                "eligible_sample_candidates": cnt,
                "meets_target_in_sample": cnt >= target,
                "shortfall_in_sample": max(0, target - cnt),
                "complete_corpus_status": "not_checked_locally (375MB full Enron CSV not in workspace)",
            }
        )
    write_csv(
        AUDIT_DIR / "rare_category_availability.csv",
        ["category", "target_minimum", "eligible_sample_candidates", "meets_target_in_sample", "shortfall_in_sample", "complete_corpus_status"],
        rare_rows,
    )

    # 7. Data cleaning report
    cleaning_rows = [{"metric": k, "count": v} for k, v in sorted(cleaning_stats.items())]
    write_csv(AUDIT_DIR / "data_cleaning_report.csv", ["metric", "count"], cleaning_rows)

    # Console summary
    print("=== STAGE 1 NON-DESTRUCTIVE AUDIT COMPLETE ===")
    print(f"Total source rows: {len(raw_rows)}")
    print("Folder groups:", dict(folder_group_counts))
    print("Owner-sender flagged:", len(owner_rows), dict(Counter(r["owner_status"] for r in owner_rows)))
    print("Client-audit flagged:", len(client_rows), dict(Counter(r["client_flag_type"] for r in client_rows)))
    print("Exclusions applied in audit:", dict(excluded_counts))
    print(f"Net eligible emails: {len(eligible_records)}")
    print("\nPreliminary category candidate distribution (eligible pool):")
    for row in cand_rows:
        print(f"  {row['category']:35s} {row['preliminary_candidate_count']}")
    print("\nRare-category availability (target >= 30):")
    for row in rare_rows:
        print(
            f"  {row['category']:35s} candidates={row['eligible_sample_candidates']:4d} "
            f"meets_30={row['meets_target_in_sample']} shortfall={row['shortfall_in_sample']}"
        )
    print("\nData cleaning metrics:")
    for row in cleaning_rows:
        print(f"  {row['metric']:35s} {row['count']}")


if __name__ == "__main__":
    main()
