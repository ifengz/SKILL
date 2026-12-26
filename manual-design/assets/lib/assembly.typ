// Thin reusable Typst layout components for single-page A4 assembly manuals.
// Incorporates lightweight i18n label dictionary (inspired by typst-community/linguify).
#import "tokens.typ": *

#let _i18n = (
  en: (
    assembly: "Assembly guide",
    do_not_print: "DO NOT PRINT",
    fixing_detail: "FIXING DETAIL",
    parts: "PARTS",
    hardware: "HARDWARE",
  ),
  zh: (
    assembly: "安装说明",
    do_not_print: "草稿 · 禁止印刷",
    fixing_detail: "装配细节",
    parts: "零件清单",
    hardware: "五金配件",
  ),
  de: (
    assembly: "Montageanleitung",
    do_not_print: "NICHT DRUCKEN",
    fixing_detail: "MONTAGEDETAIL",
    parts: "TEILE",
    hardware: "BESCHLÄGE",
  ),
  fr: (
    assembly: "Guide de montage",
    do_not_print: "NE PAS IMPRIMER",
    fixing_detail: "DÉTAIL DE FIXATION",
    parts: "PIÈCES",
    hardware: "QUINCAILLERIE",
  ),
  es: (
    assembly: "Guía de montaje",
    do_not_print: "NO IMPRIMIR",
    fixing_detail: "DETALLE DE FIJACIÓN",
    parts: "PIEZAS",
    hardware: "HERRAJES",
  ),
)

#let tr(lang, key) = {
  let code = str(lang).split("-").at(0)
  let dict = _i18n.at(code, default: _i18n.en)
  dict.at(key, default: _i18n.en.at(key, default: key))
}

#let resolve-accent(doc) = {
  let raw = doc.at("accent", default: none)
  if raw == none or str(raw).trim() == "" { color-accent } else { rgb(str(raw).trim()) }
}

#let _resolve-img(src, height: 10mm) = {
  if src == none {
    none
  } else if type(src) == content {
    src
  } else {
    let p = if str(src).starts-with("/") { str(src) } else { "/" + str(src) }
    image(p, width: 100%, height: height, fit: "contain")
  }
}

#let apply-a4-defaults(title: "", model: "", lang: "en", body) = {
  let code = str(lang).split("-").at(0)
  set document(
    title: if model != "" { title + " | " + model } else { title },
    author: "",
  )
  set page(paper: page-paper, margin: page-margin)
  set text(
    font: font-family,
    size: size-body,
    fill: color-ink,
    lang: code,
    hyphenate: false,
    top-edge: 0.75em,
    bottom-edge: "baseline",
    number-width: "tabular",
  )
  set par(leading: baseline - 0.75em, spacing: 0pt)
  set block(spacing: 0pt)
  body
  context assert(counter(page).final().first() == 1, message: "Assembly sheet must fit on one A4 page.")
}

#let doc-header(title, model: "", subtitle: none, notice: none, status-banner: none, accent: color-accent) = {
  block(width: 100%, stroke: (top: 1.5pt + accent), inset: (top: 0.8mm), {
    grid(
      columns: (1fr, auto), column-gutter: 3 * space, row-gutter: 1.5 * space,
      align: (left + horizon, right + horizon),
      text(size: size-title, weight: "bold", tracking: -0.015em, title),
      text(weight: "bold", fill: accent, model),
      ..if subtitle != none or status-banner != none {
        (text(size: size-usage, fill: color-muted, if subtitle != none { subtitle } else { [] }),
         text(size: size-usage, weight: "bold", fill: color-warning,
           if status-banner != none { status-banner } else { [] }))
      } else { () },
    )
    if notice != none {
      v(1.5 * space)
      text(size: size-usage, weight: "bold", fill: color-warning, notice)
    }
  })
}

#let _qty(n) = "×\u{a0}" + (if n == none { "?" } else { str(n) })

#let part-cell(id, name, qty, img-path, height: part-cell-height, unit: "") = {
  block(width: 100%, height: height, inset: (x: 1.4mm, y: 1.7mm), breakable: false,
    layout(area => {
      let name-line = align(center, text(size: size-part-label, fill: color-ink, name))
      let heading = grid(
        columns: (1fr, auto), align: horizon,
        text(weight: "bold", str(id)),
        text(size: size-usage, weight: "bold", fill: color-muted, _qty(qty) + unit),
      )
      let free = area.height - measure(heading, width: area.width).height - measure(name-line, width: area.width).height - 2 * space
      assert(free >= 6mm, message: "Part " + str(id) + ": shorten the label or widen the cell.")
      grid(columns: (1fr,), row-gutter: space, heading, _resolve-img(img-path, height: free), name-line)
    }),
  )
}

#let hardware-strip-cell(id, name, qty, spec: none, img-path: none, height: 10mm, unit: "") = {
  let label = if spec != none and spec != "" { name + " (" + str(spec) + ")" } else { name }
  block(width: 100%, inset: (x: 1.5 * space, y: space), breakable: false)[
    #grid(
      columns: if img-path != none { (auto, 10mm, 1fr, auto) } else { (auto, 1fr, auto) },
      column-gutter: 1.5 * space, align: horizon,
      text(weight: "bold", "(" + str(id) + ")"),
      ..if img-path != none { (_resolve-img(img-path, height: height - 2 * space),) } else { () },
      text(size: size-part-label, label),
      text(size: size-usage, weight: "bold", fill: color-muted, _qty(qty) + unit),
    )
  ]
}

// Label positions refer to the scaled image, not the surrounding cell.
#let marked-image(src, marks) = layout(area => {
  let natural = measure(image(src))
  let scale = calc.min(area.width / natural.width, area.height / natural.height)
  let w = natural.width * scale
  let h = natural.height * scale
  let drawing = block(width: w, height: h, {
    place(top + left, image(src, width: w, height: h))
    for mark in marks {
      let x = mark.x * w
      let y = mark.y * h
      if "to" in mark {
        place(top + left, dx: x, dy: y, line(end: (mark.to.at(0) * w - x, mark.to.at(1) * h - y), stroke: stroke-divider))
      }
      let caption = "caption" in mark
      let label = text(size: size-detail, weight: "bold", top-edge: "cap-height",
        if caption { mark.caption } else { mark.id })
      let tag = if caption {
        box(fill: white, inset: 0.4mm, label)
      } else {
        circle(radius: tag-radius, fill: white, stroke: 0.45pt + color-ink, inset: 0pt,
          align(center + horizon, label))
      }
      let bounds = measure(tag)
      place(top + left, dx: x - bounds.width / 2, dy: y - bounds.height / 2, tag)
      if "qty" in mark {
        place(top + left, dx: x + tag-radius + space, dy: y - 0.375 * size-detail,
          text(size: size-detail, weight: "bold", _qty(mark.qty)))
      }
    }
  })
  block(width: area.width, height: area.height, align(center + horizon, drawing))
})

#let fixing-detail-box(graphic, lang: "en", title: none) = {
  let heading = if title != none { title } else { tr(lang, "fixing_detail") }
  block(width: 100%, height: 100%, fill: white, stroke: 0.45pt + color-ink, radius: detail-radius, inset: detail-inset,
    grid(columns: (1fr,), rows: (auto, 1fr), row-gutter: 1.5mm,
      text(size: size-detail, tracking: 0.08em, weight: "bold", fill: color-ink, heading),
      graphic,
    ),
  )
}

#let format-usage(parts-map: none, hw-map: none) = {
  let tokens = ()
  if parts-map != none {
    for (k, v) in parts-map.pairs() { tokens.push(str(k) + "\u{a0}" + _qty(v)) }
  }
  if hw-map != none {
    for (k, v) in hw-map.pairs() { tokens.push("(" + str(k) + ")\u{a0}" + _qty(v)) }
  }
  tokens.join(" · ")
}

#let step-text(n, title, usage, fixings, actions, warning, accent: color-accent) = {
  let axis = 2 * step-badge-radius
  let heading = grid(
    columns: (axis, 1fr, auto), column-gutter: step-title-gap, align: horizon,
    circle(radius: step-badge-radius, fill: accent, inset: 0pt,
      align(center + horizon, text(fill: white, weight: "bold", size: size-badge,
        top-edge: "cap-height", bottom-edge: "baseline", str(n)))),
    text(weight: "bold", size: size-step-title, tracking: -0.012em, title),
    text(weight: "bold", size: size-usage, fill: color-muted, {
      usage
      if fixings != none {
        if usage != "" { linebreak() }
        fixings
      }
    }),
  )
  let copy = grid(
    columns: (if n < 10 { axis } else { 8.5mm }, 1fr), align: left + top,
    column-gutter: step-title-gap, row-gutter: baseline - 0.75em,
    ..actions.enumerate().map(((i, action)) => (
      text(weight: "bold", fill: accent, str(n) + "." + str(i + 1)), text(action),
    )).flatten(),
    ..if warning != none {
      (align(center + horizon, circle(radius: 1.8mm, fill: color-ink, inset: 0pt,
        align(center + horizon, text(fill: white, weight: "bold", size: 7pt, top-edge: "cap-height", "!")))),
       text(size: size-warning, weight: "bold", fill: color-ink, warning))
    } else { () },
  )
  (heading: heading, copy: copy)
}

#let step-panel(n, panel, graphic, height, accent: color-accent) = {
  let gap = 2 * space
  block(width: 100%, height: height, stroke: (top: 0.75pt + accent),
    inset: (top: step-top, bottom: space), breakable: false,
    layout(area => {
      let free = area.height - measure(panel.heading, width: area.width).height - measure(panel.copy, width: area.width).height - 2 * gap
      let minimum = if graphic == none { 0pt } else { min-graphic-height }
      assert(free >= minimum, message: "Step " + str(n) + ": insufficient room. Shorten the instructions or adjust the layout.")
      grid(columns: (1fr,), rows: (auto, 1fr, auto), row-gutter: gap,
        panel.heading, if graphic == none { [] } else { graphic }, panel.copy)
    }),
  )
}

#let step-card(
  n, title, usage: "", fixings: none, graphic: none, actions: (), warning: none,
  height: step-card-height, accent: color-accent,
) = {
  let panel = step-text(n, title, usage, fixings, actions, warning, accent: accent)
  step-panel(n, panel, graphic, height, accent: accent)
}

#let manual-footer(body-text) = {
  v(2 * space)
  block(width: 100%, stroke: (top: stroke-divider), inset: (top: 1.5 * space),
    text(size: size-footer, fill: color-muted, body-text))
}
