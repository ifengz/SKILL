// ManualDesign — Full-Page Flex Layout System
// Every page fills 100% of its printable canvas using 1fr flex frames (zero dead void, zero overflow).
#import "tokens.typ": *

// Internal helpers
#let _img(path, width: auto, height: auto) = {
  let p = if str(path).starts-with("/") { str(path) } else { "/" + str(path) }
  image(p, width: width, height: height, fit: "contain")
}

#let warn-tri(size: 3.4mm) = box(width: size, height: size, baseline: 18%, {
  polygon(
    (size * 0.5, size * 0.08),
    (size * 0.94, size * 0.88),
    (size * 0.06, size * 0.88),
    stroke: (paint: C.ink, thickness: 0.75pt, join: "round"),
    fill: C.white,
  )
  place(top + left, line(start: (size * 0.5, size * 0.34), end: (size * 0.5, size * 0.62), stroke: (paint: C.ink, thickness: 0.75pt, cap: "round")))
  place(top + left, dx: size * 0.5 - 0.3mm, dy: size * 0.72 - 0.3mm, circle(radius: 0.3mm, fill: C.ink))
})

#let tip-dot(size: 3.2mm) = box(width: size, height: size, baseline: 18%, {
  place(center + horizon, circle(radius: size * 0.44, fill: C.surface, stroke: B.thin + C.ink))
  place(top + left, dx: size * 0.5 - 0.28mm, dy: size * 0.28 - 0.28mm, circle(radius: 0.28mm, fill: C.ink))
  place(top + left, line(start: (size * 0.5, size * 0.44), end: (size * 0.5, size * 0.74), stroke: (paint: C.ink, thickness: 0.7pt, cap: "round")))
})

// 1. Document Setup (Single-page A4 OR Multi-page A5/A4 Booklet)
#let manual-doc(
  format: "a4",
  booklet: false,
  brand: "",
  model: "",
  title: "",
  rev: "r1",
  body,
) = {
  let f = get-fmt(format)
  set document(title: title, author: brand)
  set text(font: ("Inter", "Helvetica Neue", "Arial"), size: f.t4, fill: C.body, lang: "en",
    top-edge: 0.78em, bottom-edge: "baseline", number-width: "tabular")
  set par(leading: f.leading, spacing: 0pt, justify: false)
  set block(spacing: 0pt)
  set page(
    width: f.width,
    height: f.height,
    margin: (
      x: if booklet { f.margin-x } else { 10mm },
      top: if booklet { f.margin-top } else { 8.5mm },
      bottom: if booklet { f.margin-bottom } else { 8.5mm },
    ),
    fill: C.white,
    header: if booklet {
      context {
        if counter(page).get().first() > 1 {
          block(width: 100%, stroke: (bottom: B.thin + C.rule), inset: (bottom: S.s1),
            grid(columns: (1fr, auto), align: horizon,
              text(size: f.t5, weight: "semibold", tracking: 0.08em, fill: C.ink,
                upper(if brand != "" { brand + "  ·  " + model } else { model })),
              text(size: f.t5, weight: "medium", fill: C.muted, title),
            ),
          )
        }
      }
    } else { none },
    footer: if booklet {
      context {
        if counter(page).get().first() > 1 {
          let cur = counter(page).get().first()
          let tot = counter(page).final().first()
          block(width: 100%, stroke: (top: B.thin + C.rule), inset: (top: S.s1),
            grid(columns: (1fr, auto), align: horizon,
              text(size: f.t5, weight: "medium", fill: C.muted, model + "  ·  " + rev),
              text(size: f.t5, weight: "semibold", fill: C.ink, str(cur) + " / " + str(tot)),
            ),
          )
        }
      }
    } else { none },
  )
  body
}

// 2. Full-Page Flex Frame (guarantees 100% canvas utilization, zero bottom dead space)
#let page-frame(top: none, body, bottom: none, gap: 2.4mm) = {
  let rows = ()
  let items = ()
  if top != none { rows.push(auto); items.push(top) }
  rows.push(1fr); items.push(body)
  if bottom != none { rows.push(auto); items.push(bottom) }
  block(width: 100%, height: 100%, breakable: false,
    grid(columns: (1fr,), rows: rows, row-gutter: gap, ..items),
  )
}

// 3. Cover Page (Multi-page Booklet Page 1 — full-height 1fr hero)
#let cover-page(
  format: "a5",
  brand: "",
  guide: "USER MANUAL",
  model: "",
  title: "",
  subtitle: none,
  hero: none,
  warning: none,
  meta: (),
  rev: "r1",
) = {
  let f = get-fmt(format)
  page-frame(
    gap: S.s3,
    top: block(width: 100%, stroke: (top: B.heavy + C.ink), inset: (top: S.s2), {
      grid(columns: (1fr, auto), align: horizon,
        text(size: f.t5, weight: "bold", tracking: 0.12em, fill: C.ink,
          upper(if brand != "" { brand + "  |  " + guide } else { guide })),
        if model != "" {
          box(fill: C.surface, stroke: B.thin + C.rule, radius: B.radius, inset: (x: S.s1, y: 0.8mm),
            text(size: f.t5, weight: "semibold", fill: C.ink, model))
        },
      )
      v(S.s2)
      text(size: f.t1, weight: "bold", tracking: -0.02em, fill: C.ink, title)
      if subtitle not in (none, "") {
        v(S.s1)
        text(size: f.t4, fill: C.muted, subtitle)
      }
    }),
    if hero != none {
      block(width: 100%, height: 100%, fill: C.white, inset: S.s1,
        align(center + horizon, _img(hero, width: 100%, height: 100%)))
    } else { box() },
    bottom: block(width: 100%, {
      if warning not in (none, "") {
        block(width: 100%, fill: C.surface, stroke: B.mid + C.ink, radius: B.radius, inset: S.s2,
          grid(columns: (auto, 1fr), column-gutter: S.s1, align: horizon,
            warn-tri(),
            text(size: f.t4, weight: "semibold", fill: C.ink, warning),
          ),
        )
        v(S.s2)
      }
      if meta.len() > 0 {
        block(width: 100%, stroke: (top: B.mid + C.ink, bottom: B.thin + C.rule), inset: (y: S.s2),
          grid(
            columns: (1fr,) * meta.len(),
            column-gutter: S.s2,
            ..meta.map(((k, val)) => {
              text(size: f.t5, weight: "semibold", tracking: 0.06em, fill: C.muted, upper(k))
              linebreak()
              v(0.6mm)
              text(size: f.t4, weight: "semibold", fill: C.ink, val)
            }),
          ),
        )
      }
      v(S.s1)
      grid(columns: (1fr, auto),
        text(size: f.t5, fill: C.muted, "Keep this manual for future reference."),
        text(size: f.t5, weight: "medium", fill: C.muted, model + "  ·  " + rev),
      )
    }),
  )
  pagebreak()
}

// 4. Compact Single-Page Sheet Header (A4)
#let sheet-header(
  format: "a4",
  brand: "",
  guide: "ASSEMBLY GUIDE",
  model: "",
  title: "",
  subtitle: none,
  notice: none,
  hero: none,
) = {
  let f = get-fmt(format)
  block(width: 100%, stroke: (top: 1.0pt + C.ink), inset: (top: 2.2mm), {
    grid(
      columns: if hero == none { (1fr,) } else { (1fr, 44mm) },
      column-gutter: S.s2, align: horizon,
      stack(dir: ttb, spacing: 1.4mm,
        {
          let kicker = upper(if brand != "" { brand + "  |  " + guide } else { guide })
          let kicker-full = if model != "" { kicker + "  ·  " + model } else { kicker }
          text(size: f.t5, weight: "bold", tracking: 0.09em, fill: C.ink, kicker-full)
        },
        text(size: f.t1, weight: "bold", tracking: -0.02em, fill: C.ink, title),
        ..if subtitle not in (none, "") {
          (text(size: f.t4, fill: C.muted, subtitle),)
        } else { () },
      ),
      ..if hero != none {
        (box(width: 100%, height: 20mm, align(right + horizon, _img(hero, width: 100%, height: 20mm))),)
      } else { () },
    )
    if notice not in (none, "") {
      v(1.8mm)
      text(size: f.t5, weight: "regular", fill: C.muted, notice)
    }
  })
}

// 5. Section Bar (Unified UI Section Header)
#let section-bar(num: none, title: "", subtitle: none, format: "a5") = {
  let f = get-fmt(format)
  block(width: 100%, stroke: (bottom: B.mid + C.ink), inset: (bottom: 1.4mm),
    grid(
      columns: if num != none { (auto, 1fr) } else { (1fr,) },
      column-gutter: S.s1, align: horizon,
      ..if num != none {
        (box(fill: C.ink, radius: B.radius, inset: (x: 1.8mm, y: 0.7mm),
          text(size: f.t5, weight: "bold", fill: C.white, str(num))),)
      } else { () },
      {
        text(size: f.t2, weight: "bold", tracking: -0.01em, fill: C.ink, title)
        if subtitle not in (none, "") {
          h(S.s2)
          text(size: f.t5, weight: "medium", fill: C.muted, subtitle)
        }
      },
    ),
  )
}

// 6. Auto-Scaling Diagram Canvas with Unified Vector Callouts (○ A-Z / ▭ 1-N) & Optional Loupe
#let diagram(src, marks: (), loupe: none, height: 100%, caption: none, format: "a4") = {
  let f = get-fmt(format)
  let body = layout(area => {
    let p = if str(src).starts-with("/") { str(src) } else { "/" + str(src) }
    let nat = measure(image(p))
    let max-h = if height == 100% or height == auto { area.height } else { calc.min(area.height, height) }
    let sc = calc.min(area.width / nat.width, max-h / nat.height)
    let w = nat.width * sc
    let h = nat.height * sc
    let canvas = block(width: w, height: h, {
      place(top + left, image(p, width: w, height: h))
      for mk in marks {
        let x = mk.x * w
        let y = mk.y * h
        if "to" in mk {
          let tx = mk.to.at(0) * w
          let ty = mk.to.at(1) * h
          place(top + left, dx: x, dy: y, line(end: (tx - x, ty - y), stroke: 1.6pt + C.white))
          place(top + left, dx: x, dy: y, line(end: (tx - x, ty - y), stroke: B.thin + C.ink))
          place(top + left, dx: tx - 0.65mm, dy: ty - 0.65mm,
            circle(radius: 0.65mm, fill: C.ink, stroke: 0.5pt + C.white))
        }
        let is-cap = "caption" in mk
        let label-txt = text(size: f.t5, weight: "bold", fill: C.ink, top-edge: "cap-height",
          if is-cap { mk.caption } else { str(mk.id) })
        let is-num = (not is-cap) and (str(mk.id).match(regex("^[0-9]+$")) != none)
        let badge = if is-cap {
          box(fill: C.white, stroke: B.thin + C.rule, radius: 0.8mm, inset: (x: 1.0mm, y: 0.5mm), label-txt)
        } else if is-num {
          box(width: 5.4mm, height: 3.8mm, radius: 1.9mm, fill: C.white, stroke: B.mid + C.ink,
            align(center + horizon, label-txt))
        } else {
          circle(radius: 2.0mm, fill: C.white, stroke: B.mid + C.ink, inset: 0pt,
            align(center + horizon, label-txt))
        }
        let b = measure(badge)
        place(top + left, dx: x - b.width / 2, dy: y - b.height / 2, badge)
      }
    })
    block(width: area.width, height: max-h, {
      align(center + horizon, canvas)
      if loupe != none {
        let sz = loupe.at("size", default: 19mm)
        let al = loupe.at("align", default: top + right)
        place(al, dx: loupe.at("dx", default: -1mm), dy: loupe.at("dy", default: 0.5mm),
          box(width: sz, height: sz, radius: sz / 2, fill: C.white, stroke: B.mid + C.ink, inset: 1.5mm, clip: true,
            align(center + horizon, _img(loupe.src, width: sz - 3mm, height: sz - 3mm))))
      }
    })
  })
  if caption not in (none, "") {
    grid(columns: (1fr,), rows: (1fr, auto), row-gutter: 1mm,
      body,
      align(center, text(size: f.t5, weight: "medium", fill: C.muted, caption)),
    )
  } else {
    body
  }
}

// 7. Unified UI BOM Grid (Parts ○ A-Z + Hardware/Tools ▭ 1-N)
#let bom-grid(
  parts: (),
  hardware: (),
  part-cols: auto,
  hw-cols: 3,
  part-height: 17mm,
  hw-height: 7.2mm,
  format: "a4",
) = {
  let f = get-fmt(format)
  block(width: 100%, stroke: (top: 0.5pt + C.rule, bottom: 0.5pt + C.rule), breakable: false, {
    if parts.len() > 0 {
      let cols = if part-cols == auto { calc.min(parts.len(), 6) } else { part-cols }
      let rows = calc.ceil(parts.len() / cols)
      grid(
        columns: (1fr,) * cols,
        stroke: (x, y) => (
          top: if y != 0 { B.thin + C.rule } else { none },
          left: if x != 0 { B.thin + C.rule } else { none },
        ),
        ..parts.map(p => block(width: 100%, height: part-height, inset: (x: 1.8mm, y: 1.2mm),
          layout(area => {
            let name-line = align(center, text(size: f.t5, weight: "medium", fill: C.body, p.name))
            let name-h = measure(name-line, width: area.width).height
            let free = calc.max(6mm, area.height - name-h - 1.2mm)
            box(width: 100%, height: 100%, {
              place(top + left, circle(radius: 1.9mm, fill: C.white, stroke: B.mid + C.ink, inset: 0pt,
                align(center + horizon, text(size: f.t5, weight: "bold", fill: C.ink, top-edge: "cap-height", str(p.id)))))
              place(top + right, dy: 0.4mm, text(size: f.t5, weight: "semibold", fill: C.muted, "×" + str(p.qty)))
              if p.at("img", default: none) != none {
                place(top + center, dy: 0.6mm,
                  box(width: calc.max(8mm, area.width - 10mm), height: free - 0.6mm,
                    align(center + horizon, _img(p.img, width: 100%, height: free - 0.6mm))))
              }
              place(bottom + center, name-line)
            })
          }),
        )),
      )
    }
    if hardware.len() > 0 {
      let cols = calc.min(hardware.len(), hw-cols)
      grid(
        columns: (1fr,) * cols,
        stroke: (x, y) => (
          top: B.thin + C.rule,
          left: if x != 0 { B.thin + C.rule } else { none },
        ),
        ..hardware.map(h => {
          let is-tool = h.at("tool", default: false)
          let sc = h.at("scale", default: 1.0)
          let icon-h = calc.max(3.0mm, (hw-height - 1.6mm) * sc)
          let p-stroke = if is-tool { (paint: C.muted, thickness: B.mid, dash: "densely-dashed") } else { B.mid + C.ink }
          let qty-str = if is-tool { "Tool ×" + str(h.qty) } else { "×" + str(h.qty) }
          block(width: 100%, height: hw-height, fill: C.white,
            inset: (x: S.s1, y: 0.5mm),
            align(horizon,
              grid(
                columns: if h.at("img", default: none) != none { (5.4mm, 10mm, 1fr, auto) } else { (5.4mm, 1fr, auto) },
                column-gutter: 1.6mm, align: horizon,
                box(width: 5.4mm, height: 3.8mm, radius: 1.9mm, fill: C.white, stroke: p-stroke,
                  align(center + horizon, text(size: f.t5, weight: "bold", fill: if is-tool { C.muted } else { C.ink }, top-edge: "cap-height", str(h.id)))),
                ..if h.at("img", default: none) != none { (align(center + horizon, _img(h.img, height: icon-h)),) } else { () },
                text(size: f.t4, fill: C.body, h.name),
                text(size: f.t5, weight: "semibold", fill: C.muted, qty-str),
              ),
            ),
          )
        }),
      )
    }
  })
}

// 8. Full-Height Flex Step Grid (1fr cells — auto-fills page cleanly with zero dead void)
// mode: "stack" (diagram top 1fr, actions bottom auto) | "split" (diagram left 56%, actions right 44%)
#let step-grid(
  steps: (),
  cols: 2,
  rows: auto,
  mode: "stack",
  split-ratio: 56%,
  format: "a4",
) = {
  let f = get-fmt(format)
  let r-count = if rows == auto { calc.ceil(steps.len() / cols) } else { rows }

  let render-card(i, s) = {
    let n = s.at("n", default: i + 1)
    let header-bar = block(width: 100%, stroke: (top: 0.45pt + C.rule),
      inset: (top: 1.5mm, bottom: 0.8mm),
      grid(
        columns: (auto, 1fr, auto), column-gutter: 1.8mm, align: horizon,
        circle(radius: 2.2mm, fill: C.ink, inset: 0pt,
          align(center + horizon, text(size: f.t5, weight: "bold", fill: C.white, top-edge: "cap-height", str(n)))),
        text(size: f.t3, weight: "bold", tracking: -0.01em, fill: C.ink, s.title),
        text(size: f.t5, weight: "medium", fill: C.muted, s.at("usage", default: "")),
      ),
    )

    let action-box = block(width: 100%, inset: (top: 1.2mm, bottom: 0.4mm), {
      grid(
        columns: (5.2mm, 1fr), column-gutter: 1.4mm, row-gutter: 0.9mm, align: (left + top, left + top),
        ..s.actions.enumerate().map(((j, a)) => (
          text(size: f.t5, weight: "semibold", fill: C.muted, str(n) + "." + str(j + 1)),
          text(size: f.t4, fill: C.body, a),
        )).flatten(),
      )
      if s.at("tip", default: none) not in (none, "") {
        v(1.0mm)
        grid(columns: (5.2mm, 1fr), column-gutter: 1.4mm, align: (left + horizon, left + top),
          tip-dot(),
          text(size: f.t5, weight: "medium", fill: C.muted, s.tip),
        )
      }
      if s.at("warning", default: none) not in (none, "") {
        v(1.0mm)
        grid(columns: (5.2mm, 1fr), column-gutter: 1.4mm, align: (left + horizon, left + top),
          warn-tri(size: 3.2mm),
          text(size: f.t5, weight: "semibold", fill: C.ink, s.warning),
        )
      }
    })

    block(width: 100%, height: 100%, breakable: false,
      if mode == "split" and s.at("img", default: none) != none {
        grid(
          columns: (1fr,), rows: (auto, 1fr),
          header-bar,
          grid(
            columns: (split-ratio, 1fr), rows: (1fr,),
            column-gutter: S.s2,
            block(width: 100%, height: 100%, inset: (y: 1mm),
              diagram(s.img, marks: s.at("marks", default: ()), loupe: s.at("loupe", default: none), height: 100%, format: format)),
            align(top + left, action-box),
          ),
        )
      } else {
        grid(
          columns: (1fr,), rows: (auto, 1fr, auto),
          header-bar,
          if s.at("img", default: none) != none {
            block(width: 100%, height: 100%, inset: (x: 0.5mm, y: 0.6mm),
              diagram(s.img, marks: s.at("marks", default: ()), loupe: s.at("loupe", default: none), height: 100%, format: format))
          } else { box() },
          action-box,
        )
      },
    )
  }

  block(width: 100%, height: 100%,
    grid(
      columns: (1fr,) * cols,
      rows: (1fr,) * r-count,
      column-gutter: 5.0mm,
      row-gutter: 2.2mm,
      ..steps.enumerate().map(((i, s)) => render-card(i, s)),
    ),
  )
}

// 9. Callout Box (Safety / Notice / Tips)
#let callout-box(title: "Safety Instructions", items: (), kind: "warning", format: "a5") = {
  let f = get-fmt(format)
  block(width: 100%, stroke: (if kind == "warning" { B.mid + C.ink } else { B.thin + C.rule }),
    radius: B.radius, clip: true, breakable: false, {
    block(width: 100%, fill: C.surface, stroke: (bottom: B.thin + C.rule), inset: (x: S.s2, y: 1.4mm),
      grid(columns: (auto, 1fr), column-gutter: 1.6mm, align: horizon,
        if kind == "warning" { warn-tri() } else { tip-dot() },
        text(size: f.t3, weight: "semibold", fill: C.ink, title),
      ),
    )
    block(width: 100%, inset: S.s2, {
      for (idx, item) in items.enumerate() {
        if idx > 0 { v(1.0mm) }
        grid(columns: (3mm, 1fr), column-gutter: 1mm, align: (center + top, left + top),
          text(size: f.t4, weight: "bold", fill: C.ink, "•"),
          text(size: f.t4, fill: C.body, item),
        )
      }
    })
  })
}

// 10. Unified UI Data Table (Control Panel / Indicators / Specs / Troubleshooting)
#let info-table(headers: (), rows: (), widths: auto, format: "a5") = {
  let f = get-fmt(format)
  let cols = if widths == auto { (1fr,) * headers.len() } else { widths }
  block(width: 100%, stroke: B.thin + C.rule, radius: B.radius, clip: true, breakable: false,
    table(
      columns: cols,
      inset: (x: S.s1, y: 1.5mm),
      fill: (x, y) => if y == 0 { C.surface } else { C.white },
      stroke: (x, y) => (
        top: if y > 0 { B.thin + C.rule } else { none },
        left: if x > 0 { B.thin + C.rule } else { none },
      ),
      align: left + horizon,
      ..headers.map(h => text(size: f.t5, weight: "semibold", tracking: 0.04em, fill: C.ink, upper(h))),
      ..rows.flatten().enumerate().map(((idx, cell)) => {
        let col-i = calc.rem(idx, headers.len())
        if col-i == 0 { text(size: f.t4, weight: "semibold", fill: C.ink, cell) }
        else { text(size: f.t4, fill: C.body, cell) }
      }),
    ),
  )
}

// 11. Single-Page Sheet Footer
#let sheet-footer(text-body, meta: none, format: "a4") = {
  let f = get-fmt(format)
  block(width: 100%, stroke: (top: B.mid + C.ink), inset: (top: 1.5mm),
    if meta in (none, "") {
      text(size: f.t5, fill: C.muted, text-body)
    } else {
      grid(columns: (1fr, auto), column-gutter: S.s3, align: (left + horizon, right + horizon),
        text(size: f.t5, fill: C.muted, text-body),
        text(size: f.t5, weight: "semibold", fill: C.ink, str(meta)),
      )
    },
  )
}
