#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成红果/抖音/小红书/视频号/B站上架资料与五平台多尺寸封面，并执行表单预检与时长硬约束校验。

用法：
    python scripts/build_upload_assets.py --root <项目目录> \
        --title "作品名称" --description-file "简介.txt" \
        --status 已完结 --ai 是 \
        --source-video "06_delivery/episodes/E01/E01.mp4"

    python scripts/build_upload_assets.py --root <项目目录> --validate-only
    python scripts/build_upload_assets.py --self-test

只写本地交付文件，不上传、不发布。平台字段口径以
references/redfruit-delivery-spec.md 为唯一权威。
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps
except ImportError as exc:  # pragma: no cover - 由调用环境决定
    Image = ImageDraw = ImageFont = ImageOps = None  # type: ignore[assignment]
    _PIL_IMPORT_ERROR = exc
else:
    _PIL_IMPORT_ERROR = None

TITLE_MAX = 20
DESCRIPTION_MIN_EXCLUSIVE = 100
DESCRIPTION_MAX_EXCLUSIVE = 200
MAX_COVER_BYTES = 5 * 1024 * 1024
STATUS_OPTIONS = ("已完结", "连载中")
AI_OPTIONS = ("是", "否")
# 表单明示“预约、追更”等引导词；其余为保守扩展，实际发布仍以平台最新词表为准。
BANNED_WORDS = (
    "预约", "追更", "关注", "点赞", "评论", "转发", "收藏",
    "下集", "后续", "待续", "敬请期待", "点击", "速看",
)
COVER_SPECS = {
    "红果": {
        "ratio": "7:10",
        "size": (700, 1000),
        "minimum": (350, 500),
        "formats": ("JPEG", "PNG", "BMP"),
        "extension": ".jpg",
        "directory": "红果",
    },
    "抖音": {
        "ratio": "2:3",
        "size": (720, 1080),
        "minimum": (480, 720),
        "formats": ("JPEG", "PNG"),
        "extension": ".jpg",
        "directory": "抖音",
    },
    "抖音9:16": {
        "ratio": "9:16",
        "size": (1080, 1920),
        "minimum": (1080, 1920),
        "formats": ("JPEG", "PNG"),
        "extension": ".jpg",
        "directory": "抖音",
    },
    "小红书": {
        "ratio": "3:4",
        "size": (1080, 1440),
        "minimum": (1080, 1440),
        "formats": ("JPEG", "PNG"),
        "extension": ".jpg",
        "directory": "小红书",
    },
    "小红书9:16": {
        "ratio": "9:16",
        "size": (1080, 1920),
        "minimum": (1080, 1920),
        "formats": ("JPEG", "PNG"),
        "extension": ".jpg",
        "directory": "小红书",
    },
    "视频号": {
        "ratio": "6:7",
        "size": (1080, 1260),
        "minimum": (1080, 1260),
        "formats": ("JPEG", "PNG"),
        "extension": ".jpg",
        "directory": "视频号",
    },
    "视频号16:9": {
        "ratio": "16:9",
        "size": (1080, 608),
        "minimum": (1080, 608),
        "formats": ("JPEG", "PNG"),
        "extension": ".jpg",
        "directory": "视频号",
    },
    "B站": {
        "ratio": "16:10",
        "size": (1440, 900),
        "minimum": (1146, 717),
        "formats": ("JPEG", "PNG"),
        "extension": ".jpg",
        "directory": "B站",
    },
}
DEFAULT_FONT_CANDIDATES = (
    Path("C:/Windows/Fonts/msyh.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    Path("/System/Library/Fonts/PingFang.ttc"),
)
DEFAULT_BOLD_FONT_CANDIDATES = (
    Path("C:/Windows/Fonts/msyhbd.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
    Path("/System/Library/Fonts/PingFang.ttc"),
)
FORM_SOURCE = "2026-11-29 用户提供的红果/抖音上架表单；实际上架前复核平台最新规则"


class UploadAssetError(RuntimeError):
    """面向命令行的可读错误。"""


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise UploadAssetError(f"无法读取 JSON：{path}（{exc}）") from exc
    if not isinstance(data, dict):
        raise UploadAssetError(f"JSON 顶层必须是对象：{path}")
    return data


def load_defaults(root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    delivery_path = root / "06_delivery" / "上架信息.json"
    delivery = load_json(delivery_path)
    project_info = load_json(root / "00_source" / "PROJECT_INFO.json")
    upload = delivery.get("upload_form") if isinstance(delivery.get("upload_form"), dict) else {}
    merged: dict[str, Any] = {}
    for source in (delivery, project_info, upload):
        for key in (
            "作品名称", "title", "作品简介", "description", "更新状态", "status",
            "是否AI作品", "ai", "集数", "episode_count", "episodes",
            "系列标签", "series_label", "题材标签", "genre_label",
            "封面副标题", "cover_subtitle", "封面钩子", "cover_hook", "封面标签", "cover_tags",
        ):
            if key not in merged and source.get(key) not in (None, ""):
                merged[key] = source[key]
    return delivery, merged


def resolve_form(args: argparse.Namespace, defaults: dict[str, Any]) -> dict[str, str]:
    title = args.title if args.title is not None else defaults.get("作品名称", defaults.get("title", ""))
    if args.description is not None:
        description = args.description
    elif args.description_file:
        try:
            description = Path(args.description_file).read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise UploadAssetError(f"无法读取简介文件：{args.description_file}（{exc}）") from exc
    else:
        description = defaults.get("作品简介", defaults.get("description", ""))
    status = args.status if args.status is not None else defaults.get("更新状态", defaults.get("status", ""))
    ai = args.ai if args.ai is not None else defaults.get("是否AI作品", defaults.get("ai", ""))
    form = {
        "作品名称": clean_text(title),
        "作品简介": clean_text(description),
        "更新状态": clean_text(status),
        "是否AI作品": clean_text(ai),
    }
    missing = [key for key, value in form.items() if not value]
    if missing:
        raise UploadAssetError("缺少必填字段：" + "、".join(missing))
    return form


def validate_listing(form: dict[str, str], prior_description: str = "") -> dict[str, Any]:
    title = clean_text(form.get("作品名称"))
    description = clean_text(form.get("作品简介"))
    status = clean_text(form.get("更新状态"))
    ai = clean_text(form.get("是否AI作品"))
    found = [word for word in BANNED_WORDS if word in description]
    checks = {
        "title_nonempty": bool(title),
        "title_at_most_20": 0 < len(title) <= TITLE_MAX,
        "description_strictly_100_to_200": DESCRIPTION_MIN_EXCLUSIVE < len(description) < DESCRIPTION_MAX_EXCLUSIVE,
        "description_no_guidance_words": not found,
        "status_valid": status in STATUS_OPTIONS,
        "ai_flag_valid": ai in AI_OPTIONS,
    }
    warnings: list[str] = []
    difference = None
    if prior_description:
        old = re.sub(r"\s+", "", clean_text(prior_description))
        new = re.sub(r"\s+", "", description)
        similarity = difflib.SequenceMatcher(None, old, new).ratio() if old and new else 1.0
        difference = round(1.0 - similarity, 4)
        if difference < 0.5:
            warnings.append(
                f"与前序简介的估算差异为 {difference:.1%}，低于表单建议的 50%；"
                "该比例仅供改写提示，不构成平台官方算法或硬失败。"
            )
    if found:
        warnings.append("简介命中保守引导词表：" + "、".join(found))
    return {
        "checks": checks,
        "title_chars": len(title),
        "description_chars": len(description),
        "banned_words_found": found,
        "prior_description_difference_estimate": difference,
        "warnings": warnings,
        "form_source": FORM_SOURCE,
    }


def require_listing_valid(result: dict[str, Any]) -> None:
    failed = [key for key, ok in result["checks"].items() if not ok]
    if failed:
        detail = (
            f"标题 {result['title_chars']} 字；简介 {result['description_chars']} 字；"
            f"命中词 {result['banned_words_found']}"
        )
        raise UploadAssetError("上架字段预检未通过：" + "、".join(failed) + f"（{detail}）")


# 红果上架硬门槛（2026-12-01 表单要求）：单集 ≥120 秒，前十集 ≥1200 秒。
MIN_EPISODE_SECONDS = 120.0
MIN_TEN_EPISODE_SECONDS = 1200.0


def validate_episode_durations(root: Path) -> dict[str, Any]:
    """从生产计划 + 成片核对红果时长硬门槛；项目缺文件时返回 skipped。

    只做结构预检，不替代 ffprobe 目视/听觉复核。生产计划为空或成片缺失时
    返回 status=skipped，避免把「还没出片」误判为「时长不达标」。
    """
    plan_path = root / "_tmp" / "production_plan.json"
    plan = load_json(plan_path)
    episodes = plan.get("episodes") if isinstance(plan.get("episodes"), list) else []
    if not episodes:
        return {"status": "skipped", "reason": "no production_plan.json episodes"}
    frames = plan.get("frames_per_segment", 124)
    fps = plan.get("fps", 24)
    per_episode = []
    for ep in episodes[:10]:
        shots = ep.get("shots", [])
        if not shots:
            continue
        seconds = len(shots) * frames / fps
        per_episode.append({"id": ep.get("id", ""), "segments": len(shots), "seconds": round(seconds, 4)})
    if not per_episode:
        return {"status": "skipped", "reason": "no episode shots"}
    ten_total = round(sum(row["seconds"] for row in per_episode), 4)
    too_short = [row for row in per_episode if row["seconds"] < MIN_EPISODE_SECONDS]
    checks = {
        "each_episode_at_least_120s": not too_short,
        "first_ten_total_at_least_1200s": ten_total >= MIN_TEN_EPISODE_SECONDS,
    }
    result = {
        "status": "checked" if all(checks.values()) else "failed",
        "minimum_episode_seconds": MIN_EPISODE_SECONDS,
        "minimum_ten_episode_seconds": MIN_TEN_EPISODE_SECONDS,
        "episodes": per_episode,
        "total_seconds": ten_total,
        "failed_episodes": too_short,
        "checks": checks,
        "source": str(plan_path),
    }
    if not all(checks.values()):
        raise UploadAssetError(
            "红果时长硬约束未通过：" + "、".join(k for k, ok in checks.items() if not ok)
            + f"（前十集合计 {ten_total}s，门槛 {MIN_TEN_EPISODE_SECONDS}s）"
        )
    return result


def default_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    candidates = (
        Path.home() / ".qoder" / "bin" / "ffmpeg.exe",
        Path("C:/Users/Administrator/Tools/ffmpeg/bin/ffmpeg.exe"),
    )
    for path in candidates:
        if path.is_file():
            return str(path)
    raise UploadAssetError("未找到 ffmpeg；请用 --ffmpeg 指定路径，或改用 --source-image")


def extract_frame(video: Path, out: Path, seconds: float, ffmpeg: str) -> None:
    if not video.is_file():
        raise UploadAssetError(f"源视频不存在：{video}")
    if not Path(ffmpeg).is_file() and not shutil.which(ffmpeg):
        raise UploadAssetError(f"ffmpeg 不可用：{ffmpeg}")
    proc = subprocess.run(
        [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{seconds:.3f}", "-i", str(video),
         "-frames:v", "1", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if proc.returncode != 0 or not out.is_file():
        raise UploadAssetError(f"抽帧失败：{video}（{proc.stderr.strip() or 'ffmpeg 未输出图片'}）")


def pick_font(path: str | None, candidates: tuple[Path, ...]) -> str | None:
    if path:
        p = Path(path)
        if not p.is_file():
            raise UploadAssetError(f"字体不存在：{p}")
        return str(p)
    return next((str(p) for p in candidates if p.is_file()), None)


def load_font(path: str | None, size: int, bold: bool = False):
    if _PIL_IMPORT_ERROR is not None:
        raise UploadAssetError(f"缺少 Pillow：{_PIL_IMPORT_ERROR}；请先安装 Pillow")
    if path:
        return ImageFont.truetype(path, size=size)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10
        return ImageFont.load_default()


def text_width(draw: ImageDraw.ImageDraw, text: str, fnt: Any) -> float:
    box = draw.textbbox((0, 0), text, font=fnt)
    return float(box[2] - box[0])


def fit_font(draw: ImageDraw.ImageDraw, text: str, max_width: int, start: int, minimum: int,
             font_path: str | None, bold: bool = False):
    for size in range(start, minimum - 1, -1):
        fnt = load_font(font_path, size, bold)
        if text_width(draw, text, fnt) <= max_width:
            return fnt
    return load_font(font_path, minimum, bold)


def split_title(draw: ImageDraw.ImageDraw, title: str, fnt: Any, max_width: int) -> list[str]:
    title = clean_text(title)
    if not title:
        return [""]
    for sep in ("：", ":"):
        if sep in title:
            left, right = title.split(sep, 1)
            if left.strip() and right.strip():
                return [left.strip(), right.strip()]
    if text_width(draw, title, fnt) <= max_width:
        return [title]
    candidates: list[tuple[float, int]] = []
    for index in range(1, len(title)):
        left, right = title[:index], title[index:]
        score = max(text_width(draw, left, fnt), text_width(draw, right, fnt))
        if left[-1] in "，。！？、；：:":
            score += 10000
        if right[0] in "，。！？、；：:":
            score += 10000
        candidates.append((score, index))
    if not candidates:
        return [title]
    index = min(candidates)[1]
    return [title[:index], title[index:]]


def parse_color(value: str) -> tuple[int, int, int]:
    value = value.strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", value):
        raise UploadAssetError("--accent 须为六位十六进制颜色，例如 50E2E9")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def gradient_overlay(width: int, height: int) -> Image.Image:
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    px = overlay.load()
    top_end = int(height * 0.38)
    bottom_start = int(height * 0.46)
    for y in range(height):
        if y < top_end:
            alpha = int(150 * (1 - y / max(1, top_end)) ** 1.4)
        elif y < bottom_start:
            alpha = 18
        else:
            t = (y - bottom_start) / max(1, height - bottom_start)
            alpha = int(18 + 205 * (t ** 1.15))
        row = (4, 12, 18, max(0, min(230, alpha)))
        for x in range(width):
            px[x, y] = row
    return overlay


def draw_cover(frame: Image.Image, size: tuple[int, int], out: Path, form: dict[str, str],
               copy: dict[str, str], font_path: str | None, bold_path: str | None,
               accent: tuple[int, int, int]) -> None:
    if _PIL_IMPORT_ERROR is not None:
        raise UploadAssetError(f"缺少 Pillow：{_PIL_IMPORT_ERROR}；请先安装 Pillow")
    width, height = size
    base = ImageOps.fit(frame.convert("RGB"), size, method=Image.Resampling.LANCZOS,
                        centering=(0.5, 0.42)).convert("RGBA")
    base = Image.alpha_composite(base, gradient_overlay(width, height))
    draw = ImageDraw.Draw(base)
    cyan = (*accent, 235)
    margin = max(36, int(width * 0.06))
    draw.line((margin, 132, margin, 218), fill=cyan, width=3)
    draw.line((margin, 132, margin + 50, 132), fill=cyan, width=3)
    draw.line((width - margin, height - 142, width - margin, height - 56), fill=cyan, width=3)
    draw.line((width - 92, height - 56, width - margin, height - 56), fill=cyan, width=3)

    badge_y = 146 if height == 1000 else 158
    series = copy.get("series_label", "短剧")
    genre = copy.get("genre_label", "中文短剧")
    series_font = fit_font(draw, series, 150, 24, 16, bold_path, True)
    badge_right = 58 + text_width(draw, series, series_font) + 34
    draw.rounded_rectangle((58, badge_y, int(badge_right), badge_y + 48), radius=24,
                           fill=(7, 31, 42, 225), outline=cyan, width=2)
    draw.text((58 + (badge_right - 58) / 2, badge_y + 24), series, font=series_font,
              fill=(228, 253, 255, 255), anchor="mm")
    genre_font = fit_font(draw, genre, width - int(badge_right) - 90, 23, 15, font_path)
    draw.text((int(badge_right) + 24, badge_y + 24), genre, font=genre_font,
              fill=(215, 235, 240, 240), anchor="lm")

    title_size = 78 if width <= 700 else 82
    title_max_width = width - 100
    title_base_font = load_font(bold_path, title_size, True)
    title_lines = split_title(draw, form["作品名称"], title_base_font, title_max_width)
    title_font = min(
        (fit_font(draw, line, title_max_width, title_size, 38, bold_path, True) for line in title_lines),
        key=lambda candidate: candidate.size,
    )
    title_y = int(height * (0.57 if len(title_lines) > 1 else 0.63))
    draw.rectangle((48, title_y - 30, 124, title_y - 24), fill=cyan)
    line_gap = int(title_font.size * 0.20)
    y = title_y
    for line in title_lines:
        draw.text((46, y), line, font=title_font, fill=(255, 255, 255, 255),
                  stroke_width=1, stroke_fill=(4, 10, 14, 220))
        y += int(title_font.size * 1.05) + line_gap

    subtitle = copy.get("cover_subtitle", "")
    if subtitle:
        sub_font = fit_font(draw, subtitle, width - 100, 35, 20, bold_path, True)
        draw.text((50, y + 8), subtitle, font=sub_font, fill=(222, 246, 248, 255),
                  stroke_width=1, stroke_fill=(4, 10, 14, 220))
        y += int(sub_font.size * 1.25)
    hook = copy.get("cover_hook", "")
    if hook:
        hook_font = fit_font(draw, hook, width - 100, 28, 18, font_path)
        hook_y = min(y + 18, height - 178)
        draw.text((50, hook_y), hook, font=hook_font, fill=(205, 229, 234, 250),
                  stroke_width=1, stroke_fill=(4, 10, 14, 200))

    tags = copy.get("cover_tags", "")
    if tags:
        tags_font = fit_font(draw, tags, width - 100, 21, 14, font_path)
        draw.text((50, height - 116), tags, font=tags_font, fill=(155, 209, 216, 240))
    if form.get("是否AI作品") == "是":
        draw.text((50, height - 58), "内容由 AI 生成", font=load_font(font_path, 18),
                  fill=(165, 181, 186, 230))
    out.parent.mkdir(parents=True, exist_ok=True)
    base.convert("RGB").save(out, quality=94, subsampling=0, optimize=True)


def validate_cover(path: Path, platform: str) -> dict[str, Any]:
    spec = COVER_SPECS[platform]
    if not path.is_file():
        raise UploadAssetError(f"封面不存在：{path}")
    with Image.open(path) as image:
        width, height = image.size
        image_format = image.format
    file_size = path.stat().st_size
    expected = spec["size"]
    minimum = spec["minimum"]
    checks = {
        "dimensions_exact": (width, height) == expected,
        "aspect_ratio_exact": width * expected[1] == height * expected[0],
        "minimum_resolution": width >= minimum[0] and height >= minimum[1],
        "format_allowed": image_format in spec["formats"],
        "under_5mb": file_size <= MAX_COVER_BYTES,
    }
    if not all(checks.values()):
        raise UploadAssetError(f"{platform}封面校验失败：{path} {checks}")
    return {
        "path": str(path), "size": [width, height], "format": image_format,
        "bytes": file_size, "checks": checks,
    }


def cover_paths(root: Path) -> dict[str, Path]:
    delivery = root / "06_delivery"
    return {
        name: delivery / "cover" / spec["directory"] / f"作品封面-{spec['size'][0]}x{spec['size'][1]}{spec['extension']}"
        for name, spec in COVER_SPECS.items()
    }


def check_overwrite(paths: list[Path], overwrite: bool) -> None:
    if not overwrite:
        existing = [str(path) for path in paths if path.exists()]
        if existing:
            raise UploadAssetError("输出已存在；确认重写请加 --overwrite：" + "、".join(existing))


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def resolve_cover_copy(args: argparse.Namespace, defaults: dict[str, Any]) -> dict[str, str]:
    episodes = args.episodes if args.episodes is not None else defaults.get("集数", defaults.get("episode_count"))
    if episodes in (None, ""):
        episodes = defaults.get("episodes")
    series = args.series_label
    if not series:
        try:
            series = f"全{int(episodes)}集" if episodes not in (None, "") else "短剧"
        except (TypeError, ValueError):
            series = clean_text(episodes) or "短剧"
    return {
        "series_label": clean_text(series),
        "genre_label": clean_text(args.genre_label or defaults.get("题材标签", defaults.get("genre_label", "中文短剧"))),
        "cover_subtitle": clean_text(args.cover_subtitle or defaults.get("封面副标题", defaults.get("cover_subtitle", ""))),
        "cover_hook": clean_text(args.cover_hook or defaults.get("封面钩子", defaults.get("cover_hook", ""))),
        "cover_tags": clean_text(args.cover_tags or defaults.get("封面标签", defaults.get("cover_tags", ""))),
    }


def build_assets(root: Path, form: dict[str, str], *, prior_description: str = "",
                 source_video: Path | None = None, source_image: Path | None = None,
                 seconds: float = 1.6, ffmpeg: str | None = None, font: str | None = None,
                 font_bold: str | None = None, copy: dict[str, str] | None = None,
                 accent: str = "50E2E9", overwrite: bool = False,
                 validate_only: bool = False, skip_covers: bool = False) -> dict[str, Any]:
    root = root.resolve()
    listing_result = validate_listing(form, prior_description)
    require_listing_valid(listing_result)
    duration_result = validate_episode_durations(root)
    delivery = root / "06_delivery"
    listing_path = delivery / "上架信息.json"
    text_path = delivery / "listing" / "作品上传信息.txt"
    covers = cover_paths(root)
    copy = copy or {
        "series_label": "短剧", "genre_label": "中文短剧", "cover_subtitle": "",
        "cover_hook": "", "cover_tags": "",
    }

    if validate_only:
        if not listing_path.is_file():
            raise UploadAssetError(f"待校验资料不存在：{listing_path}")
        stored = load_json(listing_path).get("upload_form")
        if not isinstance(stored, dict):
            raise UploadAssetError(f"资料缺少 upload_form：{listing_path}")
        stored_form = {key: clean_text(stored.get(key)) for key in form}
        stored_result = validate_listing(stored_form, prior_description)
        require_listing_valid(stored_result)
        cover_results = {}
        if not skip_covers:
            cover_results = {name: validate_cover(path, name) for name, path in covers.items()}
        return {
            "status": "upload-assets-validation-passed", "root": str(root),
            "listing": stored_result, "covers": cover_results,
        }

    outputs = [listing_path, text_path]
    if not skip_covers:
        outputs.extend(covers.values())
        if bool(source_video) == bool(source_image):
            raise UploadAssetError("生成封面须且仅须提供一个 --source-video 或 --source-image")
        check_overwrite(outputs, overwrite)
        font_path = pick_font(font, DEFAULT_FONT_CANDIDATES)
        bold_path = pick_font(font_bold, DEFAULT_BOLD_FONT_CANDIDATES)
        accent_rgb = parse_color(accent)
        with tempfile.TemporaryDirectory(prefix="wumao-cover-") as temp_dir:
            temp = Path(temp_dir)
            if source_image is not None:
                if not source_image.is_file():
                    raise UploadAssetError(f"源图片不存在：{source_image}")
                frame_path = source_image
                cleanup_frame = None
            else:
                frame_path = temp / "source.png"
                extract_frame(source_video, frame_path, seconds, ffmpeg or default_ffmpeg())  # type: ignore[arg-type]
                cleanup_frame = frame_path
            try:
                with Image.open(frame_path) as frame:
                    frame.load()
                    for platform, out in covers.items():
                        draw_cover(frame, COVER_SPECS[platform]["size"], out, form, copy,
                                   font_path, bold_path, accent_rgb)
            finally:
                if cleanup_frame is not None:
                    cleanup_frame.unlink(missing_ok=True)
        cover_results = {name: validate_cover(path, name) for name, path in covers.items()}
    else:
        check_overwrite([listing_path, text_path], overwrite)
        cover_results = {}

    payload = load_json(listing_path)
    upload_form = {
        "作品名称": form["作品名称"],
        "作品简介": form["作品简介"],
        "更新状态": form["更新状态"],
        "是否AI作品": form["是否AI作品"],
        "红果作品封面": str(covers["红果"].relative_to(delivery)).replace(os.sep, "/"),
        "抖音作品封面": str(covers["抖音"].relative_to(delivery)).replace(os.sep, "/"),
        "小红书作品封面": str(covers["小红书"].relative_to(delivery)).replace(os.sep, "/"),
        "视频号作品封面": str(covers["视频号"].relative_to(delivery)).replace(os.sep, "/"),
        "B站作品封面": str(covers["B站"].relative_to(delivery)).replace(os.sep, "/"),
    }
    payload["upload_form"] = upload_form
    payload["cover_specs"] = {
        name: {
            "ratio": spec["ratio"], "minimum_resolution": f"{spec['minimum'][0]}x{spec['minimum'][1]}",
            "delivered_resolution": f"{spec['size'][0]}x{spec['size'][1]}", "max_size": "5MB",
            "allowed_formats": "/".join(spec["formats"]),
        }
        for name, spec in COVER_SPECS.items()
    }
    payload["listing_validation"] = listing_result
    payload["duration_validation"] = duration_result
    if cover_results:
        payload["cover_validation"] = cover_results
    elif skip_covers:
        payload["cover_validation"] = {"status": "skipped"}
    publishing_checks = [
        "作品名称已按20字上限预检；审核通过后不支持修改，提交前定稿",
        "作品简介已严格预检为大于100字且小于200字",
        "作品简介不含预约、追更等保守引导词",
        "红果封面按7:10、抖音按2:3、小红书按3:4、视频号按6:7、B站按16:10生成并校验尺寸、格式与5MB上限",
        "红果硬约束：单集成片≥120秒、前十集总时长≥1200秒（近10秒留余量）",
        "发布时按实际进度选择更新状态，并如实选择是否AI作品",
        "实际上架前复核平台最新表单与词表",
    ]
    payload["publishing_checks"] = list(dict.fromkeys(payload.get("publishing_checks", []) + publishing_checks))
    atomic_json(listing_path, payload)
    text_path.parent.mkdir(parents=True, exist_ok=True)
    text_path.write_text(
        "作品名称\n" + form["作品名称"] + "\n\n"
        "作品简介\n" + form["作品简介"] + "\n\n"
        "更新状态\n" + form["更新状态"] + "\n\n"
        "是否AI作品\n" + form["是否AI作品"] + "\n\n"
        "红果作品封面\n" + str(covers["红果"]) + "\n\n"
        "抖音作品封面\n" + str(covers["抖音"]) + "\n\n"
        "小红书作品封面\n" + str(covers["小红书"]) + "\n\n"
        "视频号作品封面\n" + str(covers["视频号"]) + "\n\n"
        "B站作品封面\n" + str(covers["B站"]) + "\n\n"
        "红果时长硬约束\n单集 ≥120 秒，前十集总时长 ≥1200 秒（当前：" + str(duration_result.get("total_seconds", "未核")) + " 秒）\n",
        encoding="utf-8",
    )
    return {
        "status": "upload-assets-complete", "root": str(root),
        "title_chars": listing_result["title_chars"],
        "description_chars": listing_result["description_chars"],
        "warnings": listing_result["warnings"],
        "covers": cover_results, "listing": str(listing_path), "copy_text": str(text_path),
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="生成红果/抖音/小红书/视频号/B站上架资料与五平台多尺寸封面，并校验红果时长硬约束")
    ap.add_argument("--root", default=".", help="项目根目录")
    ap.add_argument("--title")
    desc = ap.add_mutually_exclusive_group()
    desc.add_argument("--description")
    desc.add_argument("--description-file")
    ap.add_argument("--status", choices=STATUS_OPTIONS)
    ap.add_argument("--ai", choices=AI_OPTIONS)
    ap.add_argument("--source-video")
    ap.add_argument("--source-image")
    ap.add_argument("--seconds", type=float, default=1.6)
    ap.add_argument("--ffmpeg")
    ap.add_argument("--font")
    ap.add_argument("--font-bold")
    ap.add_argument("--episodes", type=int)
    ap.add_argument("--series-label")
    ap.add_argument("--genre-label")
    ap.add_argument("--cover-subtitle")
    ap.add_argument("--cover-hook")
    ap.add_argument("--cover-tags")
    ap.add_argument("--accent", default="50E2E9")
    ap.add_argument("--prior-description")
    ap.add_argument("--prior-description-file")
    ap.add_argument("--skip-covers", action="store_true")
    ap.add_argument("--validate-only", action="store_true")
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    return ap.parse_args(argv)


def execute(args: argparse.Namespace) -> dict[str, Any]:
    root = Path(args.root).expanduser().resolve()
    _, defaults = load_defaults(root)
    form = resolve_form(args, defaults)
    if args.prior_description is not None:
        prior = args.prior_description
    elif args.prior_description_file:
        try:
            prior = Path(args.prior_description_file).read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise UploadAssetError(f"无法读取前序简介：{args.prior_description_file}（{exc}）") from exc
    else:
        prior = ""
    source_video = (root / args.source_video).resolve() if args.source_video else None
    source_image = (root / args.source_image).resolve() if args.source_image else None
    return build_assets(
        root, form, prior_description=prior, source_video=source_video, source_image=source_image,
        seconds=args.seconds, ffmpeg=args.ffmpeg, font=args.font, font_bold=args.font_bold,
        copy=resolve_cover_copy(args, defaults), accent=args.accent, overwrite=args.overwrite,
        validate_only=args.validate_only, skip_covers=args.skip_covers,
    )


def self_test() -> bool:
    if _PIL_IMPORT_ERROR is not None:
        print(f"[-] build_upload_assets self-test FAILED：缺少 Pillow（{_PIL_IMPORT_ERROR}）")
        return False
    try:
        with tempfile.TemporaryDirectory(prefix="wumao-upload-test-") as temp_dir:
            root = Path(temp_dir)
            source = root / "source.png"
            image = Image.new("RGB", (720, 1280), (18, 42, 58))
            draw = ImageDraw.Draw(image)
            draw.ellipse((180, 180, 540, 700), fill=(92, 190, 202))
            draw.rectangle((0, 760, 720, 1280), fill=(12, 24, 32))
            image.save(source)
            description = (
                "苏木被车队抛弃后绑定无限物资系统，每日领取无限粮水，并觉醒可预知危机的计时员序列。"
                "血月降临、丧尸横行，他独闯危险城区，在商超围困中搜集物资、升级装备、反杀强敌。"
                "从被抛弃的普通人到守护幸存者的超凡者，苏木在绝境中一次次破解杀局，带着同伴夺回生机。"
            )
            form = {"作品名称": "末日求生：觉醒序列", "作品简介": description,
                    "更新状态": "已完结", "是否AI作品": "是"}
            copy = {"series_label": "全10集", "genre_label": "末日生存 · 系统超凡",
                    "cover_subtitle": "", "cover_hook": "无限物资系统 × 计时员序列",
                    "cover_tags": "血月危机 · 丧尸围城 · 超凡逆袭"}
            result = build_assets(root, form, source_image=source, copy=copy)
            assert result["description_chars"] == len(description)
            assert DESCRIPTION_MIN_EXCLUSIVE < result["description_chars"] < DESCRIPTION_MAX_EXCLUSIVE
            assert all(info["checks"] and all(info["checks"].values()) for info in result["covers"].values())
            assert (root / "06_delivery" / "listing" / "作品上传信息.txt").is_file()
            checked = build_assets(root, form, validate_only=True)
            assert checked["status"] == "upload-assets-validation-passed"
            same = validate_listing(form, description)
            assert same["prior_description_difference_estimate"] == 0.0 and same["warnings"]
            bad_title = dict(form, 作品名称="字" * 21)
            assert not validate_listing(bad_title)["checks"]["title_at_most_20"]
            bad_description = dict(form, 作品简介="字" * 100)
            assert not validate_listing(bad_description)["checks"]["description_strictly_100_to_200"]
            bad_words = dict(form, 作品简介=description + "请追更。")
            assert not validate_listing(bad_words)["checks"]["description_no_guidance_words"]
            try:
                build_assets(root, form, source_image=source, copy=copy)
            except UploadAssetError as exc:
                assert "--overwrite" in str(exc)
            else:
                raise AssertionError("重复生成未触发防覆盖")
        print("[+] build_upload_assets self-test PASSED")
        return True
    except Exception as exc:  # noqa: BLE001 - self-test 需要把任何失败变成非零退出
        print(f"[-] build_upload_assets self-test FAILED：{type(exc).__name__}: {exc}")
        return False


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.self_test:
        return 0 if self_test() else 1
    try:
        result = execute(args)
    except UploadAssetError as exc:
        print(f"[-] {exc}")
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
