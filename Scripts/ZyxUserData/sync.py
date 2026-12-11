#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pypinyin>=0.53"]
# ///
"""Keep the zyx build's user dictionary in step with the lab and with what the owner picks.

Two managed blocks, each between a `# >>> zyx:<name>` and a `# <<< zyx:<name>` line.
Only text inside a block is rewritten; every other line in the file stays as written.

1. `members` in userdata-cht.txt: the full name of every current WinLab member
   (portal list_lab_members, alumni left out), and "<name>信箱" whose value is the
   member's e-mail. Readings come from pypinyin, with a surname table for the
   characters whose surname reading differs; a given-name character with two
   readings gives both.
2. `learned`: a candidate the owner reached by paging (rank > 0) at least
   MIN_PICKS times within WINDOW_DAYS for the same reading. A single syllable goes
   to candidate-sequence-cht.txt (pinned first); a longer reading goes to
   userdata-cht.txt. Learned entries stay once added.

The files live on the Mac (`--host`, over ssh) or in a local folder (`--dir`, for tests).
Before a file changes, the old copy goes to a backup folder next to it.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import shlex
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

CONTAINER = "Library/Containers/tw.zyx.inputmethod.vChewing/Data/Library/Application Support"
USERDATA = "vChewing/userdata-cht.txt"
SEQUENCE = "vChewing/candidate-sequence-cht.txt"
SELECTION_LOG = "vChewing_selection-log.jsonl"
BACKUP_DIR = "zyx-userdata-backups"
KEEP_BACKUPS = 20

WINDOW_DAYS = 7
MIN_PICKS = 2
MAX_READINGS_PER_NAME = 4
MAILBOX_READING = "ㄒㄧㄣˋ-ㄒㄧㄤ"  # 信箱
# A second reading of a character counts when vChewing rates it within this many log10 units of the best one.
READING_MARGIN = 0.7

# Surname readings that differ from the everyday reading of the character.
SURNAMES: dict[str, list[str]] = {
  "單": ["ㄕㄢˋ"],
  "曾": ["ㄗㄥ"],
  "覃": ["ㄑㄧㄣˊ", "ㄊㄢˊ"],
  "解": ["ㄒㄧㄝˋ"],
  "仇": ["ㄑㄧㄡˊ"],
  "區": ["ㄡ"],
  "朴": ["ㄆㄧㄠˊ"],
  "查": ["ㄓㄚ"],
  "繆": ["ㄇㄧㄠˋ"],
  "樂": ["ㄩㄝˋ", "ㄌㄜˋ"],
  "召": ["ㄕㄠˋ"],
  "尉": ["ㄩˋ", "ㄨㄟˋ"],
  "冼": ["ㄒㄧㄢˇ"],
  "盛": ["ㄕㄥˋ"],
  "華": ["ㄏㄨㄚˋ"],
  "任": ["ㄖㄣˊ"],
  "員": ["ㄩㄣˋ"],
  "種": ["ㄔㄨㄥˊ"],
  "長": ["ㄓㄤˇ"],
  "秘": ["ㄅㄧˋ"],
  "黑": ["ㄏㄜˋ"],
  "葛": ["ㄍㄜˇ"],
  "折": ["ㄕㄜˊ"],
  "隗": ["ㄨㄟˇ"],
  "缪": ["ㄇㄧㄠˋ"],
}


# MARK: - Storage


class Store:
  """Reads and writes files under the vChewing container, on the Mac or locally."""

  def __init__(self, host: str | None, root: Path | None):
    self.host = host
    self.root = root

  def _path(self, name: str) -> str:
    if self.root is not None:
      return str(self.root / name)
    # Used inside double quotes in a bash script; CONTAINER and the names hold no quote or $.
    return f"$HOME/{CONTAINER}/{name}"

  def _ssh(self, script: str, stdin: str | None = None) -> str:
    out = subprocess.run(
      ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", self.host, "bash -c " + shlex.quote(script)],
      input=stdin, capture_output=True, text=True, timeout=120,
    )
    if out.returncode != 0:
      raise RuntimeError(f"ssh {self.host} failed: {out.stderr.strip()}")
    return out.stdout

  def read(self, name: str) -> str:
    if self.root is not None:
      p = self.root / name
      return p.read_text(encoding="utf-8") if p.exists() else ""
    return self._ssh(f'd="$HOME/{CONTAINER}"; [ -d "$d" ] || {{ echo "no container: $d" >&2; exit 3; }}; f="{self._path(name)}"; [ -f "$f" ] && cat "$f" || true')

  def write(self, name: str, text: str) -> None:
    """Back up the old file, then replace it in one rename so vChewing never reads half a file."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = name.rsplit("/", 1)[-1]
    if self.root is not None:
      target = self.root / name
      backups = self.root / BACKUP_DIR
      backups.mkdir(exist_ok=True)
      if target.exists():
        (backups / f"{base}.{stamp}").write_bytes(target.read_bytes())
      prune_local(backups, base)
      tmp = target.with_name(f".{base}.zyx-tmp")
      tmp.write_text(text, encoding="utf-8")
      tmp.replace(target)
      return
    root = f"$HOME/{CONTAINER}"
    script = f"""set -e
f="{self._path(name)}"; b="{root}/{BACKUP_DIR}"; mkdir -p "$b"
[ -f "$f" ] && cp -p "$f" "$b/{base}.{stamp}"
ls -1t "$b"/{base}.* 2>/dev/null | tail -n +{KEEP_BACKUPS + 1} | while read -r old; do rm -f "$old"; done
t="$(dirname "$f")/.{base}.zyx-tmp"; cat > "$t"; mv "$t" "$f"
"""
    self._ssh(script, stdin=text)


def prune_local(backups: Path, base: str) -> None:
  olds = sorted(backups.glob(f"{base}.*"), key=lambda p: p.stat().st_mtime, reverse=True)
  for old in olds[KEEP_BACKUPS:]:
    old.unlink()


# MARK: - Managed blocks


def begin(name: str) -> str:
  return f"# >>> zyx:{name} (written by Scripts/ZyxUserData/sync.py; edits inside are replaced)"


def end(name: str) -> str:
  return f"# <<< zyx:{name}"


def split_block(text: str, name: str) -> tuple[list[str], list[str]]:
  """Return (lines outside the block, lines inside the block)."""
  outside: list[str] = []
  inside: list[str] = []
  state = 0
  for line in text.splitlines():
    if state == 0 and (line.startswith(f"# >>> zyx:{name} ") or line == f"# >>> zyx:{name}"):
      state = 1
      continue
    if state == 1 and line == end(name):
      state = 2
      continue
    (inside if state == 1 else outside).append(line)
  return outside, inside


def put_block(outside: list[str], name: str, body: list[str]) -> str:
  while outside and not outside[-1].strip():
    outside.pop()
  lines = outside + ["", begin(name), *body, end(name)]
  return "\n".join(lines) + "\n"


def entries(lines: list[str]) -> list[tuple[str, str]]:
  """Data lines of a userdata file as (value, reading); comments and blanks left out."""
  out = []
  for line in lines:
    if not line.strip() or line.startswith("#") or line[0].isspace():
      continue
    cells = line.split()
    if len(cells) >= 2:
      out.append((cells[0], cells[1]))
  return out


# MARK: - Members


def fetch_members(token: str) -> list[dict]:
  req = urllib.request.Request(
    "https://portal.winlab.tw/api/actions/list_lab_members",
    data=b"{}",
    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    method="POST",
  )
  with urllib.request.urlopen(req, timeout=30) as resp:
    data = json.load(resp)
  if not isinstance(data, list):
    raise RuntimeError(f"list_lab_members returned {type(data).__name__}, not a list")
  return [m for m in data if m.get("status") != "alumni"]


def to_vchewing(bopomofo: str) -> str:
  """pypinyin writes the neutral tone first (˙ㄉㄜ); vChewing writes it last (ㄉㄜ˙)."""
  if bopomofo.startswith("˙"):
    return bopomofo[1:] + "˙"
  return bopomofo


def is_cjk(ch: str) -> bool:
  return "㐀" <= ch <= "鿿" or "豈" <= ch <= "﫿" or "\U00020000" <= ch <= "\U0003134f"


def load_lexicon(path: Path | None) -> dict[str, dict[str, float]]:
  """Single-character readings of vChewing's factory dictionary: char -> {reading: log10 prob}."""
  if path is None or not path.exists():
    return {}
  lines = path.read_text(encoding="utf-8").split("\n")
  vstart = lines.index("#PRAGMA:VANGUARD_HOMA_LEXICON_VALUES") + 1
  kstart = lines.index("#PRAGMA:VANGUARD_HOMA_LEXICON_KEY_LINE_MAP") + 1
  values = lines[vstart : kstart - 1]
  best: dict[str, dict[str, float]] = {}
  for line in lines[kstart:]:
    cells = line.split("\t")
    if len(cells) != 3 or "-" in cells[0]:
      continue
    key, start, count = cells[0], int(cells[1]), int(cells[2])
    for row in values[start : start + count]:
      if not row.startswith("@"):
        continue
      cols = row.split("\t")
      prob = float(cols[0][1:])
      cht = cols[2] if len(cols) > 2 and cols[2] else cols[1]
      for ch in cht.split("|"):
        if len(ch) == 1:
          readings = best.setdefault(ch, {})
          readings[key] = max(readings.get(key, -99.0), prob)
  return best


def char_readings(ch: str, lexicon: dict[str, dict[str, float]]) -> list[str]:
  """The pypinyin reading first, then readings vChewing rates close to its best one."""
  from pypinyin import Style, pinyin

  default = to_vchewing(pinyin(ch, style=Style.BOPOMOFO)[0][0])
  known = lexicon.get(ch, {})
  out = [default] if is_bopomofo(default) and (not known or default in known) else []
  if known:
    top = max(known.values())
    # A neutral-tone variant (ㄒㄧㄝ˙) is how the character reads inside a word, never in a name.
    out += [
      r for r, p in sorted(known.items(), key=lambda x: -x[1])
      if top - p <= READING_MARGIN and not r.endswith("˙")
    ]
  return list(dict.fromkeys(out))[:2]


def name_readings(name: str, lexicon: dict[str, dict[str, float]]) -> list[str]:
  per_char: list[list[str]] = []
  for i, ch in enumerate(name):
    if i == 0:
      # A surname has one reading unless the surname table says otherwise.
      readings = SURNAMES.get(ch) or char_readings(ch, lexicon)[:1]
    else:
      readings = char_readings(ch, lexicon)
    if not readings:
      return []
    per_char.append(readings)
  combos = ["-".join(c) for c in itertools.product(*per_char)]
  return combos[:MAX_READINGS_PER_NAME]


def is_bopomofo(r: str) -> bool:
  return all("㄀" <= c <= "ㄯ" or c in "ˊˇˋ˙" for c in r)


def member_block(members: list[dict], lexicon: dict[str, dict[str, float]]) -> list[str]:
  body: list[str] = []
  for m in sorted(members, key=lambda m: (m.get("name") or "")):
    name = (m.get("name") or "").strip()
    if len(name) < 2 or not all(is_cjk(c) for c in name):
      continue
    email = (m.get("email") or "").strip()
    for reading in name_readings(name, lexicon):
      body.append(f"{name} {reading}")
      if email and " " not in email:
        body.append(f"{email} {reading}-{MAILBOX_READING}")
  return body


# MARK: - Learning


def learned_picks(log_text: str, now: float) -> list[tuple[str, str, float]]:
  """(reading, value, last pick time) for picks made by paging, often enough, lately."""
  counts: Counter[tuple[str, str]] = Counter()
  last: dict[tuple[str, str], float] = {}
  for line in log_text.splitlines():
    try:
      row = json.loads(line)
    except json.JSONDecodeError:
      continue
    if row.get("mode") != "cht" or int(row.get("rank", 0)) <= 0:
      continue
    ts = float(row.get("ts", 0))
    if now - ts > WINDOW_DAYS * 86400:
      continue
    key = (row.get("reading", ""), row.get("value", ""))
    if not key[0] or not key[1] or " " in key[1]:
      continue
    counts[key] += 1
    last[key] = max(last.get(key, 0), ts)
  return sorted(((r, v, last[(r, v)]) for (r, v), n in counts.items() if n >= MIN_PICKS), key=lambda x: x[2])


def merge_sequence(old_body: list[str], picks: list[tuple[str, str]]) -> list[str]:
  """Keep the learned order per reading; a newer pick moves to the front."""
  order: dict[str, list[str]] = {}
  for line in old_body:
    cells = line.split()
    if len(cells) >= 2 and not line.startswith("#"):
      order[cells[0]] = cells[1:]
  for reading, value in picks:
    values = [v for v in order.get(reading, []) if v != value]
    order[reading] = [value, *values]
  return [f"{r} {' '.join(vs)}" for r, vs in sorted(order.items())]


# MARK: - Main


def sync(store: Store, token: str | None, dry_run: bool, now: float, lexicon_path: Path | None = None) -> list[str]:
  report: list[str] = []
  userdata = store.read(USERDATA)
  if not userdata.strip():
    # vChewing always writes a header, so an empty read means the read went wrong. Never write over it.
    raise RuntimeError(f"{USERDATA} read as empty; nothing written")
  sequence = store.read(SEQUENCE)
  log_text = store.read(SELECTION_LOG)
  new_userdata = userdata

  # Learned picks.
  picks = learned_picks(log_text, now)
  single = [(r, v) for r, v, _ in picks if "-" not in r]
  multi = [(r, v) for r, v, _ in picks if "-" in r]

  seq_outside, seq_inside = split_block(sequence, "learned")
  manual_readings = {line.split()[0] for line in seq_outside if line.strip() and not line.startswith("#")}
  single = [(r, v) for r, v in single if r not in manual_readings]
  seq_body = merge_sequence(seq_inside, single)
  new_sequence = put_block(seq_outside, "learned", seq_body) if seq_body else sequence

  ud_outside, ud_learned = split_block(new_userdata, "learned")
  known = set(entries(ud_outside))
  learned = list(dict.fromkeys(f"{v} {r}" for v, r in entries(ud_learned)))
  for r, v in multi:
    line = f"{v} {r}"
    if (v, r) not in known and line not in learned:
      learned.append(line)
  if learned:
    new_userdata = put_block(ud_outside, "learned", learned)

  # Members.
  if token:
    members = fetch_members(token)
    ud_outside, _ = split_block(new_userdata, "members")
    body = member_block(members, load_lexicon(lexicon_path))
    generated = set(entries(body))
    # A hand-added line the block now covers is dropped, so a name is listed once.
    kept = [line for line in ud_outside if tuple(line.split()[:2]) not in generated or line.startswith("#")]
    dropped = len(ud_outside) - len(kept)
    new_userdata = put_block(kept, "members", body)
    report.append(f"members: {len(members)} current, {len(body)} lines, {dropped} duplicate hand-added lines removed")

  report.append(f"learned: {len(seq_body)} single-syllable readings, {len(learned)} phrases")
  for name, old, new in ((USERDATA, userdata, new_userdata), (SEQUENCE, sequence, new_sequence)):
    if old == new:
      report.append(f"{name}: unchanged")
      continue
    report.append(f"{name}: {'would change' if dry_run else 'updated'}")
    if not dry_run:
      store.write(name, new)
  return report


def main() -> int:
  ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
  where = ap.add_mutually_exclusive_group(required=True)
  where.add_argument("--host", help="ssh host of the Mac, e.g. workbench")
  where.add_argument("--dir", type=Path, help="local folder laid out like the vChewing container (tests)")
  ap.add_argument("--dry-run", action="store_true")
  ap.add_argument("--no-members", action="store_true", help="skip the portal member sync")
  ap.add_argument("--lexicon", type=Path, help="vChewing factory dictionary (VanguardFactoryDict4Typing.txtMap) to rate readings")
  ap.add_argument("--now", type=float, help="current time as a Unix timestamp (tests)")
  args = ap.parse_args()
  token = None if args.no_members else os.environ.get("PORTAL_TOKEN")
  if not args.no_members and not token:
    print("PORTAL_TOKEN is not set; pass --no-members to skip the member sync", file=sys.stderr)
    return 2
  store = Store(args.host, args.dir)
  for line in sync(store, token, args.dry_run, args.now or time.time(), args.lexicon):
    print(line)
  return 0


if __name__ == "__main__":
  sys.exit(main())
