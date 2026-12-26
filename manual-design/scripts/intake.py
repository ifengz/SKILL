"""Read-only evidence intake for the manual assistant. Never infer a BOM from filenames."""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps
import pypdfium2 as pdfium


VIDEO = {'.mp4', '.mov', '.m4v', '.webm', '.avi', '.mkv'}
PICTURE = {'.jpg', '.jpeg', '.png', '.webp', '.tif', '.tiff'}


def _ffmpeg():
    if os.getenv('IMAGEIO_FFMPEG_EXE'):
        return os.environ['IMAGEIO_FFMPEG_EXE']
    exe = shutil.which('ffmpeg')
    if exe:
        return exe
    try:
        import imageio_ffmpeg
    except ImportError:
        return None
    return imageio_ffmpeg.get_ffmpeg_exe()


def _duration(exe, path):
    proc = subprocess.run([exe, '-hide_banner', '-nostdin', '-protocol_whitelist', 'file',
                           '-i', str(path), '-map', '0:v:0', '-frames:v', '1', '-an', '-f', 'null', '-'],
                          capture_output=True, text=True, timeout=60)
    duration = re.search(r'Duration: (\d+):(\d+):([\d.]+)', proc.stderr)
    if proc.returncode or not duration:
        raise ValueError('Cannot measure video duration: ' + proc.stderr[-300:])
    h, m, s = map(float, duration.groups())
    return 3600 * h + 60 * m + s


def _frame(exe, path, sec, dest):
    cmd = [exe, '-loglevel', 'error', '-nostdin', '-protocol_whitelist', 'file',
           '-ss', str(sec), '-i', str(path), '-map', '0:v:0', '-frames:v', '1', '-an',
           '-vf', 'scale=640:640:force_original_aspect_ratio=decrease', '-q:v', '2', str(dest)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if proc.returncode or not dest.is_file():
        raise ValueError(f'Frame at {sec}s unavailable: {proc.stderr[-240:]}')


def _pdf(source, dest):
    pages = []
    with pdfium.PdfDocument(source) as doc:
        for i in range(len(doc)):
            page = doc[i]
            try:
                text = page.get_textpage()
                try:
                    body = text.get_text_bounded().strip()
                finally:
                    text.close()
                name = f'page-{i+1}.jpg'
                bitmap = page.render(scale=min(2, 1200 / max(page.get_size())))
                try:
                    bitmap.to_pil().convert('RGB').save(dest / name, quality=89)
                finally:
                    bitmap.close()
                pages.append(dict(page=i + 1, text=body or None, preview=name))
            finally:
                page.close()
    return pages


def _contact_sheet(pictures, work):
    files = []
    for start in range(0, len(pictures), 16):
        batch = pictures[start:start + 16]
        sheet = Image.new('RGB', (1024, 252 * math.ceil(len(batch) / 4)), 'white')
        draw = ImageDraw.Draw(sheet)
        for j, (caption, path) in enumerate(batch):
            x, y = (j % 4) * 256, (j // 4) * 252
            with Image.open(path) as photo:
                photo.thumbnail((246, 217))
                sheet.paste(photo, (x + (256 - photo.width)//2, y + 6))
            draw.text((x + 10, y + 225), caption, fill='black')
        name = f'contact-{len(files)+1:02d}.jpg'
        sheet.save(work / name, quality=92)
        files.append(name)
    return files


def collect(folder, output):
    folder, output = Path(folder).resolve(), Path(output).resolve()
    if not folder.is_dir():
        raise ValueError('Provide a directory of product materials')
    if output.exists() or folder in output.parents or {'0-安装步骤', '1-output', '.git'} & set(output.parts):
        raise ValueError('Use a new folder outside the input, raw materials and releases')
    sources = sorted(p for p in folder.rglob('*') if p.is_file() and not any(
        x.startswith('.') or x in {'1-output', 'node_modules', '__pycache__'} for x in p.relative_to(folder).parts))
    if not sources:
        raise ValueError('No source files found')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp) / 'intake'
        work.mkdir()
        entries, pictures = [], []
        for i, p in enumerate(sources, 1):
            code = f'S{i:03d}'
            ext = p.suffix.lower()
            entry = dict(id=code, path=p.relative_to(folder).as_posix(), status='review', kind='other')
            entries.append(entry)
            if p.is_symlink() or folder not in p.resolve().parents:
                entry.update(status='error', reason='Linked files must be checked separately')
                continue
            dest = work / code
            dest.mkdir()
            try:
                if ext in PICTURE:
                    with Image.open(p) as src:
                        pic = ImageOps.exif_transpose(src).convert('RGB')
                        pic.thumbnail((1440, 1440))
                        pic.save(dest / 'view.jpg', quality=92)
                    entry.update(kind='photo', preview='view.jpg')
                    pictures.append((code, dest / 'view.jpg'))
                elif ext in VIDEO:
                    entry.update(kind='video', frames=[])
                    exe = _ffmpeg()
                    if not exe:
                        raise ValueError('Video needs ffmpeg or imageio-ffmpeg. No frames extracted.')
                    seconds = _duration(exe, p)
                    entry['seconds'] = seconds
                    interval = max(1, math.ceil(seconds / 32))
                    # Preserve seek times as sample positions, never as inferred action boundaries.
                    for sec in range(0, math.ceil(seconds), interval):
                        name = f'frame-{sec}.jpg'
                        _frame(exe, p, sec, dest / name)
                        entry['frames'].append(dict(second=sec, preview=name))
                        pictures.append((f'{code}@{sec//60:02d}:{sec%60:02d}', dest / name))
                elif ext == '.pdf':
                    pages = _pdf(p, dest)
                    entry.update(kind='pdf', pages=pages)
                    pictures.extend((f'{code}#p{x["page"]}', dest / x['preview']) for x in pages)
                elif ext in ('.md', '.txt', '.csv', '.yaml', '.yml', '.json'):
                    body = p.read_text(encoding='utf-8-sig')
                    (dest / 'text.txt').write_text(body, encoding='utf-8')
                    entry.update(kind='text', lines=len(body.splitlines()))
                elif ext == '.svg':
                    entry.update(kind='vector', status='original', reason='Inspect original vector artwork')
                    continue
                else:
                    entry['reason'] = 'Review original format separately'
                    continue
                entry['status'] = 'indexed'
            except (ValueError, OSError, subprocess.TimeoutExpired, pdfium.PdfiumError) as error:
                entry.update(status='error', reason=str(error))
        result = dict(sources=entries, contact_sheets=_contact_sheet(pictures, work))
        (work / 'sources.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        work.rename(output)
    return result


def validate_links(manifest, steps):
    """Check each locator against its own source, without claiming visual confirmation."""
    entries = {row['id']: row for row in manifest['sources']}
    issues = []
    for n, step in enumerate(steps, 1):
        refs = step.get('evidence')
        if not refs:
            issues.append(f'Step {n}: missing evidence')
            continue
        for ref in refs if isinstance(refs, list) else [refs]:
            token = re.fullmatch(r'(S[0-9]{3,})(?:@([0-9]+):([0-5][0-9])|#p([1-9][0-9]*)|#L([1-9][0-9]*))?', str(ref))
            source = entries.get(token[1]) if token else None
            ok = source and source['status'] in ('indexed', 'original')
            if ok and token[2]:
                ok = source['kind'] == 'video' and int(token[2])*60 + int(token[3]) < source['seconds']
            elif ok and token[4]:
                ok = source['kind'] == 'pdf' and int(token[4]) <= len(source['pages'])
            elif ok and token[5]:
                ok = source['kind'] == 'text' and int(token[5]) <= source['lines']
            elif ok:
                ok = source['kind'] in ('photo', 'vector')
            if not ok:
                issues.append(f'Step {n}: invalid or unavailable evidence {ref}')
    return issues
