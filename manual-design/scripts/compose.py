"""Local, print-size alternatives from one assembly draft. Never edits product files."""
from __future__ import annotations

import json
import math
import shutil
import subprocess
import tempfile
import unicodedata
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as raw
import yaml

import validate_manual
from intake import validate_links


LIB = Path(__file__).resolve().parents[1] / "assets" / "lib"
PAPERS = {"a4": (210, 297), "pocket": (80, 120), "a6": (105, 148),
          "book130": (130, 180), "a5": (148, 210), "fold": (90, 135)}


def images(root, data):
    """One source per slot, resolved locally. Only the named assets are staged."""
    files = {}

    def slot(stem, required=False):
        paths = [root / 'assets' / (stem + ext) for ext in ('.svg', '.png', '.jpg', '.jpeg')]
        matches = [p for p in paths if p.is_file()]
        if not matches:
            if required:
                raise ValueError(f"Missing illustration: assets/{stem}.svg, .png or .jpg")
            return None
        if len(matches) > 1:
            raise ValueError(f"Choose a single illustration for {stem}: {[p.name for p in matches]}")
        p = matches[0]
        if p.resolve().parent != root / 'assets':
            raise ValueError(f"Image must live inside assets: {p.name}")
        ref = '/assets/' + p.name
        files[ref] = p
        return ref

    graphics = []
    for n in range(1, len(data['steps']) + 1):
        graphics.append(dict(main=slot(f'step-{n}', True), detail=slot(f'detail-{n}')))
    inventory = {}
    for bucket, prefix in [('parts', 'p-'), ('hardware', 'h-')]:
        for item in data[bucket]:
            key = str(item['id'])
            inventory[prefix + key] = slot('part-' + key)
    marks_file = root / 'assets' / 'marks.json'
    if marks_file.is_symlink():
        raise ValueError('marks.json must be a local file')
    marks = json.loads(marks_file.read_text(encoding='utf-8')) if marks_file.is_file() else {}
    overview = slot('assembled')
    if not isinstance(marks, dict) or set(marks) - set(files):
        raise ValueError('marks.json must use the exact image paths, for example /assets/step-1.svg')
    return files, dict(graphics=graphics, inventory=inventory, marks=marks, overview=overview)


def layout(key, data, mode, focus, pocket, overview):
    width, height = PAPERS[key]
    steps = data['steps']
    count = len(steps)
    spec = dict(key=key, closed_mm=[width, height], mode=mode, focus=focus,
                within_pocket_xy=None, combined=False, turn_after=None, panels=1)
    if pocket:
        spec['within_pocket_xy'] = all(x <= y for x, y in zip(sorted([width, height]), sorted(pocket)))
        if not spec['within_pocket_xy']:
            raise ValueError(f'{width}×{height} mm exceeds the available footprint')
    if key == 'a4':
        return dict(spec, kind='single', pages=1, trim_mm=[width, height])

    faces = [dict(role='cover')]
    inventory = len(data['parts']) + len(data['hardware'])
    actions = [dict(role='step', n=i) for i in range(1, count + 1)]
    if key == 'fold':
        if count > 7:
            raise ValueError('More than four panels: compare booklets for this sequence')
        # An even number of actions leaves a dedicated inventory panel.
        if count % 2 == 0 and count > 2:
            faces.append(dict(role='parts', start=0, end=inventory))
        else:
            spec['combined'] = True
        faces += actions
        if len(faces) < 4:
            faces.append(dict(role='index'))
        if len(faces) < 4:
            faces.insert(1, dict(role='parts', start=0, end=inventory))
            spec['combined'] = False
        panels = len(faces) // 2
        if panels == 2:
            sides = [[3, 0], [1, 2]]
        else:
            sides = [list(range(panels)), list(range(panels, len(faces)))]
        turn = faces[sides[0][-1] if panels > 2 else 2].get('n')
        return dict(spec, kind='fold', panels=panels, faces=faces, sides=sides, pages=2,
                    turn_after=turn if turn != count else None, trim_mm=[width * panels, height],
                    folds_mm=[width*i for i in range(1, panels)])

    # Boundaries follow complete parts or steps. Keep the spine free of critical details.
    per_page = 14 if width == 80 else 18 if width == 105 else 30
    for start in range(0, inventory, per_page):
        faces.append(dict(role='parts', start=start, end=min(start + per_page, inventory)))
    faces += actions
    page_numbers = [i + 1 for i, desc in enumerate(faces) if desc['role'] == 'step']
    checks = [i + 1 for i, step in enumerate(steps) if step.get('warning')]
    extra = (-len(faces) - 1) % 4
    if extra and checks:
        faces.append(dict(role='checks', steps=checks))
        extra -= 1
    if extra and overview:
        faces.append(dict(role='overview'))
        extra -= 1
    while extra:
        group = max((x for x in faces if x['role'] == 'parts'),
                    key=lambda x: x['end'] - x['start'], default=None)
        if group is None or group['end'] - group['start'] < 2:
            raise ValueError('Not enough distinct material to fill a four-page signature. Use a fold.')
        start, end = group['start'], group['end']
        mid = (start + end + 1) // 2
        group['end'] = mid
        faces.insert(faces.index(group) + 1, dict(role='parts', start=mid, end=end))
        page_numbers = [n + 1 for n in page_numbers]
        extra -= 1
    faces.append(dict(role='index'))
    if len(faces) < 8:
        raise ValueError('Only one sheet needed. Use a half-fold instead.')
    return dict(spec, kind='saddle', faces=faces, pages=len(faces), step_pages=page_numbers,
                trim_mm=[width, height], sheets=len(faces) // 4)


def _clean(text):
    return ''.join(unicodedata.normalize('NFKC', text).casefold().split())


def _inspect_page(page, spec, index):
    """Use PDFium's ink bounds and the final text transform, including SVG scaling."""
    width, height = page.get_size()
    mm = 25.4 / 72
    if any(abs(a * mm - b) > 0.2 for a, b in zip((width, height), spec['trim_mm'])):
        raise ValueError('Wrong trim size')
    text = page.get_textpage()
    try:
        strings = text.get_text_bounded()
        if not strings.strip():
            raise ValueError('No readable text')
        # Compare real glyphs across lines, ignoring kerning within one baseline.
        zones = {}
        minimum = math.inf
        previous = None
        for i in range(text.count_chars()):
            char = chr(raw.FPDFText_GetUnicode(text, i))
            if char.isspace() or char in ('\x00', '\u200b'):
                previous = None
                continue
            x0, y0, x1, y1 = text.get_charbox(i)
            if x1 <= x0 or y1 <= y0:
                continue
            if min(x0, width - x1, y0, height - y1) * mm < 4.5:
                raise ValueError(f'Text close to trim at {x0*mm:.1f}, {(height-y1)*mm:.1f} mm')
            if any(x0 * mm < pos + 5 and x1 * mm > pos - 5 for pos in spec.get('folds_mm', [])):
                raise ValueError('Text in fold clearance')
            matrix = raw.FS_MATRIX()
            if not raw.FPDFText_GetMatrix(text, i, matrix):
                raise ValueError('Cannot measure text transform')
            size = raw.FPDFText_GetFontSize(text, i) * math.hypot(matrix.c, matrix.d)
            minimum = min(minimum, size)
            if size < 7.95:
                raise ValueError(f'Text below 8 pt: {size:.2f} pt at {x0*mm:.1f}, {(height-y1)*mm:.1f} mm')
            # PDFium expands e.g. the single “fl” glyph into two characters at one box.
            current = (x0, y0, x1, y1, matrix.e, matrix.f)
            if previous == current:
                continue
            previous = current
            for cell_x in range(int(x0 // 16), int(x1 // 16) + 1):
                for cell_y in range(int(y0 // 16), int(y1 // 16) + 1):
                    entries = zones.setdefault((cell_x, cell_y), [])
                    for left, low, right, high in entries:
                        dx = min(x1, right) - max(x0, left)
                        dy = min(y1, high) - max(y0, low)
                        if dx > min(right - left, x1 - x0) * 0.52 and dy > min(high - low, y1 - y0) * 0.36:
                            raise ValueError(f'Text collision at {x0*mm:.1f}, {(height-y1)*mm:.1f} mm')
                    entries.append((x0, y0, x1, y1))
        if not math.isfinite(minimum):
            raise ValueError('No measurable glyphs')
        if spec['kind'] == 'fold':
            panel = width / spec['panels']
            faces = {n: text.get_text_bounded(left=i*panel, right=(i+1)*panel)
                     for i, n in enumerate(spec['sides'][index])}
        else:
            faces = {index: strings}
        return faces, round(minimum, 2)
    finally:
        text.close()


def proof_pages(pdf, data, spec):
    """A proof is eligible only when each step survived on its own page or panel."""
    pages = []
    faces = {}
    with pdfium.PdfDocument(pdf) as doc:
        if len(doc) != spec['pages']:
            raise ValueError(f'Expected {spec["pages"]} pages, rendered {len(doc)}')
        for i in range(len(doc)):
            page = doc[i]
            try:
                content, minimum = _inspect_page(page, spec, i)
                faces.update(content)
                pages.append(dict(page=i + 1, min_type_pt=minimum))
            except ValueError as exc:
                raise ValueError(f'Page {i+1}: {exc}') from exc
            finally:
                page.close()
        steps = {face['n']: i for i, face in enumerate(spec.get('faces', [])) if face['role'] == 'step'}
        for n, step in enumerate(data['steps'], 1):
            text = _clean(faces[0 if spec['kind'] == 'single' else steps[n]])
            expected = [step['title'], *step['actions'], step.get('view', ''), step.get('warning', '')]
            if any(_clean(line) not in text for line in expected):
                raise ValueError(f'Step {n}: text or warning missing on its assigned face')
        flat = _clean(' '.join(faces.values()))
        for line in (data['document']['title'], data['document']['model'],
                     data['document'].get('notice', ''), data['document'].get('configuration', ''),
                     data.get('footer', '')):
            if _clean(line) not in flat:
                raise ValueError(f'Missing document text: {line}')
        previews = pdf.parent / spec['key']
        previews.mkdir()
        for i, record in enumerate(pages):
            page = doc[i]
            try:
                bitmap = page.render(scale=2.0)
                try:
                    path = previews / f'{i+1:02d}.png'
                    bitmap.to_pil().save(path)
                    record['preview'] = path.relative_to(pdf.parent).as_posix()
                finally:
                    bitmap.close()
            finally:
                page.close()
    return pages


def compose(root, output, typst, *, mode='auto', focus=None, pocket=None, formats=None):
    root = Path(root).resolve()
    output = Path(output).resolve()
    if {'0-安装步骤', '1-output', '.git'} & set(output.parts):
        raise ValueError('Review output must be outside raw materials and released versions')
    if output.exists():
        raise ValueError(f'Choose a new review directory: {output}')
    source = root / 'manual.yaml'
    if source.is_symlink() or (root / 'assets').is_symlink():
        raise ValueError('Use local manual.yaml and assets, not symbolic links')
    check = validate_manual.validate_manual(source, check_output=False)
    if check['kind'] != 'assembly' or check['status'] == 'blocked' or check['errors']:
        raise ValueError(f"Cannot compose this assembly: {check['status']} {check['issues']}")
    data = yaml.safe_load(source.read_text(encoding='utf-8'))
    legacy = [key for key in ('accessories', 'tools', 'compact_steps', 'configuration', 'notice') if data.get(key)]
    legacy.extend(f'document.{key}' for key in ('preparation', 'warning') if data['document'].get(key))
    for n, step in enumerate(data['steps'], 1):
        legacy.extend(f'steps[{n}].{key}' for key in ('note', 'use', 'items', 'usage', 'fixings') if step.get(key))
        if any(key in step and not isinstance(step[key], dict) for key in ('parts', 'hardware')):
            legacy.append(f'steps[{n}] usage maps')
    if legacy:
        raise ValueError('Map these legacy fields before composing: ' + ', '.join(legacy))
    if not all(isinstance(s.get('actions'), list) and s['actions'] for s in data['steps']):
        raise ValueError('Every step needs its own actions list')
    manifest = root / 'sources.json'
    if manifest.is_symlink():
        raise ValueError('Use a local sources.json')
    if manifest.is_file():
        evidence = json.loads(manifest.read_text(encoding='utf-8'))
        gaps = validate_links(evidence, data['steps'])
        if gaps:
            raise ValueError('; '.join(gaps))
        for entry in evidence['sources']:
            if entry['status'] != 'indexed':
                check['issues'].append(dict(severity='WARN', code='SOURCE_REVIEW', path=entry['id'],
                                            message=entry.get('reason', 'Review the original source')))
    if focus is not None and not 1 <= focus <= len(data['steps']):
        raise ValueError('Choose an existing step for focus')
    if pocket and min(pocket) <= 0:
        raise ValueError('Usable dimensions must be positive')
    assets, slots = images(root, data)
    output.parent.mkdir(parents=True, exist_ok=True)
    candidates = []
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp) / 'options'
        src = work / 'source'
        (src / 'assets').mkdir(parents=True)
        shutil.copytree(LIB, src / '_lib')
        for relative, path in assets.items():
            shutil.copy2(path, src / relative.lstrip('/'))
        if slots['marks']:
            shutil.copy2(root / 'assets/marks.json', src / 'assets/marks.json')
        if manifest.is_file():
            shutil.copy2(manifest, src / 'sources.json')
        # All variants are for review. A previous approval cannot authorize a new layout.
        data['document']['status'] = 'draft'
        (src / 'manual.yaml').write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')
        for key in dict.fromkeys(formats or PAPERS):
            candidate = dict(key=key, closed_mm=PAPERS[key], result='excluded')
            candidates.append(candidate)
            try:
                spec = layout(key, data, mode, focus, pocket, slots['overview'])
            except ValueError as err:
                candidate['reason'] = str(err)
                continue
            candidate.update(spec)
            config = src / 'composition.json'
            config.write_text(json.dumps(dict(spec, **slots), ensure_ascii=False), encoding='utf-8')
            pdf = work / (key + '.pdf')
            command = [typst, 'compile', '--root', '.', '_lib/compact.typ', str(pdf)]
            proc = subprocess.run(command, cwd=src, capture_output=True, text=True)
            if proc.returncode:
                candidate['reason'] = proc.stderr.strip()
                continue
            try:
                candidate['previews'] = proof_pages(pdf, data, spec)
            except ValueError as exc:
                candidate['reason'] = str(exc)
                pdf.unlink()
                continue
            candidate['result'] = 'draft'
            candidate['file'] = pdf.name
            shutil.copy2(config, work / (key + '.json'))
        config = src / 'composition.json'
        if config.exists():
            config.unlink()
        allowed = {row['key']: row for row in candidates if row['result'] == 'draft'}
        order = ('a4', 'pocket', 'fold', 'a6', 'book130', 'a5')
        best = next((k for k in order if k in allowed), None)
        result = dict(model=data['document']['model'], status='draft', pocket_mm=pocket,
                      evidence_links='checked' if manifest.is_file() else 'not_indexed',
                      recommended=best, packaging_verified=False,
                      candidates=candidates, issues=check['issues'])
        (work / 'options.json').write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
        work.rename(output)
    return result
