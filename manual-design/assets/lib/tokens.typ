// ManualDesign — Strict UI Design Tokens (Print-Safe Monochrome)
// Rule: Every size, weight, spacing, and color in the entire manual MUST come from here.

// 1. Monochrome Print-Safe Palette (70–80g offset paper, 150-LPI crisp)
#let C = (
  ink: rgb("111111"),       // Primary lines, titles, step pills, warnings
  body: rgb("262626"),      // Body text (clean, high-contrast, easy to read)
  muted: rgb("666666"),     // Meta, subtitles, quantities, running headers
  rule: rgb("D4D4D8"),      // Hairline dividers and card borders
  surface: rgb("F4F4F5"),   // Subtle 5% tint for card headers, table headers, callout bars
  white: rgb("FFFFFF"),     // Pure white paper & diagram canvas
)

// 2. Strict 4-Step Spacing Grid (2mm base unit)
#let S = (
  s1: 2mm,    // Tight inner gap
  s2: 4mm,    // Standard element / row gap
  s3: 6mm,    // Section / column gutter
  s4: 8mm,    // Major block separation
)

// 3. Border / Stroke & Radius Tokens
#let B = (
  thin: 0.5pt,
  mid: 0.75pt,
  heavy: 1.5pt,
  radius: 1.5mm,
)

// 4. Page Format & Strict 5-Step Type Scale (T1–T5 ONLY)
// Weights: T1=bold, T2=bold, T3=semibold, T4=regular, T5=medium
#let FORMATS = (
  "a4": (
    width: 210mm,
    height: 297mm,
    margin-x: 12mm,
    margin-top: 12mm,
    margin-bottom: 12mm,
    t1: 20pt,    // Cover / Sheet Title
    t2: 12pt,    // Section Title
    t3: 9.5pt,   // Step / Card Title
    t4: 8.5pt,   // Body / Action / Table Cell
    t5: 7.5pt,   // Meta / Badge / Qty / Footer
    leading: 0.52em,
  ),
  "a5": (
    width: 148mm,
    height: 210mm,
    margin-x: 11mm,
    margin-top: 14mm,
    margin-bottom: 13mm,
    t1: 17pt,
    t2: 11pt,
    t3: 9.5pt,
    t4: 8.5pt,
    t5: 7.5pt,
    leading: 0.52em,
  ),
)

#let get-fmt(name) = {
  if name in FORMATS { FORMATS.at(name) } else { FORMATS.at("a4") }
}
