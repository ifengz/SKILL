#!/usr/bin/env python3
"""Self-contained CLI entrypoint bundled inside the manual-design Skill.

Subcommands:
  intake  <materials> --out <new-directory>         Index the original product evidence
  studio  <review-folder> [--product <product-dir>] Review and edit locally in the browser
  doctor                                            Check local environment (Python, Typst, vtracer, rembg, libs)
  init    <dir-name> --model <SKU> --title <TITLE>  Create standalone product folder (with _lib/ Typst templates)
  plan    <product-dir>                             Estimate page capacity before creating artwork
  compose <product-dir> --out <new-review-folder>   Compare rendered formats with all illustrations
  trace   <input.png> [output.svg] [--remove-bg]    Convert B&W line-art PNG/JPG to vector SVG
  release <product-dir> [--require-vector]          Full publish pipeline: validate -> typst -> preview -> snapshot -> diff -> verify
  check   <product-dir> [--rev rN] [--diff]         Validate manual.yaml + verify PDF/preview (+ diff.png)
  audit                                             Read-only audit across all products in 0.products/
"""
from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import yaml

SCRIPTS_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import raster_to_svg
import validate_manual
import verify_manual


REV_RE = re.compile(r"^r([1-9][0-9]*)$")

MANUAL_YAML_TEMPLATE = """schema_version: 1
kind: assembly
document:
  id: "{prod_id}"
  model: "{model}"
  title: "{title}"
  language: "en"
  revision: "r1"
  status: "draft"
  status_note: "Initial draft — confirm factory packed hardware quantities before setting status to approved."
  notice: "IMPORTANT: Keep screws loose until all parts align, then tighten fully."
parts:
  - {{id: A, name: "Side frame", qty: 2, category: part}}
  - {{id: B, name: "Shelf", qty: 1, category: part}}
hardware:
  - {{id: "1", name: "Screw", role: fastener, packed: null, installed: 4, unused: null, spec: null}}
  - {{id: "2", name: "Hex key", role: tool, packed: 1, installed: 0, unused: 1, spec: null}}
steps:
  - title: "Assemble the frame"
    actions:
      - "Align shelf B with frames A."
      - "Fit four screws (1) loosely using hex key (2)."
    warning: "Do not tighten screws until all tiers are aligned."
    parts: {{A: 2, B: 1}}
    hardware: {{"1": 4}}
footer: "Keep these instructions for reference. Check that all fixings remain tight before loading."
"""

MANUAL_TYP_TEMPLATE = """#import "_lib/assembly.typ": *
#import "_lib/sheet.typ": guide-page

#let m = yaml("manual.yaml")
#let lang = m.document.language
#show: apply-a4-defaults.with(title: m.document.title, model: m.document.model, lang: lang)
#guide-page(m, tr(lang, "assembly"), mode: "auto", overview: none)
"""


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", name.strip()).strip("-").lower()
    return slug or "product"


def _default_products_root() -> Path:
    cwd = Path.cwd().resolve()
    if (cwd / "0.products").is_dir():
        return cwd / "0.products"
    return cwd


def _find_typst() -> str | None:
    return shutil.which("typst") or (str(Path.home() / ".local/bin/typst") if (Path.home() / ".local/bin/typst").is_file() else None)


def cmd_doctor(_args: argparse.Namespace) -> int:
    print("=== ManualDesign 环境自检 (doctor) ===\n")
    missing_req = []

    print(f"[OK  ] Python: {sys.version.split()[0]}")

    req_pkgs = [
        ("yaml", "pyyaml"),
        ("pypdf", "pypdf"),
        ("pypdfium2", "pypdfium2"),
        ("PIL", "pillow"),
        ("numpy", "numpy"),
    ]
    for mod, pip_name in req_pkgs:
        try:
            importlib.import_module(mod)
            print(f"[OK  ] Python 依赖 {pip_name}")
        except ImportError:
            missing_req.append(pip_name)
            print(f"[FAIL] 缺少必需 Python 依赖 {pip_name} -> 安装: pip install {pip_name}")

    typst = _find_typst()
    if typst:
        print(f"[OK  ] Typst: {typst}")
    else:
        missing_req.append("typst")
        print("[FAIL] 缺少必需排版工具 Typst -> 安装: brew install typst")

    # Optional enhancers
    has_vt = bool(shutil.which("vtracer"))
    if not has_vt:
        try:
            importlib.import_module("vtracer")
            has_vt = True
        except ImportError:
            pass
    if has_vt:
        print("[OK  ] 可选增强 vtracer（黑白线稿平滑矢量）")
    else:
        print("[OPT ] 未装 vtracer（当前自动用内置兜底引擎；想更平滑可运行: pip install vtracer）")

    try:
        importlib.import_module("rembg")
        print("[OK  ] 可选增强 rembg（实拍图自动去背景）")
    except ImportError:
        print("[OPT ] 未装 rembg（仅杂乱实拍图去背景需要，可选安装: pip install rembg）")

    print()
    if missing_req:
        print(f"结论：缺少 {len(missing_req)} 项必需组件（{', '.join(missing_req)}），按上面提示安装后即可全流程运行。")
        return 1
    print("结论：必需环境全部就绪，可直接运行 init / trace / release / check。")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    base = Path(args.root).resolve() if args.root else _default_products_root()
    prod_dir = base / args.name
    if prod_dir.exists() and not args.force:
        print(f"ERROR: {prod_dir} already exists (pass --force to overwrite template files).", file=sys.stderr)
        return 2

    (prod_dir / "0-安装步骤").mkdir(parents=True, exist_ok=True)
    (prod_dir / "assets").mkdir(parents=True, exist_ok=True)
    (prod_dir / "1-output").mkdir(parents=True, exist_ok=True)

    lib_src = SKILL_DIR / "assets" / "lib"
    lib_dst = prod_dir / "_lib"
    lib_dst.mkdir(parents=True, exist_ok=True)
    for fname in ("tokens.typ", "assembly.typ", "sheet.typ"):
        shutil.copy2(lib_src / fname, lib_dst / fname)

    prod_id = args.id or _slugify(args.model)
    (prod_dir / "manual.yaml").write_text(
        MANUAL_YAML_TEMPLATE.format(prod_id=prod_id, model=args.model, title=args.title),
        encoding="utf-8",
    )
    (prod_dir / "manual.typ").write_text(MANUAL_TYP_TEMPLATE, encoding="utf-8")
    (prod_dir / "README.md").write_text(
        f"# {args.name}\n\n"
        f"- 型号：`{args.model}`\n"
        f"- 状态：草稿（未确认工厂五金装箱数前禁止印刷）\n"
        f"- 原始素材请放入 `0-安装步骤/`，线稿放入 `assets/`。\n",
        encoding="utf-8",
    )
    print(f"Initialized standalone product scaffold: {prod_dir}")
    return 0


def _format_dimensions(candidate: dict, pocket: list[int] | None) -> None:
    """Plan a reader's spread or a flat strip, never a press sheet."""
    width, height = candidate["closed_mm"]
    steps = candidate["steps"]
    if candidate["kind"] == "accordion" or len(steps) == 1:
        # One cover/checklist panel followed by one panel per step.
        panels = max(2, (len(steps) + 2) // 2)
        candidate.update(panels=panels, folds=panels - 1, faces=2 * panels,
                         open_mm=[panels * width, height], turn_after=panels - 1,
                         fold_marks_mm=[width * i for i in range(1, panels)],
                         layers=panels)
        if panels == 2:
            candidate["kind"] = "half_fold"
            candidate["turn_after"] = 2 if len(steps) == 3 else None
    else:
        # Cover, inventory, one page per step, back cover. Include all four covers.
        required = len(steps) + 3
        pages = ((required + 3) // 4) * 4
        candidate.update(pages=pages, sheets=pages // 4, layers=pages // 2,
                         open_mm=[2 * width, height], centre=[pages // 2, pages // 2 + 1],
                         step_pages=[s["number"] + 2 for s in steps])
    candidate["tight_steps"] = [s["number"] for s in steps if not s["fits"]]
    candidate["within_pocket_xy"] = None if pocket is None else all(
        side <= limit for side, limit in zip(sorted([width, height]), sorted(pocket))
    )


def cmd_plan(args: argparse.Namespace) -> int:
    """Compare layouts from the proposed steps without writing product or release files."""
    source = Path(args.target) / "manual.yaml"
    validation = validate_manual.validate_manual(source, check_output=False)
    if validation["errors"] or validation["kind"] != "assembly":
        print("Planning requires an assembly draft with a valid manual.yaml.", file=sys.stderr)
        for issue in validation["issues"]:
            if issue["severity"] == "ERROR":
                print(f"{issue['path']}: {issue['message']}", file=sys.stderr)
        return 2
    data = yaml.safe_load(source.read_text(encoding="utf-8"))
    steps = data["steps"]
    count = len(steps)
    if args.pocket_mm and min(args.pocket_mm) <= 0:
        print("--pocket-mm needs two positive dimensions in mm.", file=sys.stderr)
        return 2
    if args.focus is not None and not 1 <= args.focus <= count:
        print("--focus must identify an existing step.", file=sys.stderr)
        return 2
    if args.break_after is not None and not 1 <= args.break_after < count:
        print("--break-after must leave steps on both sides.", file=sys.stderr)
        return 2
    if any(not isinstance(s.get("actions"), list) or not s["actions"]
           or any(not isinstance(a, str) or not a.strip() for a in s["actions"]) for s in steps):
        print("Each step needs a non-empty actions list. Map legacy text before planning.", file=sys.stderr)
        return 2
    typst = _find_typst()
    if not typst:
        print("Typst is required for layout measurement.", file=sys.stderr)
        return 2

    # Use the shipped typesetting rules even before the illustrations exist.
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        shutil.copytree(SKILL_DIR / "assets" / "lib", work / "lib")
        shutil.copyfile(source, work / "manual.yaml")
        (work / "plan.typ").write_text(
            '''#import "lib/assembly.typ": apply-a4-defaults
#import "lib/sheet.typ": plan-sheet
#let m = yaml("manual.yaml")
#show: apply-a4-defaults.with(lang: m.document.at("language", default: "en"))
#plan-sheet(m, sys.inputs.mode, sys.inputs.overview == "yes",
  if "focus" in sys.inputs { int(sys.inputs.focus) },
  if "split" in sys.inputs { int(sys.inputs.split) })
''', encoding="utf-8")
        command = [typst, "query", "--one", "--field", "value", "--input", f"mode={args.mode}",
                   "--input", "overview=" + ("yes" if args.overview else "no")]
        if args.compact or args.pocket_mm:
            command.extend(["--input", "compact=yes"])
        for key, value in (("focus", args.focus), ("split", args.break_after)):
            if value is not None:
                command.extend(["--input", f"{key}={value}"])
        run = subprocess.run(command + ["plan.typ", "metadata"], cwd=work, text=True, capture_output=True)
    if run.returncode:
        print(run.stderr, file=sys.stderr)
        return 1

    report = json.loads(run.stdout)
    report["pocket_mm"] = args.pocket_mm
    for candidate in report["formats"]:
        _format_dimensions(candidate, args.pocket_mm)
    report.update(model=data["document"]["model"], status=validation["status"],
                  overview=args.overview, focus=args.focus, warnings=validation["issues"],
                  steps=[{"number": i, "title": s["title"], "actions": len(s["actions"]),
                          "warning": s.get("warning"), "evidence": s.get("evidence")}
                         for i, s in enumerate(steps, 1)])
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"{report['model']} · {count} 步 · {report['mode']} · 按标准模板预估，未检查实图")
        for step in report["steps"]:
            print(f"{step['number']}. {step['title']} · {step['actions']} 条操作 · {step['evidence'] or '待补来源'}")
        labels = {"single": "A4 单面", "focus": f"单面加宽第 {args.focus} 步", "duplex": "原 A4 双面容量对照（非选型建议）"}
        for option in report["options"]:
            print(labels[option["name"]])
            for page in option["pages"]:
                result = "容量足够" if page["fits"] else "需重排"
                if not page["count_ok"]:
                    result += "，超过单面装配步数限制"
                if page["short_mm"]:
                    result += f"，缺 {page['short_mm']} mm，先看第 {page['largest_step']} 步"
                print(f"  第 {page['first']}–{page['last']} 步 · {result}")
        if report["formats"]:
            print("小包装打样候选 · 单步图文试算，另核清单、折位、厚度和实物装盒")
        for candidate in report["formats"]:
            w, h = candidate["closed_mm"]
            spread = candidate["open_mm"][0]
            if candidate["kind"] == "saddle":
                label = f"骑马订 {candidate['pages']} 页，{candidate['sheets']} 张套折"
            elif candidate["kind"] == "half_fold":
                label = "对折 4 面，内侧连续阅读"
                if candidate["turn_after"]:
                    label += "，第 2 步后翻至封底"
            else:
                label = f"风琴折 {candidate['faces']} 面，{candidate['folds']} 道折，第 {candidate['turn_after']} 步后翻面"
            size = {True: "平面尺寸可放", False: "超过净尺寸", None: "包装尺寸待核"}
            tight = candidate["tight_steps"]
            note = f"需重排步骤 {tight}" if tight else "单步文字可容纳"
            print(f"  {label} · 合起 {w}×{h}，展开 {spread}×{h} mm · {size[candidate['within_pocket_xy']]} · {note}")
        for issue in report["warnings"]:
            print(f"{issue['path']}: {issue['message']}")
    return 0


def cmd_studio(args: argparse.Namespace) -> int:
    from studio import serve

    typst = _find_typst()
    if not typst:
        print("Typst is required to save edits", file=sys.stderr)
        return 2
    try:
        serve(args.target, typst, args.port, product=args.product)
    except (ValueError, OSError, yaml.YAMLError) as exc:
        print(f"Cannot open review: {exc}", file=sys.stderr)
        return 2
    return 0


def cmd_intake(args: argparse.Namespace) -> int:
    from intake import collect

    try:
        result = collect(args.target, args.out)
    except (ValueError, OSError) as exc:
        print(f"Cannot index sources: {exc}", file=sys.stderr)
        return 2
    for item in result["sources"]:
        print(item["id"], item["kind"], item["status"], item["path"], item.get("reason", ""))
    print(f"{len(result['sources'])} sources, {len(result['contact_sheets'])} contact sheets")
    return int(any(item["status"] == "error" for item in result["sources"]))


def cmd_compose(args: argparse.Namespace) -> int:
    from compose import compose

    typst = _find_typst()
    if not typst:
        print("Typst is required to render proofs.", file=sys.stderr)
        return 2
    try:
        report = compose(args.target, args.out, typst, mode=args.mode, focus=args.focus,
                         pocket=args.pocket_mm, formats=args.formats)
    except (ValueError, OSError, yaml.YAMLError) as error:
        print(f"Cannot compose: {error}", file=sys.stderr)
        return 2
    for item in report['candidates']:
        print(item['key'], item['result'], item.get('reason') or item.get('file'))
    for issue in report['issues']:
        if issue['code'] == 'SOURCE_REVIEW':
            print(f"Source pending review: {issue['path']} {issue['message']}", file=sys.stderr)
    if report['recommended']:
        print(f"Recommended proof: {report['recommended']} | physical packaging not verified")
        return 0
    return 1


def cmd_trace(args: argparse.Namespace) -> int:
    src = Path(args.input).resolve()
    dst = Path(args.output).resolve() if args.output else src.with_suffix(".svg")
    info = raster_to_svg.convert(
        src,
        dst,
        backend=args.backend,
        threshold=args.threshold,
        simplify=args.simplify,
        filter_speckle=args.filter_speckle,
        remove_bg=args.remove_bg,
        autocrop=not args.no_autocrop,
    )
    print(f"OK [{info['backend']}] {src.name} -> {dst} ({info['bytes']} bytes, rembg={info['rembg']})")
    return 0


def _next_revision(prod_dir: Path) -> tuple[str, Path | None]:
    out_dir = prod_dir / "1-output"
    out_dir.mkdir(parents=True, exist_ok=True)
    revs = sorted(
        (d for d in out_dir.iterdir() if d.is_dir() and REV_RE.match(d.name)),
        key=lambda d: int(REV_RE.match(d.name).group(1)),
    )
    if not revs:
        return "r1", None
    last = revs[-1]
    next_n = int(REV_RE.match(last.name).group(1)) + 1
    return f"r{next_n}", last


def _render_first_page_png(pdf_path: Path, out_png: Path, scale: float = 2.0) -> None:
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        bitmap = doc[0].render(scale=scale)
        bitmap.to_pil().save(str(out_png), format="PNG")
    finally:
        doc.close()


def cmd_release(args: argparse.Namespace) -> int:
    """One-command release: validate -> compile PDF -> render preview -> snapshot source -> verify + diff."""
    prod_dir = Path(args.target).resolve()
    manual_yaml = prod_dir / "manual.yaml"
    manual_typ = prod_dir / "manual.typ"

    if not manual_yaml.is_file() or not manual_typ.is_file():
        print(f"ERROR: {prod_dir} must contain both manual.yaml and manual.typ.", file=sys.stderr)
        return 2

    # 1. Pre-flight content validation
    val = validate_manual.validate_manual(manual_yaml, check_output=False)
    if val["status"] == "blocked":
        print("BLOCKED: manual.yaml document.status is 'blocked'; refusing to release.", file=sys.stderr)
        return 2
    if val["errors"] > 0:
        print(f"ERROR: manual.yaml failed validation with {val['errors']} error(s):", file=sys.stderr)
        for iss in val["issues"]:
            if iss["severity"] == "ERROR":
                print(f"  - {iss['code']} ({iss['path']}): {iss['message']}", file=sys.stderr)
        return 2

    typst = _find_typst()
    if not typst:
        print("ERROR: typst not found on PATH or ~/.local/bin/typst (run `manualctl.py doctor`).", file=sys.stderr)
        return 2

    data = yaml.safe_load(manual_yaml.read_text(encoding="utf-8")) or {}
    doc = data.get("document") or {}
    model = str(doc.get("model") or prod_dir.name).replace(" ", "_")
    lang = str(doc.get("language") or "en").upper().split("-")[0]

    next_rev, prev_rev_dir = _next_revision(prod_dir)
    new_dir = prod_dir / "1-output" / next_rev
    new_dir.mkdir(parents=True, exist_ok=False)

    pdf_name = f"{model}_A4_Assembly_{lang}.pdf"
    pdf_path = new_dir / pdf_name

    # 2. Compile PDF via Typst
    res = subprocess.run([typst, "compile", str(manual_typ), str(pdf_path)], capture_output=True, text=True)
    if res.returncode != 0:
        shutil.rmtree(new_dir, ignore_errors=True)
        print(f"ERROR: typst compile failed:\n{res.stderr}", file=sys.stderr)
        return 1

    # 3. Render preview.png
    preview_path = new_dir / "preview.png"
    _render_first_page_png(pdf_path, preview_path, scale=2.0)

    # 4. Snapshot immutable source/
    snap_dir = new_dir / "source"
    snap_dir.mkdir()
    shutil.copy2(manual_yaml, snap_dir / "manual.yaml")
    shutil.copy2(manual_typ, snap_dir / "manual.typ")
    if (prod_dir / "assets").is_dir():
        shutil.copytree(prod_dir / "assets", snap_dir / "assets")
    if (prod_dir / "_lib").is_dir():
        shutil.copytree(prod_dir / "_lib", snap_dir / "_lib")

    # 5. Verify + generate diff.png against previous revision
    report = verify_manual.verify_revision(
        prod_dir,
        rev=next_rev,
        expected_pages=1 if val["kind"] == "assembly" else None,
        expect_a4=not args.allow_non_a4,
        require_vector=args.require_vector,
    )
    if prev_rev_dir is not None:
        prev_preview = verify_manual._find_preview(prev_rev_dir)
        if prev_preview and prev_preview.is_file():
            report["preview_diff"] = verify_manual.generate_preview_diff(
                prev_preview, preview_path, new_dir / "diff.png"
            )

    report["generated_at"] = datetime.now().strftime("%Y-%m-%d")
    report["document_status"] = val["status"]
    (new_dir / "verification.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    # 6. Plain-Chinese README.md
    note_lines = [
        f"# {prod_dir.name} — {next_rev}",
        "",
        f"- 生成日期：{report['generated_at']}",
        f"- 文档状态：`{val['status']}` | 校验结果：**{report['result'].upper()}**",
        f"- 成品 PDF：`{pdf_name}`",
        "- 预览图：`preview.png`",
    ]
    if isinstance(report.get("preview_diff"), dict) and "changed_ratio_pct" in report["preview_diff"]:
        d = report["preview_diff"]
        note_lines.append(f"- 改版标红图：`diff.png`（变动 {d['changed_ratio_pct']}% — {d['advice']}）")
    if args.note:
        note_lines.append(f"- 本版改动：{args.note}")
    if report["reasons"]:
        note_lines += ["", "## 待处理项"] + [f"- {r}" for r in report["reasons"]]
    (new_dir / "README.md").write_text("\n".join(note_lines) + "\n", encoding="utf-8")

    print(f"RELEASED {new_dir} | result={report['result'].upper()} | pdf={pdf_name}")
    return 1 if report["result"] == "fail" else 0


def cmd_check(args: argparse.Namespace) -> int:
    prod_dir = Path(args.target).resolve()
    rc = 0
    manual_yaml = prod_dir / "manual.yaml"
    if manual_yaml.is_file():
        print("=== 1. Content & Schema Validation ===")
        v_rc = validate_manual.main([str(manual_yaml), "--no-output-check"])
        rc = max(rc, v_rc)
    else:
        print("=== 1. Content & Schema Validation ===\nSkipped (no live manual.yaml)\n")

    if (prod_dir / "1-output").is_dir():
        print("=== 2. Output PDF & Preview Verification ===")
        v_args = [str(prod_dir)]
        if args.rev:
            v_args += ["--rev", args.rev]
        if args.diff:
            v_args.append("--diff")
        if args.diff_against:
            v_args += ["--diff-against", args.diff_against]
        if args.allow_non_a4:
            v_args.append("--allow-non-a4")
        if args.require_vector:
            v_args.append("--require-vector")
        if args.write:
            v_args.append("--write")
        p_rc = verify_manual.main(v_args)
        rc = max(rc, p_rc)
    else:
        print("=== 2. Output PDF & Preview Verification ===\nSkipped (no 1-output/ directory yet)")
    return rc


def cmd_audit(_args: argparse.Namespace) -> int:
    print("=== Live manual.yaml Validation ===")
    rc1 = validate_manual.main([])
    print("\n=== 1-output/ PDF Audit ===")
    rc2 = verify_manual.main(["--audit"])
    return 1 if (rc1 or rc2) else 0


def _local_pkg_version(pypi_name: str) -> str | None:
    try:
        return importlib.metadata.version(pypi_name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _local_cmd_version(cmd_name: str) -> str | None:
    exe = _find_typst() if cmd_name == "typst" else shutil.which(cmd_name)
    if not exe:
        return None
    try:
        res = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=3)
        line = (res.stdout or res.stderr or "").strip().splitlines()[0]
        m = re.search(r"([0-9]+\.[0-9]+(?:\.[0-9]+)?)", line)
        return m.group(1) if m else line[:24]
    except Exception:
        return "installed"


def _fetch_json(url: str, timeout: float = 4.0) -> dict | None:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "ManualDesign-Skill/1.0", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None


def _upstream_latest(item: dict) -> str | None:
    if item.get("pypi"):
        data = _fetch_json(f"https://pypi.org/pypi/{item['pypi']}/json")
        if isinstance(data, dict) and isinstance(data.get("info"), dict):
            return str(data["info"].get("version") or "") or None
    if item.get("github"):
        data = _fetch_json(f"https://api.github.com/repos/{item['github']}/releases/latest")
        if isinstance(data, dict) and data.get("tag_name"):
            return str(data["tag_name"]).lstrip("v")
    return None


def cmd_check_upstream(args: argparse.Namespace) -> int:
    manifest = SKILL_DIR / "references" / "upstream-sources.yaml"
    if not manifest.is_file():
        print(f"ERROR: upstream manifest not found: {manifest}", file=sys.stderr)
        return 2
    data = yaml.safe_load(manifest.read_text(encoding="utf-8")) or {}
    sources = data.get("sources") or []

    print("=== 上游源仓与依赖版本检查（只读，不修改任何文件） ===\n")
    print(f"{'名称':<20} {'类型':<12} {'本地版本':<14} {'上游最新':<14} 说明")
    print("-" * 82)
    for item in sources:
        name = str(item.get("name", "?"))
        status = str(item.get("status", ""))
        if args.only_core and status not in ("core", "optional_accelerator"):
            continue
        local_ver = None
        if item.get("pypi"):
            local_ver = _local_pkg_version(item["pypi"])
        elif item.get("local_cmd"):
            local_ver = _local_cmd_version(item["local_cmd"])
        elif status in ("pattern_absorbed", "watchlist"):
            local_ver = "仅思路/观察"

        if args.offline or status in ("pattern_absorbed", "watchlist") and not args.include_patterns:
            up_ver = "离线跳过" if args.offline else "—"
        else:
            up_ver = _upstream_latest(item) or "联网失败"

        flag = ""
        if (
            local_ver
            and up_ver
            and local_ver not in ("未安装", "仅思路/观察", "installed")
            and up_ver not in ("离线跳过", "联网失败", "—")
            and local_ver != up_ver
        ):
            flag = " [有新版]"
        print(
            f"{name:<20} {item.get('category', ''):<12} "
            f"{(local_ver or '未安装'):<14} {up_ver:<14} {item.get('role', '')}{flag}"
        )

    print("\n提示：升级任何核心工具后，务必运行单元测试 + 1 个真实产品 release 并检查 diff.png。")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ManualDesign self-contained Skill CLI (manualctl).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_doc = sub.add_parser("doctor", help="Check local environment & optional open-source accelerators.")
    p_doc.set_defaults(func=cmd_doctor)

    p_up = sub.add_parser("check-upstream", help="Read-only check of upstream GitHub/PyPI versions from upstream-sources.yaml.")
    p_up.add_argument("--offline", action="store_true", help="Skip network requests and only show local versions + manifest.")
    p_up.add_argument("--only-core", action="store_true", help="Show only installed/installable toolchain items.")
    p_up.add_argument("--include-patterns", action="store_true", help="Also query GitHub releases for pattern_absorbed/watchlist repos.")
    p_up.set_defaults(func=cmd_check_upstream)

    p_init = sub.add_parser("init", help="Create a standalone product folder with v1 schema & _lib/ templates.")
    p_init.add_argument("name", help="Product directory name (e.g. 'IN80-1-Black 双层置物架').")
    p_init.add_argument("--model", required=True, help="SKU/model printed on the manual (e.g. IN80-1-Black).")
    p_init.add_argument("--title", required=True, help="Manual title (e.g. '2-Tier Kitchen Rack Assembly').")
    p_init.add_argument("--id", help="Optional stable document.id (defaults to slug of --model).")
    p_init.add_argument("--root", help="Optional parent dir (defaults to ./0.products if present, else cwd).")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing template files.")
    p_init.set_defaults(func=cmd_init)

    p_plan = sub.add_parser("plan", help="Compare draft step layouts without creating a revision.")
    p_plan.add_argument("target", help="Product directory containing manual.yaml")
    p_plan.add_argument("--mode", choices=("auto", "assembly", "dense", "operation", "photo"), default="auto")
    p_plan.add_argument("--overview", action="store_true", help="Reserve the finished-product image area.")
    p_plan.add_argument("--compact", action="store_true", help="Compare folded strips and saddle-stitched booklets even if A4 fits.")
    p_plan.add_argument("--pocket-mm", nargs=2, type=int, metavar=("WIDTH", "HEIGHT"),
                        help="Usable insert footprint in mm after allowance. Does not verify thickness.")
    p_plan.add_argument("--focus", type=int, help="Compare a wider step, numbered from 1.")
    p_plan.add_argument("--break-after", type=int, help="Also estimate a front/back split after this step.")
    p_plan.add_argument("--json", action="store_true", help="Include per-step graphic dimensions in mm.")
    p_plan.set_defaults(func=cmd_plan)

    p_studio = sub.add_parser("studio", help="Review and locally edit rendered candidates.")
    p_studio.add_argument("target", help="Review directory created by compose")
    p_studio.add_argument("--product", help="Product directory for archiving selected review PDFs")
    p_studio.add_argument("--port", type=int, default=0, help="Loopback port (0 selects an available port)")
    p_studio.set_defaults(func=cmd_studio)

    p_intake = sub.add_parser("intake", help="Index local product evidence for review before writing a manual.")
    p_intake.add_argument("target", help="Product materials directory")
    p_intake.add_argument("--out", required=True, help="New evidence directory outside the input tree")
    p_intake.set_defaults(func=cmd_intake)

    p_compose = sub.add_parser("compose", help="Render print-size alternatives into a fresh review folder.")
    p_compose.add_argument("target", help="Directory containing manual.yaml and assets")
    p_compose.add_argument("--out", required=True, help="New review directory, never an existing revision")
    p_compose.add_argument("--mode", choices=("auto", "assembly", "dense", "operation", "photo"), default="auto")
    p_compose.add_argument("--focus", type=int, help="Give this step more space on the A4 sheet")
    p_compose.add_argument("--pocket-mm", type=int, nargs=2, metavar=("WIDTH", "HEIGHT"))
    p_compose.add_argument("--formats", nargs="+", choices=("a4", "fold", "pocket", "a6", "book130", "a5"))
    p_compose.set_defaults(func=cmd_compose)

    p_trace = sub.add_parser("trace", help="Convert B&W line-art PNG/JPG to vector SVG.")
    p_trace.add_argument("input", help="Source PNG/JPG path.")
    p_trace.add_argument("output", nargs="?", help="Destination SVG path (defaults to same stem .svg).")
    p_trace.add_argument("--backend", choices=("auto", "vtracer", "builtin"), default="auto")
    p_trace.add_argument("--threshold", type=int, default=180)
    p_trace.add_argument("--simplify", type=float, default=0.75)
    p_trace.add_argument("--filter-speckle", type=int, default=4)
    p_trace.add_argument("--remove-bg", action="store_true", help="Remove background via rembg before tracing.")
    p_trace.add_argument("--no-autocrop", action="store_true", help="Disable automatic whitespace cropping.")
    p_trace.set_defaults(func=cmd_trace)

    p_rel = sub.add_parser("release", help="One-command build: validate -> typst -> preview -> source snapshot -> diff -> verify.")
    p_rel.add_argument("target", help="Product directory path.")
    p_rel.add_argument("--note", help="Short changelog note for this revision's README.md.")
    p_rel.add_argument("--allow-non-a4", action="store_true")
    p_rel.add_argument("--require-vector", action="store_true", help="Fail if PDF embeds raster images.")
    p_rel.set_defaults(func=cmd_release)

    p_check = sub.add_parser("check", help="Validate manual.yaml and verify latest 1-output/rN/.")
    p_check.add_argument("target", help="Product directory path.")
    p_check.add_argument("--rev", help="Specific revision (e.g. r5).")
    p_check.add_argument("--diff", action="store_true", help="Generate red-highlighted diff.png vs previous revision.")
    p_check.add_argument("--diff-against", help="Explicit previous revision or PNG path.")
    p_check.add_argument("--allow-non-a4", action="store_true")
    p_check.add_argument("--require-vector", action="store_true")
    p_check.add_argument("--write", action="store_true", help="Write canonical verification.json if missing.")
    p_check.set_defaults(func=cmd_check)

    p_audit = sub.add_parser("audit", help="Run read-only validation + output audit across all products.")
    p_audit.set_defaults(func=cmd_audit)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
