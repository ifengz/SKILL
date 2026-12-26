#!/usr/bin/env python3
"""Canonical PDF & output verifier for ManualDesign (bundled in manual-design Skill).

Checks:
  1. PDF page count & dimensions (A4 portrait 595.28 x 841.89 pt, +/- 2.5 pt tolerance)
  2. Embedded raster image count (with optional --require-vector hard gate)
  3. Text extraction, page-boundary overflow, and CJK leak check on English manuals
  4. Preview image existence (preview.png / *_preview.png / page.png)
  5. Hardware 3-number reconciliation (packed == installed + unused, no nulls on pass)
  6. Visual regression diff.png against previous revision with severity classification
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from pypdf import PdfReader


A4_W_PT = 595.28
A4_H_PT = 841.89
PT_TO_MM = 25.4 / 72.0
DIM_TOL_PT = 2.5
REV_RE = re.compile(r"^r([1-9][0-9]*)$")
CJK_RE = re.compile(r"[\u4e00-\u9fff]+")


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _find_latest_rev(product_dir: Path, rev: str | None = None) -> Path | None:
    out_dir = product_dir / "1-output"
    if not out_dir.is_dir():
        return None
    if rev:
        target = out_dir / rev
        return target if target.is_dir() else None
    revs = sorted(
        (d for d in out_dir.iterdir() if d.is_dir() and REV_RE.match(d.name)),
        key=lambda d: int(REV_RE.match(d.name).group(1)),
    )
    return revs[-1] if revs else None


def _find_prev_rev(product_dir: Path, curr_rev: str) -> Path | None:
    out_dir = product_dir / "1-output"
    m = REV_RE.match(curr_rev)
    if not out_dir.is_dir() or not m:
        return None
    curr_num = int(m.group(1))
    candidates = []
    for d in out_dir.iterdir():
        if d.is_dir():
            dm = REV_RE.match(d.name)
            if dm and int(dm.group(1)) < curr_num:
                candidates.append((int(dm.group(1)), d))
    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0])
    return candidates[-1][1]


def _pick_primary_pdf(rev_dir: Path) -> Path | None:
    pdfs = sorted(p for p in rev_dir.glob("*.pdf") if p.is_file())
    if not pdfs:
        return None
    for pat in ("*A4*", "*Assembly*", "*manual*", "*rebuild*"):
        matched = sorted(rev_dir.glob(f"{pat}.pdf"))
        if matched:
            return matched[0]
    return pdfs[0]


def _find_preview(rev_dir: Path) -> Path | None:
    for name in ("preview.png", "page.png"):
        p = rev_dir / name
        if p.is_file():
            return p
    for pat in ("*preview*.png", "page-*.png", "*.png"):
        found = sorted(rev_dir.glob(pat))
        if found:
            return found[0]
    return None


def _inspect_pdf(
    pdf_path: Path,
    expect_a4: bool = True,
    expected_pages: int | None = None,
    require_vector: bool = False,
    forbid_cjk: bool = False,
) -> dict[str, Any]:
    reader = PdfReader(str(pdf_path))
    pages = len(reader.pages)
    box = reader.pages[0].mediabox
    w_pt = round(float(box.width), 2)
    h_pt = round(float(box.height), 2)
    w_mm = round(w_pt * PT_TO_MM, 1)
    h_mm = round(h_pt * PT_TO_MM, 1)

    is_a4_portrait = abs(w_pt - A4_W_PT) <= DIM_TOL_PT and abs(h_pt - A4_H_PT) <= DIM_TOL_PT
    is_a4_landscape = abs(w_pt - A4_H_PT) <= DIM_TOL_PT and abs(h_pt - A4_W_PT) <= DIM_TOL_PT

    raster_count = 0
    overflow_runs: list[str] = []
    cjk_hits: list[str] = []
    total_chars = 0

    for idx, page in enumerate(reader.pages, 1):
        try:
            raster_count += len(page.images)
        except Exception:
            pass

        pw = float(page.mediabox.width)
        ph = float(page.mediabox.height)

        def _visitor(text: str, cm: list[float], tm: list[float], _font_dict: Any, _font_size: float) -> None:
            nonlocal total_chars
            stripped = text.strip()
            if not stripped:
                return
            total_chars += len(stripped)
            if len(cjk_hits) < 5:
                m = CJK_RE.search(stripped)
                if m:
                    cjk_hits.append(f"p{idx}:{m.group(0)[:12]}")
            tx, ty = float(tm[4]), float(tm[5])
            x = float(cm[0]) * tx + float(cm[2]) * ty + float(cm[4])
            y = float(cm[1]) * tx + float(cm[3]) * ty + float(cm[5])
            if x < -2.0 or y < -2.0 or x > pw + 2.0 or y > ph + 2.0:
                if len(overflow_runs) < 10:
                    overflow_runs.append(f"p{idx}:{stripped[:20]}@({round(x,1)},{round(y,1)})")

        try:
            page.extract_text(visitor_text=_visitor)
        except Exception:
            pass

    checks = {
        "page_count_ok": (pages == expected_pages) if expected_pages is not None else (pages >= 1),
        "a4_portrait_ok": is_a4_portrait if expect_a4 else True,
        "no_text_overflow": len(overflow_runs) == 0,
        "vector_only_ok": (raster_count == 0) if require_vector else True,
        "no_cjk_leak_ok": (len(cjk_hits) == 0) if forbid_cjk else True,
    }
    return {
        "file": pdf_path.name,
        "pages": pages,
        "width_pt": w_pt,
        "height_pt": h_pt,
        "width_mm": w_mm,
        "height_mm": h_mm,
        "is_a4_portrait": is_a4_portrait,
        "is_a4_landscape": is_a4_landscape,
        "embedded_raster_images": raster_count,
        "extracted_chars": total_chars,
        "overflow_words": overflow_runs,
        "cjk_hits": cjk_hits,
        "checks": checks,
    }


def _reconcile_hardware(data: dict[str, Any] | None, rev_dir: Path) -> tuple[list[dict[str, Any]], str]:
    items: list[dict[str, Any]] = []

    if data is not None:
        hw_list = data.get("hardware")
        if isinstance(hw_list, list):
            for hw in hw_list:
                if not isinstance(hw, dict):
                    continue
                role = hw.get("role", "fastener")
                name = str(hw.get("name", ""))
                if role == "tool" or any(k in name.lower() for k in ("hex key", "spanner", "screwdriver", "wrench")):
                    continue
                packed = hw.get("packed")
                installed = hw.get("installed")
                unused = hw.get("unused")
                if _is_int(packed) and _is_int(installed) and _is_int(unused):
                    balanced = packed == installed + unused
                else:
                    balanced = None
                items.append(
                    {
                        "id": str(hw.get("id", "")),
                        "name": name,
                        "packed": packed,
                        "installed": installed,
                        "unused": unused,
                        "balanced": balanced,
                    }
                )
    else:
        existing = rev_dir / "verification.json"
        if existing.is_file():
            try:
                vdata = json.loads(existing.read_text(encoding="utf-8"))
                hw_rec = vdata.get("hardware_reconciliation")
                if isinstance(hw_rec, list):
                    for hw in hw_rec:
                        if not isinstance(hw, dict):
                            continue
                        p, i, u = hw.get("packed"), hw.get("installed"), hw.get("unused")
                        bal = (p == i + u) if (_is_int(p) and _is_int(i) and _is_int(u)) else None
                        items.append({"id": str(hw.get("id", "")), "name": hw.get("name", ""), "packed": p, "installed": i, "unused": u, "balanced": bal})
                elif isinstance(hw_rec, dict):
                    for k, hw in hw_rec.items():
                        if not isinstance(hw, dict):
                            continue
                        p, i, u = hw.get("packed"), hw.get("installed"), hw.get("unused")
                        bal = (p == i + u) if (_is_int(p) and _is_int(i) and _is_int(u)) else None
                        items.append({"id": str(k), "name": str(k), "packed": p, "installed": i, "unused": u, "balanced": bal})
            except Exception:
                pass

    if not items:
        return [], "not_applicable"
    if any(x["balanced"] is False for x in items):
        return items, "fail"
    if any(x["balanced"] is None for x in items):
        return items, "incomplete"
    return items, "pass"


def generate_preview_diff(
    prev_png: Path,
    curr_png: Path,
    out_png: Path,
    threshold: int = 18,
) -> dict[str, Any]:
    """Compare two preview PNGs and render a red-highlighted diff.png (zero extra deps)."""
    import numpy as np
    from PIL import Image

    img_prev = Image.open(prev_png).convert("RGB")
    img_curr = Image.open(curr_png).convert("RGB")
    resized = False
    if img_prev.size != img_curr.size:
        img_prev = img_prev.resize(img_curr.size, Image.Resampling.LANCZOS)
        resized = True

    arr_prev = np.asarray(img_prev, dtype=np.int16)
    arr_curr = np.asarray(img_curr, dtype=np.int16)

    delta = np.max(np.abs(arr_curr - arr_prev), axis=2)
    changed_mask = delta > threshold

    gray = np.mean(arr_curr, axis=2)
    faded = np.clip(255 - (255 - gray) * 0.28, 0, 255).astype(np.uint8)
    out = np.stack([faded, faded, faded], axis=2)
    out[changed_mask] = np.array([220, 32, 32], dtype=np.uint8)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out, mode="RGB").save(out_png, format="PNG")

    total_px = int(changed_mask.size)
    changed_px = int(np.count_nonzero(changed_mask))
    ratio_pct = round((changed_px / total_px) * 100.0, 3) if total_px else 0.0
    if ratio_pct == 0.0:
        severity = "identical"
        advice = "与上一版像素完全一致，请确认是否真的重新编译了新版 PDF。"
    elif ratio_pct <= 15.0:
        severity = "localized"
        advice = "局部改动，请扫一眼标红区域是否仅覆盖预期改动。"
    else:
        severity = "major_shift"
        advice = "大面积变动（>15%），请重点检查是否改跑版或整体错位。"
    return {
        "prev_file": str(prev_png),
        "curr_file": str(curr_png),
        "diff_file": str(out_png),
        "resized_prev_to_match": resized,
        "changed_pixels": changed_px,
        "total_pixels": total_px,
        "changed_ratio_pct": ratio_pct,
        "severity": severity,
        "advice": advice,
    }


def verify_revision(
    product_dir: Path,
    rev: str | None = None,
    expect_a4: bool = True,
    expected_pages: int | None = None,
    require_vector: bool = False,
) -> dict[str, Any]:
    rev_dir = _find_latest_rev(product_dir, rev)
    if rev_dir is None:
        return {
            "schema_version": 1,
            "product": product_dir.name,
            "revision": rev,
            "result": "fail",
            "reasons": ["no 1-output/rN directory found"],
            "pdf": None,
            "preview": None,
            "hardware_reconciliation": [],
            "hardware_status": "not_applicable",
        }

    pdf_path = _pick_primary_pdf(rev_dir)
    preview_path = _find_preview(rev_dir)
    reasons: list[str] = []

    if pdf_path is None:
        return {
            "schema_version": 1,
            "product": product_dir.name,
            "revision": rev_dir.name,
            "result": "fail",
            "reasons": [f"no PDF found in 1-output/{rev_dir.name}"],
            "pdf": None,
            "preview": preview_path.name if preview_path else None,
            "hardware_reconciliation": [],
            "hardware_status": "not_applicable",
        }

    # Keep revision checks tied to that edition when a source snapshot exists.
    manual = rev_dir / "source" / "manual.yaml"
    if not manual.is_file():
        manual = product_dir / "manual.yaml"
    data = None
    lang = None
    if manual.is_file():
        try:
            data = yaml.safe_load(manual.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("document", {}), dict):
                raise ValueError("expected a mapping for the manual and document")
        except (OSError, ValueError, yaml.YAMLError) as exc:
            return {
                "schema_version": 1, "product": product_dir.name, "revision": rev_dir.name,
                "result": "fail", "reasons": [f"Cannot read {manual}: {exc}"], "pdf": None,
                "preview": preview_path.name if preview_path else None,
                "hardware_reconciliation": [], "hardware_status": "incomplete",
            }
        lang = data.get("document", {}).get("language")
        if expected_pages is None and (data.get("kind") == "assembly" or ("kind" not in data and "steps" in data)):
            expected_pages = 1
    forbid_cjk = bool(lang and str(lang).lower().startswith("en"))

    pdf_info = _inspect_pdf(
        pdf_path,
        expect_a4=expect_a4,
        expected_pages=expected_pages,
        require_vector=require_vector,
        forbid_cjk=forbid_cjk,
    )
    hw_items, hw_status = _reconcile_hardware(data, rev_dir)

    hard_fail = False
    incomplete = False

    if not pdf_info["checks"]["page_count_ok"]:
        hard_fail = True
        reasons.append(f"unexpected page count: {pdf_info['pages']}")
    if not pdf_info["checks"]["a4_portrait_ok"]:
        hard_fail = True
        reasons.append(f"not A4 portrait ({pdf_info['width_mm']}x{pdf_info['height_mm']}mm)")
    if not pdf_info["checks"]["no_text_overflow"]:
        hard_fail = True
        reasons.append(f"text overflow outside page bounds: {pdf_info['overflow_words'][:3]}")
    if not pdf_info["checks"]["vector_only_ok"]:
        hard_fail = True
        reasons.append(f"embedded raster images found ({pdf_info['embedded_raster_images']}) under --require-vector")
    if not pdf_info["checks"]["no_cjk_leak_ok"]:
        hard_fail = True
        reasons.append(f"Chinese characters leaked into English PDF: {pdf_info['cjk_hits']}")
    if hw_status == "fail":
        hard_fail = True
        reasons.append("hardware reconciliation math mismatch (packed != installed + unused)")
    elif hw_status == "incomplete":
        incomplete = True
        reasons.append("hardware reconciliation incomplete (null packed/installed/unused)")

    if preview_path is None:
        incomplete = True
        reasons.append("missing preview PNG")

    if hard_fail:
        result = "fail"
    elif incomplete:
        result = "incomplete"
    else:
        result = "pass"

    return {
        "schema_version": 1,
        "product": product_dir.name,
        "revision": rev_dir.name,
        "result": result,
        "reasons": reasons,
        "pdf": pdf_info,
        "preview": preview_path.name if preview_path else None,
        "hardware_reconciliation": hw_items,
        "hardware_status": hw_status,
        "existing_verification_json": (rev_dir / "verification.json").is_file(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify ManualDesign PDF outputs and hardware reconciliation.")
    parser.add_argument("target", nargs="?", help="Product directory. Omit with --audit.")
    parser.add_argument("--rev", help="Specific revision (e.g. r8). Defaults to latest rN.")
    parser.add_argument("--audit", action="store_true", help="Read-only audit of all products with 1-output/.")
    parser.add_argument("--allow-non-a4", action="store_true", help="Do not fail on non-A4 page dimensions.")
    parser.add_argument("--require-vector", action="store_true", help="Fail if PDF contains embedded raster images.")
    parser.add_argument("--expected-pages", type=int, default=None, help="Expected PDF page count.")
    parser.add_argument("--diff", action="store_true", help="Generate diff.png comparing preview.png against previous revision.")
    parser.add_argument("--diff-against", help="Explicit previous revision (e.g. r4) or PNG path for --diff.")
    parser.add_argument("--diff-out", help="Optional output path for diff PNG (defaults to 1-output/<rev>/diff.png).")
    parser.add_argument("--write", action="store_true", help="Write canonical verification.json into target 1-output/rN/.")
    parser.add_argument("--force", action="store_true", help="Allow overwriting existing verification.json when used with --write.")
    parser.add_argument("--json", action="store_true", help="Output JSON.")
    args = parser.parse_args(argv)

    root = Path.cwd().resolve()

    if args.audit:
        pdir = root / "0.products"
        products = sorted(d for d in pdir.iterdir() if d.is_dir() and (d / "1-output").is_dir())
        reports = [verify_revision(d, expect_a4=not args.allow_non_a4, require_vector=args.require_vector) for d in products]
        if args.json:
            print(json.dumps(reports, indent=2, ensure_ascii=False))
        else:
            counts = {"pass": 0, "incomplete": 0, "fail": 0}
            for r in reports:
                counts[r["result"]] += 1
            print(f"Audited {len(reports)} products with 1-output/: pass={counts['pass']}, incomplete={counts['incomplete']}, fail={counts['fail']}\n")
            for r in reports:
                pdf = r["pdf"] or {}
                dim = f"{pdf.get('width_mm', '?')}x{pdf.get('height_mm', '?')}mm" if pdf else "no-pdf"
                pg = f"{pdf.get('pages', '?')}p" if pdf else "-"
                prev = "yes" if r["preview"] else "NO"
                vjson = "yes" if r.get("existing_verification_json") else "NO"
                reason_str = "; ".join(r["reasons"]) if r["reasons"] else "ok"
                print(
                    f"[{r['result'].upper():<10}] {r['product']:<36} {str(r['revision']):<4} "
                    f"{pg:<4} {dim:<14} prev={prev:<3} vjson={vjson:<3} hw={r['hardware_status']:<14} | {reason_str}"
                )
        return 1 if any(r["result"] == "fail" for r in reports) else 0

    if not args.target:
        parser.error("Provide a product directory or pass --audit.")

    product_dir = Path(args.target).resolve()
    report = verify_revision(
        product_dir,
        rev=args.rev,
        expect_a4=not args.allow_non_a4,
        expected_pages=args.expected_pages,
        require_vector=args.require_vector,
    )

    if args.diff and report["revision"] and report["preview"]:
        rev_dir = product_dir / "1-output" / report["revision"]
        curr_png = rev_dir / report["preview"]
        prev_png: Path | None = None
        if args.diff_against:
            cand = Path(args.diff_against)
            if cand.is_file():
                prev_png = cand.resolve()
            else:
                prev_rev_dir = product_dir / "1-output" / args.diff_against
                prev_png = _find_preview(prev_rev_dir) if prev_rev_dir.is_dir() else None
        else:
            prev_rev_dir = _find_prev_rev(product_dir, report["revision"])
            prev_png = _find_preview(prev_rev_dir) if prev_rev_dir else None

        if prev_png and prev_png.is_file():
            out_png = Path(args.diff_out).resolve() if args.diff_out else (rev_dir / "diff.png")
            report["preview_diff"] = generate_preview_diff(prev_png, curr_png, out_png)
        else:
            report["preview_diff"] = {"status": "skipped", "reason": "no previous revision preview.png found"}

    if args.write and report["revision"]:
        out_path = product_dir / "1-output" / report["revision"] / "verification.json"
        if out_path.exists() and not args.force:
            print(f"REFUSE: {out_path} already exists (pass --force to overwrite).", file=sys.stderr)
            return 2
        out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        extra = ""
        if isinstance(report.get("preview_diff"), dict) and "changed_ratio_pct" in report["preview_diff"]:
            d = report["preview_diff"]
            extra = f" | diff={d['changed_ratio_pct']}% ({d['severity']}) -> {d['diff_file']}"
        print(f"[{report['result'].upper()}] {report['product']} {report['revision']} | {', '.join(report['reasons']) or 'ok'}{extra}")
    return 1 if report["result"] == "fail" else 0


if __name__ == "__main__":
    raise SystemExit(main())
