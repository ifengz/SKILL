#!/usr/bin/env python3
"""Minimal deterministic pre-press & visual-QA CLI for ManualDesign.

Subcommands:
  1. plan   — Area-conservation pagination calculator (A4 Single / A4 Duplex / A5 Booklet).
  2. prep   — Clean line-art to pure #FFFFFF background + crisp #111111 ink + tight crop.
  3. grid   — Overlay 0.1–0.9 coordinate grid on step images (for exact marks.json readout).
  4. build  — Validate marks & BOM coverage (FAIL/WARN), sync _lib/, compile Typst,
              render PNG previews + optional 100% zoomed audit crops.
  5. crops  — Slice rendered preview PNGs into 100% zoomed bands for adversarial review.
  6. edit   — Zero-dependency local browser drag-and-drop editor for marks.json + 1-click rebuild.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import re
import shutil
import subprocess
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image, ImageDraw, ImageOps
import pypdfium2 as pdfium
from pdfminer.high_level import extract_pages
from pdfminer.layout import LTChar, LTTextContainer

SKILL_DIR = Path(__file__).resolve().parent.parent
LIB_DIR = SKILL_DIR / "assets" / "lib"
FONTS_DIR = SKILL_DIR / "assets" / "fonts"
VALID_MARK_KEYS = {"id", "caption", "x", "y", "to"}


# ---------------------------------------------------------------------------
# 1. PLAN: First-Principles Area-Conservation Pagination Calculator
# ---------------------------------------------------------------------------
def cmd_plan(args: argparse.Namespace) -> int:
    parts = args.parts
    hw = args.hw
    steps = args.steps
    is_complex = args.complex

    # A4 printable vertical budget (297mm - 2*8.5mm margins = 280mm)
    a4_h = 280.0
    header_h = 31.0
    footer_h = 8.5
    section_bars_h = 12.0  # BOM bar + Steps bar + gaps

    part_cols = 7 if parts <= 7 else 6
    part_rows = (parts + part_cols - 1) // part_cols if parts > 0 else 0
    hw_cols = min(4, hw) if hw > 0 else 1  # Hard ceiling: <=4 cols so "Tool x1" never collides
    hw_rows = (hw + hw_cols - 1) // hw_cols if hw > 0 else 0

    bom_h = part_rows * 18.5 + hw_rows * 7.8 + 4.0
    rem_h_p1 = a4_h - header_h - bom_h - section_bars_h - footer_h

    step_rows_single = (steps + 1) // 2  # 2-column grid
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
        raw_pages = 2 + (steps + 1) // 2  # cover + BOM + 2 steps/page
        pages = max(4, ((raw_pages + 3) // 4) * 4)  # saddle-stitch multiple of 4
        layout_note = f"A5 Saddle-Stitch Booklet ({pages} pages, multiple of 4): 1-2 steps per page."

    result = {
        "inputs": {"parts": parts, "hw": hw, "steps": steps, "complex": is_complex},
        "bom_grid": {"part_cols": part_cols, "part_rows": part_rows, "hw_cols": hw_cols, "hw_rows": hw_rows, "bom_height_mm": round(bom_h, 1)},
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
def cmd_prep(args: argparse.Namespace) -> int:
    src = Path(args.input).resolve()
    dst = Path(args.output).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)

    im = Image.open(src).convert("RGBA")
    bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
    im = Image.alpha_composite(bg, im).convert("L")

    if args.trim_watermark > 0:
        w, h = im.size
        im = im.crop((0, 0, w, int(h * (1.0 - args.trim_watermark))))

    def lut(v: int) -> int:
        if v >= args.white_cutoff:
            return 255
        if v <= args.black_cutoff:
            return 17
        t = (v - args.black_cutoff) / max(1, args.white_cutoff - args.black_cutoff)
        return int(17 + t * (255 - 17))

    im = im.point(lut)
    inv = ImageOps.invert(im)
    bbox = inv.getbbox()
    if bbox:
        pad = args.pad
        x0 = max(0, bbox[0] - pad)
        y0 = max(0, bbox[1] - pad)
        x1 = min(im.width, bbox[2] + pad)
        y1 = min(im.height, bbox[3] + pad)
        im = im.crop((x0, y0, x1, y1))

    if args.max_px and max(im.size) > args.max_px:
        im.thumbnail((args.max_px, args.max_px), Image.Resampling.LANCZOS)

    im.convert("RGB").save(dst, "PNG", optimize=True)
    print(f"PREPPED {dst} ({im.width}x{im.height}px)")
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
# 5. BUILD: Conservative FAIL / WARN Coverage + Physics Auditor + Typst Build
# ---------------------------------------------------------------------------
def _validate_marks_and_coverage(work_dir: Path, typ_file: Path) -> tuple[list[str], list[str]]:
    failures: list[str] = []
    warnings: list[str] = []

    typ_text = typ_file.read_text(encoding="utf-8")
    # Extract BOM IDs declared in bom-grid parts/hardware
    bom_ids = set(re.findall(r'\(\s*id:\s*"([A-Za-z0-9]+)"\s*,\s*name:', typ_text))

    marks_path = work_dir / "assets" / "marks.json"
    marks_data: dict[str, list[dict]] = {}
    if marks_path.exists():
        marks_data = json.loads(marks_path.read_text(encoding="utf-8"))
        for key, items in marks_data.items():
            if not isinstance(items, list):
                failures.append(f"marks.json[{key}] must be a list")
                continue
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
                if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
                    failures.append(f"marks.json[{key}][{idx}] out of [0,1] range: ({x}, {y})")
                elif x < 0.04 or x > 0.96 or y < 0.04 or y > 0.96:
                    warnings.append(f"marks.json[{key}][{idx}] near edge ({x:.2f}, {y:.2f}) — check clipping")
                mid = str(mk.get("id", ""))
                if mid and bom_ids and mid not in bom_ids:
                    failures.append(f"marks.json[{key}][{idx}] id '{mid}' not found in BOM")

    # Collect inline marks from manual.typ as well
    inline_mark_ids = set(re.findall(r'\(\s*id:\s*"([A-Za-z0-9]+)"\s*,\s*x:', typ_text))
    json_mark_ids = {
        str(mk["id"])
        for items in marks_data.values()
        if isinstance(items, list)
        for mk in items
        if isinstance(mk, dict) and "id" in mk
    }
    all_marked_ids = inline_mark_ids | json_mark_ids

    # Check BOM coverage across usage + marks
    usage_strs = re.findall(r'usage:\s*"([^"]+)"', typ_text)
    usage_ids: set[str] = set()
    for u in usage_strs:
        # Tokens like "A ×2 · 1 ×4 · H"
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

    # Warn on high-qty items (>=6) where diffusion models often miscount
    for bid, qty in re.findall(r'\(\s*id:\s*"([A-Za-z0-9]+)"[^)]*qty:\s*([0-9]+)', typ_text):
        if int(qty) >= 6:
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
    typ_file = Path(args.typ_file).resolve()
    work_dir = typ_file.parent
    out_dir = Path(args.out).resolve() if args.out else (work_dir / "out")
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Validate marks.json + BOM/step coverage (FAIL vs WARN)
    pre_fails, warnings = _validate_marks_and_coverage(work_dir, typ_file)
    if pre_fails:
        for e in pre_fails:
            print(f"FAIL: {e}", file=sys.stderr)
        return 2

    # 2. Sync latest _lib/{tokens,layout,primitives}.typ
    dst_lib = work_dir / "_lib"
    dst_lib.mkdir(parents=True, exist_ok=True)
    for f in LIB_DIR.glob("*.typ"):
        shutil.copy2(f, dst_lib / f.name)

    # 3. Compile with bundled Inter fonts
    pdf_name = args.pdf_name or f"{typ_file.stem}.pdf"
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

    # 4. Render PNG previews + optional 100% zoomed crops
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
            crop_files.extend(_slice_crops(p_out, out_dir / "crops"))

    # 5. Inspect universal physical print invariants
    info = _inspect_pdf(pdf_path, args.min_font, args.expect_pages)
    all_failures = pre_fails + info["failures"]
    status = "PASS" if not all_failures else "FAIL"
    report = {
        "pdf": pdf_name,
        "previews": previews,
        "crops": crop_files,
        **info,
        "failures": all_failures,
        "warnings": warnings,
        "status": status,
    }
    (out_dir / "build-report.json").write_text(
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
# 6. EDIT: Zero-Dependency Local Browser Drag-and-Drop Marks Editor
# ---------------------------------------------------------------------------
EDITOR_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>ManualDesign · Marks Visual Editor</title>
<style>
  * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Inter", sans-serif; }
  body { margin: 0; background: #f4f4f2; color: #111; display: flex; flex-direction: column; height: 100vh; }
  header { background: #111; color: #fff; padding: 10px 16px; display: flex; align-items: center; gap: 12px; }
  header h1 { font-size: 14px; margin: 0; letter-spacing: 0.04em; }
  header .spacer { flex: 1; }
  button { background: #fff; color: #111; border: 1px solid #ccc; border-radius: 6px; padding: 6px 12px; font-size: 12px; font-weight: 600; cursor: pointer; }
  button.primary { background: #111; color: #fff; border-color: #fff; }
  button:hover { opacity: 0.88; }
  main { flex: 1; display: grid; grid-template-columns: 200px 1fr 290px; overflow: hidden; }
  aside.steps { background: #fff; border-right: 1px solid #ddd; overflow-y: auto; padding: 10px; }
  .step-btn { display: block; width: 100%; text-align: left; padding: 8px 10px; margin-bottom: 6px; border: 1px solid #e2e2e2; border-radius: 6px; background: #fafafa; cursor: pointer; font-size: 12px; }
  .step-btn.active { background: #111; color: #fff; border-color: #111; }
  .stage-wrap { display: flex; align-items: center; justify-content: center; padding: 20px; overflow: auto; }
  .stage { position: relative; background: #fff; box-shadow: 0 4px 20px rgba(0,0,0,0.08); user-select: none; }
  .stage img { display: block; max-height: 76vh; max-width: 100%; pointer-events: none; }
  .stage svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
  aside.panel { background: #fff; border-left: 1px solid #ddd; padding: 12px; overflow-y: auto; font-size: 12px; }
  .mark-row { display: grid; grid-template-columns: 44px 1fr 28px; gap: 6px; align-items: center; padding: 5px 0; border-bottom: 1px solid #eee; }
  .mark-row input { width: 100%; padding: 4px 6px; border: 1px solid #ccc; border-radius: 4px; font-size: 12px; }
  .status { font-size: 12px; color: #b5f5b5; max-width: 420px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .hint { color: #666; font-size: 11px; line-height: 1.5; margin-bottom: 10px; }
</style>
</head>
<body>
<header>
  <h1>MANUALDESIGN · LAST-10% MARKS EDITOR</h1>
  <span id="status" class="status">Ready</span>
  <span class="spacer"></span>
  <button onclick="undo()">Undo</button>
  <button onclick="addMark()">+ Add Badge</button>
  <button class="primary" onclick="saveAndBuild()">Save &amp; Rebuild PDF</button>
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
    <div class="hint">Drag any <b>badge circle</b> to move label (x, y). Drag the <b>black dot</b> to aim the leader line (to). Changes save directly to <code>assets/marks.json</code>.</div>
    <div id="markList"></div>
  </aside>
</main>
<script>
let state = { steps: [], marks: {}, cur: null, history: [] };

async function init() {
  const res = await fetch('/api/state');
  const data = await res.json();
  state.steps = data.steps;
  state.marks = data.marks;
  state.cur = state.steps[0] || null;
  renderSteps();
  selectStep(state.cur);
}

function pushHistory() {
  state.history.push(JSON.stringify(state.marks));
  if (state.history.length > 40) state.history.shift();
}
function undo() {
  if (!state.history.length) return;
  state.marks = JSON.parse(state.history.pop());
  renderOverlay();
  renderPanel();
}

function renderSteps() {
  const el = document.getElementById('stepList');
  el.innerHTML = '';
  state.steps.forEach(s => {
    const b = document.createElement('button');
    b.className = 'step-btn' + (s === state.cur ? ' active' : '');
    const cnt = (state.marks[s] || []).length;
    b.textContent = `${s}  (${cnt} marks)`;
    b.onclick = () => selectStep(s);
    el.appendChild(b);
  });
}

function selectStep(key) {
  state.cur = key;
  renderSteps();
  const img = document.getElementById('stepImg');
  img.onload = () => { renderOverlay(); renderPanel(); };
  img.src = `/assets/${key}.png?t=${Date.now()}`;
}

function curList() {
  if (!state.marks[state.cur]) state.marks[state.cur] = [];
  return state.marks[state.cur];
}

function addMark() {
  pushHistory();
  curList().push({ id: 'A', x: 0.15, y: 0.15, to: [0.30, 0.30] });
  renderOverlay(); renderPanel(); renderSteps();
}

function delMark(idx) {
  pushHistory();
  curList().splice(idx, 1);
  renderOverlay(); renderPanel(); renderSteps();
}

function renderPanel() {
  const el = document.getElementById('markList');
  el.innerHTML = '';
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

function renderOverlay() {
  const svg = document.getElementById('overlay');
  const img = document.getElementById('stepImg');
  const w = img.clientWidth, h = img.clientHeight;
  svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
  svg.innerHTML = '';
  const ns = 'http://www.w3.org/2000/svg';

  curList().forEach((mk, idx) => {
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
      renderOverlay(); renderPanel();
    };
    const up = () => { window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up); };
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
  };
}

async function saveAndBuild() {
  const st = document.getElementById('status');
  st.textContent = 'Saving marks.json & compiling Typst...';
  const res = await fetch('/api/save', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ marks: state.marks }),
  });
  const out = await res.json();
  st.textContent = out.ok ? `OK: ${out.message}` : `ERR: ${out.message}`;
}

window.addEventListener('resize', renderOverlay);
init();
</script>
</body>
</html>
"""


def cmd_edit(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir).resolve()
    assets_dir = work_dir / "assets"
    marks_path = assets_dir / "marks.json"
    typ_file = work_dir / "manual.typ"
    out_dir = Path(args.out).resolve() if args.out else (work_dir / "out")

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
                self._send_json({"steps": steps, "marks": marks})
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
            if urlparse(self.path).path == "/api/save":
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                marks_path.write_text(
                    json.dumps(payload.get("marks", {}), indent=2, ensure_ascii=False) + "\n",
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
                    r = subprocess.run(build_cmd, capture_output=True, text=True)
                    msg = (r.stdout or r.stderr).strip().splitlines()[-1] if (r.stdout or r.stderr) else "done"
                    self._send_json({"ok": r.returncode == 0, "message": msg})
                else:
                    self._send_json({"ok": True, "message": "Saved marks.json (no manual.typ found)"})
                return
            self.send_error(404)

    url = f"http://127.0.0.1:{args.port}/"
    print(f"ManualDesign Marks Editor running at {url} (Ctrl+C to stop)")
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

    p_crops = sub.add_parser("crops", help="Slice rendered preview PNGs into 100% zoomed bands")
    p_crops.add_argument("inputs", nargs="+")
    p_crops.add_argument("--out", required=True)
    p_crops.set_defaults(func=cmd_crops)

    p_build = sub.add_parser("build", help="Audit, compile Typst manual, and render PNG previews")
    p_build.add_argument("typ_file")
    p_build.add_argument("--out", default=None)
    p_build.add_argument("--pdf-name", default=None)
    p_build.add_argument("--dpi", type=int, default=180)
    p_build.add_argument("--min-font", type=float, default=7.5)
    p_build.add_argument("--expect-pages", type=int, default=None)
    p_build.add_argument("--crops", action="store_true", help="Also emit 100% zoomed crops for Stage 5 review")
    p_build.set_defaults(func=cmd_build)

    p_edit = sub.add_parser("edit", help="Launch local browser drag-and-drop marks editor")
    p_edit.add_argument("work_dir")
    p_edit.add_argument("--out", default=None)
    p_edit.add_argument("--port", type=int, default=8765)
    p_edit.add_argument("--no-open", action="store_true")
    p_edit.set_defaults(func=cmd_edit)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
