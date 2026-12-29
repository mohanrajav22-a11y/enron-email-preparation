"""
Upgraded Batch-Aware CLI Review Helper for review/email_classification_review.csv

Shares scripts/review_core.py with scripts/review_ui.py so CLI and Web UI
maintain identical triage prioritization, atomic auto-save, audit trail
logging, and strict verified-only export.

Usage:
  python scripts/review_helper.py --stats
  python scripts/review_helper.py --filter needs_client_exclusion_check
  python scripts/review_helper.py --filter p1 --batch-size 15
  python scripts/review_helper.py --export
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import review_core  # noqa: E402


def print_stats() -> None:
    _, rows = review_core.load_review_rows()
    review_core.ensure_preexisting_audit_entries(rows, "review_helper_cli")
    s = review_core.compute_stats(rows)
    print(f"Total review rows        : {s['total']}")
    print(f"Human verified total     : {s['verified_total']} (included={s['verified_included']}, excluded_client={s['excluded_client']})")
    print(f"Remaining unverified     : {s['remaining']}")
    print(f"Approved vs Changed      : approved={s['approved_unchanged']}, changed={s['changed_from_suggested']}")
    print("Status breakdown         :", s["status_counts"])
    print("Priority tiers remaining :", s["tier_remaining"])
    if s["verified_by_category"]:
        print("Verified categories      :", s["verified_by_category"])


def interactive_loop(status_filter: str | None, batch_size: int, group_by: str) -> None:
    _, rows = review_core.load_review_rows()
    review_core.ensure_preexisting_audit_entries(rows, "review_helper_cli")

    candidates = []
    for r in rows:
        if review_core.is_row_human_verified(r):
            continue
        meta = review_core.compute_triage_metadata(r)
        if status_filter == "p1" and meta["priority_tier"] != "P1_HIGH_RISK":
            continue
        elif status_filter and status_filter != "p1" and r["verification_status"] != status_filter:
            continue
        candidates.append((r, meta))

    if not candidates:
        print("No unverified rows match that filter.")
        print_stats()
        return

    tier_rank = {"P1_HIGH_RISK": 0, "P2_MEDIUM_CHECK": 1, "P3_STANDARD": 2}
    if group_by == "category":
        candidates.sort(key=lambda x: (x[0]["suggested_category"], str(x[1]["sender_domain"]), x[0]["key"]))
    else:
        candidates.sort(key=lambda x: (tier_rank[str(x[1]["priority_tier"])], x[0]["suggested_category"], x[0]["key"]))

    total_batches = (len(candidates) + batch_size - 1) // batch_size
    print(f"Loaded {len(candidates)} pending rows in {total_batches} batches of {batch_size}.")
    print("Note: Triage priority/confidence is for review ordering ONLY, never proof of correctness.")
    for idx, cat in enumerate(review_core.APPROVED_CATEGORIES, 1):
        print(f"  [{idx:2d}] {cat}")
    print("  [x]  EXCLUDE_CLIENT | [s] Skip | [full] Full body | [q] Quit (auto-saved)")

    for pos, (r, meta) in enumerate(candidates, 1):
        batch_num = (pos - 1) // batch_size + 1
        in_batch = (pos - 1) % batch_size + 1
        print("\n" + "=" * 78)
        print(
            f"[Batch {batch_num}/{total_batches} | Item {in_batch}/{batch_size} | Overall {pos}/{len(candidates)}] "
            f"Tier={meta['priority_tier']} (triage={meta['triage_confidence']})"
        )
        print(f"Key     : {r['key']} | Status: {r['verification_status']}")
        print(f"From    : {r['from_address']}")
        print(f"To      : {r['to_addresses']}")
        print(f"Subject : {r['subject']}")
        if meta["suspicious_flags"]:
            print(f"Alerts  : {', '.join(meta['suspicious_flags'])}")
        print("-" * 78)
        print(r["body"][:1800])
        if len(r["body"]) > 1800:
            print(f"... [truncated {len(r['body']) - 1800} chars; type 'full' to read all]")
        print("-" * 78)
        print(f"Suggested : {r['suggested_category']}")
        print(f"Reason    : {r['classification_reason']}")
        if r["unsure_note"]:
            print(f"Unsure    : {r['unsure_note']}")

        item_start = time.monotonic()
        while True:
            cmd = input(
                "Action ([Enter]=approve, 1-16 or name=change, x=EXCLUDE_CLIENT, s=skip, full=full body, q=quit): "
            ).strip()
            if cmd.lower() == "full":
                print("\n" + r["body"] + "\n")
                continue
            if cmd.lower() == "q":
                print("All decisions saved automatically.")
                print_stats()
                return
            if cmd.lower() == "s":
                break
            if cmd.lower() == "x":
                note = input("Optional exclusion note (Enter to keep current): ").strip()
                review_core.apply_decision(
                    key=r["key"],
                    decision=review_core.EXCLUDE_MARKER,
                    unsure_note=note if note else None,
                    reviewer_tool="review_helper_cli",
                    review_duration_sec=round(time.monotonic() - item_start, 2),
                )
                break
            if cmd == "":
                chosen = r["suggested_category"]
            elif cmd.isdigit() and 1 <= int(cmd) <= len(review_core.APPROVED_CATEGORIES):
                chosen = review_core.APPROVED_CATEGORIES[int(cmd) - 1]
            elif cmd in review_core.APPROVED_CATEGORIES:
                chosen = cmd
            else:
                print("Invalid choice. Enter 1-16, exact category name, Enter, x, s, full, or q.")
                continue

            note = input("Optional unsure_note update (Enter to keep current, '-' to clear): ").strip()
            note_arg = "" if note == "-" else (note if note else None)
            review_core.apply_decision(
                key=r["key"],
                decision=chosen,
                unsure_note=note_arg,
                reviewer_tool="review_helper_cli",
                review_duration_sec=round(time.monotonic() - item_start, 2),
            )
            break

    print("\nSession complete!")
    print_stats()


def main() -> None:
    parser = argparse.ArgumentParser(description="Batch-aware CLI review helper")
    parser.add_argument("--stats", action="store_true", help="Show review progress stats and exit")
    parser.add_argument("--filter", type=str, default=None, help="Filter: p1, needs_client_exclusion_check, needs_human_review_uncertain, pending_human_review")
    parser.add_argument("--batch-size", type=int, default=20, help="Batch size for review navigation")
    parser.add_argument("--group-by", choices=["priority", "category"], default="priority")
    parser.add_argument("--export", action="store_true", help="Export verified-only CSV safely")
    parser.add_argument("--require-complete", action="store_true", help="Fail export unless 100%% of rows are human-verified")
    args = parser.parse_args()

    if args.stats:
        print_stats()
    elif args.export:
        res = review_core.export_verified_review(require_complete=args.require_complete)
        print("Export complete:", res)
    else:
        interactive_loop(args.filter, args.batch_size, args.group_by)


if __name__ == "__main__":
    main()
