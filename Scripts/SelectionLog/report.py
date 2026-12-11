#!/usr/bin/env python3
"""Summarize vChewing's local candidate selection log.

The log is written by the input method when "Keep a local log of candidate
picks" is on. Each line is one explicit pick from the candidate window:
{"mode", "rank", "reading", "total", "ts", "value"}.

This script only reads local files and prints to stdout. It shows words and
readings, never sentences, because the log holds nothing else.

Usage:
  report.py [--log PATH] [--mode cht|chs] [--days N] [--min-picks N] [--top N]
            [--phrases-only]
"""

import argparse
import collections
import json
import os
import sys
import time

CONTAINER = os.path.expanduser(
    "~/Library/Containers/tw.zyx.inputmethod.vChewing/Data/Library/Application Support"
)
DEFAULT_LOG = os.path.join(CONTAINER, "vChewing_selection-log.jsonl")


def user_phrase_path(mode):
    return os.path.join(CONTAINER, "vChewing", f"userdata-{mode}.txt")


def load_records(path, mode, since):
    records = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if rec.get("mode") != mode or rec.get("ts", 0) < since:
                continue
            records.append(rec)
    return records


def load_user_phrases(path):
    phrases = set()
    if not os.path.exists(path):
        return phrases
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if not line.strip() or line[0] in "# ":
                continue
            parts = line.split()
            if len(parts) >= 2:
                phrases.add((parts[0], parts[1]))
    return phrases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--log", default=DEFAULT_LOG)
    parser.add_argument("--mode", default="cht", choices=["cht", "chs"])
    parser.add_argument("--days", type=float, default=0, help="only the last N days (0 = all)")
    parser.add_argument("--min-picks", type=int, default=3, help="picks needed to suggest a phrase")
    parser.add_argument("--top", type=int, default=20)
    parser.add_argument("--phrases-only", action="store_true", help="print only the phrase lines")
    parser.add_argument("--dominance", type=float, default=0.8,
                        help="share of all picks of a reading the top candidate needs to be suggested")
    parser.add_argument("--user-phrases", default=None, help="user phrase file to skip known entries")
    args = parser.parse_args()

    if not os.path.exists(args.log):
        sys.exit(f"No log at {args.log}. Turn on the log in vChewing settings and pick a few candidates.")
    since = time.time() - args.days * 86400 if args.days > 0 else 0
    records = load_records(args.log, args.mode, since)
    known = load_user_phrases(args.user_phrases or user_phrase_path(args.mode))

    def is_change(rec):
        # Older lines have no "changed"; fall back to "not the first candidate".
        return rec["changed"] if rec.get("changed") is not None else rec["rank"] > 0

    changes = [r for r in records if is_change(r)]
    picks_by_reading = collections.Counter(r["reading"] for r in records)
    off_first_by_reading = collections.Counter(r["reading"] for r in changes)
    chosen = collections.Counter((r["value"], r["reading"]) for r in changes)
    all_picks = collections.Counter((r["value"], r["reading"]) for r in records)
    rank_sum = collections.defaultdict(int)
    for r in changes:
        rank_sum[(r["value"], r["reading"])] += r["rank"]

    # One suggestion per reading, and only when one candidate clearly wins:
    # a user phrase lifts that candidate everywhere, so pinning one of two
    # homophones he uses in turn (得 and 地) would cause new wrong characters.
    suggestions, mixed = [], []
    for reading, total in off_first_by_reading.items():
        value, count = max(
            ((v, c) for (v, rd), c in chosen.items() if rd == reading), key=lambda item: item[1]
        )
        if count < args.min_picks or (value, reading) in known:
            continue
        if count / picks_by_reading[reading] >= args.dominance:
            suggestions.append((value, reading, count))
        else:
            mixed.append((reading, picks_by_reading[reading]))
    suggestions.sort(key=lambda item: -item[2])
    mixed.sort(key=lambda item: -item[1])

    if args.phrases_only:
        for value, reading, _ in suggestions:
            print(f"{value} {reading}")
        return

    off_first = sum(off_first_by_reading.values())
    print(f"Picks: {len(records)}  Changed the text: {off_first}  Mode: {args.mode}")
    print()
    print(f"Top corrections (readings where the pick changed the text), top {args.top}:")
    print(f"{'reading':<24} {'fix':>4} {'picks':>5}  most chosen")
    for reading, count in off_first_by_reading.most_common(args.top):
        best = max(
            ((v, c) for (v, rd), c in chosen.items() if rd == reading), key=lambda item: item[1]
        )
        print(f"{reading:<24} {count:>4} {picks_by_reading[reading]:>5}  {best[0]} (x{best[1]})")
    print()
    print(f"Suggested user phrases (one candidate wins at least {args.dominance:.0%} of a reading's picks, {args.min_picks}+ changes):")
    for value, reading, count in suggestions:
        avg_rank = rank_sum[(value, reading)] / count + 1
        print(f"{value} {reading}    # x{count}, average position {avg_rank:.1f}")
    if not suggestions:
        print("(none yet)")
    if mixed:
        print()
        print("Mixed readings (several candidates, depends on context; no phrase suggested):")
        for reading, total in mixed:
            values = ", ".join(
                f"{v} x{c}" for (v, rd), c in all_picks.most_common() if rd == reading
            )
            print(f"{reading:<24} {total:>4}  {values}")


if __name__ == "__main__":
    main()
