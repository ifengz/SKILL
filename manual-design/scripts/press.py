#!/usr/bin/env python3
"""Minimal deterministic pre-press & visual-QA CLI for ManualDesign.

Clean Workspace Convention:
  All intermediate engineering files live inside `<product_dir>/.manual-work/`:
    .manual-work/
      manual.typ
      content.json          (optional, enables text/BOM editing in browser)
      _lib/
      assets/               (hero.png, step-*.png, marks.json, ...)
      qa/                   (build-report.json, crops/)
  Deliverable folder (`--out`, or `<product_dir>` directly when no other files exist)
  contains ONLY the final `<SKU>.pdf` and `preview*.png`.

Subcommands:
  1. plan    — Area-conservation pagination calculator (A4 Single / A4 Duplex / A5 Booklet).
  2. prep    — Clean line-art to pure #FFFFFF background + crisp #111111 ink + tight crop.
  3. compare — Side-by-side Factory Ref vs AI Line-Art contact sheet before layout.
  4. grid    — Overlay 0.1–0.9 coordinate grid on step images (for exact marks.json readout).
  5. build   — Hard-gate audit (pure-white bg, dot-on-ink, badge collision/clipping,
               compare-sheet existence, BOM coverage), sync _lib/, compile Typst,
               render PNG previews (deliverable dir) + optional 100% crops (in .manual-work/qa/).
  6. crops   — Slice rendered preview PNGs into 100% zoomed bands for adversarial review.
  7. edit    — Zero-dependency local browser editor (marks drag + text/BOM edit + step image swap)
               with 1-click Save & Rebuild PDF.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import mimetypes
import re
import shutil
import subprocess
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from PIL import Image, ImageDraw, ImageOps
import pypdfium2 as pdfium
from pdfminer.high_level import extract_pages
from pdfminer.layout import LTChar, LTTextContainer

SKILL_DIR = Path(__file__).resolve().parent.parent
LIB_DIR = SKILL_DIR / "assets" / "lib"
FONTS_DIR = SKILL_DIR / "assets" / "fonts"
VALID_MARK_KEYS = {"id", "caption", "x", "y", "to"}


def _resolve_work_and_typ(target: str) -> tuple[Path, Path]:
    """Accept either a manual.typ path, a .manual-work dir, or a product root dir."""
    p = Path(target).resolve()
    if p.is_file():
        return p.parent, p
    hidden = p / ".manual-work"
    if (hidden / "manual.typ").exists() or hidden.is_dir():
        return hidden, hidden / "manual.typ"
    return p, p / "manual.typ"


def _default_out_dir(work_dir: Path, explicit_out: str | None) -> Path:
    if explicit_out:
        return Path(explicit_out).resolve()
    if work_dir.name == ".manual-work":
        return work_dir.parent
    return work_dir / "out"


# ---------------------------------------------------------------------------
# 1. PLAN: First-Principles Area-Conservation Pagination Calculator
# ---------------------------------------------------------------------------
def cmd_plan(args: argparse.Namespace) -> int:
    parts = args.parts
    hw = args.hw
    steps = args.steps
    is_complex = args.complex

    a4_h = 280.0
    header_h = 31.0
    footer_h = 8.5
    section_bars_h = 12.0

    part_cols = 7 if parts <= 7 else 6
    part_rows = (parts + part_cols - 1) // part_cols if parts > 0 else 0
    hw_cols = min(4, hw) if hw > 0 else 1
    hw_rows = (hw + hw_cols - 1) // hw_cols if hw > 0 else 0

    bom_h = part_rows * 18.5 + hw_rows * 7.8 + 4.0
    rem_h_p1 = a4_h - header_h - bom_h - section_bars_h - footer_h

    step_rows_single = (steps + 1) // 2
    cell_h_single = rem_h_p1 / max(1, step_rows_single)
    min_cell_h = 82.0 if is_complex else 70.0

    if steps <= 6 and cell_h_single >= min_cell_h and not args.booklet:
        rec = "a4-single"
        pages = 1
        layout_note = (
            f"A4 Single Page (1 page): 2x{step_rows_single} step grid, "
            f"~{cell_h_single:.0f}mm/row >= {min_cell_h:.0f}mm floor."
        )
    elif steps <= 8 and not args.booklet:
        rec = "a4-duplex"
        pages = 2
        p1_steps = min(2, steps)
        p2_steps = steps - p1_steps
        p2_rows = (p2_steps + 1) // 2
        p2_cell_h = (a4_h - 14.0 - footer_h) / max(1, p2_rows)
        layout_note = (
            f"A4 Duplex (2 pages): Page 1 = Header + BOM ({bom_h:.0f}mm) + Steps 1-{p1_steps} "
            f"(~{rem_h_p1:.0f}mm); Page 2 = full-page 2x{p2_rows} grid for Steps {p1_steps+1}-{steps} "
            f"(~{p2_cell_h:.0f}mm/row)."
        )
    else:
        rec = "a5-booklet"
        raw_pages = 2 + (steps + 1) // 2
        pages = max(4, ((raw_pages + 3) // 4) * 4)
        layout_note = f"A5 Saddle-Stitch Booklet ({pages} pages, multiple of 4): 1-2 steps per page."

    result = {
        "inputs": {"parts": parts, "hw": hw, "steps": steps, "complex": is_complex},
        "bom_grid": {
            "part_cols": part_cols,
            "part_rows": part_rows,
            "hw_cols": hw_cols,
            "hw_rows": hw_rows,
            "bom_height_mm": round(bom_h, 1),
        },
        "a4_single_cell_height_mm": round(cell_h_single, 1),
        "legibility_floor_mm": min_cell_h,
        "recommended_format": rec,
        "pages": pages,
        "summary": layout_note,
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------------------
# 2. PREP: Clean Line-Art to #FFFFFF + #111111 + Tight Crop
# ---------------------------------------------------------------------------
def _clean_lineart_image(
    im: Image.Image,
    trim_watermark: float = 0.0,
    white_cutoff: int = 232,
    black_cutoff: int = 65,
    pad: int = 12,
    max_px: int = 1600,
) -> Image.Image:
    im = im.convert("RGBA")
    bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
    im = Image.alpha_composite(bg, im).convert("L")

    if trim_watermark > 0:
        w, h = im.size
        im = im.crop((0, 0, w, int(h * (1.0 - trim_watermark))))

    def lut(v: int) -> int:
        if v >= white_cutoff:
            return 255
        if v <= black_cutoff:
            return 17
        t = (v - black_cutoff) / max(1, white_cutoff - black_cutoff)
        return int(17 + t * (255 - 17))

    im = im.point(lut)
    inv = ImageOps.invert(im)
    bbox = inv.getbbox()
    if bbox:
        x0 = max(0, bbox[0] - pad)
        y0 = max(0, bbox[1] - pad)
        x1 = min(im.width, bbox[2] + pad)
        y1 = min(im.height, bbox[3] + pad)
        im = im.crop((x0, y0, x1, y1))

    if max_px and max(im.size) > max_px:
        im.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)

    return im.convert("RGB")


def cmd_prep(args: argparse.Namespace) -> int:
    src = Path(args.input).resolve()
    dst = Path(args.output).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    cleaned = _clean_lineart_image(
        Image.open(src),
        trim_watermark=args.trim_watermark,
        white_cutoff=args.white_cutoff,
        black_cutoff=args.black_cutoff,
        pad=args.pad,
        max_px=args.max_px,
    )
    cleaned.save(dst, "PNG", optimize=True)
    print(f"PREPPED {dst} ({cleaned.width}x{cleaned.height}px)")
    return 0


# ---------------------------------------------------------------------------
# 3. GRID: 0.1–0.9 Coordinate Grid Overlay for Exact marks.json Readout
# ---------------------------------------------------------------------------
def _draw_grid(src: Path, dst: Path) -> None:
    im = Image.open(src).convert("RGBA")
    w, h = im.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for step in range(1, 10):
        frac = step / 10.0
        x = int(round(w * frac))
        y = int(round(h * frac))
        color = (220, 40, 40, 110) if step % 2 == 0 else (40, 110, 220, 75)
        draw.line([(x, 0), (x, h)], fill=color, width=1)
        draw.line([(0, y), (w, y)], fill=color, width=1)
        label = f"{frac:.1f}"
        draw.rectangle([x + 2, 2, x + 24, 15], fill=(255, 255, 255, 210))
        draw.text((x + 4, 3), label, fill=(200, 20, 20, 255))
        draw.rectangle([2, y + 2, 24, y + 15], fill=(255, 255, 255, 210))
        draw.text((4, y + 3), label, fill=(200, 20, 20, 255))
    out = Image.alpha_composite(im, overlay).convert("RGB")
    dst.parent.mkdir(parents=True, exist_ok=True)
    out.save(dst, "PNG")


def cmd_grid(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    targets: list[Path] = []
    for p_str in args.inputs:
        p = Path(p_str).resolve()
        if p.is_dir():
            if (p / ".manual-work" / "assets").is_dir():
                p = p / ".manual-work" / "assets"
            elif (p / "assets").is_dir():
                p = p / "assets"
            targets.extend(sorted(p.glob("step-*.png")))
        elif p.exists():
            targets.append(p)
    for t in targets:
        dst = out_dir / f"grid-{t.name}"
        _draw_grid(t, dst)
        print(f"GRID {dst}")
    return 0


# ---------------------------------------------------------------------------
# 4. CROPS: 100% Zoomed Audit Slicer for Stage 5 Adversarial Review
# ---------------------------------------------------------------------------
def _slice_crops(preview_path: Path, out_dir: Path) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    im = Image.open(preview_path)
    w, h = im.size
    stem = preview_path.stem
    bands = [
        ("top", (0.0, 0.0, 1.0, 0.42)),
        ("mid", (0.0, 0.36, 1.0, 0.72)),
        ("bot", (0.0, 0.66, 1.0, 1.0)),
    ]
    written = []
    for tag, (x0, y0, x1, y1) in bands:
        box = (int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h))
        fname = f"{stem}-{tag}.png"
        im.crop(box).save(out_dir / fname, "PNG")
        written.append(fname)
    return written


def cmd_crops(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    for p_str in args.inputs:
        p = Path(p_str).resolve()
        if p.exists():
            files = _slice_crops(p, out_dir)
            print(f"CROPS {p.name} -> {files}")
    return 0


# ---------------------------------------------------------------------------
# 4b. COMPARE: Side-by-Side Factory Ref vs AI Line-Art Contact Sheet
# ---------------------------------------------------------------------------
def _fit_into_box(im: Image.Image, box_w: int, box_h: int) -> Image.Image:
    im = im.convert("RGB")
    im.thumbnail((box_w - 20, box_h - 20), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (box_w, box_h), (255, 255, 255))
    ox = (box_w - im.width) // 2
    oy = (box_h - im.height) // 2
    canvas.paste(im, (ox, oy))
    return canvas


def cmd_compare(args: argparse.Namespace) -> int:
    rows: list[tuple[str, Path, Path]] = []
    for raw_pair in args.pair:
        parts = raw_pair.split("|")
        if len(parts) != 3:
            print(f"FAIL: --pair must be 'Label|orig_img|ai_img', got: {raw_pair}", file=sys.stderr)
            return 2
        label, orig_s, ai_s = parts[0].strip(), Path(parts[1]).resolve(), Path(parts[2]).resolve()
        if not orig_s.exists() or not ai_s.exists():
            print(f"FAIL: missing image in pair '{label}': orig={orig_s.exists()} ai={ai_s.exists()}", file=sys.stderr)
            return 2
        rows.append((label, orig_s, ai_s))

    if not rows and args.orig_dir and args.ai_dir:
        orig_dir = Path(args.orig_dir).resolve()
        ai_dir = Path(args.ai_dir).resolve()
        orig_map = {p.stem: p for p in sorted(orig_dir.iterdir()) if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}}
        for ai_p in sorted(ai_dir.glob("step-*.png")):
            if ai_p.stem in orig_map:
                rows.append((ai_p.stem, orig_map[ai_p.stem], ai_p))

    if not rows:
        print("FAIL: no image pairs provided (use --pair 'Step 1|orig|ai' or --orig-dir + --ai-dir)", file=sys.stderr)
        return 2

    col_w, row_h, label_h, header_h, pad = 720, 480, 32, 48, 12
    total_w = col_w * 2 + pad * 3
    total_h = header_h + len(rows) * (label_h + row_h + pad) + pad
    sheet = Image.new("RGB", (total_w, total_h), (242, 242, 240))
    draw = ImageDraw.Draw(sheet)

    draw.rectangle([0, 0, total_w, header_h], fill=(20, 20, 20))
    draw.text((pad + 10, 16), "LEFT: FACTORY REF (ORIGINAL PHOTO)", fill=(255, 255, 255))
    draw.text((col_w + pad * 2 + 10, 16), "RIGHT: AI LINE-ART  |  CHECK PROPORTIONS, ORDER, PLUGS & HOLES", fill=(255, 220, 120))

    y = header_h + pad
    for label, orig_p, ai_p in rows:
        draw.rectangle([pad, y, total_w - pad, y + label_h], fill=(228, 228, 224))
        draw.text((pad + 10, y + 9), f"{label}   |   {orig_p.name}   vs   {ai_p.name}", fill=(17, 17, 17))
        y += label_h
        left_im = _fit_into_box(Image.open(orig_p), col_w, row_h)
        right_im = _fit_into_box(Image.open(ai_p), col_w, row_h)
        sheet.paste(left_im, (pad, y))
        sheet.paste(right_im, (col_w + pad * 2, y))
        draw.rectangle([pad, y, pad + col_w - 1, y + row_h - 1], outline=(200, 200, 200), width=1)
        draw.rectangle([col_w + pad * 2, y, col_w * 2 + pad * 2 - 1, y + row_h - 1], outline=(200, 200, 200), width=1)
        y += row_h + pad

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, "PNG", optimize=True)
    print(f"COMPARE {out_path} ({len(rows)} pairs, {total_w}x{total_h}px)")
    return 0


# ---------------------------------------------------------------------------
# 5. BUILD: Conservative FAIL / WARN Coverage + Physics Auditor + Typst Build
# ---------------------------------------------------------------------------
def _find_step_image(work_dir: Path, key: str) -> Path | None:
    for cand in (
        work_dir / "assets" / f"{key}.png",
        work_dir / "assets" / "prep" / f"{key}.png",
        work_dir / "assets" / f"{key}.jpg",
    ):
        if cand.exists():
            return cand
    return None


def _dot_hits_ink(img_gray: Image.Image, tx: float, ty: float, ink_threshold: int = 210) -> bool:
    """Return True if dark line-art ink exists near (tx, ty) normalized coordinates."""
    w, h = img_gray.size
    cx = int(round(tx * w))
    cy = int(round(ty * h))
    r = max(5, int(round(min(w, h) * 0.012)))
    box = (max(0, cx - r), max(0, cy - r), min(w, cx + r + 1), min(h, cy + r + 1))
    lo, _ = img_gray.crop(box).getextrema()
    return lo < ink_threshold


def _check_white_background(img_gray: Image.Image, white_floor: int = 248) -> tuple[bool, list[int]]:
    """Check 4 corner patches; fail if >=2 corners have median below pure white."""
    w, h = img_gray.size
    ps = max(4, min(12, w // 20, h // 20))
    boxes = [
        (0, 0, ps, ps),
        (max(0, w - ps), 0, w, ps),
        (0, max(0, h - ps), ps, h),
        (max(0, w - ps), max(0, h - ps), w, h),
    ]
    medians: list[int] = []
    for b in boxes:
        pixels = sorted(img_gray.crop(b).getdata())
        medians.append(int(pixels[len(pixels) // 2]) if pixels else 255)
    non_white = sum(1 for m in medians if m < white_floor)
    return non_white < 2, medians


def _validate_marks_and_coverage(
    work_dir: Path, typ_file: Path, check_ink: bool = True, draft: bool = False
) -> tuple[list[str], list[str]]:
    failures: list[str] = []
    warnings: list[str] = []

    # Hard lock 1: compare-sheet.png must exist before final build (unless --draft)
    qa_dir = work_dir / "qa"
    has_compare = qa_dir.is_dir() and any(qa_dir.glob("compare*.png"))
    if not has_compare:
        msg = (
            f"missing side-by-side comparison sheet in {qa_dir} (expected compare-sheet.png) — "
            f"run 'press.py compare' and verify before final build (or pass --draft for preview only)"
        )
        if draft:
            warnings.append(msg)
        else:
            failures.append(msg)

    # Hard lock 2: all step-*.png assets must have pure-white (#FFFFFF) corner backgrounds
    checked_bg: set[Path] = set()
    assets_dir = work_dir / "assets"
    if assets_dir.is_dir():
        for img_p in sorted(assets_dir.glob("step-*.png")):
            checked_bg.add(img_p.resolve())
            ok_bg, medians = _check_white_background(Image.open(img_p).convert("L"))
            if not ok_bg:
                failures.append(
                    f"step image '{img_p.name}' background is not pure white "
                    f"(corner medians={medians}) — run 'press.py prep' first"
                )

    typ_text = typ_file.read_text(encoding="utf-8")
    bom_ids = set(re.findall(r'\(\s*id:\s*"([A-Za-z0-9]+)"\s*,\s*name:', typ_text))
    usage_strs = re.findall(r'usage:\s*"([^"]+)"', typ_text)
    high_qty_pairs: list[tuple[str, int]] = [
        (bid, int(qty))
        for bid, qty in re.findall(r'\(\s*id:\s*"([A-Za-z0-9]+)"[^)]*qty:\s*([0-9]+)', typ_text)
    ]

    # Also read content.json when manual.typ loads data from it
    content_path = work_dir / "content.json"
    if content_path.exists():
        try:
            cdata = json.loads(content_path.read_text(encoding="utf-8"))
            for sec in ("parts", "hardware"):
                for item in cdata.get(sec, []) or []:
                    if isinstance(item, dict) and item.get("id"):
                        bid = str(item["id"])
                        bom_ids.add(bid)
                        q = item.get("qty")
                        if isinstance(q, int) or (isinstance(q, str) and q.isdigit()):
                            high_qty_pairs.append((bid, int(q)))
            for st in cdata.get("steps", []) or []:
                if isinstance(st, dict) and st.get("usage"):
                    usage_strs.append(str(st["usage"]))
        except Exception as exc:
            failures.append(f"content.json parse error: {exc}")

    marks_path = work_dir / "assets" / "marks.json"
    marks_data: dict[str, list[dict]] = {}
    if marks_path.exists():
        marks_data = json.loads(marks_path.read_text(encoding="utf-8"))
        for key, items in marks_data.items():
            if not isinstance(items, list):
                failures.append(f"marks.json[{key}] must be a list")
                continue
            step_img_gray: Image.Image | None = None
            img_path = _find_step_image(work_dir, key)
            if img_path is not None:
                step_img_gray = Image.open(img_path).convert("L")
                if img_path.resolve() not in checked_bg:
                    checked_bg.add(img_path.resolve())
                    ok_bg, medians = _check_white_background(step_img_gray)
                    if not ok_bg:
                        failures.append(
                            f"step image '{img_path.name}' background is not pure white "
                            f"(corner medians={medians}) — run 'press.py prep' first"
                        )
            badge_coords: list[tuple[str, float, float]] = []
            for idx, mk in enumerate(items):
                if not isinstance(mk, dict):
                    failures.append(f"marks.json[{key}][{idx}] must be an object")
                    continue
                bad = set(mk.keys()) - VALID_MARK_KEYS
                if bad:
                    failures.append(f"marks.json[{key}][{idx}] unknown keys: {sorted(bad)}")
                if "x" not in mk or "y" not in mk:
                    failures.append(f"marks.json[{key}][{idx}] missing x/y")
                    continue
                x, y = float(mk["x"]), float(mk["y"])
                mid = str(mk.get("id", mk.get("caption", "")))
                if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
                    failures.append(f"marks.json[{key}][{idx}] out of [0,1] range: ({x}, {y})")
                elif x < 0.025 or x > 0.975 or y < 0.025 or y > 0.975:
                    failures.append(
                        f"marks.json[{key}][{idx}] id '{mid}' clipped at edge ({x:.2f}, {y:.2f}) — "
                        f"move inside [0.04, 0.96]"
                    )
                elif x < 0.04 or x > 0.96 or y < 0.04 or y > 0.96:
                    warnings.append(f"marks.json[{key}][{idx}] near edge ({x:.2f}, {y:.2f}) — check clipping")
                badge_coords.append((mid or f"#{idx}", x, y))
                if mk.get("id") and bom_ids and str(mk["id"]) not in bom_ids:
                    failures.append(f"marks.json[{key}][{idx}] id '{mk['id']}' not found in BOM")
                if check_ink and step_img_gray is not None and isinstance(mk.get("to"), list) and len(mk["to"]) == 2:
                    tx, ty = float(mk["to"][0]), float(mk["to"][1])
                    if not (0.0 <= tx <= 1.0 and 0.0 <= ty <= 1.0):
                        failures.append(f"marks.json[{key}][{idx}] 'to' out of [0,1] range: ({tx}, {ty})")
                    elif not _dot_hits_ink(step_img_gray, tx, ty):
                        failures.append(
                            f"marks.json[{key}][{idx}] id '{mid}' leader dot ({tx:.2f}, {ty:.2f}) "
                            f"lands on blank white space — re-read grid after prep or drag in press.py edit"
                        )
            # Hard lock 3: pairwise badge collision check
            for i in range(len(badge_coords)):
                id_i, xi, yi = badge_coords[i]
                for j in range(i + 1, len(badge_coords)):
                    id_j, xj, yj = badge_coords[j]
                    dist = math.hypot(xi - xj, yi - yj)
                    if dist < 0.055:
                        failures.append(
                            f"marks.json[{key}] badges '{id_i}' ({xi:.2f},{yi:.2f}) and "
                            f"'{id_j}' ({xj:.2f},{yj:.2f}) collide (dist={dist:.3f} < 0.055) — spread them apart"
                        )

    inline_mark_ids = set(re.findall(r'\(\s*id:\s*"([A-Za-z0-9]+)"\s*,\s*x:', typ_text))
    json_mark_ids = {
        str(mk["id"])
        for items in marks_data.values()
        if isinstance(items, list)
        for mk in items
        if isinstance(mk, dict) and "id" in mk
    }
    all_marked_ids = inline_mark_ids | json_mark_ids

    usage_ids: set[str] = set()
    for u in usage_strs:
        for tok in re.findall(r'\b([A-Z]|[0-9]+)\b', u):
            if tok in bom_ids:
                usage_ids.add(tok)

    if bom_ids:
        unreferenced = sorted(bom_ids - (usage_ids | all_marked_ids))
        if unreferenced:
            warnings.append(f"BOM IDs never referenced in any step usage/marks: {unreferenced}")
        unmarked_usage = sorted(usage_ids - all_marked_ids)
        if unmarked_usage:
            warnings.append(f"IDs listed in step usage but missing vector callout badge: {unmarked_usage}")

    seen_high: set[str] = set()
    for bid, qty in high_qty_pairs:
        if qty >= 6 and bid not in seen_high:
            seen_high.add(bid)
            warnings.append(f"High-count item '{bid}' (qty={qty}): visually verify exact drawn count in zoomed crops")

    return failures, warnings


def _inspect_pdf(pdf_path: Path, min_font_pt: float, expect_pages: int | None) -> dict:
    doc = pdfium.PdfDocument(str(pdf_path))
    sizes_mm = []
    for i in range(len(doc)):
        w_pt, h_pt = doc[i].get_size()
        sizes_mm.append([round(w_pt * 25.4 / 72.0, 1), round(h_pt * 25.4 / 72.0, 1)])

    fonts: set[str] = set()
    min_seen = 999.0
    for page_layout in extract_pages(str(pdf_path)):
        for el in page_layout:
            if isinstance(el, LTTextContainer):
                for line in el:
                    for ch in line:
                        if isinstance(ch, LTChar) and ch.get_text().strip():
                            fname = ch.fontname.split("+")[-1]
                            fonts.add(fname)
                            if ch.size < min_seen:
                                min_seen = ch.size

    min_seen = round(min_seen, 1) if min_seen < 999.0 else 0.0
    bundled_inter_ok = any("Inter" in f for f in fonts)
    min_font_ok = min_seen >= (min_font_pt - 0.05)

    failures = []
    if not bundled_inter_ok:
        failures.append(f"Bundled Inter font not embedded (found: {sorted(fonts)})")
    if not min_font_ok:
        failures.append(f"min_font_pt={min_seen} < {min_font_pt}")
    if expect_pages is not None and len(doc) != expect_pages:
        failures.append(f"page_count={len(doc)} != expected {expect_pages}")

    return {
        "pages": len(doc),
        "sizes_mm": sizes_mm,
        "min_font_pt": min_seen,
        "fonts": sorted(fonts),
        "bundled_inter_ok": bundled_inter_ok,
        "min_font_ok": min_font_ok,
        "failures": failures,
    }


def cmd_build(args: argparse.Namespace) -> int:
    work_dir, typ_file = _resolve_work_and_typ(args.typ_file)
    if not typ_file.exists():
        print(f"FAIL: manual.typ not found at {typ_file}", file=sys.stderr)
        return 2

    out_dir = _default_out_dir(work_dir, args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    qa_dir = work_dir / "qa"
    qa_dir.mkdir(parents=True, exist_ok=True)

    # 1. Validate marks.json + content.json + BOM/step coverage + hard locks (white bg, ink hit, collision, compare-sheet)
    pre_fails, warnings = _validate_marks_and_coverage(
        work_dir,
        typ_file,
        check_ink=not getattr(args, "skip_ink_check", False),
        draft=getattr(args, "draft", False),
    )
    if pre_fails:
        for e in pre_fails:
            print(f"FAIL: {e}", file=sys.stderr)
        return 2

    # 2. Sync latest _lib/{tokens,layout,primitives}.typ into work_dir/_lib
    dst_lib = work_dir / "_lib"
    dst_lib.mkdir(parents=True, exist_ok=True)
    for f in LIB_DIR.glob("*.typ"):
        shutil.copy2(f, dst_lib / f.name)

    # 3. Compile with bundled Inter fonts -> deliverable PDF directly in out_dir
    pdf_name = args.pdf_name
    if not pdf_name:
        content_path = work_dir / "content.json"
        if content_path.exists():
            try:
                cdata = json.loads(content_path.read_text(encoding="utf-8"))
                pdf_name = cdata.get("pdf_name") or None
            except Exception:
                pass
    if not pdf_name:
        pdf_name = f"{typ_file.stem}.pdf"
    pdf_path = out_dir / pdf_name

    cmd = [
        "typst",
        "compile",
        "--root",
        str(work_dir),
        "--font-path",
        str(FONTS_DIR),
        str(typ_file),
        str(pdf_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stderr or res.stdout, file=sys.stderr)
        return res.returncode

    # 4. Render PNG previews in out_dir; keep 100% zoomed audit crops hidden in work_dir/qa/crops
    doc = pdfium.PdfDocument(str(pdf_path))
    scale = args.dpi / 72.0
    previews: list[str] = []
    crop_files: list[str] = []
    for i in range(len(doc)):
        pil_img = doc[i].render(scale=scale).to_pil()
        pname = "preview.png" if len(doc) == 1 else f"preview-p{i + 1}.png"
        p_out = out_dir / pname
        pil_img.save(p_out, "PNG")
        previews.append(pname)
        if args.crops:
            crop_files.extend(_slice_crops(p_out, qa_dir / "crops"))

    # 5. Inspect universal physical print invariants; save report in work_dir/qa/build-report.json
    info = _inspect_pdf(pdf_path, args.min_font, args.expect_pages)
    all_failures = pre_fails + info["failures"]
    status = "PASS" if not all_failures else "FAIL"
    report = {
        "pdf": pdf_name,
        "out_dir": str(out_dir),
        "previews": previews,
        "crops_dir": str(qa_dir / "crops") if crop_files else None,
        "crops": crop_files,
        **info,
        "failures": all_failures,
        "warnings": warnings,
        "status": status,
    }
    report_path = qa_dir / "build-report.json"
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        f"BUILT {pdf_path} | pages={info['pages']} | min_font={info['min_font_pt']}pt "
        f"| inter={info['bundled_inter_ok']} | warnings={len(warnings)} | status={status}"
    )
    for w in warnings:
        print(f"  WARN: {w}")
    return 0 if status == "PASS" else 1


# ---------------------------------------------------------------------------
# 6. EDIT: Zero-Dependency Local Browser Last-10% Visual & Text Editor
# ---------------------------------------------------------------------------
EDITOR_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>说明书最后 10% 微调台</title>
<style>
  * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Inter", "PingFang SC", sans-serif; }
  body { margin: 0; background: #f4f4f2; color: #111; display: flex; flex-direction: column; height: 100vh; }
  header { background: #111; color: #fff; padding: 10px 16px; display: flex; align-items: center; gap: 10px; }
  header h1 { font-size: 14px; margin: 0; letter-spacing: 0.02em; }
  header .spacer { flex: 1; }
  button { background: #fff; color: #111; border: 1px solid #ccc; border-radius: 6px; padding: 6px 12px; font-size: 12px; font-weight: 600; cursor: pointer; }
  button.primary { background: #16a34a; color: #fff; border-color: #16a34a; }
  button:hover { opacity: 0.9; }
  main { flex: 1; display: grid; grid-template-columns: 185px 1fr 340px; overflow: hidden; }
  aside.steps { background: #fff; border-right: 1px solid #ddd; overflow-y: auto; padding: 10px; }
  .step-btn { display: block; width: 100%; text-align: left; padding: 8px 10px; margin-bottom: 6px; border: 1px solid #e2e2e2; border-radius: 6px; background: #fafafa; cursor: pointer; font-size: 12px; }
  .step-btn.active { background: #111; color: #fff; border-color: #111; }
  .stage-wrap { display: flex; align-items: center; justify-content: center; padding: 20px; overflow: auto; }
  .stage { position: relative; background: #fff; box-shadow: 0 4px 20px rgba(0,0,0,0.08); user-select: none; }
  .stage img { display: block; max-height: 76vh; max-width: 100%; pointer-events: none; }
  .stage svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
  aside.panel { background: #fff; border-left: 1px solid #ddd; display: flex; flex-direction: column; overflow: hidden; font-size: 12px; }
  .tabs { display: flex; border-bottom: 1px solid #ddd; background: #f8f8f7; }
  .tab { flex: 1; text-align: center; padding: 9px 6px; font-size: 12px; font-weight: 600; cursor: pointer; border-bottom: 2px solid transparent; color: #555; }
  .tab.active { color: #111; border-bottom-color: #111; background: #fff; }
  .tab-body { flex: 1; overflow-y: auto; padding: 12px; }
  .mark-row { display: grid; grid-template-columns: 44px 1fr 28px; gap: 6px; align-items: center; padding: 5px 0; border-bottom: 1px solid #eee; }
  input, textarea { width: 100%; padding: 5px 7px; border: 1px solid #ccc; border-radius: 4px; font-size: 12px; font-family: inherit; }
  textarea { resize: vertical; min-height: 54px; }
  .field { margin-bottom: 9px; }
  .field label { display: block; font-size: 11px; font-weight: 600; color: #555; margin-bottom: 3px; }
  .bom-row { display: grid; grid-template-columns: 36px 1fr 48px; gap: 5px; margin-bottom: 5px; align-items: center; }
  .sec-title { font-size: 11px; font-weight: 700; color: #111; text-transform: uppercase; margin: 12px 0 6px; padding-bottom: 3px; border-bottom: 1px solid #eee; }
  .status { font-size: 12px; color: #bbf7d0; max-width: 420px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .hint { color: #666; font-size: 11px; line-height: 1.5; margin-bottom: 10px; background: #f8f8f6; padding: 8px; border-radius: 6px; }
  .drop-zone { border: 2px dashed #bbb; border-radius: 8px; padding: 20px 12px; text-align: center; color: #555; cursor: pointer; margin-bottom: 12px; background: #fafafa; }
  .drop-zone.drag { border-color: #111; background: #eef2ff; }
</style>
</head>
<body>
<header>
  <h1>说明书最后 10% 微调台</h1>
  <span id="status" class="status">就绪</span>
  <span class="spacer"></span>
  <button onclick="undo()">撤销</button>
  <button onclick="addMark()">+ 新增标号</button>
  <button class="primary" onclick="saveAndBuild()">保存并重新生成 PDF</button>
</header>
<main>
  <aside class="steps" id="stepList"></aside>
  <div class="stage-wrap">
    <div class="stage" id="stage">
      <img id="stepImg" src="" />
      <svg id="overlay"></svg>
    </div>
  </div>
  <aside class="panel">
    <div class="tabs">
      <div class="tab active" data-tab="marks" onclick="switchTab('marks')">标号拖拽</div>
      <div class="tab" data-tab="text" onclick="switchTab('text')">文字与数量</div>
      <div class="tab" data-tab="image" onclick="switchTab('image')">单步换图</div>
    </div>
    <div class="tab-body" id="tabBody"></div>
  </aside>
</main>
<script>
let state = { steps: [], marks: {}, content: null, has_content: false, cur: null, tab: 'marks', history: [] };

async function init() {
  const res = await fetch('/api/state');
  const data = await res.json();
  state.steps = data.steps;
  state.marks = data.marks || {};
  state.content = data.content || null;
  state.has_content = !!data.has_content;
  state.cur = state.steps[0] || null;
  renderSteps();
  if (state.cur) selectStep(state.cur);
  else renderTab();
}

function pushHistory() {
  state.history.push(JSON.stringify({ marks: state.marks, content: state.content }));
  if (state.history.length > 40) state.history.shift();
}

function undo() {
  if (!state.history.length) return;
  const prev = JSON.parse(state.history.pop());
  state.marks = prev.marks;
  state.content = prev.content;
  renderOverlay();
  renderTab();
}

function switchTab(t) {
  state.tab = t;
  document.querySelectorAll('.tab').forEach(el => el.classList.toggle('active', el.dataset.tab === t));
  renderTab();
}

function renderSteps() {
  const el = document.getElementById('stepList');
  el.innerHTML = '';
  state.steps.forEach(s => {
    const b = document.createElement('button');
    b.className = 'step-btn' + (s === state.cur ? ' active' : '');
    const cnt = (state.marks[s] || []).length;
    b.textContent = `${s}  (${cnt} 个标号)`;
    b.onclick = () => selectStep(s);
    el.appendChild(b);
  });
}

function selectStep(key) {
  state.cur = key;
  renderSteps();
  const img = document.getElementById('stepImg');
  img.onload = () => { renderOverlay(); renderTab(); };
  img.src = `/assets/${key}.png?t=${Date.now()}`;
}

function curList() {
  if (!state.cur) return [];
  if (!state.marks[state.cur]) state.marks[state.cur] = [];
  return state.marks[state.cur];
}

function addMark() {
  if (!state.cur) return;
  pushHistory();
  curList().push({ id: 'A', x: 0.15, y: 0.15, to: [0.30, 0.30] });
  switchTab('marks');
  renderOverlay(); renderSteps();
}

function delMark(idx) {
  pushHistory();
  curList().splice(idx, 1);
  renderOverlay(); renderTab(); renderSteps();
}

function renderTab() {
  const el = document.getElementById('tabBody');
  el.innerHTML = '';
  if (state.tab === 'marks') renderMarksTab(el);
  else if (state.tab === 'text') renderTextTab(el);
  else renderImageTab(el);
}

function renderMarksTab(el) {
  el.innerHTML = `<div class="hint">拖动<b>白色圆圈</b>移动标号位置，拖动<b>红色圆点</b>调整引线指向。改完点右上角“保存并重新生成 PDF”。</div>`;
  curList().forEach((mk, i) => {
    const row = document.createElement('div');
    row.className = 'mark-row';
    const inp = document.createElement('input');
    inp.value = mk.id || mk.caption || '';
    inp.onchange = () => { pushHistory(); mk.id = inp.value.trim(); renderOverlay(); };
    const coords = document.createElement('span');
    const toStr = mk.to ? ` → (${mk.to[0].toFixed(2)},${mk.to[1].toFixed(2)})` : '';
    coords.textContent = `(${mk.x.toFixed(2)},${mk.y.toFixed(2)})${toStr}`;
    const del = document.createElement('button');
    del.textContent = '×';
    del.onclick = () => delMark(i);
    row.append(inp, coords, del);
    el.appendChild(row);
  });
}

function renderTextTab(el) {
  if (!state.has_content || !state.content) {
    el.innerHTML = `<div class="hint">这份旧版说明书未使用 <code>content.json</code> 分离文字数据。你仍可拖拽标号或替换步骤图；新建的说明书将自动支持在此直接修改标题、零件数量和步骤文案。</div>`;
    return;
  }
  const c = state.content;
  const addField = (label, val, onChange, multiline=false) => {
    const d = document.createElement('div');
    d.className = 'field';
    d.innerHTML = `<label>${label}</label>`;
    const inp = document.createElement(multiline ? 'textarea' : 'input');
    inp.value = val || '';
    inp.onchange = () => { pushHistory(); onChange(inp.value); };
    d.appendChild(inp);
    el.appendChild(d);
  };

  el.insertAdjacentHTML('beforeend', `<div class="sec-title">页眉与页脚</div>`);
  addField('产品标题', c.title, v => c.title = v);
  addField('副标题 / 型号', c.subtitle, v => c.subtitle = v);
  addField('页脚说明', c.footer, v => c.footer = v);

  if (Array.isArray(c.parts) && c.parts.length) {
    el.insertAdjacentHTML('beforeend', `<div class="sec-title">主件清单 (编号 / 名称 / 数量)</div>`);
    c.parts.forEach(p => {
      const row = document.createElement('div');
      row.className = 'bom-row';
      const idI = document.createElement('input'); idI.value = p.id || ''; idI.onchange = () => { pushHistory(); p.id = idI.value.trim(); };
      const nmI = document.createElement('input'); nmI.value = p.name || ''; nmI.onchange = () => { pushHistory(); p.name = nmI.value; };
      const qtI = document.createElement('input'); qtI.type = 'number'; qtI.value = p.qty ?? 1; qtI.onchange = () => { pushHistory(); p.qty = Number(qtI.value); };
      row.append(idI, nmI, qtI);
      el.appendChild(row);
    });
  }

  if (Array.isArray(c.hardware) && c.hardware.length) {
    el.insertAdjacentHTML('beforeend', `<div class="sec-title">五金清单 (编号 / 名称 / 数量)</div>`);
    c.hardware.forEach(h => {
      const row = document.createElement('div');
      row.className = 'bom-row';
      const idI = document.createElement('input'); idI.value = h.id || ''; idI.onchange = () => { pushHistory(); h.id = idI.value.trim(); };
      const nmI = document.createElement('input'); nmI.value = h.name || ''; nmI.onchange = () => { pushHistory(); h.name = nmI.value; };
      const qtI = document.createElement('input'); qtI.type = 'number'; qtI.value = h.qty ?? 1; qtI.onchange = () => { pushHistory(); h.qty = Number(qtI.value); };
      row.append(idI, nmI, qtI);
      el.appendChild(row);
    });
  }

  if (Array.isArray(c.steps) && c.steps.length) {
    const idx = Math.max(0, state.steps.indexOf(state.cur));
    const st = c.steps[idx];
    if (st) {
      el.insertAdjacentHTML('beforeend', `<div class="sec-title">当前步骤文案 (${state.cur})</div>`);
      addField('步骤标题', st.title, v => st.title = v);
      addField('本步用件 (usage)', st.usage, v => st.usage = v);
      addField('操作说明 (每行一条)', Array.isArray(st.bullets) ? st.bullets.join('\n') : (st.body || ''), v => {
        if (Array.isArray(st.bullets)) st.bullets = v.split('\n').map(s => s.trim()).filter(Boolean);
        else st.body = v;
      }, true);
      if ('tip' in st || 'warn' in st) {
        addField('提示 / 警示', st.tip || st.warn || '', v => { if ('warn' in st) st.warn = v; else st.tip = v; });
      }
    }
  }
}

function renderImageTab(el) {
  if (!state.cur) return;
  el.innerHTML = `
    <div class="hint">只需要换 <b>${state.cur}.png</b> 这一张图时，直接把新图拖进下面虚线框（自动洗白底 + 裁边），点“保存并重新生成 PDF”即可，其余步骤和文字全部保留。</div>
    <div class="drop-zone" id="dropZone">点击选择或拖入新图片替换 <b>${state.cur}.png</b><input type="file" id="fileInput" accept="image/*" style="display:none" /></div>
    <div class="field">
      <label>如需让 AI 只重画这一步，可复制这句话发给 AI：</label>
      <textarea readonly>只重画 ${state.cur}.png 这一张图，保持其余步骤和版式完全不变，具体修改要求：</textarea>
    </div>`;
  const dz = el.querySelector('#dropZone');
  const fi = el.querySelector('#fileInput');
  dz.onclick = () => fi.click();
  dz.ondragover = (e) => { e.preventDefault(); dz.classList.add('drag'); };
  dz.ondragleave = () => dz.classList.remove('drag');
  dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove('drag'); if (e.dataTransfer.files[0]) uploadStepImg(e.dataTransfer.files[0]); };
  fi.onchange = () => { if (fi.files[0]) uploadStepImg(fi.files[0]); };
}

async function uploadStepImg(file) {
  const st = document.getElementById('status');
  st.textContent = `正在清洗并替换 ${state.cur}.png ...`;
  const res = await fetch(`/api/upload-image?step=${encodeURIComponent(state.cur)}`, {
    method: 'POST',
    body: file,
  });
  const out = await res.json();
  if (out.ok) {
    st.textContent = `已替换 ${state.cur}.png (${out.width}x${out.height})，请点右上角重新生成 PDF`;
    selectStep(state.cur);
  } else {
    st.textContent = `替换失败: ${out.message}`;
  }
}

function renderOverlay() {
  const svg = document.getElementById('overlay');
  const img = document.getElementById('stepImg');
  const w = img.clientWidth, h = img.clientHeight;
  if (!w || !h) return;
  svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
  svg.innerHTML = '';
  const ns = 'http://www.w3.org/2000/svg';

  curList().forEach((mk) => {
    const x = mk.x * w, y = mk.y * h;
    if (mk.to) {
      const tx = mk.to[0] * w, ty = mk.to[1] * h;
      const line = document.createElementNS(ns, 'line');
      line.setAttribute('x1', x); line.setAttribute('y1', y);
      line.setAttribute('x2', tx); line.setAttribute('y2', ty);
      line.setAttribute('stroke', '#111'); line.setAttribute('stroke-width', '1.6');
      svg.appendChild(line);

      const dot = document.createElementNS(ns, 'circle');
      dot.setAttribute('cx', tx); dot.setAttribute('cy', ty); dot.setAttribute('r', '5');
      dot.setAttribute('fill', '#e11d48'); dot.setAttribute('stroke', '#fff'); dot.setAttribute('stroke-width', '1.5');
      dot.style.cursor = 'grab';
      makeDrag(dot, (nx, ny) => { mk.to = [nx, ny]; });
      svg.appendChild(dot);
    }

    const g = document.createElementNS(ns, 'g');
    g.style.cursor = 'grab';
    const c = document.createElementNS(ns, 'circle');
    c.setAttribute('cx', x); c.setAttribute('cy', y); c.setAttribute('r', '12');
    c.setAttribute('fill', '#fff'); c.setAttribute('stroke', '#111'); c.setAttribute('stroke-width', '2');
    const t = document.createElementNS(ns, 'text');
    t.setAttribute('x', x); t.setAttribute('y', y + 4);
    t.setAttribute('text-anchor', 'middle'); t.setAttribute('font-size', '11'); t.setAttribute('font-weight', '700');
    t.textContent = mk.id || mk.caption || '?';
    g.append(c, t);
    makeDrag(g, (nx, ny) => { mk.x = nx; mk.y = ny; });
    svg.appendChild(g);
  });
}

function makeDrag(el, onMove) {
  el.onmousedown = (e) => {
    e.preventDefault();
    pushHistory();
    const img = document.getElementById('stepImg');
    const rect = img.getBoundingClientRect();
    const move = (ev) => {
      const nx = Math.max(0.01, Math.min(0.99, (ev.clientX - rect.left) / rect.width));
      const ny = Math.max(0.01, Math.min(0.99, (ev.clientY - rect.top) / rect.height));
      onMove(Number(nx.toFixed(3)), Number(ny.toFixed(3)));
      renderOverlay();
      if (state.tab === 'marks') renderTab();
    };
    const up = () => { window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up); };
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
  };
}

async function saveAndBuild() {
  const st = document.getElementById('status');
  st.textContent = '正在保存并重新生成 PDF ...';
  const res = await fetch('/api/save', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ marks: state.marks, content: state.has_content ? state.content : null }),
  });
  const out = await res.json();
  st.textContent = out.ok ? `完成: ${out.message}` : `出错: ${out.message}`;
}

window.addEventListener('resize', renderOverlay);
init();
</script>
</body>
</html>
"""


def cmd_edit(args: argparse.Namespace) -> int:
    work_dir, typ_file = _resolve_work_and_typ(args.work_dir)
    assets_dir = work_dir / "assets"
    marks_path = assets_dir / "marks.json"
    content_path = work_dir / "content.json"
    out_dir = _default_out_dir(work_dir, args.out)

    if not marks_path.exists():
        assets_dir.mkdir(parents=True, exist_ok=True)
        marks_path.write_text("{}\n", encoding="utf-8")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *a):
            pass

        def _send_json(self, obj: dict, code: int = 200):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/":
                body = EDITOR_HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(body)
                return
            if parsed.path == "/api/state":
                steps = sorted(p.stem for p in assets_dir.glob("step-*.png"))
                marks = json.loads(marks_path.read_text(encoding="utf-8"))
                content = None
                if content_path.exists():
                    content = json.loads(content_path.read_text(encoding="utf-8"))
                self._send_json({
                    "steps": steps,
                    "marks": marks,
                    "content": content,
                    "has_content": content is not None,
                    "out_dir": str(out_dir),
                })
                return
            if parsed.path.startswith("/assets/"):
                rel = parsed.path[len("/assets/") :]
                f = (assets_dir / rel).resolve()
                if f.parent == assets_dir and f.exists():
                    mime, _ = mimetypes.guess_type(str(f))
                    self.send_response(200)
                    self.send_header("Content-Type", mime or "application/octet-stream")
                    self.end_headers()
                    self.wfile.write(f.read_bytes())
                    return
            self.send_error(404)

        def do_POST(self):
            parsed = urlparse(self.path)
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)

            if parsed.path == "/api/upload-image":
                qs = parse_qs(parsed.query)
                step = (qs.get("step") or [""])[0]
                if not re.fullmatch(r"[A-Za-z0-9_-]+", step):
                    self._send_json({"ok": False, "message": "Invalid step name"}, 400)
                    return
                try:
                    im = Image.open(io.BytesIO(raw))
                    cleaned = _clean_lineart_image(im)
                    dst = assets_dir / f"{step}.png"
                    cleaned.save(dst, "PNG", optimize=True)
                    self._send_json({"ok": True, "width": cleaned.width, "height": cleaned.height})
                except Exception as exc:
                    self._send_json({"ok": False, "message": str(exc)}, 400)
                return

            if parsed.path == "/api/save":
                payload = json.loads(raw.decode("utf-8"))
                marks_path.write_text(
                    json.dumps(payload.get("marks", {}), indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
                if payload.get("content") is not None:
                    content_path.write_text(
                        json.dumps(payload["content"], indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8",
                    )
                if typ_file.exists():
                    build_cmd = [
                        sys.executable,
                        str(Path(__file__).resolve()),
                        "build",
                        str(typ_file),
                        "--out",
                        str(out_dir),
                    ]
                    if args.pdf_name:
                        build_cmd.extend(["--pdf-name", args.pdf_name])
                    qa_dir = work_dir / "qa"
                    if not (qa_dir.is_dir() and any(qa_dir.glob("compare*.png"))):
                        build_cmd.append("--draft")
                    r = subprocess.run(build_cmd, capture_output=True, text=True)
                    msg = (r.stdout or r.stderr).strip().splitlines()[-1] if (r.stdout or r.stderr) else "done"
                    self._send_json({"ok": r.returncode == 0, "message": msg})
                else:
                    self._send_json({"ok": True, "message": "已保存数据（未找到 manual.typ）"})
                return

            self.send_error(404)

    url = f"http://127.0.0.1:{args.port}/"
    print(f"ManualDesign 微调台已启动: {url} (按 Ctrl+C 退出)")
    if not args.no_open:
        webbrowser.open(url)
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nEditor stopped.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="ManualDesign pre-press & visual-QA CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_plan = sub.add_parser("plan", help="First-principles area-conservation pagination calculator")
    p_plan.add_argument("--parts", type=int, required=True)
    p_plan.add_argument("--hw", type=int, required=True)
    p_plan.add_argument("--steps", type=int, required=True)
    p_plan.add_argument("--complex", action="store_true", help="High-density cabinet/multi-tier product")
    p_plan.add_argument("--booklet", action="store_true", help="Force A5 saddle-stitch booklet calculation")
    p_plan.set_defaults(func=cmd_plan)

    p_prep = sub.add_parser("prep", help="Clean line-art to pure white + tight crop")
    p_prep.add_argument("input")
    p_prep.add_argument("output")
    p_prep.add_argument("--trim-watermark", type=float, default=0.0)
    p_prep.add_argument("--white-cutoff", type=int, default=232)
    p_prep.add_argument("--black-cutoff", type=int, default=65)
    p_prep.add_argument("--pad", type=int, default=12)
    p_prep.add_argument("--max-px", type=int, default=1600)
    p_prep.set_defaults(func=cmd_prep)

    p_grid = sub.add_parser("grid", help="Overlay 0.1-0.9 coordinate grid on step images")
    p_grid.add_argument("inputs", nargs="+")
    p_grid.add_argument("--out", required=True)
    p_grid.set_defaults(func=cmd_grid)

    p_crops = sub.add_parser("crops", help="Slice rendered preview PNGs into 100%% zoomed bands")
    p_crops.add_argument("inputs", nargs="+")
    p_crops.add_argument("--out", required=True)
    p_crops.set_defaults(func=cmd_crops)

    p_cmp = sub.add_parser("compare", help="Build side-by-side Factory Ref vs AI Line-Art comparison sheet")
    p_cmp.add_argument("--pair", action="append", default=[], help="Format: 'Label|orig_img|ai_img' (repeatable)")
    p_cmp.add_argument("--orig-dir", default=None, help="Optional folder of orig step-*.png/jpg")
    p_cmp.add_argument("--ai-dir", default=None, help="Optional folder of AI step-*.png")
    p_cmp.add_argument("--out", required=True, help="Output PNG path (e.g. .manual-work/qa/compare-sheet.png)")
    p_cmp.set_defaults(func=cmd_compare)

    p_build = sub.add_parser("build", help="Audit, compile Typst manual, and render PNG previews")
    p_build.add_argument("typ_file", help="Path to manual.typ, .manual-work/, or product folder")
    p_build.add_argument("--out", default=None, help="Deliverable folder (defaults to product root when using .manual-work)")
    p_build.add_argument("--pdf-name", default=None)
    p_build.add_argument("--dpi", type=int, default=180)
    p_build.add_argument("--min-font", type=float, default=7.5)
    p_build.add_argument("--expect-pages", type=int, default=None)
    p_build.add_argument("--crops", action="store_true", help="Also emit 100%% zoomed crops into .manual-work/qa/crops")
    p_build.add_argument("--draft", action="store_true", help="Draft preview mode: warn instead of fail when compare-sheet.png is missing")
    p_build.add_argument("--skip-ink-check", action="store_true", help="Bypass leader-dot blank-space check for drafts")
    p_build.set_defaults(func=cmd_build)

    p_edit = sub.add_parser("edit", help="Launch local browser visual & text editor")
    p_edit.add_argument("work_dir", help="Product folder or .manual-work folder")
    p_edit.add_argument("--out", default=None)
    p_edit.add_argument("--pdf-name", default=None)
    p_edit.add_argument("--port", type=int, default=8765)
    p_edit.add_argument("--no-open", action="store_true")
    p_edit.set_defaults(func=cmd_edit)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
