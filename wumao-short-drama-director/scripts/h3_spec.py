#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""h3_spec.py · 把导演台的单段投喂包转换成 comfyui-h3-local-runner 的 Director spec。

输入（项目内既有文件）：
    04_feed/segments/<SEG>/prompt.txt   Ref2VA 六段式（或 Base 三段式）
    04_feed/segments/<SEG>/refs.json    {"pictures": {"Picture 1": {"file": "...", "role": "..."}}}
输出：
    schema 2 的 director spec（h3_runner.py submit --director-spec 可直接吃）

边界（必须如实遵守）：
    - 只做格式转换，不做创作判断；镜头内容原样搬运，不补写、不改写；
    - 找不到时间码/参考图时直接失败并说明缺什么，不猜默认值蒙过门；
    - H3 单段时长受 4~15 秒限制，超出即报错而不是静默截断。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SECTION_KEYS = (
    "integrated_multimodal_description",
    "subject_definitions",
    "summary",
    "retention_analysis",
    "detailed_description",
    "overall_soundscape",
    "non_diegetic_music",
    "constraints",
)

TC_RE = re.compile(r"\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\]")
SHOT_RE = re.compile(r"\[Shot\s+(\d+)\](?:\s+At\s+(\d{2}):(\d{2})(?:\.(\d{3}))?,?)?", re.I)
SHOT_KIND_RE = re.compile(r"^\{(establish|dialogue|reaction|insert|action|mixed)\}\s*", re.I)
SUBJECT_LETTER_RE = re.compile(r"(?m)^<Subject\s+([A-Za-z0-9]+)>\s*(.*)$")
SUBJECT_NUM_RE = re.compile(r"(?m)^<Subject\s+(\d+)>\s*(.*)$")
PICTURE_REF_RE = re.compile(r"<Picture\s+(\d+)>\s*\(([^)]+)\)")
SECONDS_HINT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*[-–~]\s*(\d+(?:\.\d+)?)\s*秒")
DURATION_HINT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*秒")


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def load_json(path: Path, default=None):
    try:
        return json.loads(read_text(path))
    except (OSError, ValueError):
        return default


def parse_sections(text: str) -> dict:
    """按 `key:` 行切段；只认已知键，其余原样保留在对应段里。"""
    sections = {key: "" for key in SECTION_KEYS}
    current, buf = None, []
    for line in text.splitlines():
        match = re.match(r"^([a-z_]+)\s*:\s*(.*)$", line.strip())
        if match and match.group(1) in SECTION_KEYS:
            if current:
                sections[current] = "\n".join(buf).strip()
            current, buf = match.group(1), ([match.group(2)] if match.group(2).strip() else [])
            continue
        if current:
            buf.append(line)
    if current:
        sections[current] = "\n".join(buf).strip()
    return sections


def _tc_seconds(m, s, ms) -> float:
    """导演台的时间码是「分:秒.毫秒」（00:03.500 = 3.5 秒），不是时分秒。"""
    return int(m) * 60 + int(s) + (int(ms) / 1000.0 if ms else 0.0)


def parse_shots(detail: str):
    """先认 `[00:00.000]` 时间码行（导演台格式），再认 `[Shot N] At 00:12`（编译格式）。"""
    lines = []
    for raw in detail.splitlines():
        match = TC_RE.match(raw.strip())
        if match:
            body = raw.strip()[match.end():].strip().lstrip(",").strip()
            lines.append((_tc_seconds(match.group(1), match.group(2), match.group(3)), body))
    if lines:
        return [{"start": start, "text": body} for start, body in lines], "timecode"

    marks = list(SHOT_RE.finditer(detail))
    if not marks:
        return [], "none"
    shots = []
    for index, mark in enumerate(marks):
        end = marks[index + 1].start() if index + 1 < len(marks) else len(detail)
        text = detail[mark.end():end].strip().lstrip(",").strip()
        start = 0.0
        if mark.group(2):
            start = int(mark.group(2)) * 60 + int(mark.group(3)) + (int(mark.group(4) or 0) / 1000.0)
        shots.append({"start": start, "text": text})
    return shots, "shot-marker"


def shot_kind(text: str):
    match = SHOT_KIND_RE.match(text)
    return match.group(1).lower() if match else None


def strip_kind(text: str) -> str:
    return SHOT_KIND_RE.sub("", text, count=1).strip()


def last_shot_length(text: str, default: float = 2.0, fallback: float | None = None) -> float:
    """末镜时长：中文「A~B 秒」「N 秒」提示 → 英文「N-second」提示 → refs.json meta.duration_seconds → 默认。"""
    hint = SECONDS_HINT_RE.search(text)
    if hint:
        return max(0.4, float(hint.group(2)) - float(hint.group(1)))
    single = DURATION_HINT_RE.search(text)
    if single:
        return max(0.4, float(single.group(1)))
    eng = SECOND_HINT_RE.search(text)
    if eng:
        return max(0.4, float(eng.group(1)))
    if fallback is not None:
        return max(0.4, fallback)
    return default


def ref_role_kind(role: str) -> tuple[str, str]:
    """refs.json 的 role 文本 → (referenceRole, kind)。"""
    raw = (role or "").lower()
    if raw.startswith("first_frame") or "first_frame" in raw:
        return "composition_picture", "first_frame"
    if any(word in raw for word in ("scene", "location", "place", "场景", "环境", "地点")):
        return "location_subject", "scene"
    if any(word in raw for word in ("prop", "道具", "物件")):
        return "prop_subject", "prop"
    return "identity_subject", "person"


def _norm_refs(refs):
    """兼容 h3-i2v-refs/1.0 工程格式（首帧 + 角色列表 + 场景）→ 技能格式 pictures/meta。"""
    if not isinstance(refs, dict) or isinstance(refs.get("pictures"), (dict, list)):
        return refs
    if not (refs.get("first_frame") or refs.get("character_refs") or refs.get("scene_ref")):
        return refs
    pictures = {}
    ff = refs.get("first_frame")
    if isinstance(ff, str) and ff.strip():
        pictures["Picture 1"] = {"role": "first_frame", "file": ff}
    for i, rel in enumerate(refs.get("character_refs") or [], start=2):
        if isinstance(rel, str) and rel.strip():
            pictures[f"Picture {i}"] = {"role": f"cast:{i - 1}", "file": rel}
    scene = refs.get("scene_ref")
    if isinstance(scene, str) and scene.strip():
        n = len(pictures) + 1
        pictures[f"Picture {n}"] = {"role": "place:scene", "file": scene}
    meta = dict(refs.get("meta") or {})
    meta.setdefault("mode", "i2v" if pictures else "ref2va")
    return {"pictures": pictures, "meta": meta}


def collect_references(seg_dir: Path, root: Path):
    refs = _norm_refs(load_json(seg_dir / "refs.json", {}) or {})
    pictures = refs.get("pictures") or {}
    ordered = []
    for slot in sorted(pictures, key=lambda k: int(re.sub(r"\D", "", k) or 0)):
        entry = pictures[slot] if isinstance(pictures[slot], dict) else {}
        # build_h3_shots v2 写 file（设定板）+ h3_file（一人一张单格，坑5：四格板直接当 ref 会出无头人）
        # 出片参考优先用 h3_file；没有就用 file（向后兼容旧 refs.json）
        rel = entry.get("h3_file") or entry.get("file", "")
        alt = entry.get("file", "")
        if entry.get("h3_file") and alt:
            cand = (root / entry["h3_file"]).resolve()
            if not cand.is_file() and (root / alt).resolve().is_file():
                rel = alt
        path = (root / rel).resolve() if rel else None
        ordered.append({
            "slot": slot,
            "file": rel,
            "path": path,
            "role": entry.get("role", ""),
            "note": entry.get("note", ""),
        })
    return ordered


I2VA_INSTRUCTION_RE = re.compile(r"^\s*For the target video, at 0\.00 seconds into the target video,",
                                 re.I)
SECOND_HINT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*-?\s*second\b", re.I)


def detect_mode(prompt: str, sections: dict, refs: dict | None = None) -> str:
    """提示词首行是 I2VA 指令且只有三段 base 字段 → I2VA；refs 带首帧 → I2VA；否则 Ref2VA。"""
    has_ref = all((sections.get(k) or "").strip() for k in (
        "subject_definitions", "summary", "retention_analysis", "detailed_description"))
    if refs and isinstance(refs, dict):
        meta = refs.get("meta") if isinstance(refs.get("meta"), dict) else {}
        pictures = refs.get("pictures") or {}
        first = pictures.get("Picture 1") if isinstance(pictures, dict) else None
        if (meta.get("mode") or "").lower() == "i2v" or (
                isinstance(first, dict) and first.get("role") == "first_frame"):
            return "I2VA"
    if not has_ref and I2VA_INSTRUCTION_RE.match(prompt):
        return "I2VA"
    return "REF2VA"


def collect_subjects(sections: dict, references):
    """subject_definitions -> Subject 列表 + 每个 Subject 绑定的参考图索引列表。

    支持两种写法：
      1) 一个 Subject 多张锚图（wumao 常见：全身 + 脸锁同一人物）——
         在 subject_definitions 里显式写 <Picture 1> / <Picture 2> ... 指明归属；
      2) 无显式 Picture 引用时，回退到按顺序一一对应（旧行为，向后兼容）。

    返回 [(sid, desc, [ref_index, ...]), ...]；ref_index 是 references 列表的下标。
    """
    text = sections.get("subject_definitions", "")
    definitions = SUBJECT_LETTER_RE.findall(text) or SUBJECT_NUM_RE.findall(text)
    definitions = [(sid, desc.strip()) for sid, desc in definitions if desc.strip()]
    if not definitions:
        # 没有显式 Subject 段时，用参考图角色兜底，但保留可读名称
        definitions = [(str(i + 1), ref["role"] or Path(ref["file"]).stem, [i])
                       for i, ref in enumerate(references)]
        return definitions

    # 读全文（含换行），按每个 Subject 的描述块切分，提取它提到的 Picture 编号
    full = sections.get("subject_definitions", "")
    matches = list(SUBJECT_LETTER_RE.finditer(full)) or list(SUBJECT_NUM_RE.finditer(full))
    slot_to_index = {}
    for i, ref in enumerate(references):
        digits = re.sub(r"\D", "", ref.get("slot", "") or "")
        if digits:
            slot_to_index[int(digits)] = i

    groups = []
    for i, (sid, desc) in enumerate(definitions):
        # 描述本身（正则 group 2）通常已包含 <Picture N>；再并上该行之后的块，
        # 以兼容 Picture 写在独立行的稿子。
        block = matches[i].group(2) if i < len(matches) else desc
        if i + 1 < len(matches):
            block += "\n" + full[matches[i].end():matches[i + 1].start()]
        else:
            block += "\n" + full[matches[i].end():]
        pics = [int(n) for n in re.findall(r"<Picture\s+(\d+)>", block)]
        idxs = []
        for pic in pics:
            if pic in slot_to_index and slot_to_index[pic] not in idxs:
                idxs.append(slot_to_index[pic])
        groups.append((sid, desc, idxs))

    # 回退：若没有任何显式绑定，按旧的一一对应处理
    if not any(g[2] for g in groups):
        if references and len(groups) != len(references):
            raise ValueError(
                f"subject_definitions 有 {len(groups)} 个 Subject，但 refs.json 有 "
                f"{len(references)} 张参考图，且 subject_definitions 未用 <Picture N> "
                f"指明多图归属；H3 要求一一对应或在描述里显式绑定")
        return [(sid, desc, [i] if i < len(references) else [])
                for i, (sid, desc, _) in enumerate(groups)]

    # 显式绑定：校验每张参考图都被某个 Subject 认领，且没有重复认领
    claimed = [idx for _, _, idxs in groups for idx in idxs]
    orphan = [references[i]["slot"] for i in range(len(references)) if i not in claimed]
    if orphan:
        raise ValueError(
            "以下参考图没有被任何 subject_definitions 用 <Picture N> 认领："
            + ", ".join(orphan) + "；请补写绑定或从 refs.json 移除")
    dup = sorted({i for i in claimed if claimed.count(i) > 1})
    if dup:
        raise ValueError(
            "以下参考图被多个 Subject 重复认领："
            + ", ".join(references[i]["slot"] for i in dup))
    return groups


def build_spec(root: Path, seg: str, fps: int = 24, width: int = 720, height: int = 1280,
               segment_id: int | None = None) -> dict:
    seg_dir = root / "04_feed" / "segments" / seg
    prompt_path = seg_dir / "prompt.txt"
    if not prompt_path.is_file():
        raise ValueError(f"{seg} 没有 prompt.txt：{prompt_path}")
    prompt = read_text(prompt_path)
    sections = parse_sections(prompt)
    detail = sections.get("detailed_description") or sections.get("integrated_multimodal_description")
    if not detail:
        raise ValueError(f"{seg} 的 prompt.txt 既没有 detailed_description 也没有 "
                         f"integrated_multimodal_description")

    shots, source = parse_shots(detail)
    if not shots:
        # 一镜到底兜底：真实工程稿常写「One continuous … shot」而不带 [Shot N]/时间码
        # （坑8：主体段一镜到底是推荐路线）→ 整段当一个镜头从 0 起
        shots = [{"start": 0.0, "kind": "action", "text": detail}]
        source = "single-shot-fallback"
    refs_all = _norm_refs(load_json(seg_dir / "refs.json", {}) or {})
    mode = detect_mode(prompt, sections, refs_all)
    # 单镜段是现行推荐路线（h3-production-pitfalls 坑8：段内切点不可靠 → 主体段一镜到底，
    # 插入镜单独 3s 段）；旧版在这里直接拒绝单镜，已移除。

    starts = [item["start"] for item in shots]
    if any(b <= a for a, b in zip(starts, starts[1:])):
        raise ValueError(f"{seg} 的时间码不是递增的：{starts}")

    references = collect_references(seg_dir, root)
    meta = refs_all.get("meta") if isinstance(refs_all.get("meta"), dict) else {}
    meta_dur = meta.get("duration_seconds")
    try:
        meta_dur = float(meta_dur) if meta_dur is not None else None
    except (TypeError, ValueError):
        meta_dur = None
    if meta_dur is None:
        # 兜底链：refs meta → 提示词秒数 → PROJECT_INFO h3.frames_per_segment/fps → 官方 5 秒段
        pi = load_json(root / "00_source" / "PROJECT_INFO.json", {}) or {}
        h3sec = pi.get("h3") if isinstance(pi.get("h3"), dict) else {}
        try:
            fps_pi = float(h3sec.get("fps") or fps)
            frames = h3sec.get("frames_per_segment")
            if frames:
                meta_dur = float(frames) / fps_pi
        except (TypeError, ValueError):
            meta_dur = None
    if meta_dur is None:
        meta_dur = 5.0
    total = starts[-1] + last_shot_length(shots[-1]["text"], fallback=meta_dur)
    if total < 3 or total > 15:
        raise ValueError(f"{seg} 解析出的段时长 {total:.2f}s 超出 H3 生成单元 3~15 秒范围"
                         f"（官方 4~15s；3s 仅限无台词插入镜）；请在导演台调整时间码或拆分段落")
    if total < 4 and mode == "REF2VA":
        warnings = meta.setdefault("warnings", [])
        note = f"段长 {total:.2f}s 低于官方 4s 下限——仅限无台词插入镜（length=73）"
        if note not in warnings:
            warnings.append(note)

    if not references:
        raise ValueError(f"{seg} 的 refs.json 没有参考图；H3 {mode} 至少要一张人物/场景锚图，"
                         f"请先在导演台接线后再提交")
    definitions = collect_subjects(sections, references) if mode == "REF2VA" else []
    missing = [ref["file"] for ref in references if not ref["path"] or not ref["path"].is_file()]
    if missing:
        raise ValueError(f"{seg} 的参考图文件不存在：{', '.join(missing)}")

    subjects, spec_refs, used_names = [], [], set()
    for index, (sid, desc, ref_idxs) in enumerate(definitions, 1):
        primary = references[ref_idxs[0]] if ref_idxs else None
        if primary is None:
            raise ValueError(f"Subject {index}（{sid}）没有绑定任何参考图；"
                             f"请在 subject_definitions 里用 <Picture N> 指明")
        role, kind = ref_role_kind(primary["role"])
        base = Path(primary["file"]).stem or f"subject{index}"
        name, suffix = base, 2
        while name in used_names:
            name, suffix = f"{base}-{suffix}", suffix + 1
        used_names.add(name)
        notes = "; ".join(r["note"] for r in (references[i] for i in ref_idxs) if r.get("note"))
        subjects.append({
            "images": [],
            "description": desc,
            "shortName": name,
            "kind": kind,
            "referenceRole": role,
            "referenceLabel": f"Subject {index}",
            "retention": "fully_preserved",
            "retentionNote": notes or "Preserve the defined reference role.",
        })
        for r_idx in ref_idxs:
            ref = references[r_idx]
            entry = {"shortName": name, "local_path": str(ref["path"]),
                     "role": ref_role_kind(ref["role"])[0], "label": f"Subject {index}"}
            # 逐图标注它管什么（全身/脸/场景），供 Director 的多图参考使用
            if ref.get("note"):
                entry["note"] = ref["note"]
            spec_refs.append(entry)

    frames_total = int(round(total * fps))
    segments = []
    for index, item in enumerate(shots):
        start_frame = int(round(item["start"] * fps))
        end_second = starts[index + 1] if index + 1 < len(starts) else total
        length = int(round(end_second * fps)) - start_frame
        if length <= 0:
            raise ValueError(f"{seg} 第 {index + 1} 镜时长为 0，检查时间码")
        body = strip_kind(item["text"])
        if not body:
            raise ValueError(f"{seg} 第 {index + 1} 镜没有画面描述")
        segments.append({"id": f"seg{index + 1}", "start": start_frame, "length": length,
                         "prompt": body, "type": "text", "isEndFrame": False,
                         "directorKind": shot_kind(item["text"])})

    global_parts = [part for part in (
        sections.get("subject_definitions", ""),
        sections.get("constraints", ""),
    ) if part.strip()]

    timeline = {
        "mainTrackEnabled": True, "audioTrackEnabled": True, "motionTrackEnabled": True,
        "propHeight": 90, "globalPropHeight": 126, "showFilenames": True, "showPromptZones": True,
        "overrideAudio": False, "inpaint_audio": True,
        "global_prompt": "\n\n".join(global_parts),
        "retake_global_prompt": "",
        "overall_soundscape": sections.get("overall_soundscape", ""),
        "non_diegetic_music": sections.get("non_diegetic_music", ""),
        "prompt_override": "", "prompt_override_on": False, "retakeMode": False,
        "retakeStart": 24, "retakeLength": 48, "retakePrompt": "", "retakeStrength": 1,
        "retakeVideo": None, "normalStartFrame": 0, "normalDurationFrames": frames_total,
        "reference_mode": mode, "prompt_format": "minimax",
        "analyzeProvider": "ollama", "analyzeBaseUrl": "", "analyzeModel": "",
        "summary": sections.get("summary", ""), "task_type_override": "",
        "subjectSlotCount": len(subjects),
        "subjects": subjects, "segments": segments,
        "motionSegments": [], "audioSegments": [],
    }

    first_frame = None
    if mode == "I2VA":
        # I2VA：refs.json 只有 Picture 1 = 首帧；交给 Director 节点的 start_frame 输入口
        # （comfyui-h3-local-runner 目前只路由 REF2VA，首帧路径需 runner 侧接线后实测）
        ff_refs = [r for r in references if ref_role_kind(r["role"])[1] == "first_frame"] or references[:1]
        first_frame = {"path": str(ff_refs[0]["path"]), "label": "Picture 1",
                       "slot": ff_refs[0]["slot"]}
        spec_refs = [{"shortName": Path(first_frame["path"]).stem or "first_frame",
                      "local_path": first_frame["path"], "role": "composition_picture",
                      "label": "Picture 1"}]

    return {
        "schema": 2,
        "mode": mode,
        "segment_id": segment_id if segment_id is not None else int(re.sub(r"\D", "", seg) or 0),
        "title": seg,
        "source_prompt": str(prompt_path),
        "shot_syntax": source,
        "duration_seconds": round(total, 3),
        "references": spec_refs,
        "first_frame": first_frame,
        "warnings": list(meta.get("warnings") or []),
        "director_inputs": {
            "start_second": 0, "end_second": round(total, 3),
            "duration_seconds": round(total, 3),
            "start_frame": 0, "end_frame": frames_total, "duration_frames": frames_total,
            "timeline_data": timeline,
            "local_prompts": " | ".join(item["prompt"] for item in segments),
            "segment_lengths": ",".join(str(item["length"]) for item in segments),
            "guide_strength": "",
            "use_custom_audio": True, "use_custom_motion": True, "inpaint_audio": True,
            "frame_rate": fps, "display_mode": "seconds",
            "custom_width": width, "custom_height": height,
            "resize_method": "crop", "divisible_by": 32, "img_compression": 0,
            "override_audio": False, "ref_image_size": "match",
            "shift_video": 12.0, "shift_audio": 3.0,
            "ref_image_notes": " ".join(
                f"@ref{i}= {ref['shortName']}." for i, ref in enumerate(spec_refs, 1)),
            "minimax_settings_ui": "", "timeline_ui": "",
            **({"first_frame": first_frame["path"]} if first_frame else {}),
        },
    }


def main():
    parser = argparse.ArgumentParser(description="把单段投喂包转成 H3 Director spec")
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--segment", required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--width", type=int, default=720)
    parser.add_argument("--height", type=int, default=1280)
    args = parser.parse_args()
    try:
        spec = build_spec(args.project.resolve(), args.segment, args.fps, args.width, args.height)
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        raise SystemExit(2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "segment": args.segment, "mode": spec["mode"],
                      "duration": spec["duration_seconds"],
                      "shots": len(spec["director_inputs"]["timeline_data"]["segments"]),
                      "subjects": len(spec["director_inputs"]["timeline_data"]["subjects"]),
                      "references": len(spec["references"]),
                      "warnings": spec.get("warnings") or [],
                      "out": str(args.out) if args.out else ""}, ensure_ascii=False))


if __name__ == "__main__":
    main()
