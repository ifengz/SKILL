// ManualDesign — Universal Vector Primitives (Product-Independent)
// Auto-synced to _lib/primitives.typ by press.py build.
// Import with: #import "_lib/primitives.typ": *
#import "tokens.typ": *

// 1. Unified Callout Badges (usable inline in prose, tables, or custom diagram overlays)
#let badge-part(id, size: 4.0mm, format: "a4") = {
  let f = get-fmt(format)
  box(baseline: 20%,
    circle(radius: size / 2, fill: C.white, stroke: B.mid + C.ink, inset: 0pt,
      align(center + horizon, text(size: f.t5, weight: "bold", fill: C.ink, top-edge: "cap-height", str(id)))))
}

#let badge-hw(id, width: 5.4mm, height: 3.8mm, format: "a4") = {
  let f = get-fmt(format)
  box(width: width, height: height, radius: height / 2, fill: C.white, stroke: B.mid + C.ink, baseline: 18%,
    align(center + horizon, text(size: f.t5, weight: "bold", fill: C.ink, top-edge: "cap-height", str(id))))
}

#let badge-tool(id, width: 5.4mm, height: 3.8mm, format: "a4") = {
  let f = get-fmt(format)
  box(width: width, height: height, radius: height / 2, fill: C.white,
    stroke: (paint: C.muted, thickness: B.mid, dash: "densely-dashed"), baseline: 18%,
    align(center + horizon, text(size: f.t5, weight: "bold", fill: C.muted, top-edge: "cap-height", str(id))))
}

#let badge-step(n, size: 4.4mm, format: "a4") = {
  let f = get-fmt(format)
  box(baseline: 20%,
    circle(radius: size / 2, fill: C.ink, inset: 0pt,
      align(center + horizon, text(size: f.t5, weight: "bold", fill: C.white, top-edge: "cap-height", str(n)))))
}

// 2. Standard Action Arrows & Alignment Guides (rotatable to any angle)
#let arrow-straight(length: 9mm, angle: 0deg, hollow: true) = {
  let h = 3.4mm
  let head = calc.min(3.2mm, length * 0.42)
  let tail = length - head
  let st = 0.85pt + C.ink
  let fl = if hollow { C.white } else { C.ink }
  rotate(angle, reflow: true, box(width: length, height: h, {
    polygon(
      (0pt, h * 0.34),
      (tail, h * 0.34),
      (tail, 0pt),
      (length, h * 0.5),
      (tail, h),
      (tail, h * 0.66),
      (0pt, h * 0.66),
      fill: fl,
      stroke: (paint: C.ink, thickness: 0.75pt, join: "round"),
    )
  }))
}

#let arrow-dual(length: 12mm, angle: 0deg) = {
  let h = 3.2mm
  let head = 2.4mm
  rotate(angle, reflow: true, box(width: length, height: h, {
    place(top + left, line(start: (head * 0.6, h * 0.5), end: (length - head * 0.6, h * 0.5),
      stroke: (paint: C.ink, thickness: 0.85pt, cap: "round")))
    polygon((0pt, h * 0.5), (head, 0.2mm), (head, h - 0.2mm), fill: C.ink)
    polygon((length, h * 0.5), (length - head, 0.2mm), (length - head, h - 0.2mm), fill: C.ink)
  }))
}

#let arrow-rotate(size: 7mm, cw: true) = {
  let r = size * 0.38
  let cx = size * 0.5
  let cy = size * 0.5
  let pts = range(0, 19).map(i => {
    let deg = if cw { -140 + i * 13 } else { -40 - i * 13 }
    let rad = deg * calc.pi / 180
    (cx + r * calc.cos(rad), cy + r * calc.sin(rad))
  })
  let tip = pts.last()
  let prev = pts.at(pts.len() - 2)
  let dx = tip.at(0) - prev.at(0)
  let dy = tip.at(1) - prev.at(1)
  let mag = calc.max(0.001mm, calc.sqrt(calc.pow(dx / 1mm, 2) + calc.pow(dy / 1mm, 2)) * 1mm)
  let ux = dx / mag
  let uy = dy / mag
  let ah = size * 0.24
  let aw = size * 0.14
  box(width: size, height: size, {
    place(top + left, curve(
      stroke: (paint: C.ink, thickness: 0.8pt, cap: "round", join: "round"),
      curve.move(pts.first()),
      ..pts.slice(1).map(p => curve.line(p)),
    ))
    place(top + left, polygon(
      (tip.at(0) + ux * ah * 0.5, tip.at(1) + uy * ah * 0.5),
      (tip.at(0) - ux * ah - uy * aw, tip.at(1) - uy * ah + ux * aw),
      (tip.at(0) - ux * ah + uy * aw, tip.at(1) - uy * ah - ux * aw),
      fill: C.ink,
    ))
  })
}

#let dashed-guide(length: 12mm, angle: 0deg) = {
  rotate(angle, reflow: true, box(width: length, height: 1mm,
    place(horizon + left, line(start: (0pt, 0pt), end: (length, 0pt),
      stroke: (paint: C.ink, thickness: 0.6pt, dash: (2pt, 1.8pt))))))
}

// 3. Universal Safety & Verification Symbols (B&W print-safe)
#let icon-check(size: 3.6mm) = box(width: size, height: size, baseline: 18%, {
  place(center + horizon, circle(radius: size * 0.45, fill: C.white, stroke: 0.75pt + C.ink))
  place(top + left, curve(
    stroke: (paint: C.ink, thickness: 0.85pt, cap: "round", join: "round"),
    curve.move((size * 0.26, size * 0.52)),
    curve.line((size * 0.44, size * 0.70)),
    curve.line((size * 0.75, size * 0.34)),
  ))
})

#let icon-cross(size: 3.6mm) = box(width: size, height: size, baseline: 18%, {
  place(center + horizon, circle(radius: size * 0.45, fill: C.white, stroke: 0.75pt + C.ink))
  place(top + left, line(start: (size * 0.30, size * 0.30), end: (size * 0.70, size * 0.70),
    stroke: (paint: C.ink, thickness: 0.85pt, cap: "round")))
  place(top + left, line(start: (size * 0.70, size * 0.30), end: (size * 0.30, size * 0.70),
    stroke: (paint: C.ink, thickness: 0.85pt, cap: "round")))
})

#let icon-warn(size: 3.4mm) = box(width: size, height: size, baseline: 18%, {
  polygon(
    (size * 0.5, size * 0.08),
    (size * 0.94, size * 0.88),
    (size * 0.06, size * 0.88),
    stroke: (paint: C.ink, thickness: 0.75pt, join: "round"),
    fill: C.white,
  )
  place(top + left, line(start: (size * 0.5, size * 0.34), end: (size * 0.5, size * 0.62),
    stroke: (paint: C.ink, thickness: 0.75pt, cap: "round")))
  place(top + left, dx: size * 0.5 - 0.3mm, dy: size * 0.72 - 0.3mm, circle(radius: 0.3mm, fill: C.ink))
})

#let icon-info(size: 3.2mm) = box(width: size, height: size, baseline: 18%, {
  place(center + horizon, circle(radius: size * 0.44, fill: C.surface, stroke: B.thin + C.ink))
  place(top + left, dx: size * 0.5 - 0.28mm, dy: size * 0.28 - 0.28mm, circle(radius: 0.28mm, fill: C.ink))
  place(top + left, line(start: (size * 0.5, size * 0.44), end: (size * 0.5, size * 0.74),
    stroke: (paint: C.ink, thickness: 0.7pt, cap: "round")))
})
