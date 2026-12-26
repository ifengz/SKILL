// Review copies use the same step data, warning and figure for each format.
#import "tokens.typ": *
#import "assembly.typ": *
#import "sheet.typ": guide-page

#let m = yaml("/manual.yaml")
#let doc = m.document
#let spec = json("/composition.json")
#let w = spec.closed_mm.first() * 1mm
#let h = spec.closed_mm.last() * 1mm
#let book = spec.kind == "saddle"
#let sheet = spec.kind == "single"
#let lang = doc.language.split("-").first()
#let words = (
  en: ("STEP", "Check before use", "Turn over", "Next", "Pack counts unknown", "Steps"),
  zh: ("步骤", "使用前检查", "翻到背面", "下一步", "装箱数待核", "安装步骤"),
  de: ("SCHRITT", "Vor Gebrauch prüfen", "Umdrehen", "Weiter", "Packmenge offen", "Schritte"),
  es: ("PASO", "Antes de usar", "Dar la vuelta", "Siguiente", "Cantidad sin confirmar", "Pasos"),
  fr: ("ÉTAPE", "Avant utilisation", "Retourner", "Suite", "Quantité à vérifier", "Étapes"),
).at(lang)
#let last = m.steps.len()
#let brand = {
  let raw = doc.at("brand", default: none)
  if raw == none { "" } else { str(raw).trim() }
}
#let accent = resolve-accent(doc)
#let note = if doc.at("notice", default: none) == none { "" } else { str(doc.notice).trim() }
#let footer = if m.at("footer", default: none) == none { "" } else { str(m.footer).trim() }
#let badge(t) = text(size: size-detail, weight: "bold", tracking: 0.075em, fill: color-muted, t)
#let strong(t) = text(weight: "bold", t)
#let title(t, size: 15pt) = text(size: size, weight: "bold", tracking: -0.02em, t)
#let alert(t) = text(size: size-body, weight: "bold", fill: color-warning, t)
#let number(n) = circle(radius: 3.3mm, inset: 0pt, fill: accent,
  align(center + horizon, text(size: size-badge, top-edge: "cap-height", fill: white, weight: "bold", str(n))))
#let proof = if doc.at("status", default: "draft") != "approved" {
  text(fill: color-warning, weight: "bold", size: size-detail, tr(lang, "do_not_print"))
} else { [] }
#let use(s) = format-usage(parts-map: s.at("parts", default: none), hw-map: s.at("hardware", default: none))
#let art(file) = {
  let marks = spec.marks.at(file, default: ())
  if marks.len() == 0 { image(file, width: 100%, height: 100%, fit: "contain") }
  else { marked-image(file, marks) }
}
#let graphic(n) = {
  let g = spec.graphics.at(n - 1)
  if g.detail == none { art(g.main) } else {
    let detail = fixing-detail-box(art(g.detail), lang: lang)
    layout(area => {
      let natural = measure(image(g.detail))
      if natural.width > natural.height * 1.6 {
        grid(columns: (1fr,), rows: (1fr, 1fr), row-gutter: 1.5mm, art(g.main), detail)
      } else {
        grid(columns: (1fr, 38%), rows: (1fr,), column-gutter: 2mm, align: horizon,
          art(g.main), block(height: calc.min(area.height, 38mm), width: 100%, detail))
      }
    })
  }
}
#let items = m.parts + m.hardware
#let stock(parts, icons: true) = {
  let columns = if w >= 125mm { 3 } else { 2 }
  grid(columns: (1fr,) * columns, column-gutter: 3mm, row-gutter: 2.3mm,
    ..parts.map(p => {
      let hw = "packed" in p
      let id = if hw { "(" + str(p.id) + ")" } else { str(p.id) }
      let amount = if hw { p.packed } else { p.qty }
      let qty = "×" + (if amount == none { "?" } else { str(amount) }) + p.at("unit", default: "")
      let label = p.name + (if p.at("spec", default: none) in (none, "") { "" } else { " " + str(p.spec) })
      let file = spec.inventory.at((if hw { "h-" } else { "p-" }) + str(p.id), default: none)
      set text(size: size-usage)
      if icons and file != none {
        grid(columns: (auto, 1fr, auto), column-gutter: 1mm, align: horizon,
          strong(id), image(file, width: 100%, height: 6.4mm, fit: "contain"), strong(qty))
        v(0.9mm)
        text(label)
      } else {
        grid(columns: (auto, 1fr, auto), column-gutter: 1mm, strong(id), label, strong(qty))
      }
    }))
}
#let inventory-note = if m.hardware.any(p => p.packed == none) {
  text(size: size-usage, weight: "bold", "×?   " + words.at(4))
}
#let sheet-stock() = {
  if m.parts.len() > 0 and (spec.mode != "operation" or m.parts.len() > 1 or m.parts.first().qty != 1) {
    let cols = calc.ceil(m.parts.len() / calc.ceil(m.parts.len() / 8))
    grid(columns: (1fr,) * cols, stroke: (top: stroke-divider),
      ..m.parts.map(p => {
        let file = spec.inventory.at("p-" + p.id)
        assert(file != none, message: "Missing parts illustration: " + p.id)
        part-cell(p.id, p.name, p.qty, file, unit: p.at("unit", default: ""))
      }))
  }
  if m.hardware.len() > 0 {
    grid(columns: (1fr,) * calc.min(m.hardware.len(), 4), stroke: (top: stroke-divider),
      ..m.hardware.map(h => hardware-strip-cell(h.id, h.name, h.packed,
        img-path: spec.inventory.at("h-" + h.id), spec: h.at("spec", default: none),
        unit: h.at("unit", default: ""))))
  }
}
#let folio(i, total, cue) = {
  let num = text(size: size-detail, strong(str(i)) + " / " + str(total))
  let hint = text(size: size-detail, weight: "bold", cue)
  block(width: 100%, stroke: (top: stroke-divider), inset: (top: 2.2mm),
    if book and calc.even(i) {
      grid(columns: (auto, 1fr), column-gutter: 2mm, align: (left, right), num, hint)
    } else {
      grid(columns: (1fr, auto), column-gutter: 2mm, align: (left, right), hint, num)
    })
}
#let page-frame(i, total, cue, content, header-left: none) = layout(area => {
  let left-label = if header-left != none { header-left } else { badge(doc.model) }
  let bar = grid(columns: (1fr, auto), column-gutter: 1.5mm, align: bottom, left-label, proof)
  let top = block(width: 100%, stroke: (bottom: stroke-divider), inset: (bottom: 1.5mm),
    block(width: 100%, height: calc.max(measure(bar, width: area.width).height, 2.55mm), align(bottom, bar)))
  let bottom = folio(i, total, cue)
  let room = area.height - measure(top, width: area.width).height - measure(bottom, width: area.width).height - 5.2mm
  assert(room > 0pt, message: "No room for content on face " + str(i))
  grid(columns: (1fr,), rows: (auto, 1fr, auto), row-gutter: 2.6mm, top, content, bottom)
})
#let sized(body, label) = layout(area => {
  let required = measure(body, width: area.width).height
  assert(required <= area.height + 0.05pt, message: label + " exceeds available height by " + repr(required - area.height))
  body
})
#let intro(with-parts: false) = layout(area => {
  let subtitle = doc.at("subtitle", default: none)
  let configuration = doc.at("configuration", default: none)
  let head = {
    if brand != "" {
      badge(upper(tr(lang, "assembly")))
      box(width: 1.8mm)
      text(size: size-detail, "·")
      box(width: 1.8mm)
      text(size: size-usage, weight: "bold", doc.model)
      v(2.2mm)
    } else {
      text(size: size-usage, weight: "bold", doc.model)
      v(2mm)
    }
    title(doc.title, size: if with-parts { 16pt } else { 19pt })
    if subtitle not in (none, "") { v(2mm); text(size: 9pt, subtitle) }
    if configuration not in (none, "") { v(1.8mm); text(size: 9pt, configuration) }
  }
  let rest = {
    if note != "" { text(size: size-usage, weight: "bold", note); if with-parts { v(2.2mm) } }
    if with-parts { stock(items, icons: false); if inventory-note != none { v(2mm); inventory-note } }
  }
  let room = area.height - measure(head, width: area.width).height - measure(rest, width: area.width).height - 5.2mm
  assert(room >= 20mm, message: "Cover and inventory need a larger format or separate pages")
  grid(columns: (1fr,), rows: (auto, 1fr, auto), row-gutter: 2.6mm,
    head, if spec.overview != none { art(spec.overview) } else {
      grid(columns: (1fr,), rows: (auto, 1fr), row-gutter: 2mm,
        badge(words.first() + " 1"), art(spec.graphics.first().main))
    }, rest)
})
#let action(n) = layout(area => {
  let s = m.steps.at(n - 1)
  let view = s.at("view", default: none)
  let head = {
    grid(columns: (6.6mm, 1fr), column-gutter: step-title-gap, align: horizon,
      number(n), title(s.title, size: 13pt))
    if use(s) != "" { v(1.8mm); text(size: size-usage, weight: "bold", use(s)) }
    if view not in (none, "") { v(1.6mm); text(size: size-usage, weight: "bold", view) }
  }
  let copy = {
    step-text(n, s.title, "", none, s.actions, s.at("warning", default: none)).copy
    if not book and n == last and footer != "" {
      v(2.5mm)
      text(size: size-footer, footer)
    }
  }
  let room = area.height - measure(head, width: area.width).height - measure(copy, width: area.width).height - 5.2mm
  assert(room >= min-graphic-height, message: "Step " + str(n) + " has too little space for its illustration: " + repr(room))
  grid(columns: (1fr,), rows: (auto, 1fr, auto), row-gutter: 2.6mm, head, graphic(n), copy)
})
#let index-card(start, end, page-index: false) = {
  title(words.at(5))
  v(3.5mm)
  for i in range(start, end) {
    grid(columns: (auto, 1fr, auto), column-gutter: 2mm, align: horizon,
      strong(str(i + 1)), text(size: 9.5pt, m.steps.at(i).title),
      if page-index { badge(str(spec.step_pages.at(i))) } else { [] })
    v(2.4mm)
  }
}
#let chapter(desc) = {
  if desc.role == "cover" { intro(with-parts: not book and spec.combined) }
  else if desc.role == "step" { action(desc.n) }
  else if desc.role == "parts" {
    sized({
      title(tr(lang, "parts"))
      v(2.8mm)
      stock(items.slice(desc.start, desc.end))
      if inventory-note != none { v(2.4mm); inventory-note }
    }, "Parts list")
  } else if desc.role == "checks" {
    sized({
      title(words.at(1)); v(3.5mm)
      for i in desc.steps {
        grid(columns: (auto, 1fr), column-gutter: 2mm, strong(str(i)), m.steps.at(i - 1).warning)
        v(2.8mm)
      }
    }, "Check list")
  } else if desc.role == "overview" {
    grid(columns: (1fr,), rows: (auto, 1fr), row-gutter: 3mm, title(doc.title), art(spec.overview))
  } else {
    sized({
      index-card(0, last, page-index: book)
      if book and footer != "" {
        v(2.6mm)
        block(width: 100%, stroke: (top: stroke-divider), inset: (top: 2.4mm),
          text(size: size-footer, footer))
      }
    }, "Index or footer")
  }
}
#let face(i) = {
  let count = spec.faces.len()
  let desc = spec.faces.at(i)
  let header-left = if desc.role == "cover" {
    if brand != "" { text(size: 9.5pt, weight: "bold", tracking: 0.08em, brand) }
    else { badge(upper(tr(lang, "assembly"))) }
  } else if brand != "" and w >= 100mm {
    { text(size: size-detail, weight: "bold", tracking: 0.06em, brand); box(width: 1.6mm); text(size: size-detail, "·"); box(width: 1.6mm); badge(doc.model) }
  } else {
    badge(doc.model)
  }
  let cue = if not book and desc.at("n", default: none) == spec.turn_after and spec.turn_after != none {
    words.at(2) + "  → " + str(spec.turn_after + 1)
  } else if i < count - 1 { words.at(3) + "  →" }
  else if brand != "" { if w >= 100mm { brand + " · " + tr(lang, "assembly") } else { brand } }
  else { tr(lang, "assembly") }
  page-frame(i + 1, count, cue, chapter(desc), header-left: header-left)
}
#let guide(body) = {
  set text(font: font-family, size: size-body, lang: lang, top-edge: 0.75em, bottom-edge: "baseline", hyphenate: false, number-width: "tabular")
  set block(spacing: 0pt)
  set par(leading: baseline - 0.75em, spacing: 0pt)
  set document(title: doc.title + " | " + doc.model, author: "")
  body
}
#show: guide
#if sheet {
  show: apply-a4-defaults.with(title: doc.title, model: doc.model, lang: lang)
  guide-page(m, tr(lang, "assembly"), inventory: sheet-stock(),
    overview: if spec.overview != none { art(spec.overview) }, figures: graphic, mode: spec.mode, focus: spec.focus)
} else if book {
  set page(width: w, height: h, margin: (inside: 8mm, outside: 6mm, y: 6mm), binding: left)
  for i in range(spec.faces.len()) {
    if i > 0 { pagebreak() }
    block(width: 100%, height: h - 12mm, breakable: false, face(i))
  }
} else {
  set page(width: w * spec.panels, height: h, margin: 0mm)
  for side in spec.sides {
    if side != spec.sides.first() { pagebreak() }
    grid(columns: (w,) * spec.panels, rows: (h,),
      ..side.map(i => block(width: w, height: h, inset: (x: 5.5mm, y: 6mm), face(i))))
  }
}
