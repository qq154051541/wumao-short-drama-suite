"""build_h3_shots.py v2（演绎引擎）回归：不跑 ComfyUI，只验投喂稿结构与护栏。

运行：python -m unittest scripts/test_build_h3_shots.py
"""
import json
import tempfile
import unittest
from pathlib import Path

import build_h3_shots as B

FIELDS_REF = ["subject_definitions", "summary", "retention_analysis",
              "detailed_description", "overall_soundscape", "non_diegetic_music"]
FIELDS_BASE = ["integrated_multimodal_description", "overall_soundscape", "non_diegetic_music"]

CAST = {
    "cast": {
        "lin": {"name": "Lin", "face": "a 28-year-old woman with a black bob and pale skin",
                "wardrobe": "a grey wool coat over a white shirt", "board": "b/lin.png", "ref": "r/lin.png",
                "voice": "a low, steady female voice", "pronoun": "she", "speaker": "S1"},
        "zhao": {"name": "Zhao", "face": "a 40-year-old man with a shaved head",
                 "wardrobe": "a black tactical jacket", "board": "b/zhao.png", "ref": "r/zhao.png",
                 "voice": "a gravelly, slow male voice", "pronoun": "he", "speaker": "S2"},
    },
    "places": {"kitchen": {"text": "narrow apartment kitchen", "ref": "r/kitchen.png"}},
    "props": {"cup": {"name": "chipped white mug", "board": "b/cup.png", "ref": "r/cup.png"}},
}


def line(sp, text, delivery="in a low, even voice", **kw):
    d = {"speaker": sp, "text": text, "body": "sets the mug down", "face": "eyes stay on his",
         "delivery": delivery, "after": "She lets the silence sit"}
    d.update(kw)
    return d


def shot(**kw):
    base = {"id": "S01", "seconds": 5.17, "cast_ids": ["lin", "zhao"], "place": "kitchen",
            "camera": "A medium two-shot, locked off.", "casting": "<Subject 1> stands left of the counter.",
            "action": "Lin sets the mug down and waits.",
            "lines": [line("S1", "你早就知道了。"), line("S2", "知道什么。", "flat and clipped")],
            "guard": "No subtitles.", "sound": "A refrigerator hums.", "music": "none"}
    base.update(kw)
    return base


def sections(text):
    out, cur = {}, None
    for ln in text.splitlines():
        for k in FIELDS_REF + FIELDS_BASE:
            if ln.startswith(k + ":"):
                cur = k
                out[cur] = ln[len(k) + 1:].strip()
                break
        else:
            if cur and ln.strip():
                out[cur] += " " + ln.strip()
    return out


class Ref2VA(unittest.TestCase):
    def setUp(self):
        self.text, self.refs, self.slots, self.warnings = B.build_one(
            "e01", shot(), CAST["cast"], CAST["places"], CAST["props"])

    def test_six_fields_in_order(self):
        keys = [k for k in FIELDS_REF if k + ":" in self.text]
        self.assertEqual(keys, FIELDS_REF)
        for i in range(5):
            self.assertLess(self.text.index(FIELDS_REF[i] + ":"), self.text.index(FIELDS_REF[i + 1] + ":"))

    def test_wardrobe_lock_prefix_and_single_definition(self):
        sub = sections(self.text)["subject_definitions"]
        self.assertTrue(sub.startswith("Characters and wardrobe, keep identical in every shot: <Subject 1> is Lin"))
        self.assertEqual(sub.count("<Subject 1> is"), 1, "同一 Subject 不得重复定义")
        self.assertIn("Lin wears a grey wool coat", sub)
        self.assertIn("speaks with a low, steady female voice", sub)

    def test_scene_not_attached_by_default(self):
        self.assertEqual(self.slots, ["Picture 1", "Picture 2"], "坑D：场景默认不挂图")
        self.assertNotIn("<Subject 3>", self.text)
        self.assertIn("in the narrow apartment kitchen", self.text)

    def test_scene_attached_when_requested(self):
        text, _, slots, _ = B.build_one("e01", shot(scene_ref=True), CAST["cast"], CAST["places"], {})
        self.assertEqual(slots, ["Picture 1", "Picture 2", "Picture 3"])
        self.assertIn("<Subject 3> is the location defined by <Picture 3>", text)

    def test_dialogue_has_body_face_delivery_after(self):
        d = sections(self.text)["detailed_description"]
        self.assertIn("<Subject 1> (S1) sets the mug down, eyes stay on his; she says in a low, even voice, <d>[Chinese] 你早就知道了。</d>", d)
        self.assertIn("<Subject 2> (S2) sets the mug down, eyes stay on his; he says, flat and clipped, <d>[Chinese] 知道什么。</d>", d)
        self.assertNotIn("(S1) says, <d>", d, "零演绎旧模板不得复现")

    def test_guards_airlock_settle(self):
        d = sections(self.text)["detailed_description"]
        self.assertIn("For the first second nobody speaks:", d)
        self.assertIn("Neither character speaks again; both mouths stay closed through the final frame.", d)
        self.assertIn("Exactly two people in frame.", d)
        self.assertIn("No subtitles.", d)
        self.assertEqual(sections(self.text)["non_diegetic_music"], "N/A")

    def test_refs_json_meta(self):
        self.assertEqual(self.refs["pictures"]["Picture 1"]["role"], "cast:lin")
        self.assertEqual(self.refs["meta"]["mode"], "ref2va")
        self.assertEqual(self.refs["meta"]["speakers"], ["S1", "S2"])
        self.assertEqual(self.refs["meta"]["count_guard"], "Exactly two people in frame.")


class SilenceGuard(unittest.TestCase):
    def test_listener_gets_closed_mouth_guard(self):
        text, *_ = B.build_one("e01", shot(lines=[line("S1", "你早就知道了。")]), CAST["cast"], CAST["places"], {})
        d = sections(text)["detailed_description"]
        self.assertIn("<Subject 2> remains completely silent with his mouth closed, speaking no dialogue.", d)
        self.assertNotIn("<Subject 1> remains completely silent", d)
        self.assertIn("Neither character speaks again", d)

    def test_single_speaker_pronoun(self):
        text, *_ = B.build_one("e01", shot(cast_ids=["zhao"], lines=[line("S2", "走。")]), CAST["cast"], CAST["places"], {})
        d = sections(text)["detailed_description"]
        self.assertIn("He does not speak again; his lips stay closed through the final frame.", d)
        self.assertIn("Exactly one person in frame.", d)

    def test_offscreen_official_phrase_and_no_she_line(self):
        text, *_ = B.build_one("e01", shot(cast_ids=["zhao"], lines=[], seconds=3.0,
                                            offscreen=[{"speaker": "S1", "who": "Lin's voice", "text": "别碰它。", "delivery": "sharp"}]),
                               CAST["cast"], CAST["places"], {})
        d = sections(text)["detailed_description"]
        self.assertIn("Lin's voice (S1), sharp, says in an off-screen voiceover, <d>[Chinese] 别碰它。</d> while his lips remain completely closed.", d)
        self.assertNotIn("speaks again", d, "无画内台词时不输出「不再说话」")
        self.assertIn("For the first half second nobody speaks:", d, "3 s 插入镜 AIRLOCK 缩短")


class I2VA(unittest.TestCase):
    def test_three_fields_and_instruction_first_line(self):
        text, refs, slots, _ = B.build_one(
            "e01", shot(mode="i2va", cast_ids=["lin"], lines=[line("S1", "我不是回来了。", "barely above a whisper")],
                        first_frame="02_assets/h3_frames/S01.png"),
            CAST["cast"], CAST["places"], {})
        self.assertEqual(text.splitlines()[0], B.I2VA_INSTRUCTION)
        keys = [k for k in FIELDS_BASE if k + ":" in text]
        self.assertEqual(keys, FIELDS_BASE)
        self.assertIn("[Shot 1] Live-action, cinematic.", text)
        self.assertIn("The first frame is <Picture 1>:", text)
        self.assertIn("From the first frame onward:", text)
        self.assertEqual(slots, ["Picture 1"])
        self.assertEqual(refs["pictures"]["Picture 1"]["role"], "first_frame")
        self.assertNotIn("subject_definitions", text)

    def test_i2va_requires_first_frame(self):
        with self.assertRaises(ValueError):
            B.build_one("e01", shot(mode="i2va"), CAST["cast"], CAST["places"], {})


class Budget(unittest.TestCase):
    def test_missing_delivery_is_error(self):
        with self.assertRaisesRegex(ValueError, "缺演绎"):
            B.build_one("e01", shot(lines=[{"speaker": "S1", "text": "你早就知道了。"}]), CAST["cast"], CAST["places"], {})

    def test_v1_pair_parses_but_needs_delivery(self):
        self.assertEqual(B.normalize_lines([["S1", "你早就知道了。"]]), [{"speaker": "S1", "text": "你早就知道了。"}])
        with self.assertRaisesRegex(ValueError, "缺演绎"):
            B.build_one("e01", shot(lines=[["S1", "你早就知道了。"]]), CAST["cast"], CAST["places"], {})

    def test_three_lines_rejected(self):
        with self.assertRaisesRegex(ValueError, "> 2"):
            B.build_one("e01", shot(lines=[line("S1", "一。"), line("S2", "二。"), line("S1", "三。")]),
                        CAST["cast"], CAST["places"], {})

    def test_over_budget_warns_then_strict_raises(self):
        long = line("S1", "你早就知道了你早就知道了你早就", "flat")
        _, _, _, warns = B.build_one("e01", shot(lines=[long]), CAST["cast"], CAST["places"], {})
        self.assertTrue(any("字 > 预算" in w or "> 10 字" in w for w in warns))
        with self.assertRaises(ValueError):
            B.build_one("e01", shot(lines=[long]), CAST["cast"], CAST["places"], {}, strict=True)

    def test_duration_bounds(self):
        with self.assertRaises(ValueError):
            B.build_one("e01", shot(seconds=2.0), CAST["cast"], CAST["places"], {})

    def test_unknown_speaker_rejected(self):
        with self.assertRaises(KeyError):
            B.build_one("e01", shot(lines=[line("S9", "谁。")]), CAST["cast"], CAST["places"], {})


class Helpers(unittest.TestCase):
    def test_vp_strips_leading_pronoun(self):
        self.assertEqual(B._vp("She sets the mug down"), "sets the mug down")
        self.assertEqual(B._vp("Her eyes stay on his"), "eyes stay on his")
        self.assertEqual(B._vp("The mug clicks"), "The mug clicks")

    def test_chars_counts_han_only(self):
        self.assertEqual(B._chars("你早就知道了。"), 6)

    def test_line_block_delivery_joiner(self):
        out = B.line_block("<Subject 1>", "S1", line("S1", "走。", "with a tired laugh"), ("she", "her", "her"))
        self.assertIn("she says with a tired laugh, <d>", out)
        out2 = B.line_block("<Subject 1>", "S1", line("S1", "走。", "flat, clipped"), ("she", "her", "her"))
        self.assertIn("she says, flat, clipped, <d>", out2)


class EndToEnd(unittest.TestCase):
    def test_cli_writes_segment_packages(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "02_assets").mkdir()
            (root / "04_feed").mkdir()
            for rel in ("b/lin.png", "b/zhao.png", "r/lin.png", "r/zhao.png"):
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"\x89PNG")
            (root / "02_assets/H3_CAST.json").write_text(json.dumps(CAST, ensure_ascii=False), encoding="utf-8-sig")
            shots = [shot(), shot(id="S02", lines=[], offscreen=[{"speaker": "S1", "text": "别碰它。", "delivery": "sharp"}]),
                     shot(id="S03", lines=[{"speaker": "S1", "text": "缺演绎。"}])]
            (root / "04_feed/e01_shots.json").write_text(json.dumps(shots, ensure_ascii=False), encoding="utf-8")
            import sys
            argv = sys.argv
            sys.argv = ["build_h3_shots.py", "--root", str(root), "--ep", "e01"]
            try:
                with self.assertRaises(SystemExit) as cm:
                    B.main()
            finally:
                sys.argv = argv
            self.assertEqual(cm.exception.code, 1, "有失败段必须非零退出")
            self.assertTrue((root / "04_feed/segments/E01-S01/prompt.txt").is_file())
            self.assertTrue((root / "04_feed/segments/E01-S02/refs.json").is_file())
            self.assertFalse((root / "04_feed/segments/E01-S03").exists())
            tl = json.loads((root / "04_feed/e01_timeline.json").read_text(encoding="utf-8"))
            self.assertEqual(tl, ["E01-S01", "E01-S02"])

    def test_cli_flat_global_segment_ids(self):
        """--flat：段目录 = 全局段号 S01（导演台 SEGMENT_ID_RE 口径）。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "02_assets").mkdir()
            (root / "04_feed").mkdir()
            for rel in ("b/lin.png", "b/zhao.png", "r/lin.png", "r/zhao.png"):
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"\x89PNG")
            (root / "02_assets/H3_CAST.json").write_text(json.dumps(CAST, ensure_ascii=False), encoding="utf-8-sig")
            (root / "04_feed/e01_shots.json").write_text(json.dumps([shot()], ensure_ascii=False), encoding="utf-8")
            import sys
            argv = sys.argv
            sys.argv = ["build_h3_shots.py", "--root", str(root), "--ep", "e01", "--flat"]
            try:
                B.main()
            finally:
                sys.argv = argv
            self.assertTrue((root / "04_feed/segments/S01/prompt.txt").is_file())
            self.assertFalse((root / "04_feed/segments/E01-S01").exists())
            tl = json.loads((root / "04_feed/e01_timeline.json").read_text(encoding="utf-8"))
            self.assertEqual(tl, ["S01"])


if __name__ == "__main__":
    unittest.main()
