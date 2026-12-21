#!/usr/bin/env python3
"""Read-only validator for ManualDesign product manuals (schema + business gates).

Usage:
  python3 scripts/validate_manual.py                 # validate all live manual.yaml under 0.products/
  python3 scripts/validate_manual.py <path-or-dir>   # validate specific manual.yaml or product dir
  python3 scripts/validate_manual.py --json          # emit machine-readable JSON report
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

import yaml


VALID_STATUSES = {"draft", "blocked", "approved"}
VALID_KINDS = {"assembly", "book"}
VALID_HW_ROLES = {"fastener", "tool", "component"}
LANG_RE = re.compile(r"^[a-z]{2}(-[A-Z]{2})?$")
REV_RE = re.compile(r"^r[1-9][0-9]*$")
# Parses display strings like "8 ×10 · 39 ×4" or "1 ×6 · 3 ×6"
HW_DISPLAY_RE = re.compile(r"(?<![A-Za-z0-9])([0-9]+)\s*[×x]\s*([0-9]+)")
BLOCKED_README_PATTERNS = (
    re.compile(r"no version is currently approved", re.I),
    re.compile(r"do not compile them for distribution", re.I),
    re.compile(r"do not print", re.I),
)
# Invisible zero-width spaces & stray control chars (inspired by textlint technical-writing preset)
INVISIBLE_CHAR_RE = re.compile(r"[\u200b-\u200d\ufeff\x00-\x08\x0b\x0c\x0e-\x1f]")
EN_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*")
STE_MAX_WORDS_PER_ACTION = 22


@dataclass
class Issue:
    severity: str  # "ERROR" | "WARN"
    code: str
    path: str
    message: str


def _is_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _infer_kind(data: dict[str, Any]) -> str:
    if data.get("kind") in VALID_KINDS:
        return data["kind"]
    if "sections" in data and "steps" not in data:
        return "book"
    return "assembly"


def _check_readme_status_conflict(product_dir: Path, doc_status: Any, issues: list[Issue]) -> None:
    readme = product_dir / "README.md"
    if not readme.is_file():
        return
    try:
        text = readme.read_text(encoding="utf-8")
    except OSError:
        return
    flagged = any(p.search(text) for p in BLOCKED_README_PATTERNS)
    if flagged and doc_status not in ("draft", "blocked"):
        issues.append(
            Issue(
                "ERROR",
                "STATUS_README_CONFLICT",
                "document.status",
                "README.md marks this product as unapproved/do-not-print, "
                f"but manual.yaml document.status is {doc_status!r} (expected 'blocked' or 'draft').",
            )
        )


def _check_latest_verification(product_dir: Path, issues: list[Issue]) -> None:
    out_dir = product_dir / "1-output"
    if not out_dir.is_dir():
        return
    revs = sorted(
        (d for d in out_dir.iterdir() if d.is_dir() and REV_RE.match(d.name)),
        key=lambda d: int(d.name[1:]),
    )
    if not revs:
        return
    latest = revs[-1]
    vpath = latest / "verification.json"
    if not vpath.is_file():
        issues.append(
            Issue(
                "WARN",
                "VERIFICATION_MISSING",
                f"1-output/{latest.name}/verification.json",
                f"Latest revision {latest.name} has no verification.json.",
            )
        )
        return
    try:
        vdata = json.loads(vpath.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        issues.append(
            Issue("ERROR", "VERIFICATION_INVALID_JSON", str(vpath.relative_to(product_dir)), str(exc))
        )
        return

    build_res = (vdata.get("build") or {}).get("result") or vdata.get("result")
    hw_rec = vdata.get("hardware_reconciliation")
    if isinstance(hw_rec, dict):
        null_items = [
            k
            for k, v in hw_rec.items()
            if isinstance(v, dict) and (v.get("packed") is None or v.get("unused") is None)
        ]
        if null_items and str(build_res).lower() == "pass":
            issues.append(
                Issue(
                    "ERROR",
                    "FALSE_PASS_VERIFICATION",
                    f"1-output/{latest.name}/verification.json",
                    f"verification.json reports result='pass' while hardware_reconciliation "
                    f"has null packed/unused for: {', '.join(null_items)}.",
                )
            )


def validate_manual(manual_path: Path, check_output: bool = True) -> dict[str, Any]:
    issues: list[Issue] = []
    product_dir = manual_path.parent

    try:
        raw = yaml.safe_load(manual_path.read_text(encoding="utf-8"))
    except Exception as exc:
        issues.append(Issue("ERROR", "YAML_PARSE_ERROR", str(manual_path), str(exc)))
        return {
            "product": product_dir.name,
            "path": str(manual_path),
            "kind": "unknown",
            "status": None,
            "errors": 1,
            "warnings": 0,
            "issues": [asdict(i) for i in issues],
        }

    if not isinstance(raw, dict):
        issues.append(Issue("ERROR", "ROOT_NOT_MAPPING", "$", "Top-level YAML must be a mapping."))
        return {
            "product": product_dir.name,
            "path": str(manual_path),
            "kind": "unknown",
            "status": None,
            "errors": 1,
            "warnings": 0,
            "issues": [asdict(i) for i in issues],
        }

    # 1. Schema version & kind
    if raw.get("schema_version") != 1:
        issues.append(
            Issue(
                "WARN",
                "LEGACY_SCHEMA_VERSION",
                "schema_version",
                "Missing 'schema_version: 1' (legacy format).",
            )
        )
    kind = _infer_kind(raw)
    if raw.get("kind") not in VALID_KINDS:
        issues.append(
            Issue(
                "WARN",
                "MISSING_KIND",
                "kind",
                f"Missing explicit 'kind' (inferred '{kind}').",
            )
        )

    # 2. Document metadata & status gate
    doc = raw.get("document")
    if not isinstance(doc, dict):
        issues.append(Issue("ERROR", "MISSING_DOCUMENT", "document", "Missing required 'document' block."))
        doc = {}

    for field in ("id", "model", "title", "language", "revision"):
        val = doc.get(field)
        if not isinstance(val, str) or not val.strip():
            sev = "ERROR" if field in ("title", "model") else "WARN"
            issues.append(Issue(sev, f"MISSING_DOC_{field.upper()}", f"document.{field}", f"Missing document.{field}."))

    if isinstance(doc.get("language"), str) and not LANG_RE.match(doc["language"]):
        issues.append(Issue("WARN", "INVALID_LANGUAGE", "document.language", f"Unexpected language code: {doc['language']!r}."))
    if isinstance(doc.get("revision"), str) and not REV_RE.match(doc["revision"]):
        issues.append(Issue("WARN", "INVALID_REVISION", "document.revision", f"Expected rN revision, got {doc['revision']!r}."))

    doc_status = doc.get("status")
    if doc_status not in VALID_STATUSES:
        issues.append(
            Issue(
                "ERROR",
                "INVALID_OR_MISSING_STATUS",
                "document.status",
                f"document.status must be one of {sorted(VALID_STATUSES)}, got {doc_status!r}.",
            )
        )
    _check_readme_status_conflict(product_dir, doc_status, issues)

    # Non-canonical top-level / doc notice aliases
    if "warning" in doc or "preparation" in doc:
        alias = "document.warning" if "warning" in doc else "document.preparation"
        issues.append(
            Issue("WARN", "NON_CANONICAL_NOTICE_KEY", alias, f"Use 'document.notice' instead of '{alias}'.")
        )
    if "notice" in raw or "configuration" in raw:
        issues.append(
            Issue("WARN", "TOP_LEVEL_DOC_META", "$", "Move top-level 'notice'/'configuration' into 'document.*'.")
        )

    # 3. Copywriting hygiene checks (absorbed from textlint + ASD-STE100)
    _check_copy_hygiene(raw, kind, str(doc.get("language") or "en"), issues)

    # 4. Kind-specific checks
    if kind == "book":
        _validate_book(raw, product_dir, issues)
    else:
        _validate_assembly(raw, product_dir, doc_status, issues)

    if check_output:
        _check_latest_verification(product_dir, issues)

    err_count = sum(1 for i in issues if i.severity == "ERROR")
    warn_count = sum(1 for i in issues if i.severity == "WARN")
    return {
        "product": product_dir.name,
        "path": str(manual_path),
        "kind": kind,
        "status": doc_status if doc_status in VALID_STATUSES else None,
        "errors": err_count,
        "warnings": warn_count,
        "issues": [asdict(i) for i in issues],
    }


def _walk_strings(node: Any, prefix: str = "$"):
    if isinstance(node, str):
        yield prefix, node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield from _walk_strings(v, f"{prefix}.{k}")
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            yield from _walk_strings(item, f"{prefix}[{idx}]")


def _check_copy_hygiene(raw: dict[str, Any], kind: str, language: str, issues: list[Issue]) -> None:
    """Zero-dependency prose hygiene checks absorbed from textlint and ASD-STE100."""
    for path, text in _walk_strings(raw):
        if INVISIBLE_CHAR_RE.search(text):
            issues.append(
                Issue(
                    "WARN",
                    "COPY_INVISIBLE_CHAR",
                    path,
                    "Contains invisible zero-width space or stray control character (often copied from chat/Excel).",
                )
            )

    if kind == "assembly" and language.lower().startswith("en"):
        steps = raw.get("steps")
        if isinstance(steps, list):
            for idx, step in enumerate(steps):
                if not isinstance(step, dict):
                    continue
                actions = step.get("actions") if isinstance(step.get("actions"), list) else step.get("items")
                if not isinstance(actions, list):
                    continue
                for aidx, action in enumerate(actions):
                    if not isinstance(action, str):
                        continue
                    words = EN_WORD_RE.findall(action)
                    if len(words) > STE_MAX_WORDS_PER_ACTION:
                        issues.append(
                            Issue(
                                "WARN",
                                "COPY_STE_WORDY_STEP",
                                f"steps[{idx}].actions[{aidx}]",
                                f"English step action has {len(words)} words (recommended <= {STE_MAX_WORDS_PER_ACTION} "
                                "per ASD-STE100 for non-native readers & single-page A4 fit).",
                            )
                        )


def _validate_book(raw: dict[str, Any], product_dir: Path, issues: list[Issue]) -> None:
    sections = raw.get("sections")
    if not isinstance(sections, list) or not sections:
        issues.append(Issue("ERROR", "MISSING_SECTIONS", "sections", "Book manual requires non-empty 'sections'."))
        return
    for idx, sec in enumerate(sections):
        if not isinstance(sec, dict):
            issues.append(Issue("ERROR", "INVALID_SECTION", f"sections[{idx}]", "Section must be a mapping."))
            continue
        img = sec.get("image")
        if isinstance(img, dict) and isinstance(img.get("src"), str):
            asset = product_dir / img["src"]
            if not asset.is_file():
                issues.append(
                    Issue("ERROR", "MISSING_ASSET", f"sections[{idx}].image.src", f"Asset not found: {img['src']}")
                )


def _validate_assembly(
    raw: dict[str, Any],
    product_dir: Path,
    doc_status: Any,
    issues: list[Issue],
) -> None:
    if "accessories" in raw or "tools" in raw:
        issues.append(
            Issue(
                "WARN",
                "SPLIT_INVENTORY_TABLES",
                "$",
                "Merge 'accessories' into 'parts' (category: accessory) and 'tools' into 'hardware' (role: tool).",
            )
        )
    if "compact_steps" in raw:
        issues.append(
            Issue(
                "WARN",
                "DUPLICATE_COMPACT_STEPS",
                "compact_steps",
                "Duplicate 'compact_steps' alongside 'steps' risks text drift.",
            )
        )

    # Collect part IDs
    part_ids: dict[str, int] = {}
    for bucket in ("parts", "accessories"):
        items = raw.get(bucket)
        if items is None:
            if bucket == "parts":
                issues.append(Issue("ERROR", "MISSING_PARTS", "parts", "Assembly manual requires 'parts' list."))
            continue
        if not isinstance(items, list):
            issues.append(Issue("ERROR", "INVALID_PARTS", bucket, f"'{bucket}' must be a list."))
            continue
        for idx, item in enumerate(items):
            if not isinstance(item, dict) or "id" not in item:
                issues.append(Issue("ERROR", "INVALID_PART_ITEM", f"{bucket}[{idx}]", "Part item requires 'id'."))
                continue
            pid = str(item["id"])
            if pid in part_ids:
                issues.append(Issue("ERROR", "DUPLICATE_PART_ID", f"{bucket}[{idx}].id", f"Duplicate part id {pid!r}."))
            qty = item.get("qty")
            if not _is_int(qty) or qty < 1:
                issues.append(Issue("ERROR", "INVALID_PART_QTY", f"{bucket}[{idx}].qty", f"Part {pid!r} qty must be positive int."))
            else:
                part_ids[pid] = qty
            if not item.get("name"):
                issues.append(Issue("WARN", "MISSING_PART_NAME", f"{bucket}[{idx}].name", f"Part {pid!r} is missing 'name'."))

    # Collect hardware & check 3-number reconciliation
    hw_items = raw.get("hardware")
    hw_map: dict[str, dict[str, Any]] = {}
    if not isinstance(hw_items, list):
        issues.append(Issue("ERROR", "MISSING_HARDWARE", "hardware", "Assembly manual requires 'hardware' list."))
        hw_items = []

    is_approved = doc_status == "approved"
    for idx, hw in enumerate(hw_items):
        if not isinstance(hw, dict) or "id" not in hw:
            issues.append(Issue("ERROR", "INVALID_HARDWARE_ITEM", f"hardware[{idx}]", "Hardware item requires 'id'."))
            continue
        hid = str(hw["id"])
        if hid in hw_map:
            issues.append(Issue("ERROR", "DUPLICATE_HARDWARE_ID", f"hardware[{idx}].id", f"Duplicate hardware id {hid!r}."))
        hw_map[hid] = hw

        role = hw.get("role", "fastener")
        if role not in VALID_HW_ROLES:
            issues.append(Issue("ERROR", "INVALID_HARDWARE_ROLE", f"hardware[{idx}].role", f"Invalid role {role!r}."))
        name_lower = str(hw.get("name", "")).lower()
        looks_like_tool = role == "tool" or any(k in name_lower for k in ("hex key", "spanner", "screwdriver", "wrench"))

        has_triad = all(k in hw for k in ("packed", "installed", "unused"))
        if not has_triad:
            issues.append(
                Issue(
                    "ERROR" if is_approved else "WARN",
                    "MISSING_RECONCILIATION_FIELDS",
                    f"hardware[{idx}]",
                    f"Hardware {hid!r} ({hw.get('name', '?')}) lacks explicit packed/installed/unused triad.",
                )
            )
        else:
            packed, installed, unused = hw["packed"], hw["installed"], hw["unused"]
            if packed is None or installed is None or unused is None:
                if not looks_like_tool:
                    issues.append(
                        Issue(
                            "ERROR" if is_approved else "WARN",
                            "INCOMPLETE_RECONCILIATION",
                            f"hardware[{idx}]",
                            f"Hardware {hid!r} ({hw.get('name', '?')}) has null packed/installed/unused "
                            f"(packed={packed}, installed={installed}, unused={unused}).",
                        )
                    )
            elif _is_int(packed) and _is_int(installed) and _is_int(unused):
                if packed != installed + unused:
                    issues.append(
                        Issue(
                            "ERROR",
                            "HARDWARE_MATH_MISMATCH",
                            f"hardware[{idx}]",
                            f"Hardware {hid!r} ({hw.get('name', '?')}): packed({packed}) != installed({installed}) + unused({unused}).",
                        )
                    )
            else:
                issues.append(
                    Issue(
                        "ERROR",
                        "INVALID_RECONCILIATION_TYPE",
                        f"hardware[{idx}]",
                        f"Hardware {hid!r}: packed/installed/unused must be integers or null.",
                    )
                )

    # Validate steps & aggregate step hardware usage
    steps = raw.get("steps")
    if not isinstance(steps, list) or not steps:
        issues.append(Issue("ERROR", "MISSING_STEPS", "steps", "Assembly manual requires non-empty 'steps'."))
        steps = []

    step_hw_totals: dict[str, int] = {}
    has_structured_step_hw = False

    for idx, step in enumerate(steps):
        if not isinstance(step, dict):
            issues.append(Issue("ERROR", "INVALID_STEP", f"steps[{idx}]", "Step must be a mapping."))
            continue
        if not step.get("title"):
            issues.append(Issue("ERROR", "MISSING_STEP_TITLE", f"steps[{idx}].title", "Step requires 'title'."))

        if "actions" not in step:
            if "items" in step:
                issues.append(Issue("WARN", "NON_CANONICAL_ACTIONS_KEY", f"steps[{idx}].items", "Use 'actions' instead of 'items'."))
            else:
                issues.append(Issue("ERROR", "MISSING_STEP_ACTIONS", f"steps[{idx}].actions", "Step requires 'actions' list."))

        if "note" in step and "warning" not in step:
            issues.append(Issue("WARN", "NON_CANONICAL_WARNING_KEY", f"steps[{idx}].note", "Use 'warning' instead of 'note'."))

        # Check structured hardware/parts usage
        if isinstance(step.get("hardware"), dict):
            has_structured_step_hw = True
            for k, v in step["hardware"].items():
                sk = str(k)
                if sk not in hw_map:
                    issues.append(Issue("ERROR", "UNKNOWN_HARDWARE_REF", f"steps[{idx}].hardware.{sk}", f"Hardware id {sk!r} not in hardware list."))
                elif _is_int(v):
                    step_hw_totals[sk] = step_hw_totals.get(sk, 0) + v
        elif isinstance(step.get("hardware"), str):
            issues.append(
                Issue("WARN", "UNSTRUCTURED_STEP_HARDWARE", f"steps[{idx}].hardware", "Step hardware is a display string; prefer structured {id: qty} map.")
            )
            for hid, cnt in HW_DISPLAY_RE.findall(step["hardware"]):
                has_structured_step_hw = True
                if hid not in hw_map:
                    issues.append(Issue("ERROR", "UNKNOWN_HARDWARE_REF", f"steps[{idx}].hardware", f"Hardware id {hid!r} in display string not in hardware list."))
                else:
                    step_hw_totals[hid] = step_hw_totals.get(hid, 0) + int(cnt)

        if isinstance(step.get("parts"), dict):
            for k in step["parts"]:
                sk = str(k)
                if sk not in part_ids:
                    issues.append(Issue("ERROR", "UNKNOWN_PART_REF", f"steps[{idx}].parts.{sk}", f"Part id {sk!r} not in parts list."))

        if isinstance(step.get("use"), dict):
            has_structured_step_hw = True
            issues.append(Issue("WARN", "NON_CANONICAL_USE_KEY", f"steps[{idx}].use", "Split 'use' into 'parts' and 'hardware' maps."))
            for k, v in step["use"].items():
                sk = str(k)
                if sk in hw_map and _is_int(v):
                    step_hw_totals[sk] = step_hw_totals.get(sk, 0) + v
                elif sk not in part_ids and sk not in hw_map:
                    issues.append(Issue("ERROR", "UNKNOWN_REF_IN_USE", f"steps[{idx}].use.{sk}", f"ID {sk!r} not found in parts or hardware."))

    # Cross-check step totals against hardware inventory
    if has_structured_step_hw:
        for hid, used in sorted(step_hw_totals.items()):
            hw = hw_map[hid]
            packed = hw.get("packed") if "packed" in hw else hw.get("qty")
            installed = hw.get("installed")
            if _is_int(packed) and used > packed:
                issues.append(
                    Issue(
                        "ERROR",
                        "STEP_USAGE_EXCEEDS_PACKED",
                        f"hardware[{hid}]",
                        f"Hardware {hid!r} ({hw.get('name', '?')}): steps sum to {used}, exceeding packed/qty ({packed}).",
                    )
                )
            if _is_int(installed) and used != installed:
                issues.append(
                    Issue(
                        "ERROR",
                        "STEP_USAGE_MISMATCH_INSTALLED",
                        f"hardware[{hid}]",
                        f"Hardware {hid!r} ({hw.get('name', '?')}): steps sum to {used}, but hardware.installed is {installed}.",
                    )
                )

    # Provenance relative file path check
    prov = raw.get("provenance")
    if isinstance(prov, dict):
        sv = prov.get("source_video")
        if isinstance(sv, str) and sv and not sv.startswith(("http://", "https://")):
            resolved = (product_dir / sv).resolve()
            if not resolved.exists():
                issues.append(
                    Issue(
                        "WARN",
                        "BROKEN_PROVENANCE_PATH",
                        "provenance.source_video",
                        f"Referenced source_video does not exist: {sv}",
                    )
                )


def discover_manuals(root: Path) -> list[Path]:
    pdir = root / "0.products"
    if not pdir.is_dir():
        return []
    return sorted(pdir.glob("*/manual.yaml"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate ManualDesign manual.yaml files (read-only).")
    parser.add_argument("targets", nargs="*", help="manual.yaml paths or product directories (defaults to all live manuals).")
    parser.add_argument("--json", action="store_true", help="Output JSON report.")
    parser.add_argument("--no-output-check", action="store_true", help="Skip 1-output/rN/verification.json check.")
    args = parser.parse_args(argv)

    root = Path.cwd().resolve()
    if args.targets:
        manuals: list[Path] = []
        for t in args.targets:
            p = Path(t)
            if p.is_dir():
                p = p / "manual.yaml"
            manuals.append(p.resolve())
    else:
        manuals = discover_manuals(root)

    results = [validate_manual(m, check_output=not args.no_output_check) for m in manuals]

    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        total_err = sum(r["errors"] for r in results)
        total_warn = sum(r["warnings"] for r in results)
        print(f"Validated {len(results)} live manuals: {total_err} ERROR(s), {total_warn} WARN(s)\n")
        for r in results:
            tag = "PASS" if r["errors"] == 0 else "FAIL"
            print(f"[{tag}] {r['product']} (kind={r['kind']}, status={r['status']}, err={r['errors']}, warn={r['warnings']})")
            for iss in r["issues"]:
                print(f"  - {iss['severity']:<5} {iss['code']} ({iss['path']}): {iss['message']}")
            print()

    return 1 if any(r["errors"] > 0 for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
