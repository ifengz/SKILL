// Thin reusable Typst layout components for single-page A4 assembly manuals.
// Incorporates lightweight i18n label dictionary (inspired by typst-community/linguify).
#import "tokens.typ": *

#let _i18n = (
  en: (
    do_not_print: "DO NOT PRINT",
    fixing_detail: "FIXING DETAIL",
    parts: "PARTS",
    hardware: "HARDWARE",
  ),
  zh: (
    do_not_print: "草稿 · 禁止印刷",
    fixing_detail: "装配细节",
    parts: "零件清单",
    hardware: "五金配件",
  ),
  de: (
    do_not_print: "NICHT DRUCKEN",
    fixing_detail: "MONTAGEDETAIL",
    parts: "TEILE",
    hardware: "BESCHLÄGE",
  ),
  fr: (
    do_not_print: "NE PAS IMPRIMER",
    fixing_detail: "DÉTAIL DE FIXATION",
    parts: "PIÈCES",
    hardware: "QUINCAILLERIE",
  ),
  es: (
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
  )
  set par(leading: 2.5pt, spacing: 0pt)
  set block(spacing: 0pt)
  body
}

#let doc-header(title, model: "", subtitle: none, notice: none, status-banner: none) = {
  grid(
    columns: (1fr, auto),
    align(horizon, text(size: size-title, weight: "bold", title)),
    align(horizon, text(size: size-model, weight: "bold", model)),
  )
  if subtitle != none or status-banner != none {
    v(1.2mm)
    grid(
      columns: (1fr, auto),
      if subtitle != none { text(size: size-subtitle, subtitle) } else { [] },
      if status-banner != none {
        text(size: size-usage, weight: "bold", fill: color-warning, status-banner)
      } else { [] },
    )
  }
  if notice != none {
    v(1.2mm)
    text(size: size-warning, weight: "bold", fill: color-warning, notice)
  }
}

#let part-cell(id, name, qty, img-path, height: part-cell-height, unit: "") = {
  let qty-str = if qty == none { "—" } else { "×" + str(qty) + unit }
  block(
    height: height,
    width: 100%,
    inset: 1mm,
    stroke: stroke-part,
    breakable: false,
  )[
    #grid(
      columns: (1fr, auto),
      text(weight: "bold", size: size-body, str(id)),
      text(weight: "bold", size: size-body, qty-str),
    )
    #_resolve-img(img-path, height: height - 10mm)
    #v(0.8mm)
    #align(center, text(size: size-part-label, name))
  ]
}

#let hardware-strip-cell(id, name, qty, spec: none, img-path: none, height: 10mm) = {
  let qty-str = if qty == none { "×?" } else { "×" + str(qty) }
  let label = if spec != none and spec != "" { name + " (" + str(spec) + ")" } else { name }
  block(
    height: height,
    width: 100%,
    inset: 1mm,
    stroke: stroke-part,
    breakable: false,
  )[
    #grid(
      columns: if img-path != none { (4.5mm, 11mm, 1fr, auto) } else { (4.5mm, 1fr, auto) },
      column-gutter: 1mm,
      align: horizon,
      text(weight: "bold", size: size-body, str(id)),
      ..if img-path != none { (_resolve-img(img-path, height: height - 2.4mm),) } else { () },
      text(size: size-part-label, label),
      text(weight: "bold", size: size-body, qty-str),
    )
  ]
}

#let fixing-detail-box(graphic, lang: "en", title: none) = {
  let heading = if title != none { title } else { tr(lang, "fixing_detail") }
  block(
    width: 100%,
    inset: 1mm,
    stroke: 0.35pt + color-border,
    breakable: false,
  )[
    #text(size: 6.8pt, weight: "bold", heading)
    #v(0.5mm)
    #graphic
  ]
}

#let format-usage(parts-map: none, hw-map: none) = {
  let tokens = ()
  if parts-map != none {
    for (k, v) in parts-map.pairs() {
      tokens.push(str(k) + " ×" + str(v))
    }
  }
  if hw-map != none {
    for (k, v) in hw-map.pairs() {
      tokens.push(str(k) + " ×" + str(v))
    }
  }
  tokens.join(" · ")
}

#let step-card(
  n,
  title,
  usage: "",
  fixings: none,
  graphic: none,
  actions: (),
  warning: none,
  height: step-card-height,
) = {
  block(
    height: height,
    width: 100%,
    inset: 1.8mm,
    stroke: stroke-card,
    breakable: false,
  )[
    #grid(
      columns: (step-badge-radius * 2 + 0.4mm, 1fr, auto),
      column-gutter: 1.3mm,
      circle(radius: step-badge-radius, fill: color-ink, stroke: none)[
        #align(center + horizon, text(fill: white, weight: "bold", size: 9pt, str(n)))
      ],
      align(horizon, text(weight: "bold", size: size-step-title, title)),
      align(horizon, text(weight: "bold", size: size-usage, usage)),
    )
    #if fixings != none {
      v(0.7mm)
      align(right, text(weight: "bold", size: size-usage, fixings))
    }
    #if graphic != none {
      v(0.9mm)
      graphic
    }
    #v(1.6mm)
    #for (i, action) in actions.enumerate() {
      grid(
        columns: (6mm, 1fr),
        column-gutter: 0.7mm,
        text(weight: "bold", size: size-body, str(n) + "." + str(i + 1)),
        text(size: size-body, action),
      )
      v(1.2mm)
    }
    #if warning != none {
      text(size: size-warning, weight: "bold", fill: color-warning, warning)
    }
  ]
}

#let manual-footer(body-text) = {
  v(1.3mm)
  text(size: size-footer, body-text)
}
