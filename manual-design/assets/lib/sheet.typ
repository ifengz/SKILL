#import "tokens.typ": *
#import "assembly.typ": *

// The same reading order and type sizes carry across the four layouts.
#let _brand-text(d) = {
  let raw = d.at("brand", default: none)
  if raw == none { "" } else { str(raw).trim() }
}

#let _header(d, guide, overview, mark) = {
  let lang = d.at("language", default: "en")
  let brand = _brand-text(d)
  let accent = resolve-accent(d)
  let model = str(d.at("model", default: "")).trim()
  let subtitle = d.at("subtitle", default: none)
  let configuration = d.at("configuration", default: none)
  let notice = d.at("notice", default: none)
  let guide-line = {
    text(size: size-detail, weight: "bold", tracking: 0.12em, fill: color-muted, upper(guide))
    if model != "" {
      h(2mm)
      text(size: size-detail, fill: color-muted, "·")
      h(2mm)
      text(size: size-usage, weight: "bold", fill: accent, model)
    }
  }
  let meta = if brand != "" {
    stack(dir: ttb, spacing: 1.4mm,
      text(size: 9.5pt, weight: "bold", tracking: 0.12em, fill: accent, upper(brand)),
      guide-line,
    )
  } else {
    guide-line
  }
  let lead = {
    if mark != none {
      grid(columns: (auto, 1fr), column-gutter: 2.5mm, align: horizon, mark, meta)
    } else {
      meta
    }
    v(2.2mm)
    text(size: size-title, weight: "bold", tracking: -0.025em, d.title)
    if subtitle not in (none, "") {
      v(1.9mm)
      text(size: 9pt, fill: color-muted, subtitle)
    }
    if configuration not in (none, "") {
      v(1.8mm)
      text(size: 9pt, fill: color-muted, configuration)
    }
  }
  block(width: 100%, stroke: (top: 1.5pt + accent), inset: (top: 1.4mm),
    grid(columns: if overview == none { (1fr,) } else { (1fr, 51mm) },
      align: horizon, column-gutter: 4mm, lead,
      ..if type(overview) == content { (block(width: 100%, height: 27mm, overview),) }
        else if overview == auto { (block(height: 27mm),) }
        else if overview != none { (image(overview, width: 100%, height: 27mm, fit: "contain"),) }
        else { () },
    ),
  )
  if notice not in (none, "") or d.status != "approved" {
    v(2.2mm)
    grid(columns: (1fr, auto), column-gutter: 3mm, align: horizon,
      text(size: 9pt, weight: "bold", fill: color-ink, if notice == none { "" } else { notice }),
      if d.status != "approved" {
        text(size: size-usage, weight: "bold", fill: color-warning, upper(d.status) + "  /  " + tr(lang, "do_not_print"))
      } else { [] },
    )
  }
}

#let _inventory(m, dense, measure-only: false) = {
  let parts = m.parts
  let hardware = m.hardware
  if parts.len() > 0 {
    let rows = calc.ceil(parts.len() / 8)
    let columns = calc.ceil(parts.len() / rows)
    grid(columns: (1fr,) * columns, stroke: (x, y) => (top: stroke-divider,
      left: if x != 0 { 0.25pt }),
      ..parts.map(p => {
        let path = "/assets/part-" + p.id + ".svg"
        let unit = p.at("unit", default: "")
        if dense and p.name == p.id {
          block(width: 100%, inset: (x: 1.4mm, y: 1.3mm), grid(columns: (1fr, auto),
            row-gutter: space, text(weight: "bold", p.id),
            text(size: size-usage, "× " + str(p.qty) + unit),
            grid.cell(colspan: 2, if measure-only { block(height: 7.5mm) }
              else { image(path, height: 7.5mm, width: 100%, fit: "contain") })))
        } else {
          part-cell(p.id, p.name, p.qty, if measure-only { none } else { path }, unit: unit)
        }
      }),
    )
  }
  if hardware.len() > 0 {
    let columns = calc.min(hardware.len(), if dense { 5 } else { 4 })
    grid(columns: (1fr,) * columns, stroke: (x, y) => (top: stroke-divider,
      left: if x != 0 { 0.25pt }),
      ..hardware.map(h => hardware-strip-cell(h.id, h.name, h.at("packed", default: none),
        spec: h.at("spec", default: none), unit: h.at("unit", default: ""))),
    )
  }
}

#let _photo-panel(panel, picture, height, number) = block(
  width: 100%, height: height, inset: (top: step-top, bottom: space),
  stroke: (top: stroke-section), breakable: false,
  layout(area => {
    let width = area.width * 0.55 - 2mm
    let free = area.height - measure(panel.heading, width: area.width).height - 2mm
    assert(free >= 22mm and measure(panel.copy, width: width).height <= free,
      message: "Step " + str(number) + ": insufficient room for photo and instructions.")
    grid(columns: (1fr,), rows: (auto, 1fr), row-gutter: 2mm,
      panel.heading, grid(columns: (1fr, width), column-gutter: 3mm, rows: (1fr,),
        align: horizon, picture, panel.copy),
    )
  }),
)

#let _style(m, mode) = {
  let style = if mode != "auto" { mode } else if m.parts.len() > 8 or m.hardware.len() > 4 {
    "dense"
  } else { "assembly" }
  assert(("assembly", "dense", "operation", "photo").contains(style), message: "Unknown guide mode: " + style)
  style
}

#let _within-step-limit(photos, count) = count > 0 and (photos or count <= 6)

#let _content(m, guide, style, overview, mark, inventory, first: 1, measure-only: false) = {
  let d = m.document
  assert(inventory != none or m.hardware.len() == 0,
    message: "Show the hardware list or supply a custom inventory.")
  let head = {
    _header(d, guide, overview, mark)
    if first == 1 and inventory != auto {
      if inventory != none { v(2.5mm); inventory }
    } else if first == 1 and (m.hardware.len() > 0 or (m.parts.len() > 0 and
      (style != "operation" or m.parts.len() > 1 or m.parts.first().qty != 1))) {
      v(2.5mm)
      _inventory(m, style == "dense", measure-only: measure-only)
    }
  }
  let foot = if m.at("footer", default: none) not in (none, "") { manual-footer(m.footer) } else { [] }
  let accent = resolve-accent(d)
  let panels = m.steps.enumerate().map(((i, s)) => step-text(i + first, s.title,
    format-usage(parts-map: s.at("parts", default: none), hw-map: s.at("hardware", default: none)),
    s.at("view", default: none), s.actions, s.at("warning", default: none), accent: accent))
  (head: head, foot: foot, panels: panels)
}

// Planning and publishing measure the same headings, actions and warnings.
#let _measure(area, head, foot, panels, photos, focus) = {
  let count = panels.len()
  let cols = if count == 1 { 1 } else { 2 }
  let rows = calc.ceil(count / cols)
  if focus != none {
    assert(focus in range(1, count + 1), message: "Focus must be an existing step.")
  }
  let span = area.width - step-grid-gutter
  let widths = range(count).map(i => {
    if count == i + 1 and calc.odd(count) { area.width }
    else if focus == none or calc.floor(i / 2) != calc.floor((focus - 1) / 2) { span / 2 }
    else if i + 1 == focus { span * 0.56 } else { span * 0.44 }
  })
  let room = area.height - measure(head, width: area.width).height - measure(foot, width: area.width).height - 4mm - (rows - 1) * step-row-gutter
  // Short guides keep a readable scale even with only one or two rows.
  let budget = calc.min(room, rows * 96mm)
  let heights = ()
  let minimums = ()
  let worst = (number: 1, height: 0pt)
  for row in range(rows) {
    let need = 0pt
    for i in range(row * cols, calc.min((row + 1) * cols, count)) {
      let panel = panels.at(i)
      let width = widths.at(i)
      let label = measure(panel.heading, width: width).height
      let copy = measure(panel.copy, width: if photos { width * 0.55 - 2mm } else { width }).height
      let content = if photos { 2mm + calc.max(22mm, copy) } else { 4mm + min-graphic-height + copy }
      let minimum = step-top + space + label + content
      minimums.push(minimum)
      if minimum > worst.height { worst = (number: i + 1, height: minimum) }
      need = calc.max(need, minimum)
    }
    heights.push(need)
  }
  let extra = (budget - heights.sum()) / rows
  (cols: cols, rows: rows, widths: widths, heights: heights, extra: extra,
    minimums: minimums, worst: worst)
}

// Choose by material. Product-specific image paths and callouts stay in manual.typ.
#let guide-page(m, guide, mode: "auto", overview: none, mark: none, inventory: auto, figures: none, focus: none) = {
  let style = _style(m, mode)
  let photos = style == "photo"
  let (head: head, foot: foot, panels: panels) = _content(m, guide, style, overview, mark, inventory)
  let count = panels.len()
  assert(_within-step-limit(photos, count), message: "Assembly sheet must fit on one A4 page.")
  layout(area => {
    let (cols: cols, rows: rows, widths: widths, heights: heights, extra: extra, worst: worst, ..) = _measure(area, head, foot, panels, photos, focus)
    assert(extra >= 0pt, message: "Step " + str(worst.number) + ": insufficient room in this row. Shorten copy or reorganise the parts list.")
    head
    v(2.5mm)
    stack(dir: ttb, spacing: step-row-gutter, ..range(rows).map(row => {
      let start = row * cols
      let end = calc.min(start + cols, count)
      let height = heights.at(row) + extra
      grid(columns: widths.slice(start, end), column-gutter: step-grid-gutter,
        ..range(start, end).map(i => {
          let n = i + 1
          let picture = if figures == none {
            image("/assets/step-" + str(n) + (if photos { ".jpg" } else { ".svg" }), width: 100%, height: 100%, fit: "contain")
          } else { figures(n) }
          let panel = panels.at(i)
          if photos { _photo-panel(panel, picture, height, n) } else { step-panel(n, panel, picture, height) }
        }),
      )
    }))
    foot
  })
}

// One whole action per panel/page. Reserve the running head, folio and gaps.
// Content area only: artwork, the parts page and actual stock need a physical proof.
#let _compact-steps(m, width, height) = {
  m.steps.enumerate().map(((i, s)) => {
    let usage = format-usage(parts-map: s.at("parts", default: none),
      hw-map: s.at("hardware", default: none))
    let head = grid(columns: (7mm, 1fr), column-gutter: step-title-gap,
      box(height: 7mm), text(size: 13pt, weight: "bold", s.title))
    let panel = step-text(i + 1, s.title, usage, none, s.actions, s.at("warning", default: none))
    let note = text(size: 9pt, weight: "bold", usage + " " + s.at("view", default: ""))
    let free = height - 24mm - measure(head, width: width).height - measure(note, width: width).height - measure(panel.copy, width: width).height
    (number: i + 1, available_mm: calc.floor(free / 1mm * 10) / 10, fits: free >= min-graphic-height)
  })
}

// Query-only capacity estimates. Never emit a printable second page.
#let plan-sheet(m, mode, overview, focus, split) = layout(area => {
  let style = _style(m, mode)
  let photos = style == "photo"
  let n = m.steps.len()
  let page(first, last, wide: none) = {
    let part = m
    part.steps = m.steps.slice(first - 1, last)
    let content = _content(part, tr(m.document.at("language", default: "en"), "assembly"), style,
      if first == 1 and overview { auto } else { none }, none, auto,
      first: first, measure-only: true)
    let fit = _measure(area, content.head, content.foot, content.panels, photos, wide)
    let space-ok = fit.extra >= 0pt
    let count-ok = _within-step-limit(photos, last - first + 1)
    let mm(length) = calc.round(length / 1mm, digits: 1)
    let sizes = fit.widths.enumerate().map(((idx, width)) => {
      let h = fit.heights.at(calc.floor(idx / fit.cols)) + fit.extra
      let panel = content.panels.at(idx)
      let pic = if photos {
        h - step-top - space - 2mm - measure(panel.heading, width: width).height
      } else { h - fit.minimums.at(idx) + min-graphic-height }
      (number: first + idx, width_mm: mm(if photos { width * 0.45 - 1mm } else { width }),
       height_mm: mm(pic))
    })
    (first: first, last: last, fits: count-ok and space-ok, count_ok: count-ok,
     short_mm: mm(calc.max(0pt, -fit.extra * fit.rows)),
     largest_step: first - 1 + fit.worst.number, graphics: sizes)
  }
  let options = ((name: "single", pages: (page(1, n),)),)
  if focus != none and not (focus == n and calc.odd(n)) {
    options.push((name: "focus", pages: (page(1, n, wide: focus),)))
  }
  if split != none {
    options.push((name: "duplex", pages: (page(1, split), page(split + 1, n))))
  }
  let formats = ()
  if "compact" in sys.inputs or not options.first().pages.first().fits {
    for (kind, w, h) in (("saddle", 80, 120), ("accordion", 90, 135),
                         ("saddle", 105, 148), ("saddle", 130, 180)) {
      let width = (w - (if kind == "accordion" { 11 } else { 14 })) * 1mm
      let sizes = _compact-steps(m, width, (h - 12) * 1mm)
      formats.push((kind: kind, closed_mm: (w, h), steps: sizes))
    }
  }
  metadata((mode: style, options: options, formats: formats))
})
