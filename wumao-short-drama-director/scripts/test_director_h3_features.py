"""导演台 v1.7 H3 增强回归：GPU 状态 / spec 预览 / 批量授权队列 / 试片成片档 / 帧级批注 / 多版本。
只使用临时目录，不调用 ComfyUI，不提交任何 GPU 任务。"""
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import director_server as server


def _write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        p = patch.object(server, "ROOT", self.root)
        p.start()
        self.addCleanup(p.stop)
        server.begin_request(False)
        self.addCleanup(server.begin_request, False)

    def get(self, path):
        handler = object.__new__(server.Handler)
        handler.path = path
        handler.headers = {}
        handler.rfile = io.BytesIO(b"")
        responses = []
        handler._json = lambda body, code=200: responses.append((code, body))
        handler._send = lambda *a, **k: responses.append((500, {"error": "_send called"}))
        handler.do_GET()
        self.assertTrue(responses, "GET 必须返回响应")
        return responses[0]

    def post(self, path, body):
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        handler = object.__new__(server.Handler)
        handler.path = path
        handler.headers = {"Content-Length": str(len(raw))}
        handler.rfile = io.BytesIO(raw)
        responses = []
        handler._json = lambda b, code=200: responses.append((code, b))
        handler.do_POST()
        self.assertTrue(responses, "POST 必须返回响应")
        return responses[0]

    # ---- 最小可出片的段：提示词 + refs.json(h3_file) + 连续性 pass ----
    def make_ready(self):
        seg_dir = self.root / "04_feed/segments/S01"
        png = self.root / "02_assets/h3_refs/lin.png"
        png.parent.mkdir(parents=True, exist_ok=True)
        png.write_bytes(b"\x89PNG\r\n\x1a\n")
        _write(seg_dir / "prompt.txt", (
            "subject_definitions: Characters and wardrobe, keep identical in every shot: <Subject 1> is Lin, whose face comes from <Picture 1>; Lin wears a grey sweater.\n"
            "summary: [reference generation] A 5-second single continuous shot.\n"
            "retention_analysis: <Picture 1>: fully_preserved - same face.\n"
            "detailed_description: [Shot 1] Live-action. <Subject 1> (S1) says in a low, even voice, <d>[Chinese] 你早就知道了。</d> She lets the silence sit.\n"
            "overall_soundscape: A fridge hums.\n"
            "non_diegetic_music: N/A\n"))
        _write(seg_dir / "refs.json", json.dumps({
            "pictures": {"Picture 1": {"role": "cast:lin", "file": "02_assets/h3_refs/board_lin.png",
                                        "h3_file": "02_assets/h3_refs/lin.png"}},
            "meta": {"mode": "ref2va", "duration_seconds": 5, "fps": 24,
                     "arc": "probe_wall", "beat": {"trigger": "she sets the mug down"},
                     "speakers": ["S1"], "count_guard": "Exactly one person in frame."}}))
        for name in (server.H3_TEMPLATE, server.H3_STATE):
            _write(self.root / name, "{}")


class ComfyuiLiveTests(Base):
    def test_parses_queue_and_system_stats_without_proxy(self):
        def fake(url, timeout=3.0):
            if url.endswith("/queue"):
                return {"queue_running": [[1]], "queue_pending": [[2], [3]]}
            if url.endswith("/system_stats"):
                return {"devices": [{"vram_free": 2_684_354_560, "vram_total": 17_179_869_184,
                                     "name": "NVIDIA GeForce RTX 4080"}]}
            raise AssertionError(url)
        with patch.object(server, "_http_get_json", side_effect=fake):
            live = server.comfyui_live()
        self.assertTrue(live["online"])
        self.assertEqual((live["running"], live["pending"]), (1, 2))
        self.assertEqual(live["vram_free_mb"], 2560)
        self.assertEqual(live["gpu"], "NVIDIA GeForce RTX 4080")

    def test_offline_is_reported_not_raised(self):
        with patch.object(server, "_http_get_json", side_effect=OSError("refused")):
            live = server.comfyui_live()
        self.assertFalse(live["online"])
        self.assertIn("refused", live["error"])

    def test_engines_route_exposes_comfyui_block(self):
        with patch.object(server, "comfyui_live", return_value={"online": False, "error": "x"}):
            code, body = self.get("/api/engines")
        self.assertEqual(code, 200)
        self.assertEqual(body["video"]["comfyui"]["online"], False)


class SpecPreviewTests(Base):
    def test_spec_preview_is_dry_run_and_reports_subjects(self):
        self.make_ready()
        out = server.spec_preview("S01")
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["mode"], "REF2VA")
        self.assertEqual(out["duration_seconds"], 5)
        self.assertEqual(out["shots"][0]["id"], "seg1")
        self.assertEqual(out["subjects"][0]["name"], "lin")
        self.assertTrue(out["references"][0]["path"].replace("\\", "/").endswith("02_assets/h3_refs/lin.png"), out["references"])
        self.assertEqual(out["beat"]["arc"], "probe_wall")
        self.assertFalse((self.root / server.SPECS_DIR / "S01.json").exists(), "干跑不得写 spec.json")

    def test_spec_preview_reports_error_instead_of_raising(self):
        _write(self.root / "04_feed/segments/S09/prompt.txt", "summary: broken\n")
        out = server.spec_preview("S09")
        self.assertFalse(out["ok"])
        self.assertTrue(out["error"])

    def test_route(self):
        self.make_ready()
        code, body = self.get("/api/segment/S01/spec")
        self.assertEqual(code, 200)
        self.assertTrue(body["ok"])


class RegenQualityTests(Base):
    def test_final_requires_confirm(self):
        code, body = self.post("/api/segment/S01/regen", {"quality": "final"})
        self.assertEqual(code, 400)
        self.assertIn("confirm", body["error"])

    def test_unknown_quality_rejected(self):
        code, body = self.post("/api/segment/S01/regen", {"quality": "ultra", "confirm": True})
        self.assertEqual(code, 400)

    def test_draft_default_and_final_pass_through(self):
        with patch.object(server, "do_regen", return_value="job-1") as regen:
            code, body = self.post("/api/segment/S01/regen", {})
            self.assertEqual((code, body["quality"], regen.call_args.args, regen.call_args.kwargs), (200, "draft", ("S01",), {"quality": "draft"}))
            code, body = self.post("/api/segment/S01/regen", {"quality": "final", "confirm": True})
            self.assertEqual(code, 200)
            self.assertEqual((regen.call_args.args, regen.call_args.kwargs), (("S01",), {"quality": "final"}))

    def test_label_follows_quality(self):
        self.assertEqual(server._regen_label("S01", "draft"), "s01-040mp-regen")
        self.assertEqual(server._regen_label("S01", "final"), "s01-final-regen")


class BatchAuthorizeTests(Base):
    def setUp(self):
        super().setUp()
        self.make_ready()

    def test_requires_explicit_authorization(self):
        body, code = server.batch_authorize({"segments": ["S01"], "note": "已逐段看过提示词"})
        self.assertEqual(code, 403)
        self.assertIn("授权", body["error"])

    def test_requires_note(self):
        body, code = server.batch_authorize({"segments": ["S01"], "authorized": True, "note": "ok"})
        self.assertEqual(code, 400)

    def test_rejects_bad_segment_ids(self):
        _, code = server.batch_authorize({"segments": ["../x"], "authorized": True, "note": "导演已审"})
        self.assertEqual(code, 400)
        _, code = server.batch_authorize({"segments": "S01", "authorized": True, "note": "导演已审"})
        self.assertEqual(code, 400)

    def test_cap_blocks_oversized_batches(self):
        with patch.object(server, "_batch_cap", return_value=2):
            body, code = server.batch_authorize({"segments": ["S01", "S02", "S03"],
                                                 "authorized": True, "note": "导演已审"})
        self.assertEqual(code, 400)
        self.assertIn("cap", body["error"])

    def test_not_ready_returns_409_without_jobs(self):
        (self.root / server.H3_STATE).unlink()
        with patch.object(server, "new_job") as new_job:
            body, code = server.batch_authorize({"segments": ["S01"], "authorized": True, "note": "导演已审"})
        self.assertEqual(code, 409)
        new_job.assert_not_called()

    def test_authorized_batch_queues_serial_worker(self):
        with patch.object(server, "h3_status", return_value={"ready": True}), \
                patch.object(server, "_regen_preflight", return_value=[]), \
                patch.object(server.threading, "Thread") as thread, \
                patch.object(server, "new_job", side_effect=lambda kind, label=None: f"job-{label}") as new_job:
            body, code = server.batch_authorize({"segments": ["S01", "S02"],
                                                 "authorized": True, "note": "导演已审", "quality": "final"})
        self.assertEqual(code, 200)
        self.assertEqual(body["accepted"], ["S01", "S02"])
        self.assertEqual(new_job.call_count, 2)
        kw = thread.call_args.kwargs
        self.assertEqual(kw["target"], server._batch_worker)
        pairs = kw["args"][1]
        self.assertEqual([p[0] for p in pairs], ["S01", "S02"], "串行队列按提交顺序")
        self.assertEqual(kw["args"][2], "final")
        recs = server.batch_records()
        self.assertEqual(recs[-1]["status"], "queued")
        self.assertEqual(recs[-1]["scale"], 1.0)

    def test_preflight_failures_are_skipped_not_queued(self):
        with patch.object(server, "h3_status", return_value={"ready": True}), \
                patch.object(server, "_regen_preflight",
                             side_effect=lambda s: [] if s == "S01" else ["连续性复核未通过"]), \
                patch.object(server.threading, "Thread") as thread, \
                patch.object(server, "new_job", return_value="j"):
            body, code = server.batch_authorize({"segments": ["S01", "S02"],
                                                 "authorized": True, "note": "导演已审"})
        self.assertEqual(body["accepted"], ["S01"])
        self.assertEqual(body["skipped"], [{"segment": "S02", "reason": "连续性复核未通过"}])
        thread.assert_called_once()

    def _queue(self, segments=("S01", "S02")):
        """走真实 batch_authorize 建记录，但拦截线程与 preflight，再手动驱动 worker。"""
        with patch.object(server, "h3_status", return_value={"ready": True}), \
                patch.object(server, "_regen_preflight", return_value=[]), \
                patch.object(server.threading, "Thread"), \
                patch.object(server, "new_job", side_effect=lambda kind, label=None: f"job-{label}"):
            body, code = server.batch_authorize({"segments": list(segments), "authorized": True,
                                                 "note": "导演已审", "quality": "draft"})
        self.assertEqual(code, 200, body)
        return [(s, f"job-{s}") for s in segments]

    def test_worker_runs_sequentially_and_marks_done(self):
        pairs = self._queue()
        order = []
        with patch.object(server, "h3_spec") as spec, \
                patch.object(server, "_run_local_h3_job",
                             side_effect=lambda job, seg, *a: order.append(seg) or time.sleep(0.01)), \
                patch.object(server, "_set_job"):
            spec.build_spec.return_value = {"ok": True}
            server._batch_worker(0, pairs, "draft")
        self.assertEqual(order, ["S01", "S02"])
        self.assertEqual(server.batch_records()[-1]["status"], "done")
        self.assertTrue((self.root / server.SPECS_DIR / "S02.json").is_file())

    def test_worker_records_error_and_continues(self):
        pairs = self._queue()
        with patch.object(server, "h3_spec") as spec, \
                patch.object(server, "_run_local_h3_job",
                             side_effect=[RuntimeError("boom"), None]) as run, \
                patch.object(server, "_set_job") as set_job:
            spec.build_spec.return_value = {}
            server._batch_worker(0, pairs, "draft")
        self.assertEqual(run.call_count, 2, "一条失败不得中断后续队列")
        self.assertEqual(set_job.call_args_list[0].kwargs["status"], "error")
        self.assertEqual(server.batch_records()[-1]["status"], "done")

    def test_queue_route(self):
        with patch.object(server, "comfyui_live", return_value={"online": True}):
            code, body = self.get("/api/production/batch")
        self.assertEqual(code, 200)
        self.assertEqual(body["cap"], server._batch_cap())
        self.assertTrue(body["comfyui"]["online"])


class FrameNoteTests(Base):
    def setUp(self):
        super().setUp()
        self.make_ready()

    def test_save_validate_resolve(self):
        result, code = server.save_frame_note("S01", {"t": 2.5, "text": "眼神跳了", "kind": "frame", "src": "regen"})
        self.assertEqual(code, 200)
        self.assertEqual(result["note"]["status"], "open")
        for bad in ({"t": -1, "text": "x"}, {"t": 2, "text": ""}, {"text": "x"}):
            _, c = server.save_frame_note("S01", bad)
            self.assertEqual(c, 400, bad)
        out, code = server.resolve_frame_note("S01", result["note"]["id"])
        self.assertEqual(code, 200)
        self.assertEqual(out["count"], 0)
        self.assertEqual(server.load_frame_notes("S01")[0]["status"], "resolved")
        _, c = server.resolve_frame_note("S01", 12345)
        self.assertEqual(c, 404)

    def test_routes_and_read_segment_exposure(self):
        code, note = self.post("/api/segment/S01/notes", {"t": 1.0, "text": "嘴还在动", "src": "official"})
        self.assertEqual(code, 200)
        self.assertEqual(note["note"]["src"], "official")
        code, _ = self.post(f"/api/segment/S01/notes/{note['note']['id']}/resolve", {})
        self.assertEqual(code, 200)
        code, body = self.get("/api/segment/S01/notes")
        self.assertEqual(len(body["notes"]), 1)
        detail = server.read_segment("S01")
        self.assertEqual(len(detail["frame_notes"]), 1)
        self.assertEqual(detail["mode"], "ref2va")
        self.assertEqual(detail["beat"]["arc"], "probe_wall")
        self.assertEqual(detail["versions"], [])


class RegenVersionsTests(Base):
    def test_versions_sorted_newest_first_with_quality(self):
        out = self.root / "clips/raw/local-runner"
        out.mkdir(parents=True)
        old = out / "s01-040mp-regen_20260101-000000-000000000.mp4"
        new = out / "s01-final-regen_20260102-000000-000000000.mp4"
        for p in (old, new):
            p.write_bytes(b"x")
        os.utime(old, (1_700_000_000, 1_700_000_000))
        os.utime(new, (1_700_100_000, 1_700_100_000))
        versions = server.regen_versions("S01")
        self.assertEqual([v["quality"] for v in versions], ["final", "draft"])
        self.assertTrue(all(v["path"].startswith("clips/raw/local-runner/") for v in versions))


class QcSheetTests(Base):
    def test_qc_sheet_uses_ffmpeg_tile_and_reports_path(self):
        clip = self.root / "clips/raw/local-runner/s01-040mp-regen_x.mp4"
        clip.parent.mkdir(parents=True)
        clip.write_bytes(b"v")
        proc = type("P", (), {})()
        proc.returncode = 0
        proc.stdout = proc.stderr = ""
        seen = {}

        def run(cmd, *a, **k):
            seen["cmd"] = cmd
            out = Path(cmd[-1])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"jpg")
            return proc
        with patch.object(server, "_ffmpeg", return_value="ffmpeg"), \
                patch.object(server.subprocess, "run", side_effect=run), \
                patch.object(server, "_record_history"), \
                patch.object(server, "ffprobe_duration", return_value=5.2):
            out = server.qc_sheet("S01", "regen")
        self.assertTrue(out["ok"], out)
        self.assertIn("tile=6x4", seen["cmd"][seen["cmd"].index("-vf") + 1])
        self.assertEqual(out["step"], 0.217)
        self.assertTrue(out["sheet"].startswith(server.DATA_DIR + "/qc/"))
        self.assertFalse(out["asr"]["available"])

    def test_qc_sheet_without_clip_is_not_ok(self):
        out = server.qc_sheet("S01", "regen")
        self.assertFalse(out["ok"])


class ProjectRefsCompat(unittest.TestCase):
    """真实工程格式（h3-i2v-refs/1.0）兼容：refs 折算 + 段 ID 正则放宽。"""

    def test_norm_project_refs(self):
        out = server._h3_refs_norm({
            "schema": "h3-i2v-refs/1.0", "kind": "i2v",
            "first_frame": "02_assets/keyframes/E01_S01.png",
            "character_refs": ["02_assets/characters/CHR-001.png"],
            "scene_ref": "02_assets/scenes/SCN-000A.png",
        })
        self.assertEqual(list(out["pictures"]), ["Picture 1", "Picture 2", "Picture 3"])
        self.assertEqual(out["pictures"]["Picture 1"]["role"], "first_frame")
        self.assertEqual(out["pictures"]["Picture 2"]["role"], "cast:1")
        self.assertEqual(out["pictures"]["Picture 3"]["role"], "place:scene")
        self.assertEqual(out["meta"]["mode"], "i2v")

    def test_norm_passthrough(self):
        self.assertEqual(server._h3_refs_norm({"pictures": {}, "meta": {}}),
                         {"pictures": {}, "meta": {}})
        self.assertEqual(server._h3_refs_norm({}), {})
        self.assertIsNone(server._h3_refs_norm(None))

    def test_ref_picture_items_uses_norm(self):
        items = dict(server._ref_picture_items({
            "schema": "h3-i2v-refs/1.0",
            "first_frame": "ff.png", "character_refs": ["c.png"],
        }))
        self.assertEqual(list(items), ["Picture 1", "Picture 2"])

    def test_segment_id_regex_accepts_project_ids(self):
        for seg in ("S01", "E01_S01", "E10_S34"):
            self.assertIsNotNone(server.SEGMENT_ID_RE.match(seg), seg)
        for bad in ("s01", "E01S01", "X", ""):
            self.assertIsNone(server.SEGMENT_ID_RE.match(bad), bad)


if __name__ == "__main__":
    unittest.main()

