#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导演台数据自检契约：D2 必须与后端的集段映射口径一致。"""
import json
from pathlib import Path
import tempfile
import unittest

import check_director_data


class DirectorDataContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "01_script" / "episodes").mkdir(parents=True)
        (self.root / "01_script" / "episodes" / "E01.md").write_text(
            "# E01 · 测试\n", encoding="utf-8"
        )

    def tearDown(self):
        self.tmp.cleanup()

    def d2(self):
        rows = [r for r in check_director_data.check(self.root) if r["code"] == "D2"]
        self.assertEqual(len(rows), 1, rows)
        return rows[0]

    def make_segment(self, number):
        directory = self.root / "04_feed" / "segments" / f"S{number:02d}"
        directory.mkdir(parents=True)
        for name in ("prompt.txt", "prompt.md", "refs.json"):
            (directory / name).write_text("{}" if name.endswith("json") else "", encoding="utf-8")

    def test_default_mapping_still_requires_six_segments(self):
        row = self.d2()
        self.assertEqual(row["status"], "FAIL")
        self.assertIn("S06", row["msg"])

    def test_custom_single_segment_mapping_is_respected(self):
        (self.root / "_tmp").mkdir()
        (self.root / "_tmp" / "seg_map.json").write_text(
            json.dumps({"E01": [1]}), encoding="utf-8"
        )
        self.make_segment(1)
        row = self.d2()
        self.assertEqual(row["status"], "PASS", row)
        self.assertIn("1 个段投产包", row["msg"])

    def test_custom_mapping_uses_backend_min_max_range(self):
        (self.root / "_tmp").mkdir()
        (self.root / "_tmp" / "seg_map.json").write_text(
            json.dumps({"E01": [1, 3]}), encoding="utf-8"
        )
        self.make_segment(1)
        self.make_segment(3)
        row = self.d2()
        self.assertEqual(row["status"], "FAIL")
        self.assertIn("S02", row["msg"])

    def test_invalid_custom_mapping_fails_instead_of_fallback(self):
        (self.root / "_tmp").mkdir()
        (self.root / "_tmp" / "seg_map.json").write_text(
            json.dumps({"E01": []}), encoding="utf-8"
        )
        row = self.d2()
        self.assertEqual(row["status"], "FAIL")
        self.assertIn("seg_map", row["msg"])

    def test_mixed_valid_invalid_mapping_never_reports_pass(self):
        (self.root / "01_script" / "episodes" / "E02.md").write_text(
            "# E02 · 测试\n", encoding="utf-8"
        )
        (self.root / "_tmp").mkdir()
        (self.root / "_tmp" / "seg_map.json").write_text(
            json.dumps({"E01": [1], "E02": []}), encoding="utf-8"
        )
        self.make_segment(1)
        row = self.d2()
        self.assertEqual(row["status"], "FAIL")
        self.assertIn("E02", row["msg"])


if __name__ == "__main__":
    unittest.main()
