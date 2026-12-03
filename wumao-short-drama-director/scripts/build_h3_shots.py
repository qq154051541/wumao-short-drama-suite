#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_h3_shots.py v2 — 从「角色登记表 + 镜头表」生成 H3 投喂稿（演绎引擎）。

v1（2026-11-20）：六段 Ref2VA，台词模板 `<Subject N> (S1) says, <d>…</d>` —— 零演绎，
   两个人站着轮流念稿，就是「你一句我一句」的根因。
v2（2026-12-02）：按 references/h3-performance-direction.md 把每句台词翻译成
   身体 → 面部 → 声音 → 台词 → 余韵 → 听者回声，并加上 H3 必需的四道护栏：
   闭嘴护栏（防咕哝/串词）、人数护栏（防多出人）、服装锁（参考图管不住服装）、
   官方画外音句式。支持 Ref2VA 六段 与 I2VA 三段（首帧锁脸）两种模式。

输入：
  02_assets/H3_CAST.json   cast{name,face,wardrobe,board,ref,voice,pronoun,speaker}
                           places{text,board,ref}  props{name,board,ref}
  04_feed/<ep>_shots.json  镜头表 v2（见 h3-performance-direction.md §十；
                           lines/offscreen 兼容 v1 的 [[S1,"台词"]] 形式）

输出：
  04_feed/segments/<EP>-<ID>/prompt.txt   六段 / 三段投喂稿（全英文，中文只在 <d> 内）
  04_feed/segments/<EP>-<ID>/refs.json    {"pictures": {...}, "meta": {mode,duration_seconds,first_frame,...}}
  04_feed/<ep>_timeline.json              拼接顺序

用法：
  python build_h3_shots.py --root <项目> --ep e01 [--dry-run] [--strict]

--strict：把预算类警告（台词超字数、超过 2 句、缺余韵）升级为错误，不出稿。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

FIELDS_REF = ("subject_definitions", "summary", "retention_analysis",
              "detailed_description", "overall_soundscape", "non_diegetic_music")
FIELDS_BASE = ("integrated_multimodal_description", "overall_soundscape", "non_diegetic_music")

I2VA_INSTRUCTION = ("For the target video, at 0.00 seconds into the target video, "
                    "<Picture 1> (from [Shot 1]) is fully referenced.")

# 预算（h3-performance-direction.md §六）：5.17 s → ≤2 句、总 ≤16 字、单句 ≤10 字
MAX_LINES_PER_SEGMENT = 2
MAX_CHARS_PER_SECOND = 3.1
MAX_CHARS_PER_LINE = 10
MIN_SEG_SECONDS, MAX_SEG_SECONDS = 3.0, 15.0

PRONOUNS = {
    "she": ("she", "her", "her"),
    "he": ("he", "his", "him"),
    "they": ("they", "their", "them"),
}
VOICE_RE = re.compile(
    r"\b(voice|tone|pace|paced|whisper\w*|quiet\w*|loud\w*|loudly|breath\w*|breathes?|trembl\w*|stead\w+|clipped|"
    r"slow\w*|fast\w*|soft\w*|softly|low\b|lowly|flat\w*|sharp\w*|sharply|calm\w*|cold\w*|coldly|warm\w*|warmly|"
    r"shak\w*|shakily|almost|pitch|volume|rasp\w*|rasping|catches|crack\w*|even\b|evenly|"
    # 发声动作也算演绎：笑/叹/哭/喘/吞/咬字
    r"laugh\w*|sigh\w*|sighed|sob\w*|sobbed|cry\w*|cried|sniff\w*|chuckl\w*|groan\w*|pant\w*|exhal\w*|inhal\w*|"
    r"swallow\w*|gulp\w*|mutter\w*|murmur\w*|shout\w*|yell\w*|scream\w*|hiss\w*|stammer\w*|stutter\w*|"
    r"pause[ds]?|pausing|under (?:her|his|their) breath|through (?:clenched|gritted|pressed) "
    r"(?:teeth|lips)|voice\s+breaks?|breaks? (?:her|his|their) voice)\b", re.I)


def load_json(p: Path, default=None):
    """容错读取：utf-8-sig 吞掉 Windows 编辑器常见的 BOM。"""
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def _norm(s: str) -> str:
    """压空白、去尾点、保证首字母大写以外的标点整洁。"""
    s = re.sub(r"\s+", " ", (s or "").strip()).rstrip(".。 ")
    return s


def _sentence(s: str) -> str:
    s = _norm(s)
    return (s + ".") if s else ""


def _pronouns(entry: dict) -> tuple[str, str, str]:
    return PRONOUNS.get((entry.get("pronoun") or "they").lower(), PRONOUNS["they"])


def _chars(zh: str) -> int:
    """汉字计数（标点不计）。"""
    return len(re.findall(r"[\u4e00-\u9fff]", zh or ""))


def normalize_lines(raw) -> list[dict]:
    """lines / offscreen 兼容：[[S1,"台词"]] | [{"speaker","text",...}]"""
    out = []
    for item in raw or []:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            out.append({"speaker": str(item[0]), "text": str(item[1])})
        elif isinstance(item, dict):
            out.append(dict(item))
        else:
            raise ValueError(f"台词条目无法识别：{item!r}")
    return out


_LEAD_PRONOUN_RE = re.compile(r"^(she|he|they|her|his|their|its)\s+", re.I)


def _vp(s: str) -> str:
    """把 'She sets the mug down' / 'Her eyes stay' 这类主语开头的句子压成动词/名词短语，
    以便直接挂在 <Subject N> 后面。"""
    s = _norm(s)
    return _LEAD_PRONOUN_RE.sub("", s)


def line_block(subj: str, sid: str, line: dict, pronouns: tuple[str, str, str]) -> str:
    """一句台词 → 身体 → 面部 → 声音 → says, <d>…</d> → 余韵。

    官方风格（h3-prompt-writing base-en.txt）：
      <Subject 1> John McClane (S1) lets out a short, tired laugh and shakes his head, then his
      expression sharpens as he glances past her shoulder ... and says, <d>[Chinese] …</d>
    所以：`<Subject N> (Sx) {body}, {face}; {she} says {delivery}, <d>…</d> {after}.`
    """
    pron, _, _ = pronouns
    body, face = _vp(line.get("body", "")), _vp(line.get("face", ""))
    delivery = _norm(line.get("delivery", ""))
    text = (line.get("text") or "").strip()
    after = _norm(line.get("after", ""))
    if not delivery or not VOICE_RE.search(delivery):
        raise ValueError(f"台词「{text}」缺演绎（delivery 须含音高/语速/音量/呼吸）："
                         f"见 h3-performance-direction.md §四")
    head = f"{subj} ({sid})"
    if body:
        head += " " + body
    if face:
        head += (", " if body else " ") + face
    sep = " " if delivery.lower().startswith(("in ", "with ", "without ", "through ")) else ", "
    said = f"{head}; {pron} says{sep}{delivery}, <d>[Chinese] {text}</d>"
    if after:
        said += " " + _sentence(_vp(after) if not _LEAD_PRONOUN_RE.match(after) else after)
    return said + "." if not said.endswith(".") else said


def build_one(ep: str, shot: dict, cast: dict, places: dict, props: dict, strict: bool = False):
    """返回 (text, refs, slots, warnings)。"""
    warnings: list[str] = []
    mode = (shot.get("mode") or "ref2va").lower()
    if mode not in ("ref2va", "i2va"):
        raise ValueError(f"{shot.get('id')}: mode 只能是 ref2va / i2va，收到 {mode!r}")
    first_frame = shot.get("first_frame")
    if mode == "i2va" and not first_frame:
        raise ValueError(f"{shot.get('id')}: i2va 模式必须给 first_frame（02_assets/h3_frames/*.png）")

    pics: list[tuple[str, str, str, str, str]] = []   # (slot, board, ref, kind, key)
    subj_lines, retention = [], []
    speaker_map: dict[str, int] = {}
    cast_order = list(shot.get("cast_ids") or [])
    if not cast_order:
        raise ValueError(f"{shot.get('id')}: cast_ids 为空")

    # ---- 人物（Subject 1..K 按 cast_ids 顺序；服装锁 + 身份定义合为一句，避免重复定义）----
    for i, cid in enumerate(cast_order, 1):
        c = cast.get(cid)
        if not c:
            raise KeyError(f"未登记角色 {cid}")
        n = i
        pics.append((f"Picture {n}", c["board"], c["ref"], "cast", cid))
        name = c["name"]
        voice = _norm(c.get("voice", ""))
        subj_lines.append(
            f"<Subject {n}> is {name}, whose face, hair, build and age come from <Picture {n}>: "
            f"{_norm(c['face'])}; {name} wears {c['wardrobe'].rstrip('.')}"
            + (f"; {name} speaks with {voice}" if voice else "") + ".")
        retention.append(
            f"<Subject {n}> (appears in [Shot 1]): fully_preserved - the same face, hair, "
            f"age and clothes as <Picture {n}>, no restyling, no re-casting.")
        if c.get("speaker"):
            speaker_map[c["speaker"]] = n

    # ---- 场景（默认不挂图：坑D；shot.scene_ref=true 且 places[key].ref 存在才挂）----
    place_key = shot["place"]
    pl = places.get(place_key)
    if not pl:
        raise KeyError(f"未登记场景 {place_key}")
    place_text = _norm(pl.get("text") or pl.get("en") or "")
    place_sub = f"the {place_text}" if place_text and not place_text.lower().startswith(("the ", "a ", "an ")) else place_text
    if shot.get("scene_ref") and pl.get("ref"):
        n = len(pics) + 1
        pics.append((f"Picture {n}", pl.get("board") or pl["ref"], pl["ref"], "place", place_key))
        subj_lines.append(f"<Subject {n}> is the location defined by <Picture {n}>: {place_text}.")
        retention.append(f"<Subject {n}> (appears in [Shot 1]): fully_preserved - the same room, "
                         f"furniture layout and light direction as <Picture {n}>.")
        place_sub = f"<Subject {n}>"

    # ---- 道具 ----
    prop_subs = []
    for pid in shot.get("prop_ids") or []:
        pr = props.get(pid)
        if not pr:
            raise KeyError(f"未登记道具 {pid}")
        n = len(pics) + 1
        pics.append((f"Picture {n}", pr["board"], pr["ref"], "prop", pid))
        subj_lines.append(f"<Subject {n}> is the {pr['name']} whose shape and colour come from <Picture {n}>.")
        retention.append(f"<Subject {n}> (appears in [Shot 1]): fully_preserved - same shape, colour and material as <Picture {n}>.")
        prop_subs.append(f"<Subject {n}>")

    cast_subs = [f"<Subject {i + 1}>" for i in range(len(cast_order))]
    n_people = len(cast_order)
    who = " and ".join(cast_subs)
    count_guard = (f"Exactly one person in frame." if n_people == 1
                   else f"Exactly {['zero','one','two','three','four','five','six'][n_people]} people in frame.")

    # ---- 台词 ----
    lines = normalize_lines(shot.get("lines"))
    offscreen = normalize_lines(shot.get("offscreen"))
    sec = float(shot.get("seconds") or 5.17)
    if not (MIN_SEG_SECONDS <= sec <= MAX_SEG_SECONDS):
        raise ValueError(f"{shot.get('id')}: seconds={sec} 越界 {MIN_SEG_SECONDS}~{MAX_SEG_SECONDS}")
    if len(lines) > MAX_LINES_PER_SEGMENT:
        msg = f"{shot.get('id')}: {len(lines)} 句台词 > {MAX_LINES_PER_SEGMENT}（H3 5 秒段 3 句必乱念）"
        raise ValueError(msg)
    def _budget(msg: str):
        """预算类问题：--strict 时升级为错误。"""
        if strict:
            raise ValueError(msg)
        warnings.append(msg)

    total_chars = sum(_chars(l.get("text", "")) for l in lines + offscreen)
    budget = int(MAX_CHARS_PER_SECOND * sec)
    if total_chars > budget:
        _budget(f"{shot.get('id')}: 台词 {total_chars} 字 > 预算 {budget} 字（{sec}s）")
    for l in lines:
        if _chars(l.get("text", "")) > MAX_CHARS_PER_LINE:
            _budget(f"{shot.get('id')}: 单句「{l.get('text')}」> {MAX_CHARS_PER_LINE} 字")
        if not (l.get("after") or l.get("echo")):
            _budget(f"{shot.get('id')}: 台词「{l.get('text')}」无余韵/回声（after/echo）")

    # 时间预算：silence_before + after 要留出 AIRLOCK / LAND SETTLED（普通话约 3.8 字/s）
    sb = float(shot.get("silence_before", 1.0))
    sa = float(shot.get("silence_after", 1.2))
    speech = total_chars / 3.8
    if sb + sa + speech > sec + 0.3:
        _budget(f"{shot.get('id')}: AIRLOCK {sb}s + 台词≈{speech:.1f}s + SETTLE {sa}s > {sec}s，"
                f"请减字或拆段")

    # 非说话者护栏（画内、无台词）；画外音段所有画内人物同样闭嘴
    speaking = {l["speaker"] for l in lines}
    silent_cast = [cid for cid in cast_order if cast[cid].get("speaker") not in speaking]
    silence_guards = []
    for cid in silent_cast:
        n = cast_order.index(cid) + 1
        _, poss, _ = _pronouns(cast[cid])
        silence_guards.append(
            f"<Subject {n}> remains completely silent with {poss} mouth closed, speaking no dialogue.")

    # ---- 组台词块 ----
    dl = []
    for l in lines:
        sid = l["speaker"]
        if sid not in speaker_map:
            raise KeyError(f"{shot.get('id')}: 说话人 {sid} 不在本镜 cast 里：{cast_order}")
        n = speaker_map[sid]
        pron = _pronouns(cast[cast_order[n - 1]])
        dl.append(line_block(f"<Subject {n}>", sid, l, pron))
        echo = _norm(l.get("echo") or (shot.get("listener_echo") or {}).get(_other(sid, lines), ""))
        if echo:
            dl.append(_sentence(echo))
    for l in offscreen:
        sid = l["speaker"]
        who_txt = l.get("who") or OFFSCREEN_WHO.get(sid, "A voice")
        delivery = _norm(l.get("delivery", ""))
        text = (l.get("text") or "").strip()
        core = (f"{who_txt} ({sid}), {delivery[0].lower() + delivery[1:]}, says in an off-screen voiceover, "
                f"<d>[Chinese] {text}</d>" if delivery else
                f"{who_txt} ({sid}) says in an off-screen voiceover, <d>[Chinese] {text}</d>")
        # 画内第一人的代词
        _, poss, _ = _pronouns(cast[cast_order[0]])
        dl.append(core + f" while {poss} lips remain completely closed.")

    beat = shot.get("beat") or {}
    # ---- 段落 ----
    action = _sentence(shot.get("action", ""))
    casting = _sentence(shot.get("casting", ""))
    camera = _sentence(shot.get("camera", ""))
    guard = _sentence(shot.get("guard", ""))
    silent_open = _sentence(shot.get("silent_open") or "")
    music = (shot.get("music") or "N/A").strip()
    if music.lower() in ("none.", "none", ""):
        music = "N/A"

    # AIRLOCK 文案随时长缩放：3 s 插入镜只留半秒
    airlock_txt = (silent_open or (f"For the first half second nobody speaks: {action}" if sec <= 3.5
                                   else f"For the first second nobody speaks: {action}")) if sb >= 0.5 else action

    if mode == "ref2va":
        subject_def = ("Characters and wardrobe, keep identical in every shot: "
                       + " ".join(subj_lines))
        summary = (f"[reference generation] The target video is a {sec:.2f}-second single continuous shot, "
                   f"no cuts, of {who} in {place_sub}"
                   + (f", with {', '.join(prop_subs)}" if prop_subs else "")
                   + f". {count_guard} {beat.get('trigger') or ''}".strip())
        desc_parts = [f"[Shot 1] Live-action, cinematic.", camera, f"The place is {place_sub}.", casting, airlock_txt]
        desc_parts.extend(dl)
        if silence_guards:
            desc_parts.extend(silence_guards)
        if lines:
            p0, _, _ = _pronouns(cast[cast_order[0]])
            desc_parts.append("Neither character speaks again; both mouths stay closed through the final frame."
                              if n_people >= 2 else
                              f"{p0.capitalize()} does not speak again; "
                              f"{_pronouns(cast[cast_order[0]])[1]} lips stay closed through the final frame.")
        desc_parts.append(count_guard)
        desc_parts.append(guard)
        detailed = " ".join(p for p in desc_parts if p)
        body = [("subject_definitions", subject_def), ("summary", summary),
                ("retention_analysis", " ".join(retention)), ("detailed_description", detailed),
                ("overall_soundscape", shot.get("sound", "")), ("non_diegetic_music", music)]
        text = "\n\n".join(f"{k}: {_norm_keep(v)}" for k, v in body if _norm_keep(v))
    else:
        # I2VA 三段：Picture 1 = 首帧；首帧逐项重述身份+服装+位置，再从首帧向前发展
        ff_desc = _sentence(shot.get("first_frame_desc") or "")
        identity = " ".join(subj_lines[:len(cast_order)])
        desc_parts = [f"[Shot 1] Live-action, cinematic.",
                      f"The first frame is <Picture 1>: {ff_desc or identity} {count_guard}",
                      "From the first frame onward:"]
        if sb >= 0.5:
            desc_parts.append(silent_open or "For the first half second nobody moves or speaks.")
        desc_parts.append(action)
        desc_parts.extend(dl)
        desc_parts.extend(silence_guards)
        desc_parts.append(count_guard)
        desc_parts.append(guard)
        body = [("integrated_multimodal_description", " ".join(p for p in desc_parts if p)),
                ("overall_soundscape", shot.get("sound", "")), ("non_diegetic_music", music)]
        text = I2VA_INSTRUCTION + "\n\n" + "\n\n".join(
            f"{k}: {_norm_keep(v)}" for k, v in body if _norm_keep(v))
        # I2VA 只有一张图：首帧
        pics = [("Picture 1", first_frame, first_frame, "first_frame", "")]

    refs = {"pictures": {}, "meta": {
        "mode": mode, "duration_seconds": sec, "fps": 24,
        "first_frame": first_frame, "speakers": sorted(speaking | {l["speaker"] for l in offscreen}),
        "arc": shot.get("arc"), "beat": beat, "cast_ids": cast_order, "place": place_key,
        "count_guard": count_guard, "warnings": warnings}}
    for slot, board, ref, kind, key in pics:
        refs["pictures"][slot] = {"role": f"{kind}:{key}" if key else kind, "file": board, "h3_file": ref}
    return text, refs, [p[0] for p in pics], warnings


OFFSCREEN_WHO = {"S1": "A woman's voice", "S2": "A man's voice", "S3": "A young woman's voice", "S4": "A neutral electronic voice"}


def _other(sid: str, lines) -> str:
    """回声默认挂在「下一个说话人」身上（对手）。"""
    spk = [l["speaker"] for l in lines]
    try:
        i = spk.index(sid)
        nxt = [s for s in spk[i + 1:] if s != sid]
        return nxt[0] if nxt else (spk[0] if spk[0] != sid else "")
    except ValueError:
        return ""


def _norm_keep(v: str) -> str:
    """段落值：压多余空行，不去尾点。"""
    return re.sub(r"[ \t]+", " ", (v or "").strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--ep", default="e01")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--flat", action="store_true",
                    help="段目录用全局段号 S01（导演台 / seg_map.json 口径），默认 <EP>-<ID>")
    ap.add_argument("--strict", action="store_true", help="预算类警告升级为错误")
    a = ap.parse_args()
    root = Path(a.root).resolve()
    reg = load_json(root / "02_assets/H3_CAST.json")
    if not reg:
        print("缺 02_assets/H3_CAST.json", file=sys.stderr); sys.exit(2)
    shots = load_json(root / f"04_feed/{a.ep}_shots.json")
    if not shots:
        print(f"缺 04_feed/{a.ep}_shots.json", file=sys.stderr); sys.exit(2)

    ep_tag = a.ep.upper()
    made, all_warnings, failed = [], [], []
    for shot in shots:
        # 段目录名：镜头表给了 seg 就用它；--flat 用全局段号（导演台 / seg_map.json 口径）；
        # 默认 <EP>-<ID>（v1 兼容）
        seg = str(shot.get("seg") or shot["id"] if (a.flat or shot.get("seg")) else f"{ep_tag}-{shot['id']}")
        try:
            text, refs, slots, warnings = build_one(a.ep, shot, reg["cast"], reg["places"], reg.get("props", {}), a.strict)
        except (ValueError, KeyError) as e:
            failed.append(f"{seg}: {e}")
            print(f"[失败] {seg}: {e}")
            continue
        all_warnings.extend(f"{seg}: {w}" for w in warnings)
        for w in warnings:
            print(f"[预算] {seg}: {w}")
        missing = [s["h3_file"] for s in refs["pictures"].values()
                   if not (root / s["h3_file"]).is_file()]
        if missing:
            print(f"[缺图] {seg}: {missing}")
        if a.dry_run:
            print(f"--- {seg}  mode={refs['meta']['mode']}  refs={len(slots)}  台词={len(shot.get('lines') or [])} 句")
            print(text[:600] + (" …" if len(text) > 600 else ""))
            continue
        d = root / "04_feed" / "segments" / seg
        d.mkdir(parents=True, exist_ok=True)
        (d / "prompt.txt").write_text(text + "\n", encoding="utf-8")
        (d / "refs.json").write_text(json.dumps(refs, ensure_ascii=False, indent=2), encoding="utf-8")
        made.append(seg)
        print(f"{seg}: {refs['meta']['mode']} · {len(slots)} 图 · {len(shot.get('lines') or [])} 句台词")

    if made:
        tl = root / "04_feed" / f"{a.ep}_timeline.json"
        try:
            prev = load_json(tl, default=[]) or []
        except Exception:
            prev = []
        ids = {m for m in prev if isinstance(m, str)}
        for m in made:
            ids.add(m)
        tl.write_text(json.dumps(sorted(ids), ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n生成 {len(made)} 个镜头包 → 04_feed/segments/（{len(all_warnings)} 条预算警告）")
    if failed:
        print(f"\n{len(failed)} 段未生成（见上）", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
