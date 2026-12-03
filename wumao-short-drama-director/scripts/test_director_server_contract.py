"""导演台 HTTP / H3 任务归属回归测试；只使用临时目录，不调用 ComfyUI。"""
import io
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import director_server as server


class DirectorContractBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.root_patch = patch.object(server, "ROOT", self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)
        # 请求级记忆化是线程局部的：测试之间必须复位，否则会读到上一个用例的缓存。
        server.begin_request(False)
        self.addCleanup(server.begin_request, False)

    def post_raw(self, path, raw=b"", content_length=None):
        handler = object.__new__(server.Handler)
        handler.path = path
        length = len(raw) if content_length is None else content_length
        handler.headers = {"Content-Length": str(length)}
        handler.rfile = io.BytesIO(raw)
        responses = []
        handler._json = lambda body, code=200: responses.append((code, body))
        handler.do_POST()
        self.assertTrue(responses, "POST 必须返回响应")
        return responses[0]


class JsonRequestContractTests(DirectorContractBase):
    def setUp(self):
        super().setUp()
        self.prompt = self.root / "04_feed/segments/S02/prompt.txt"
        self.prompt.parent.mkdir(parents=True)
        self.prompt.write_text("[00:00.000] original.\n", encoding="utf-8")

    def test_malformed_json_is_rejected_before_every_post_route(self):
        paths = (
            "/api/review/S02",
            "/api/continuity/S02",
            "/api/history/restore",
            "/api/segment/S02/save",
            "/api/segment/S02/save_shots",
            "/api/segment/S02/status",
            "/api/segment/S02/asset_ack",
            "/api/segment/S02/regen",
            "/api/segment/S02/promote",
            "/api/episode/E01/assemble",
            "/api/image/prompt",
            "/api/image/regen",
            "/api/image/rollback",
            "/api/image/replace",
            "/api/not-found",
        )
        before = self.prompt.read_bytes()
        with patch.object(server, "do_regen") as regen, \
                patch.object(server, "do_promote") as promote, \
                patch.object(server, "do_assemble") as assemble, \
                patch.object(server, "new_job") as new_job, \
                patch.object(server.threading, "Thread") as thread:
            for path in paths:
                with self.subTest(path=path):
                    code, body = self.post_raw(path, b'{"prompt_txt":')
                    self.assertEqual(code, 400)
                    self.assertEqual(body, {"error": "invalid JSON body"})
            for action in (regen, promote, assemble, new_job, thread):
                action.assert_not_called()
        self.assertEqual(self.prompt.read_bytes(), before)
        self.assertFalse((self.root / server.JOBS_NAME).exists())

    def test_invalid_utf8_and_non_object_json_are_rejected_without_actions(self):
        with patch.object(server, "do_regen") as regen, \
                patch.object(server, "do_promote") as promote:
            for raw, error in ((b'{"path":"\xff"}', "invalid JSON body"),
                               (b"[]", "JSON body must be an object"),
                               (b"null", "JSON body must be an object"),
                               (b'"text"', "JSON body must be an object"),
                               (b"1", "JSON body must be an object")):
                with self.subTest(raw=raw):
                    code, body = self.post_raw("/api/segment/S02/promote", raw)
                    self.assertEqual(code, 400)
                    self.assertEqual(body["error"], error)
            regen.assert_not_called()
            promote.assert_not_called()

    def test_json_parser_recursion_error_returns_400(self):
        with patch.object(server.json, "loads", side_effect=RecursionError):
            code, response = self.post_raw("/api/review", b"{}")
        self.assertEqual(code, 400)
        self.assertEqual(response, {"error": "invalid JSON body"})

    def test_invalid_content_length_returns_400(self):
        for length in ("not-a-number", "-1"):
            with self.subTest(length=length):
                code, body = self.post_raw("/api/segment/S02/regen", b"{}", length)
                self.assertEqual((code, body), (400, {"error": "invalid JSON body"}))

    def test_empty_body_keeps_existing_bodyless_action_compatibility(self):
        clip = self.root / "clips/raw/local-runner/s02-040mp-regen_old.mp4"
        with patch.object(server, "do_promote", return_value=clip.relative_to(self.root).as_posix()) as promote:
            code, body = self.post_raw("/api/segment/S02/promote")
        self.assertEqual(code, 200)
        self.assertEqual(body["clip"], clip.relative_to(self.root).as_posix())
        promote.assert_called_once_with("S02")


class EpisodeCoverContractTests(DirectorContractBase):
    def write_project_info(self, episodes):
        path = self.root / "00_source/PROJECT_INFO.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"episodes": episodes}), encoding="utf-8")

    def make_file(self, relative):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# 第一集\n" if path.suffix == ".md" else "fixture", encoding="utf-8")
        return path

    def test_integer_episode_count_uses_delivery_cover(self):
        self.write_project_info(10)
        self.make_file("06_delivery/covers/E01.jpg")
        self.assertEqual(server.episode_cover("E01"), "06_delivery/covers/E01.jpg")

    def test_episode_metadata_dict_uses_declared_cover(self):
        self.write_project_info({"E01": {"cover": "06_delivery/cover/红果/作品封面.jpg"}})
        self.make_file("06_delivery/cover/红果/作品封面.jpg")
        self.assertEqual(server.episode_cover("E01"), "06_delivery/cover/红果/作品封面.jpg")

    def test_non_mapping_episode_values_fall_back_without_type_errors(self):
        self.make_file("06_delivery/covers/E01.jpg")
        for episodes in ([{"cover": "missing.jpg"}], "10", None, {"E01": {"cover": 123}}):
            with self.subTest(episodes=episodes):
                self.write_project_info(episodes)
                self.assertEqual(server.episode_cover("E01"), "06_delivery/covers/E01.jpg")

    def test_manifest_builds_when_project_info_episodes_is_a_count(self):
        self.write_project_info(10)
        self.make_file("01_script/episodes/E01.md")
        self.make_file("06_delivery/covers/E01.jpg")
        manifest = server.build_manifest()
        self.assertEqual(len(manifest["episodes"]), 1)
        self.assertEqual(manifest["episodes"][0]["cover"], "06_delivery/covers/E01.jpg")


class SegmentRefsCompatibilityTests(DirectorContractBase):
    def make_asset(self, relative, data=b"image"):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return relative

    def write_segment(self, refs, prompt=""):
        directory = self.root / "04_feed/segments/S01"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "refs.json").write_text(json.dumps(refs), encoding="utf-8")
        (directory / "prompt.txt").write_text(prompt, encoding="utf-8")

    def test_h3_picture_list_builds_character_index_and_passes_reference_gate(self):
        rel = self.make_asset("02_assets/characters/chr_sumu_01.png")
        scene = self.make_asset("02_assets/scenes/scn_roadside_01.png")
        refs = {"pictures": [
            {"slot": 1, "label": "<Picture 1>", "file": rel},
            {"slot": 2, "label": "<Picture 2>", "file": scene},
        ]}
        self.write_segment(refs, "<Subject 1> follows <Picture 1>; the road follows <Picture 2>.")
        characters = self.root / "02_assets/CHARACTERS.json"
        characters.write_text(json.dumps({"characters": [
            {"id": "sumu", "name": "苏木", "anchors": {"front": rel}},
        ]}), encoding="utf-8")

        index, by_name = server._segment_refs_index()
        self.assertEqual(index[rel], ["S01"])
        self.assertEqual(by_name["chr_sumu_01.png"], ["S01"])
        result = server.build_characters()
        anchor = result["characters"][0]["anchors"][0]
        self.assertEqual(anchor["segments"], ["S01"])
        self.assertTrue(anchor["exists"])
        self.assertEqual(server.reference_gate("S01", "<Picture 1> and <Picture 2>", refs), [])
        # H3 retention_analysis 的镜号说明不是文件名，不能误报 REFERENCE_FILENAME_MISMATCH。
        retention = ("<Subject 1> follows <Picture 1>.\n"
                     "<Picture 2> (appears in [Shot 1]): fully_preserved.")
        self.assertEqual(server.reference_gate("S01", retention, refs), [])
        explicit = f"<Picture 1> ({Path(rel).name}); <Picture 2> ({Path(scene).name})"
        self.assertEqual(server.reference_gate("S01", explicit, refs), [])

    def test_legacy_picture_dict_keeps_strict_filename_validation(self):
        rel = self.make_asset("02_assets/characters/chr_sumu_01.png")
        refs = {"pictures": {"Picture 1": {"file": rel, "role": "人物"}}}
        self.write_segment(refs, "<Picture 1> (chr_sumu_01.png)")
        self.assertEqual(server._segment_refs_index()[0][rel], ["S01"])
        self.assertEqual(server.reference_gate("S01", "<Picture 1> (chr_sumu_01.png)", refs), [])
        mismatch = server.reference_gate("S01", "<Picture 1> (other.png)", refs)
        self.assertEqual([item["code"] for item in mismatch], ["REFERENCE_FILENAME_MISMATCH"])
        bare = server.reference_gate("S01", "<Picture 1>", refs)
        self.assertEqual([item["code"] for item in bare], ["UNUSED_REFERENCE_SLOT"])

    def test_h3_list_is_used_by_segment_details_and_review_fingerprint(self):
        rel = self.make_asset("02_assets/characters/chr_sumu_01.png", b"first")
        refs = {"pictures": [
            {"slot": 1, "label": "<Picture 1>", "file": rel, "role": "人物"},
            "broken-entry",
        ]}
        self.write_segment(refs, "<Picture 1>")
        with patch.object(server, "ensure_shot_frames", return_value=[]), \
                patch.object(server, "continuity_details", return_value={}):
            detail = server.read_segment("S01")
        self.assertEqual(detail["pictures"], [
            {"slot": "Picture 1", "role": "人物", "file": rel},
        ])
        first, _ = server._review_inputs("S01")
        self.make_asset(rel, b"second")
        second, _ = server._review_inputs("S01")
        self.assertNotEqual(first, second, "H3 列表中的图片必须进入审阅版本指纹")

    def test_invalid_picture_containers_and_entries_fall_back_without_crashes(self):
        rel = self.make_asset("02_assets/characters/chr_sumu_01.png")
        cases = (None, "bad", 7, [], [None, "bad", {"file": 123}, {"slot": 0, "file": rel}])
        for pictures in cases:
            with self.subTest(pictures=pictures):
                refs = {"pictures": pictures}
                self.write_segment(refs, "<Picture 1>")
                self.assertIsInstance(server._segment_refs_index(), tuple)
                characters = server.build_characters()["characters"]
                self.assertTrue(all(not item["registered"] for item in characters))
                self.assertTrue(server.reference_gate("S01", "<Picture 1>", refs))
                with patch.object(server, "ensure_shot_frames", return_value=[]), \
                        patch.object(server, "continuity_details", return_value={}):
                    detail = server.read_segment("S01")
                self.assertEqual(detail["pictures"], [])


class H3OwnershipTests(DirectorContractBase):
    def setUp(self):
        super().setUp()
        self.out_dir = self.root / "clips/raw/local-runner"
        self.out_dir.mkdir(parents=True)
        self.state_path = self.root / server.H3_STATE
        self.state_path.parent.mkdir(parents=True)
        self.proc = SimpleNamespace(returncode=0, stdout="", stderr="")

    def spec_for(self, seg):
        return self.root / server.SPECS_DIR / f"{seg}.json"

    def record(self, prompt_id, seg, **overrides):
        record = {
            "prompt_id": prompt_id,
            "label": f"{seg.lower()}-040mp-regen",
            "segment_id": int(seg[1:]),
            "director_spec": str(self.spec_for(seg)),
            "status": "success",
        }
        record.update(overrides)
        return record

    def source(self, name, data):
        path = self.out_dir / name
        path.write_bytes(data)
        return path

    def write_state(self, jobs):
        self.state_path.write_text(json.dumps({"jobs": jobs}), encoding="utf-8")

    def run_job(self, seg, prompt_id, status_payload, jobs, submit_payload=None):
        self.write_state(jobs)
        job_id = server.new_job("regen", seg)
        submitted = {"submitted": True, "prompt_id": prompt_id} if submit_payload is None else submit_payload
        with patch.object(server, "_h3_call", side_effect=[
                (submitted, self.proc), (status_payload, self.proc)]) as call, \
                patch.object(server.time, "sleep"):
            server._run_local_h3_job(job_id, seg, self.spec_for(seg),
                                     f"{seg.lower()}-040mp-regen", {"scale": 0.4, "timeout": 30})
        job = next(item for item in server.load_jobs() if item["id"] == job_id)
        return job, call

    def regen_outputs(self, seg):
        return sorted(self.out_dir.glob(f"{seg.lower()}-040mp-regen_*.mp4"))

    def test_concurrent_jobs_claim_their_own_record_not_global_last(self):
        source_a = self.source("comfy-a.mp4", b"video-A")
        source_b = self.source("comfy-b.mp4", b"video-B")
        jobs = [
            self.record("prompt-A", "S01", downloaded=[str(source_a)]),
            self.record("prompt-B", "S02", downloaded=[str(source_b)]),
        ]
        global_b = {"completed": True, "status": "success", "prompt_id": "prompt-B",
                    "downloaded": [str(source_b)]}
        job_a, _ = self.run_job("S01", "prompt-A", global_b, jobs)
        self.assertEqual(job_a["status"], "success", job_a)
        output_a = self.root / job_a["output"]
        self.assertEqual(output_a.read_bytes(), b"video-A")
        self.assertTrue(output_a.name.startswith("s01-040mp-regen_"))
        self.assertEqual(self.regen_outputs("S02"), [])

        job_b, _ = self.run_job("S02", "prompt-B", global_b, jobs)
        self.assertEqual(job_b["status"], "success", job_b)
        self.assertEqual((self.root / job_b["output"]).read_bytes(), b"video-B")
        self.assertNotEqual(job_a["output"], job_b["output"])

    def test_same_segment_outputs_do_not_collide_when_finished_in_same_second(self):
        source_a = self.source("comfy-a.mp4", b"video-A")
        source_b = self.source("comfy-b.mp4", b"video-B")
        jobs = [self.record("prompt-A", "S01", downloaded=[str(source_a)]),
                self.record("prompt-B", "S01", downloaded=[str(source_b)])]
        with patch.object(server.time, "strftime", return_value="20261124-120000"):
            job_a, _ = self.run_job("S01", "prompt-A", {}, jobs)
            job_b, _ = self.run_job("S01", "prompt-B", {}, jobs)
        self.assertEqual(job_a["status"], "success", job_a)
        self.assertEqual(job_b["status"], "success", job_b)
        self.assertNotEqual(job_a["output"], job_b["output"])
        self.assertEqual((self.root / job_a["output"]).read_bytes(), b"video-A")
        self.assertEqual((self.root / job_b["output"]).read_bytes(), b"video-B")

    def test_other_task_success_cannot_finish_unfinished_job(self):
        source_b = self.source("comfy-b.mp4", b"video-B")
        jobs = [
            self.record("prompt-A", "S01", status="running"),
            self.record("prompt-B", "S02", downloaded=[str(source_b)]),
        ]
        global_b = {"completed": True, "status": "success", "prompt_id": "prompt-B",
                    "downloaded": [str(source_b)]}
        job, _ = self.run_job("S01", "prompt-A", global_b, jobs)
        self.assertEqual(job["status"], "error")
        self.assertIn("其他任务", job["error"])
        self.assertIn("拒绝领取全局 last", job["error"])
        self.assertEqual(self.regen_outputs("S01"), [])

    def test_missing_task_record_never_falls_back_to_global_last(self):
        source_b = self.source("comfy-b.mp4", b"video-B")
        jobs = [self.record("prompt-B", "S02", downloaded=[str(source_b)])]
        global_b = {"completed": True, "status": "success", "prompt_id": "prompt-B",
                    "downloaded": [str(source_b)]}
        job, _ = self.run_job("S01", "prompt-A", global_b, jobs)
        self.assertEqual(job["status"], "error")
        self.assertIn("产物归属失败", job["error"])
        self.assertIn("prompt-A", job["error"])
        self.assertEqual(self.regen_outputs("S01"), [])

    def test_multi_job_status_without_prompt_id_is_rejected(self):
        source_b = self.source("comfy-b.mp4", b"video-B")
        jobs = [self.record("prompt-A", "S01", status="submitted"),
                self.record("prompt-B", "S02", status="submitted")]
        legacy_like = {"completed": True, "status": "success", "downloaded": [str(source_b)]}
        job, _ = self.run_job("S01", "prompt-A", legacy_like, jobs)
        self.assertEqual(job["status"], "error")
        self.assertIn("缺少 prompt_id", job["error"])
        self.assertEqual(self.regen_outputs("S01"), [])

    def test_single_legacy_job_remains_compatible(self):
        source_a = self.source("comfy-a.mp4", b"video-A")
        legacy_record = {"prompt_id": "prompt-A", "status": "success", "downloaded": [str(source_a)]}
        legacy_status = {"completed": True, "status": "success", "downloaded": [str(source_a)]}
        job, _ = self.run_job("S01", "prompt-A", legacy_status, [legacy_record])
        self.assertEqual(job["status"], "success", job)
        self.assertEqual((self.root / job["output"]).read_bytes(), b"video-A")

        source_b = self.source("comfy-b.mp4", b"video-B")
        submitted_record = {"prompt_id": "prompt-B", "status": "submitted"}
        legacy_status_b = {"completed": True, "status": "success", "downloaded": [str(source_b)]}
        job_b, _ = self.run_job("S02", "prompt-B", legacy_status_b, [submitted_record])
        self.assertEqual(job_b["status"], "success", job_b)
        self.assertEqual((self.root / job_b["output"]).read_bytes(), b"video-B")

    def test_relative_legacy_spec_path_is_compatible(self):
        source_a = self.source("comfy-a.mp4", b"video-A")
        record = self.record("prompt-A", "S01", downloaded=[str(source_a)])
        record["director_spec"] = (server.SPECS_DIR + "/S01.json").replace("\\", "/")
        status = {"completed": True, "status": "success", "prompt_id": "prompt-A",
                  "downloaded": [str(source_a)]}
        job, _ = self.run_job("S01", "prompt-A", status, [record])
        self.assertEqual(job["status"], "success", job)
        self.assertEqual((self.root / job["output"]).read_bytes(), b"video-A")

    def test_record_identity_mismatch_blocks_copy(self):
        source_a = self.source("comfy-a.mp4", b"video-A")
        status = {"completed": True, "status": "success", "prompt_id": "prompt-A",
                  "downloaded": [str(source_a)]}
        mismatches = (
            {"label": "s02-040mp-regen"},
            {"segment_id": 2},
            {"director_spec": str(self.spec_for("S02"))},
        )
        for overrides in mismatches:
            with self.subTest(overrides=overrides):
                job, _ = self.run_job("S01", "prompt-A", status,
                                      [self.record("prompt-A", "S01", **overrides)])
                self.assertEqual(job["status"], "error")
                self.assertIn("产物归属失败", job["error"])
                self.assertEqual(self.regen_outputs("S01"), [])

    def test_duplicate_prompt_record_is_rejected(self):
        source_a = self.source("comfy-a.mp4", b"video-A")
        record = self.record("prompt-A", "S01", downloaded=[str(source_a)])
        status = {"completed": True, "status": "success", "prompt_id": "prompt-A",
                  "downloaded": [str(source_a)]}
        job, _ = self.run_job("S01", "prompt-A", status, [record, record])
        self.assertEqual(job["status"], "error")
        self.assertIn("对应 2 条任务记录", job["error"])
        self.assertEqual(self.regen_outputs("S01"), [])

    def test_download_must_be_a_file_inside_runner_output_directory(self):
        outside = self.root / "outside.mp4"
        outside.write_bytes(b"outside")
        missing = self.out_dir / "missing.mp4"
        status = {"completed": True, "status": "success", "prompt_id": "prompt-A"}
        for source, message in ((outside, "不在本任务输出目录"), (missing, "产物文件不存在")):
            with self.subTest(source=source):
                record = self.record("prompt-A", "S01", downloaded=[str(source)])
                job, _ = self.run_job("S01", "prompt-A", status, [record])
                self.assertEqual(job["status"], "error")
                self.assertIn(message, job["error"])
                self.assertEqual(self.regen_outputs("S01"), [])

    def test_submit_without_prompt_id_fails_before_polling(self):
        job, call = self.run_job("S01", "", {}, [], submit_payload={"submitted": True})
        self.assertEqual(job["status"], "error")
        self.assertIn("未返回 prompt_id", job["error"])
        self.assertEqual(call.call_count, 1)
        self.assertEqual(self.regen_outputs("S01"), [])


class JobRecordContractTests(DirectorContractBase):
    def test_concurrent_creation_and_updates_do_not_lose_jobs_or_reuse_ids(self):
        with patch.object(server.time, "time_ns", return_value=123):
            with ThreadPoolExecutor(max_workers=8) as pool:
                job_ids = list(pool.map(lambda _: server.new_job("regen", "S01"), range(32)))
        self.assertEqual(len(set(job_ids)), 32)
        self.assertEqual(len(server.load_jobs()), 32)

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda item: server._set_job(item[1], marker=item[0]),
                          enumerate(job_ids)))
        jobs = {job["id"]: job for job in server.load_jobs()}
        self.assertEqual(len(jobs), 32)
        for index, job_id in enumerate(job_ids):
            self.assertEqual(jobs[job_id]["marker"], index)

    def test_legacy_jobs_file_is_read_and_migrated_on_update(self):
        legacy = self.root / "_tmp/director_jobs.json"
        legacy.parent.mkdir(parents=True)
        legacy.write_text(json.dumps([{"id": "old-job", "kind": "regen", "status": "queued"}]),
                          encoding="utf-8")
        self.assertEqual(server.load_jobs()[0]["id"], "old-job")
        server._set_job("old-job", status="success")
        migrated = json.loads((self.root / server.JOBS_NAME).read_text(encoding="utf-8"))
        self.assertEqual(migrated, [{"id": "old-job", "kind": "regen", "status": "success"}])


class RealProjectLayoutContractTests(DirectorContractBase):
    """按真实项目布局复现「树形剧本页很多数据不展示」的每一个断点。

    真实项目（末日求生：开局觉醒时间序列）关键布局：
      00_source/PROJECT_INFO.json   episodes 是**整数**，不是按集字典
      00_source/原著前十章.txt        原著是 txt，不是 md
      _tmp/seg_map.json              E01:[1..11] E02:[12..22] …（全局连续段号）
      04_feed/segments/SNN/          段目录（prompt.txt / prompt.md / refs.json）
      04_feed/manifest.json          段 id 写作 `E01-S11`（集号-段内号）
      01_script/episodes/E01.md      `## 分段规划` + 表格（E09/E10 是 `## SEG-xx｜` 标题型）
      03_video/segments/E01/E01-S01.mp4   段成片
      06_delivery/episodes/E01/E01.mp4    整集成片
      06_delivery/上架信息.json           上架资料
    """

    EPISODES = ("E01", "E02")
    PER_EP = 11

    def build_project(self):
        root = self.root

        # ---- 00_source ----
        src = root / "00_source"
        src.mkdir(parents=True)
        (src / "PROJECT_INFO.json").write_text(json.dumps({
            "title": "末日求生：开局觉醒时间序列",
            "language": "zh-CN",
            "form": "中文短剧",
            "episodes": len(self.EPISODES),          # 整数写法（真实项目）
            "style": "二次元动漫",
            "aspect": "9:16",
            "episode_seconds": 65,
        }, ensure_ascii=False), encoding="utf-8")
        (src / "原著前十章.txt").write_text(
            "第01章《无限面包和水源，判我赢了？！》\n林澈睁开眼。\n\n"
            "第02章《迟缓子弹》\n弹壳落地。\n",
            encoding="utf-8")

        # ---- _tmp/seg_map.json：显式段表（最权威） ----
        seg_map = {}
        numbers = list(range(1, len(self.EPISODES) * self.PER_EP + 1))
        for i, ep in enumerate(self.EPISODES):
            seg_map[ep] = numbers[i * self.PER_EP:(i + 1) * self.PER_EP]
        (root / "_tmp").mkdir(parents=True)
        (root / "_tmp/seg_map.json").write_text(json.dumps(seg_map), encoding="utf-8")

        # ---- 01_script：E01 表格型、E02 标题型 ----
        script_dir = root / "01_script/episodes"
        script_dir.mkdir(parents=True)
        (script_dir / "E01.md").write_text(
            "# E01 · 无限面包和水，判我赢了？！\n\n"
            "> 简介：林澈穿越末日，靠系统奖励反转人生。\n\n"
            "- 本集原著章节：第01章《无限面包和水源，判我赢了？！》\n\n"
            "## 分段规划\n\n"
            "| 段号 | 时间 | 叙事任务 | 出场人 | 台词 |\n"
            "|---|---|---|---|---|\n"
            + "".join(f"| SEG-{i:02d} | 00:0{i}-00:0{i + 1} | 任务{i} | 林澈 | 台词{i} |\n"
                      for i in range(1, 11)),
            encoding="utf-8")
        (script_dir / "E02.md").write_text(
            "# E02｜迟缓子弹\n\n"
            "> 简介：第二集的剧情简介。\n\n"
            "- 原著章节：第02章《迟缓子弹》\n\n"
            + "".join(f"## SEG-{i:02d}｜01:0{i % 10}-01:0{i % 10 + 1}｜内·商超地下车库·日\n\n"
                      f"**画面动作**：第 {i} 段的动作描述。\n\n"
                      f"第 {i} 段正文。\n\n" for i in range(12, 23)),
            encoding="utf-8")

        # ---- 04_feed：段目录 + manifest ----
        segments = []
        for ep_i, ep in enumerate(self.EPISODES):
            for local in range(1, self.PER_EP + 1):
                global_no = ep_i * self.PER_EP + local
                seg = f"S{global_no:02d}"
                seg_dir = root / "04_feed/segments" / seg
                seg_dir.mkdir(parents=True)
                (seg_dir / "prompt.txt").write_text("integrated_multimodal_description: x\n",
                                                   encoding="utf-8")
                (seg_dir / "prompt.md").write_text(
                    f"# {ep}-S{local:02d} · 第{ep_i + 1}集\n\n"
                    "| 镜号 | 时码 | 景别 | 镜头描述 | 动作画面 | 台词 |\n"
                    "|---|---|---|---|---|---|\n"
                    f"| 1 | 0-5.875 | 中景 | 雨夜街口 | 林澈抬头 | 台词{local} |\n"
                    "| 2 | 5.875-11.75 | 近景 | 眼神特写 | 瞳孔收缩 | 无 |\n",
                    encoding="utf-8")
                (seg_dir / "refs.json").write_text(json.dumps({"pictures": []}),
                                                   encoding="utf-8")
                segments.append({
                    "id": f"{ep}-S{local:02d}",
                    "episode": ep,
                    "segment_number": local,
                    "title": f"第{ep_i + 1}集标题",
                    "dialogue": f"第{local}段台词内容。",
                    "prompt": f"04_feed/prompts/{ep}-S{local:02d}.txt",
                })
        (root / "04_feed").mkdir(parents=True, exist_ok=True)
        (root / "04_feed/manifest.json").write_text(
            json.dumps({"schema": "anime-h3-manifest/1.0", "segments": segments},
                       ensure_ascii=False), encoding="utf-8")

        # ---- 03_video：段成片（按集分目录） ----
        for ep_i, ep in enumerate(self.EPISODES):
            vdir = root / "03_video/segments" / ep
            vdir.mkdir(parents=True)
            for local in range(1, self.PER_EP + 1):
                (vdir / f"{ep}-S{local:02d}.mp4").write_bytes(b"\x00")

        # ---- 06_delivery：整集成片 / 封面 / 上架资料 ----
        for ep in self.EPISODES:
            edir = root / "06_delivery/episodes" / ep
            edir.mkdir(parents=True)
            (edir / f"{ep}.mp4").write_bytes(b"\x00")
        covers = root / "06_delivery/covers"
        covers.mkdir(parents=True)
        for ep in self.EPISODES:
            (covers / f"{ep}.jpg").write_bytes(b"\xff\xd8\xff")
        (root / "06_delivery/上架信息.json").write_text(json.dumps({
            "series": "末日求生：开局觉醒时间序列",
            "platform": "红果",
            "language": "zh-CN",
            "aspect_ratio": "9:16",
            "resolution": "720x1280",
            "fps": "24",
            "style": "二次元动漫",
            "genre": "末日求生",
            "logline": "穿越末日，靠系统反转人生。",
            "ai_generated": True,
            "ai_declaration": "本作品内容由 AI 生成",
            "episode_count": len(self.EPISODES),
            "episodes": [
                {"episode_id": ep, "title": f"第{i + 1}集 上架标题",
                 "description": "第 %d 集的上架简介。" % (i + 1),
                 "cover": f"covers/{ep}.jpg"}
                for i, ep in enumerate(self.EPISODES)
            ],
        }, ensure_ascii=False), encoding="utf-8")

        server.SEG_EP = server.build_seg_index()

    def setUp(self):
        super().setUp()
        self.build_project()

    def test_segment_table_comes_from_seg_map_not_hardcoded_six(self):
        ids = server.episode_segment_ids()
        self.assertEqual(sorted(ids), list(self.EPISODES))
        self.assertEqual(len(ids["E01"]), self.PER_EP)
        self.assertEqual(ids["E01"][0], "S01")
        self.assertEqual(ids["E01"][-1], "S11")
        self.assertEqual(ids["E02"][0], "S12")
        self.assertEqual(ids["E02"][-1], "S22")
        self.assertEqual(server.scan_episodes()["E01"], (1, 11))

    def test_manifest_exposes_titles_chapters_covers_and_clips(self):
        man = server.build_manifest()
        self.assertEqual(len(man["episodes"]), 2)
        e01 = man["episodes"][0]
        # 集标题去掉编号前缀
        self.assertEqual(e01["title"], "无限面包和水，判我赢了？！")
        self.assertEqual(e01["raw_title"], "E01 · 无限面包和水，判我赢了？！")
        # 原著章节（第01章《…》写法）
        self.assertEqual(e01["chapters"], "第01章《无限面包和水源，判我赢了？！》")
        # 封面 / 成片
        self.assertEqual(e01["cover"], "06_delivery/covers/E01.jpg")
        self.assertEqual(e01["film"], "06_delivery/episodes/E01/E01.mp4")
        self.assertTrue(e01["has_script"])
        # 22 段全部有标题与成片（旧实现：段数写死 6、标题全空、成片全无）
        self.assertEqual(len(e01["segs"]), self.PER_EP)
        for seg in e01["segs"] + man["episodes"][1]["segs"]:
            self.assertTrue(seg["title"], f"{seg['id']} 标题为空")
            self.assertTrue(seg["has_clip"], f"{seg['id']} 未识别到成片")

    def test_seg_title_falls_back_to_manifest_dialogue(self):
        # E01 的剧本只登记 10 个节拍，第 11 段必须回退到 manifest 台词
        self.assertTrue(server.seg_title("S01"))
        # 回退标题取台词首句并去掉句末标点（标题位不带句号）
        title = server.seg_title("S11")
        self.assertEqual(title, "第11段台词内容")
        self.assertNotIn("。", title)

    def test_heading_style_beat_prefers_action_line_over_scene_name(self):
        """标题型剧本（E09/E10）：标题第三段只是场景名，叙事任务在「画面动作」里。

        旧实现只取标题 → E09/E10 的 22 段只能显示「内·商超一层·日」，
        等于把 22 段的剧情描述整体漏掉。
        """
        title = server.seg_title("S12")
        self.assertIn("动作描述", title)
        self.assertNotIn("地下车库", title, "场景名不应占掉叙事任务位")
        self.assertTrue(title.startswith("01:02-01:03｜"), title)

    def test_segment_script_supports_table_and_heading_layouts(self):
        table = server.segment_script("S01")
        self.assertEqual(table["kind"], "table")
        self.assertEqual(table["current"], 0)
        self.assertEqual(len(table["rows"]), 10)
        block = server.segment_script("S12")
        self.assertEqual(block["kind"], "block")
        self.assertIn("SEG-12", block["title"])

    def test_clip_and_film_lookup_uses_real_layouts(self):
        clip = server.clip_for_seg("S01")
        self.assertIsNotNone(clip)
        self.assertTrue(clip.as_posix().endswith("03_video/segments/E01/E01-S01.mp4"))
        film = server.find_film("E01")
        self.assertIsNotNone(film)
        self.assertTrue(film.as_posix().endswith("06_delivery/episodes/E01/E01.mp4"))

    def test_shots_table_reads_real_h3_header(self):
        md = (self.root / "04_feed/segments/S01/prompt.md").read_text(encoding="utf-8")
        shots = server.parse_shots_table(md)
        self.assertEqual(len(shots), 2)
        self.assertEqual(shots[0]["time"], "0-5.875s")
        self.assertEqual(shots[0]["dialogue"], "台词1")
        self.assertEqual(shots[1]["time"], "5.875-11.75s")

    def test_chapters_reads_txt_source(self):
        chapters = server.build_chapters()
        self.assertIn("原著前十章.txt", chapters["source"])
        self.assertEqual(len(chapters["chapters"]), 2)
        self.assertIn("第01章", chapters["chapters"][0]["title"])

    def test_overview_reads_listing_metadata(self):
        ov = server.build_overview()
        self.assertTrue(ov["publishing"]["has_listing"])
        self.assertEqual(ov["publishing"]["series"], "末日求生：开局觉醒时间序列")
        self.assertTrue(ov["publishing"]["ai_generated"])
        row = ov["episodes"][0]
        self.assertEqual(row["hongguo_title"], "第1集 上架标题")
        self.assertEqual(row["publish_synopsis"], "第 1 集的上架简介。")


class RequestCacheContractTests(DirectorContractBase):
    """请求级记忆化回归（2026-11-29 性能修复）。

    病根（实测剖析）：同一接口内对同一份文件反复读盘——/api/manifest 2.6s、
    /api/production 4.2s，而同一进程内直接调用只花 0.001s。
    修法：请求作用域记忆化（只读请求开启、写请求关闭）+ 按 mtime/size 校验的全局哈希缓存。

    本类守住三条底线：
      ① 记忆化**不得改变任何返回内容**（与不记忆化逐字段一致）；
      ② 缓存**不得跨请求残留**（新请求必须看到最新文件）；
      ③ 写请求**必须关闭**记忆化（写入后立刻读到新值，不能读到旧值）。
    """

    EP = "E01"
    SEGS = ("S01", "S02")

    def build_project(self):
        root = self.root
        (root / "00_source").mkdir(parents=True)
        (root / "00_source/PROJECT_INFO.json").write_text(
            json.dumps({"title": "末日求生：开局觉醒时间序列", "language": "zh-CN",
                        "form": "中文短剧", "episodes": 1}, ensure_ascii=False),
            encoding="utf-8")
        (root / "_tmp").mkdir(parents=True)
        (root / "_tmp/seg_map.json").write_text(
            json.dumps({self.EP: [1, 2]}), encoding="utf-8")
        (root / "01_script/episodes").mkdir(parents=True)
        (root / "01_script/episodes/E01.md").write_text(
            "# E01 · 第一集标题\n\n- 原著章节：第01章《开篇》\n\n"
            "## 分段规划\n\n"
            "| 段号 | 时间 | 叙事任务 | 出场人 | 台词 |\n"
            "|---|---|---|---|---|\n"
            "| SEG-01 | 00:00-00:05 | 任务一 | 林澈 | 台词一 |\n"
            "| SEG-02 | 00:05-00:10 | 任务二 | 林澈 | 台词二 |\n",
            encoding="utf-8")
        segments = []
        for local, seg in enumerate(self.SEGS, start=1):
            directory = root / "04_feed/segments" / seg
            directory.mkdir(parents=True)
            (directory / "prompt.txt").write_text("integrated_multimodal_description: x\n",
                                                  encoding="utf-8")
            (directory / "prompt.md").write_text(
                f"# {self.EP}-S{local:02d}\n\n"
                "| 镜号 | 时码 | 景别 | 镜头描述 | 动作画面 | 台词 |\n"
                "|---|---|---|---|---|---|\n"
                "| 1 | 0-5.875 | 中景 | 雨夜街口 | 林澈抬头 | 台词 |\n",
                encoding="utf-8")
            (directory / "refs.json").write_text(json.dumps({"pictures": []}),
                                                 encoding="utf-8")
            segments.append({"id": f"{self.EP}-S{local:02d}", "episode": self.EP,
                             "segment_number": local, "title": f"第{local}集标题",
                             "dialogue": f"第{local}段台词内容。"})
        (root / "04_feed").mkdir(parents=True, exist_ok=True)
        (root / "04_feed/manifest.json").write_text(
            json.dumps({"schema": "anime-h3-manifest/1.0", "segments": segments},
                       ensure_ascii=False), encoding="utf-8")
        server.SEG_EP = server.build_seg_index()

    def setUp(self):
        super().setUp()
        self.build_project()

    def test_memo_helper_is_scoped_to_one_request(self):
        server.begin_request(True)
        calls = []

        def factory():
            calls.append(1)
            return object()

        first = server._memo("k", factory)
        second = server._memo("k", factory)
        self.assertIs(first, second, "同一请求内同一 key 只能算一次")
        self.assertEqual(len(calls), 1)
        # 关闭记忆化后必须每次重算
        server.begin_request(False)
        third = server._memo("k", factory)
        fourth = server._memo("k", factory)
        self.assertIsNot(third, fourth)
        self.assertEqual(len(calls), 3)

    def test_cache_does_not_leak_across_requests(self):
        info = self.root / "00_source/PROJECT_INFO.json"
        info.write_text(json.dumps({"title": "第一版"}, ensure_ascii=False),
                        encoding="utf-8")
        server.begin_request(True)
        self.assertEqual(server.load_json("00_source/PROJECT_INFO.json", {})["title"], "第一版")
        info.write_text(json.dumps({"title": "第二版"}, ensure_ascii=False),
                        encoding="utf-8")
        # 同一请求内命中缓存：值保持稳定（这是「一次请求只读一次盘」的语义）
        self.assertEqual(server.load_json("00_source/PROJECT_INFO.json", {})["title"], "第一版")
        # 新请求必须重读，不能看到旧值
        server.begin_request(True)
        self.assertEqual(server.load_json("00_source/PROJECT_INFO.json", {})["title"], "第二版")

    def test_cached_and_uncached_payloads_are_identical(self):
        server.begin_request(False)
        plain_manifest = json.dumps(server.build_manifest(), ensure_ascii=False, sort_keys=True)
        plain_production = json.dumps(server.build_production(), ensure_ascii=False, sort_keys=True)
        plain_overview = json.dumps(server.build_overview(), ensure_ascii=False, sort_keys=True)

        server.begin_request(True)
        cached_manifest = json.dumps(server.build_manifest(), ensure_ascii=False, sort_keys=True)
        cached_production = json.dumps(server.build_production(), ensure_ascii=False, sort_keys=True)
        cached_overview = json.dumps(server.build_overview(), ensure_ascii=False, sort_keys=True)

        self.assertEqual(plain_manifest, cached_manifest, "记忆化不得改变 manifest 内容")
        self.assertEqual(plain_production, cached_production, "记忆化不得改变 production 内容")
        self.assertEqual(plain_overview, cached_overview, "记忆化不得改变 overview 内容")
        self.assertIn("第一集标题", cached_manifest)

    def test_read_requests_enable_request_cache(self):
        seen = []
        original = server.build_manifest

        def _manifest():
            seen.append(server._req_cache())
            return original()

        handler = object.__new__(server.Handler)
        handler.path = "/api/manifest"
        handler.headers = {}
        handler._json = lambda body, code=200: None
        handler._send = lambda *args, **kwargs: None
        with patch.object(server, "build_manifest", side_effect=_manifest):
            handler.do_GET()
        self.assertTrue(seen, "GET 必须走到 manifest 分支")
        self.assertIsNotNone(seen[0], "只读请求必须开启请求内记忆化")

    def test_write_requests_disable_request_cache(self):
        seen = []

        def _promote(seg):
            seen.append(server._req_cache())
            return "clips/raw/local-runner/s02-040mp-regen_x.mp4"

        with patch.object(server, "do_promote", side_effect=_promote):
            code, body = self.post_raw("/api/segment/S02/promote")
        self.assertEqual(code, 200)
        self.assertEqual(seen, [None], "写请求必须关闭请求内记忆化，避免写入后读到旧值")

    def test_file_digest_cache_invalidates_when_content_changes(self):
        path = self.root / "asset.bin"
        path.write_bytes(b"one")
        first = server._file_digest(path)
        path.write_bytes(b"two-changed-bytes")
        second = server._file_digest(path)
        self.assertNotEqual(first, second, "内容变了哈希必须重算（按 mtime/size 校验缓存）")


if __name__ == "__main__":
    unittest.main()
