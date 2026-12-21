#!/usr/bin/env python3
"""Convert clean black-and-white line-art raster images (PNG/JPG) to crisp vector SVG.

Absorbed open-source capabilities:
  - vtracer (MIT): preferred binary spline vectorizer when installed (Python module or CLI).
  - rembg (MIT): optional `--remove-bg` pre-pass for noisy factory photos when installed.
  - Auto whitespace cropping & speckle filtering so SVGs fill Typst boxes cleanly.
  - Built-in zero-dependency contour tracer fallback (PIL + numpy) when vtracer is absent.

Usage:
  python3 raster_to_svg.py input.png output.svg
  python3 raster_to_svg.py photo.jpg part-A.svg --remove-bg --autocrop
  python3 raster_to_svg.py input.png output.svg --backend vtracer|builtin|auto
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image


def _preprocess_image(
    src: Path,
    remove_bg: bool = False,
    autocrop: bool = True,
    threshold: int = 180,
    pad_px: int = 4,
) -> tuple[Image.Image, bool]:
    """Return preprocessed grayscale PIL image and whether rembg was applied."""
    img = Image.open(src).convert("RGBA")
    used_rembg = False

    if remove_bg:
        try:
            from rembg import remove as rembg_remove  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "rembg is not installed (run `pip install rembg` to use --remove-bg)."
            ) from exc
        img = rembg_remove(img).convert("RGBA")
        used_rembg = True

    # Composite onto pure white background
    white = Image.new("RGBA", img.size, (255, 255, 255, 255))
    gray = Image.alpha_composite(white, img).convert("L")

    if autocrop:
        arr = np.asarray(gray, dtype=np.uint8)
        ys, xs = np.nonzero(arr < threshold)
        if ys.size > 0 and xs.size > 0:
            x0 = max(0, int(xs.min()) - pad_px)
            y0 = max(0, int(ys.min()) - pad_px)
            x1 = min(gray.width, int(xs.max()) + 1 + pad_px)
            y1 = min(gray.height, int(ys.max()) + 1 + pad_px)
            gray = gray.crop((x0, y0, x1, y1))

    return gray, used_rembg


def _try_vtracer_py(src: Path, dst: Path, filter_speckle: int = 4) -> bool:
    try:
        import vtracer  # type: ignore
    except ImportError:
        return False
    vtracer.convert_image_to_svg_py(
        str(src),
        str(dst),
        colormode="binary",
        hierarchical="stacked",
        mode="spline",
        filter_speckle=filter_speckle,
        corner_threshold=60,
        length_threshold=4.0,
        splice_threshold=45,
        path_precision=2,
    )
    return True


def _try_vtracer_cli(src: Path, dst: Path, filter_speckle: int = 4) -> bool:
    exe = shutil.which("vtracer")
    if not exe:
        return False
    cmd = [
        exe,
        "--input",
        str(src),
        "--output",
        str(dst),
        "--colormode",
        "binary",
        "--mode",
        "spline",
        "--filter_speckle",
        str(filter_speckle),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return True


def _dp_simplify(pts: list[tuple[float, float]], eps: float) -> list[tuple[float, float]]:
    if len(pts) <= 2 or eps <= 0:
        return pts
    keep = [False] * len(pts)
    keep[0] = True
    keep[-1] = True
    stack = [(0, len(pts) - 1)]
    eps_sq = eps * eps

    while stack:
        a, b = stack.pop()
        if b - a <= 1:
            continue
        x1, y1 = pts[a]
        x2, y2 = pts[b]
        dx, dy = x2 - x1, y2 - y1
        denom = dx * dx + dy * dy
        max_d2 = -1.0
        idx = -1
        for i in range(a + 1, b):
            px, py = pts[i]
            if denom == 0.0:
                d2 = (px - x1) ** 2 + (py - y1) ** 2
            else:
                t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / denom))
                proj_x = x1 + t * dx
                proj_y = y1 + t * dy
                d2 = (px - proj_x) ** 2 + (py - proj_y) ** 2
            if d2 > max_d2:
                max_d2 = d2
                idx = i
        if max_d2 > eps_sq and idx != -1:
            keep[idx] = True
            stack.append((a, idx))
            stack.append((idx, b))

    return [p for p, k in zip(pts, keep) if k]


def _polygon_area(pts: list[tuple[float, float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    acc = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        acc += x1 * y2 - x2 * y1
    return abs(acc) * 0.5


def _builtin_trace(
    gray: Image.Image,
    dst: Path,
    threshold: int = 180,
    simplify: float = 0.75,
    min_area: float = 4.0,
) -> dict:
    w, h = gray.size
    mask = np.asarray(gray, dtype=np.uint8) < threshold

    padded = np.zeros((h + 2, w + 2), dtype=bool)
    padded[1:-1, 1:-1] = mask

    adj: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)

    ys, xs = np.nonzero(padded[1:-1, 1:-1] & ~padded[0:-2, 1:-1])
    for y, x in zip(ys.tolist(), xs.tolist()):
        adj[(x, y)].append((x + 1, y))
    ys, xs = np.nonzero(padded[1:-1, 1:-1] & ~padded[1:-1, 2:])
    for y, x in zip(ys.tolist(), xs.tolist()):
        adj[(x + 1, y)].append((x + 1, y + 1))
    ys, xs = np.nonzero(padded[1:-1, 1:-1] & ~padded[2:, 1:-1])
    for y, x in zip(ys.tolist(), xs.tolist()):
        adj[(x + 1, y + 1)].append((x, y + 1))
    ys, xs = np.nonzero(padded[1:-1, 1:-1] & ~padded[1:-1, 0:-2])
    for y, x in zip(ys.tolist(), xs.tolist()):
        adj[(x, y + 1)].append((x, y))

    loops: list[list[tuple[int, int]]] = []
    for start in list(adj.keys()):
        while adj[start]:
            nxt = adj[start].pop()
            loop = [start, nxt]
            curr = nxt
            while curr != start and adj[curr]:
                curr = adj[curr].pop()
                loop.append(curr)
            if len(loop) >= 4 and loop[-1] == start:
                loops.append(loop[:-1])

    path_cmds: list[str] = []
    kept_loops = 0
    for loop in loops:
        compact: list[tuple[float, float]] = []
        n = len(loop)
        for i in range(n):
            p0 = loop[(i - 1) % n]
            p1 = loop[i]
            p2 = loop[(i + 1) % n]
            if (p1[0] - p0[0]) * (p2[1] - p1[1]) != (p1[1] - p0[1]) * (p2[0] - p1[0]):
                compact.append((float(p1[0]), float(p1[1])))
        if len(compact) < 3 or _polygon_area(compact) < min_area:
            continue
        p_start = compact[0]
        far_i = max(
            range(1, len(compact)),
            key=lambda i: (compact[i][0] - p_start[0]) ** 2 + (compact[i][1] - p_start[1]) ** 2,
        )
        h1 = _dp_simplify(compact[: far_i + 1], simplify)
        h2 = _dp_simplify(compact[far_i:] + [p_start], simplify)
        simp = h1[:-1] + h2[:-1]
        if len(simp) < 3:
            continue
        kept_loops += 1
        pts_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in simp[1:])
        path_cmds.append(f"M{simp[0][0]:.1f},{simp[0][1]:.1f} L{pts_str} Z")

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">\n'
        f'  <path fill="#000000" fill-rule="evenodd" d="{" ".join(path_cmds)}"/>\n'
        f"</svg>\n"
    )
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(svg, encoding="utf-8")
    return {"backend": "builtin", "width": w, "height": h, "loops": kept_loops, "bytes": len(svg.encode("utf-8"))}


def convert(
    src: Path,
    dst: Path,
    backend: str = "auto",
    threshold: int = 180,
    simplify: float = 0.75,
    filter_speckle: int = 4,
    remove_bg: bool = False,
    autocrop: bool = True,
) -> dict:
    gray, used_rembg = _preprocess_image(
        src, remove_bg=remove_bg, autocrop=autocrop, threshold=threshold
    )

    if backend in ("auto", "vtracer"):
        with tempfile.TemporaryDirectory() as tmp:
            pre_png = Path(tmp) / "pre.png"
            gray.save(pre_png, format="PNG")
            if _try_vtracer_py(pre_png, dst, filter_speckle=filter_speckle):
                return {"backend": "vtracer-py", "rembg": used_rembg, "bytes": dst.stat().st_size}
            if _try_vtracer_cli(pre_png, dst, filter_speckle=filter_speckle):
                return {"backend": "vtracer-cli", "rembg": used_rembg, "bytes": dst.stat().st_size}
        if backend == "vtracer":
            raise RuntimeError("vtracer is not installed (run `pip install vtracer` or `brew install vtracer`).")

    info = _builtin_trace(gray, dst, threshold=threshold, simplify=simplify, min_area=float(filter_speckle))
    info["rembg"] = used_rembg
    return info


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Convert B&W line-art PNG/JPG to vector SVG.")
    parser.add_argument("input", help="Source raster image (PNG/JPG).")
    parser.add_argument("output", help="Destination SVG path.")
    parser.add_argument("--backend", choices=("auto", "vtracer", "builtin"), default="auto")
    parser.add_argument("--threshold", type=int, default=180, help="Luminance threshold (0-255).")
    parser.add_argument("--simplify", type=float, default=0.75, help="Douglas-Peucker tolerance in px.")
    parser.add_argument("--filter-speckle", type=int, default=4, help="Minimum speckle area/size to keep.")
    parser.add_argument("--remove-bg", action="store_true", help="Remove background via rembg before tracing.")
    parser.add_argument("--no-autocrop", action="store_true", help="Disable automatic whitespace cropping.")
    args = parser.parse_args(argv)

    src = Path(args.input).resolve()
    dst = Path(args.output).resolve()
    info = convert(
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


if __name__ == "__main__":
    raise SystemExit(main())
