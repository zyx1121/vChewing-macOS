#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pypinyin>=0.53"]
# ///
"""Tests for sync.py against a fake container folder. Run: uv run Scripts/ZyxUserData/test_sync.py"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import sync  # noqa: E402

NOW = 2_000_000_000.0
DAY = 86400


def pick(reading, value, rank, days_ago=1, mode="cht"):
  return json.dumps({"mode": mode, "rank": rank, "reading": reading, "value": value, "ts": NOW - days_ago * DAY})


class SyncTests(unittest.TestCase):
  def setUp(self):
    self.tmp = tempfile.TemporaryDirectory()
    self.root = Path(self.tmp.name)
    (self.root / "vChewing").mkdir()
    (self.root / sync.USERDATA).write_text("# header\n奶龍 ㄋㄞˇ-ㄌㄨㄥˊ\n", encoding="utf-8")
    (self.root / sync.SEQUENCE).write_text("# header\nㄗㄞˋ 再 在\n", encoding="utf-8")
    self.store = sync.Store(None, self.root)

  def tearDown(self):
    self.tmp.cleanup()

  def write_log(self, rows):
    (self.root / sync.SELECTION_LOG).write_text("\n".join(rows) + "\n", encoding="utf-8")

  def run_sync(self):
    return sync.sync(self.store, None, False, NOW)

  def test_learns_repeated_paged_picks_only(self):
    self.write_log([
      pick("ㄐㄧㄝˊ", "捷", 6), pick("ㄐㄧㄝˊ", "捷", 4),  # twice, paged: learned
      pick("ㄔㄠ", "抄", 3),  # once: not learned
      pick("ㄕㄢ", "刪", 0), pick("ㄕㄢ", "刪", 0),  # first candidate: not learned
      pick("ㄅㄚ", "八", 2, days_ago=9), pick("ㄅㄚ", "八", 2, days_ago=8),  # too old
      pick("ㄑㄩㄢˊ-ㄒㄧㄢˋ", "權限", 1), pick("ㄑㄩㄢˊ-ㄒㄧㄢˋ", "權限", 1),  # phrase: userdata
      pick("ㄗㄞˋ", "在", 1), pick("ㄗㄞˋ", "在", 1),  # owner already ordered ㄗㄞˋ by hand
    ])
    self.run_sync()
    seq = (self.root / sync.SEQUENCE).read_text(encoding="utf-8")
    ud = (self.root / sync.USERDATA).read_text(encoding="utf-8")
    _, seq_block = sync.split_block(seq, "learned")
    self.assertEqual(seq_block, ["ㄐㄧㄝˊ 捷"])
    self.assertIn("ㄗㄞˋ 再 在", seq)
    _, ud_block = sync.split_block(ud, "learned")
    self.assertEqual(ud_block, ["權限 ㄑㄩㄢˊ-ㄒㄧㄢˋ"])
    self.assertTrue(ud.startswith("# header\n奶龍 ㄋㄞˇ-ㄌㄨㄥˊ\n"))

  def test_learned_entries_stay_and_rerun_is_a_no_op(self):
    self.write_log([pick("ㄐㄧㄝˊ", "捷", 6), pick("ㄐㄧㄝˊ", "捷", 4)])
    self.run_sync()
    first = (self.root / sync.SEQUENCE).read_text(encoding="utf-8")
    self.write_log([])  # a week later the log no longer shows the picks
    report = self.run_sync()
    self.assertEqual((self.root / sync.SEQUENCE).read_text(encoding="utf-8"), first)
    self.assertIn(f"{sync.SEQUENCE}: unchanged", report)

  def test_empty_userdata_is_never_overwritten(self):
    (self.root / sync.USERDATA).write_text("", encoding="utf-8")
    self.write_log([pick("ㄑㄩㄢˊ-ㄒㄧㄢˋ", "權限", 1), pick("ㄑㄩㄢˊ-ㄒㄧㄢˋ", "權限", 1)])
    with self.assertRaises(RuntimeError):
      self.run_sync()
    self.assertEqual((self.root / sync.USERDATA).read_text(encoding="utf-8"), "")

  def test_newer_pick_moves_to_front(self):
    self.assertEqual(sync.merge_sequence(["ㄐㄧㄝˊ 捷"], [("ㄐㄧㄝˊ", "節")]), ["ㄐㄧㄝˊ 節 捷"])

  def test_backup_before_write(self):
    self.write_log([pick("ㄐㄧㄝˊ", "捷", 6), pick("ㄐㄧㄝˊ", "捷", 4)])
    self.run_sync()
    backups = list((self.root / sync.BACKUP_DIR).glob("candidate-sequence-cht.txt.*"))
    self.assertEqual(len(backups), 1)
    self.assertEqual(backups[0].read_text(encoding="utf-8"), "# header\nㄗㄞˋ 再 在\n")

  def test_member_block_has_name_and_mailbox(self):
    members = [{"name": "詹詠翔", "email": "a@b.tw"}, {"name": "John", "email": "j@b.tw"}]
    body = sync.member_block(members, {})
    self.assertEqual(body, ["詹詠翔 ㄓㄢ-ㄩㄥˇ-ㄒㄧㄤˊ", "a@b.tw ㄓㄢ-ㄩㄥˇ-ㄒㄧㄤˊ-ㄒㄧㄣˋ-ㄒㄧㄤ"])

  def test_surname_table_and_second_reading(self):
    lexicon = {"朝": {"ㄔㄠˊ": -5.1, "ㄓㄠ": -5.2}, "福": {"ㄈㄨˊ": -5.0, "ㄈㄨˋ": -9.0}}
    self.assertEqual(
      sync.name_readings("覃朝福", lexicon),
      ["ㄑㄧㄣˊ-ㄔㄠˊ-ㄈㄨˊ", "ㄑㄧㄣˊ-ㄓㄠ-ㄈㄨˊ", "ㄊㄢˊ-ㄔㄠˊ-ㄈㄨˊ", "ㄊㄢˊ-ㄓㄠ-ㄈㄨˊ"],
    )


if __name__ == "__main__":
  unittest.main()
