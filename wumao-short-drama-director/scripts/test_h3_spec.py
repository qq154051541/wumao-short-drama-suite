# -*- coding: utf-8 -*-
"""h3_spec.py 回归测试（2026-12-02 · B1：单镜段 + I2VA 路径 + h3_file 优先）。

运行：python -m unittest test_h3_spec   （workdir = scripts/）
"""
import json
import tempfile
import unittest
from pathlib import Path

import h3_spec as H


def _touch(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n")


def _refs(tmp: Path, seg: str, pictures: dict, meta: dict | None = None):
    d = tmp / "04_feed" / "segments" / seg
    d.mkdir(parents=True, exist_ok=True)
    (d / "refs.json").write_text(json.dumps({"pictures": pictures, "meta": meta or {}}),
                                 encoding="utf-8")
    return d


REF_PROMPT = """subject_definitions: Characters and wardrobe, keep identical in every shot: <Subject 1> is Lin, whose face comes from <Picture 1>; Lin wears a grey sweater.

summary: [reference generation] The target video is a 5.17-second single continuous shot, no cuts, of <Subject 1>. Exactly one person in frame.

retention_analysis: <Subject 1> (appears in [Shot 1]): fully_preserved - the same face, hair, age and clothes as <Picture 1>.

detailed_description: [Shot 1] Live-action, cinematic. A locked medium shot. <Subject 1> (S1) sets the mug down, eyes on him; she says in a low, even voice, <d>[Chinese] 你早就知道了。</d> She lets the silence sit. Exactly one person in frame.

overall_soundscape: A refrigerator hums.

non_diegetic_music: N/A
"""

I2VA_PROMPT = """For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.

integrated_multimodal_description: [Shot 1] Live-action, cinematic. The first frame is <Picture 1>: Lin in a grey sweater, seated at a kitchen table, face clearly lit. Exactly one person in frame. From the first frame onward: For the first half second nobody moves or speaks. She lifts her eyes slowly; she says, barely above a whisper, <d>[Chinese] 我没哭。</d>

overall_soundscape: A refrigerator hums.

non_diegetic_music: N/A
"""


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="h3spec_"))
        self.cast = self.tmp / "02_assets" / "lin.png"
        self.cast_h3 = self.tmp / "02_assets" / "h3_refs" / "lin.png"
        self.ff = self.tmp / "02_assets" / "h3_frames" / "lin_first.png"
        for p in (self.cast, self.cast_h3, self.ff):
            _touch(p)


class SingleShot(_Base):
    def test_single_shot_ref2va_builds(self):
        """旧版对单镜直接报错；现在单镜段（一镜到底）是推荐路线。"""
        d = _refs(self.tmp, "E01-S01", {
            "Picture 1": {"role": "cast:lin", "file": "02_assets/lin.png",
                          "h3_file": "02_assets/h3_refs/lin.png"}},
            {"mode": "ref2va", "duration_seconds": 5.17})
        (d / "prompt.txt").write_text(REF_PROMPT, encoding="utf-8")
        spec = H.build_spec(self.tmp, "E01-S01")
        self.assertEqual(spec["mode"], "REF2VA")
        self.assertEqual(len(spec["director_inputs"]["timeline_data"]["segments"]), 1)
        self.assertAlmostEqual(spec["duration_seconds"], 5.17, places=2)
        # h3_file 优先于 file（坑5：四格板不能直接当 ref）
        self.assertTrue(spec["references"][0]["local_path"].endswith("h3_refs\\lin.png")
                        or spec["references"][0]["local_path"].endswith("h3_refs/lin.png"))
        self.assertIsNone(spec["first_frame"])

    def test_duration_from_meta_when_no_hint_in_text(self):
        d = _refs(self.tmp, "E01-S09", {
            "Picture 1": {"role": "cast:lin", "file": "02_assets/lin.png"}},
            {"duration_seconds": 6.0})
        (d / "prompt.txt").write_text(
            REF_PROMPT.replace("5.17-second single continuous shot", "single continuous shot"),
            encoding="utf-8")
        spec = H.build_spec(self.tmp, "E01-S09")
        self.assertAlmostEqual(spec["duration_seconds"], 6.0, places=2)

    def test_three_second_insert_warns_but_builds(self):
        d = _refs(self.tmp, "E01-S03", {
            "Picture 1": {"role": "cast:lin", "file": "02_assets/lin.png"}},
            {"duration_seconds": 3.0})
        (d / "prompt.txt").write_text(REF_PROMPT.replace("5.17-second", "3-second"), encoding="utf-8")
        spec = H.build_spec(self.tmp, "E01-S03")
        self.assertAlmostEqual(spec["duration_seconds"], 3.0, places=2)
        self.assertTrue(any("4s 下限" in w for w in spec["warnings"]))

    def test_out_of_range_rejected(self):
        d = _refs(self.tmp, "E01-S20", {
            "Picture 1": {"role": "cast:lin", "file": "02_assets/lin.png"}},
            {"duration_seconds": 16.0})
        (d / "prompt.txt").write_text(REF_PROMPT.replace("5.17-second", "16-second"), encoding="utf-8")
        with self.assertRaises(ValueError):
            H.build_spec(self.tmp, "E01-S20")

    def test_missing_refs_rejected(self):
        d = _refs(self.tmp, "E01-S30", {}, {})
        (d / "prompt.txt").write_text(REF_PROMPT, encoding="utf-8")
        with self.assertRaises(ValueError):
            H.build_spec(self.tmp, "E01-S30")


class I2VA(_Base):
    def test_i2va_detected_and_spec_shape(self):
        d = _refs(self.tmp, "E01-S02", {
            "Picture 1": {"role": "first_frame", "file": "02_assets/h3_frames/lin_first.png",
                          "h3_file": "02_assets/h3_frames/lin_first.png"}},
            {"mode": "i2va", "duration_seconds": 5.17,
             "first_frame": "02_assets/h3_frames/lin_first.png"})
        (d / "prompt.txt").write_text(I2VA_PROMPT, encoding="utf-8")
        spec = H.build_spec(self.tmp, "E01-S02")
        self.assertEqual(spec["mode"], "I2VA")
        tl = spec["director_inputs"]["timeline_data"]
        self.assertEqual(tl["reference_mode"], "I2VA")
        self.assertEqual(tl["subjects"], [])
        self.assertEqual(len(spec["references"]), 1)
        self.assertEqual(spec["references"][0]["role"], "composition_picture")
        self.assertTrue(spec["first_frame"]["path"].endswith("lin_first.png"))
        self.assertEqual(spec["director_inputs"]["first_frame"], spec["first_frame"]["path"])

    def test_six_section_with_instruction_is_ref2va(self):
        """六段稿即使首行误写了 I2VA 指令也按 Ref2VA（指令行不该出现在六段稿里，交给机检 H6）。"""
        six = dict(subject_definitions="x", summary="y", retention_analysis="z", detailed_description="w")
        self.assertEqual(H.detect_mode("For the target video, at 0.00 seconds into the target video,\n\n" + REF_PROMPT, six), "REF2VA")
        # 只有空的 ref 字段 + I2VA 指令 → I2VA
        self.assertEqual(H.detect_mode(I2VA_PROMPT, {"subject_definitions": "", "summary": ""}), "I2VA")
        # 既无指令也无六段 → REF2VA 兜底
        self.assertEqual(H.detect_mode(REF_PROMPT, {}), "REF2VA")


class RoleKind(unittest.TestCase):
    def test_first_frame_role(self):
        self.assertEqual(H.ref_role_kind("first_frame"), ("composition_picture", "first_frame"))
        self.assertEqual(H.ref_role_kind("cast:lin"), ("identity_subject", "person"))
        self.assertEqual(H.ref_role_kind("place:kitchen"), ("location_subject", "scene"))


class ProjectFormatCompat(unittest.TestCase):
    """真实工程格式（h3-i2v-refs/1.0 + 单镜无标记稿）兼容。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="h3spec_proj_"))
        self.cast = self.tmp / "02_assets" / "characters" / "CHR-001.png"
        self.ff = self.tmp / "02_assets" / "keyframes" / "E01_S01.png"
        self.scene = self.tmp / "02_assets" / "scenes" / "SCN-000A.png"
        for p in (self.cast, self.ff, self.scene):
            _touch(p)
        (self.tmp / "00_source").mkdir(parents=True, exist_ok=True)
        (self.tmp / "00_source" / "PROJECT_INFO.json").write_text(
            json.dumps({"h3": {"fps": 24, "frames_per_segment": 124}}), encoding="utf-8")

    def _segment(self, prompt):
        d = self.tmp / "04_feed" / "segments" / "E01_S01"
        d.mkdir(parents=True, exist_ok=True)
        (d / "prompt.txt").write_text(prompt, encoding="utf-8")
        (d / "refs.json").write_text(json.dumps({
            "schema": "h3-i2v-refs/1.0", "segment": "E01_S01", "kind": "i2v",
            "first_frame": "02_assets/keyframes/E01_S01.png",
            "character_refs": ["02_assets/characters/CHR-001.png"],
            "scene_ref": "02_assets/scenes/SCN-000A.png", "seed": 520101,
        }), encoding="utf-8")
        return d

    def test_norm_refs_converts_project_schema(self):
        from h3_spec import _norm_refs
        out = _norm_refs({"schema": "h3-i2v-refs/1.0", "kind": "i2v",
                         "first_frame": "ff.png", "character_refs": ["c.png"],
                         "scene_ref": "s.png"})
        self.assertEqual(list(out["pictures"]), ["Picture 1", "Picture 2", "Picture 3"])
        self.assertEqual(out["pictures"]["Picture 1"]["role"], "first_frame")
        self.assertEqual(out["pictures"]["Picture 2"]["role"], "cast:1")
        self.assertEqual(out["pictures"]["Picture 3"]["role"], "place:scene")
        self.assertEqual(out["meta"]["mode"], "i2v")
        # 技能格式原样返回
        self.assertEqual(_norm_refs({"pictures": {}, "meta": {}}), {"pictures": {}, "meta": {}})
        self.assertEqual(_norm_refs({}), {})

    def test_detect_mode_first_frame_refs_is_i2va(self):
        self.assertEqual(H.detect_mode("no markers at all", {},
                                       {"meta": {"mode": "i2v"}}), "I2VA")
        self.assertEqual(H.detect_mode("x", {},
                                       {"pictures": {"Picture 1": {"role": "first_frame"}}}), "I2VA")

    def test_single_shot_fallback_with_project_refs(self):
        prompt = ("integrated_multimodal_description: One continuous 24fps anime shot in "
                  "vertical 9:16. Yang slumps against the wooden wall; rain outside.\n\n"
                  "overall_soundscape: Rain on the roof.\n\n"
                  "non_diegetic_music: N/A\n")
        self._segment(prompt)
        spec = H.build_spec(self.tmp, "E01_S01")
        self.assertEqual(spec["mode"], "I2VA")
        self.assertEqual(len(spec["director_inputs"]["timeline_data"]["segments"]), 1)
        self.assertAlmostEqual(spec["duration_seconds"], 124 / 24, places=2)
        # I2VA：出片只消费首帧；角色/场景参考已烘进首帧，作为管线资产保留
        self.assertEqual(len(spec["references"]), 1)
        self.assertEqual(spec["references"][0]["role"], "composition_picture")
        self.assertEqual(spec["first_frame"]["path"], str(self.ff.resolve()))


if __name__ == "__main__":
    unittest.main()
