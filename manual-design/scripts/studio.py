"""Local review of rendered candidates; source edits always create a fresh proof."""
from __future__ import annotations

import base64
import io
import json
import re
import shutil
import subprocess
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import quote, urlsplit
from xml.etree import ElementTree

from PIL import Image
from pypdfium2 import PdfiumError
import yaml

from compose import PAPERS, compose, proof_pages
from intake import validate_links
from manualctl import _next_revision
from verify_manual import verify_revision


UI = Path(__file__).resolve().parents[1] / 'assets' / 'studio.html'


def read_json(path):
    if path.is_symlink():
        raise ValueError('Linked review files are not allowed')
    return json.loads(path.read_text(encoding='utf-8'))


def replace_art(source, stem, payload):
    content = base64.b64decode(payload, validate=True)
    if len(content) > 10 * 1024 * 1024:
        raise ValueError('图片超过 10 MB')
    if content.lstrip().startswith(b'<'):
        svg = ElementTree.fromstring(content)
        if svg.tag.split('}')[-1] != 'svg':
            raise ValueError('请选择 SVG、PNG 或 JPEG 图片')
        ext = '.svg'
    else:
        with Image.open(io.BytesIO(content)) as image:
            ext = {"PNG": ".png", "JPEG": ".jpg"}.get(image.format)
            if not ext:
                raise ValueError('请选择 SVG、PNG 或 JPEG 图片')
            image.verify()
    assets = source / 'assets'
    marks = assets / 'marks.json'
    annotations = read_json(marks) if marks.is_file() else {}
    for old in assets.glob(stem + '.*'):
        if old.suffix in ('.svg', '.jpg', '.png', '.jpeg'):
            annotations.pop('/assets/' + old.name, None)
            old.unlink()  # only the temporary working copy
    if marks.is_file():
        marks.write_text(json.dumps(annotations, ensure_ascii=False), encoding='utf-8')
    (assets / (stem + ext)).write_bytes(content)


def check_reproduction(source, pdf, data, spec, scratch, typst):
    pages = proof_pages(pdf, data, spec)
    rebuilt = scratch / 'rebuilt.pdf'
    command = [typst, 'compile', '--root', '.', 'manual.typ', str(rebuilt)]
    result = subprocess.run(command, cwd=source, capture_output=True, text=True)
    if result.returncode:
        raise ValueError('归档源文件无法重新编译。' + result.stderr.strip())
    proof_pages(rebuilt, data, spec)
    for page in pages:
        preview = page['preview']
        if (pdf.parent / preview).read_bytes() != (scratch / preview).read_bytes():
            raise ValueError(f'第 {page["page"]} 页与所选候选稿不符，请重新排版')
    return pages


class Studio:
    def __init__(self, folder, typst, product=None):
        self.root = Path(folder).resolve()
        self.typst = typst
        self.product = Path(product).resolve() if product is not None else None
        self.downloads = {}
        if {'1-output', '0-安装步骤', '.git'} & set(self.root.parts):
            raise ValueError('请打开独立的 compose 评审目录')
        if self.product and {'1-output', '0-安装步骤', '.git'} & set(self.product.parts):
            raise ValueError('请选择产品根目录')
        self.history = self.root / 'edits'
        if self.history.is_symlink():
            raise ValueError('Linked history directory')
        self.state(0)

    def versions(self):
        return [0] + sorted(int(p.name[1:]) for p in self.history.glob('r*')
                            if re.fullmatch(r'r[1-9][0-9]*', p.name) and not p.is_symlink()
                            and (p / 'options.json').is_file())

    def folder(self, rev):
        if type(rev) != int or rev not in self.versions():
            raise ValueError('未找到此版本')
        return self.history / f'r{rev}' if rev else self.root

    def state(self, rev):
        folder = self.folder(rev)
        src = folder / 'source'
        if src.is_symlink() or (src / 'manual.yaml').is_symlink():
            raise ValueError('Linked review source')
        report = read_json(folder / 'options.json')
        m = yaml.safe_load((src / 'manual.yaml').read_text(encoding='utf-8'))
        parent = None
        if report.get('edited'):
            base = self.folder(report['edited']['base'])
            parent = read_json(base / 'options.json')['candidates']
        return dict(version=rev, versions=self.versions(), report=report, parent=parent, steps=m['steps'],
                    product=self.product.name if self.product else None, title=m['document']['title'])

    def selection(self, rev, payload):
        state = self.state(rev)
        if type(payload['latest']) != int or state['versions'][-1] != payload['latest']:
            raise ValueError('其他窗口已保存新版本，请重新加载')
        choices = {c['key']: c for c in state['report']['candidates']}
        selected = payload['format']
        if selected not in PAPERS or choices.get(selected, {}).get('result') != 'draft':
            raise ValueError('请选一个可用的版式')
        return state, choices, selected

    def save(self, payload):
        rev = payload['base']
        state, choices, selected = self.selection(rev, payload)
        report = state['report']
        n = payload['step']
        if type(n) != int or n < 1 or n > len(state['steps']):
            raise ValueError('未知步骤')
        title, actions, warning = payload['title'].strip(), payload['actions'], payload['warning'].strip()
        if not title or not isinstance(actions, list) or not actions or not all(isinstance(a, str) and a.strip() for a in actions):
            raise ValueError('标题和动作不能为空')
        original = self.folder(rev) / 'source'
        if any(p.is_symlink() for p in original.rglob('*')):
            raise ValueError('请使用本地图片和文案')
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            src = Path(tmp) / 'source'
            shutil.copytree(original, src)
            path = src / 'manual.yaml'
            data = yaml.safe_load(path.read_text(encoding='utf-8'))
            step = data['steps'][n-1]
            if step.get('warning') and not warning:
                raise ValueError('已有警示不能留空')
            if warning:
                step['warning'] = warning
            step.update(title=title, actions=[a.strip() for a in actions])
            slot = payload.get('slot', 'step')
            if slot not in ('step', 'detail'):
                raise ValueError('图片位置错误')
            if payload.get('image'):
                replace_art(src, f'{slot}-{n}', payload['image'])
            path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=160), encoding='utf-8')
            dest = Path(tmp) / 'review'
            focus = payload.get('focus') if selected == 'a4' else choices[selected]['focus']
            if focus is not None and type(focus) != int:
                raise ValueError('重点步骤错误')
            result = compose(src, dest, self.typst, mode=choices[selected]['mode'], focus=focus,
                             pocket=report['pocket_mm'], formats=list(choices))
            picked = next(c for c in result['candidates'] if c['key'] == selected)
            if picked['result'] != 'draft':
                raise ValueError('当前版式放不下，未保存。' + picked['reason'].splitlines()[0])
            result['edited'] = dict(base=rev, step=n, format=selected,
                                    replaced=slot if payload.get('image') else None)
            (dest / 'options.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
            new = state['versions'][-1] + 1
            self.history.mkdir(exist_ok=True)
            dest.rename(self.history / f'r{new}')
        return self.state(new)

    def export(self, payload):
        if self.product is None:
            raise ValueError('启动工作台时请指定产品目录')
        rev = payload['version']
        state, choices, key = self.selection(rev, payload)
        report = state['report']
        folder = self.folder(rev)
        original = folder / 'source'
        candidate = folder / f'{key}.pdf'
        spec = read_json(folder / f'{key}.json')
        if (candidate.is_symlink() or choices[key]['file'] != candidate.name or
                any(spec[field] != choices[key][field] for field in ('key', 'kind', 'pages', 'trim_mm'))):
            raise ValueError('候选文件与所选版式不符')
        if any(p.is_symlink() for p in original.rglob('*')):
            raise ValueError('请使用本地图片和文案')

        manual = self.product / 'manual.yaml'
        output = self.product / '1-output'
        if manual.is_symlink() or output.is_symlink():
            raise ValueError('产品文档与输出目录必须位于当前产品内')
        target = yaml.safe_load(manual.read_text(encoding='utf-8'))['document']
        data = yaml.safe_load((original / 'manual.yaml').read_text(encoding='utf-8'))
        doc = data['document']
        if (report['model'] != doc['model'] or
                any(not doc.get(k) or doc[k] != target.get(k) for k in ('model', 'id'))):
            raise ValueError('产品型号或 ID 与所选稿件不符')
        if target.get('status') == 'blocked' or doc['status'] != 'draft' or report['status'] != 'draft':
            raise ValueError('请检查产品状态，仅可导出可用的草稿')
        if report.get('evidence_links') != 'checked' or not (original / 'sources.json').is_file():
            raise ValueError('请先核对来源资料')
        gaps = validate_links(read_json(original / 'sources.json'), data['steps'])
        if gaps:
            raise ValueError('; '.join(gaps))

        revision, _ = _next_revision(self.product)
        destination = output / revision
        lang = doc['language'].upper().split('-')[0]
        name = re.sub(r'[^\w.-]+', '_', f"{doc['model']}_{key.upper()}_Assembly_{lang}.pdf")
        # Verify the complete, private edition before exposing its final rN directory.
        with tempfile.TemporaryDirectory(dir=output) as temp:
            scratch = Path(temp)
            edition = scratch / '1-output' / revision
            source = edition / 'source'
            shutil.copytree(original, source)
            shutil.copy2(folder / f'{key}.json', source / 'composition.json')
            (source / 'manual.typ').write_text('#include "_lib/compact.typ"\n', encoding='utf-8')
            pdf = edition / name
            shutil.copy2(candidate, pdf)
            pages = check_reproduction(source, pdf, data, spec, scratch, self.typst)
            shutil.copy2(edition / pages[0]['preview'], edition / 'preview.png')
            verification = verify_revision(scratch, revision, expect_a4=key == 'a4', expected_pages=spec['pages'])
            if verification['result'] == 'fail':
                raise ValueError('; '.join(verification['reasons']))
            verification.update(product=self.product.name, document_status='draft', review_version=rev,
                                format=key, previews=pages, evidence_links='checked', packaging_verified=False,
                                issues=report['issues'])
            (edition / 'verification.json').write_text(json.dumps(verification, indent=2, ensure_ascii=False), encoding='utf-8')
            (edition / 'README.md').write_text(
                f'# {self.product.name} {revision}\n\n'
                f'工作台第 {rev} 版，{key}，{len(pages)} 页，草稿（draft），禁止下印。\n\n'
                f'PDF 文件为 `{name}`。五金对账结果为 {verification["hardware_status"]}。装盒待实测。\n\n'
                '进入 `source` 目录，运行 `typst compile --root . manual.typ ../rebuilt.pdf` 复现。\n',
                encoding='utf-8')
            if destination.exists() or destination.is_symlink():
                raise ValueError('该版本已存在，请重新导出')
            edition.rename(destination)
        url = f'/export/{revision}.pdf'
        self.downloads[url] = destination / name
        return dict(revision=revision, pdf=name, url=url)


class ReviewHandler(BaseHTTPRequestHandler):
    def send(self, data, mime='application/json', status=200, download=None):
        if mime == 'application/json':
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', mime)
        if download:
            self.send_header('Content-Disposition', f"attachment; filename*=UTF-8''{quote(download)}")
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self' blob:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get('Host') != self.server.host:
            return self.send({}, status=403)
        studio = self.server.studio
        route = urlsplit(self.path).path
        try:
            if route == '/':
                return self.send(UI.read_bytes(), 'text/html; charset=utf-8')
            if route == '/state':
                return self.send(studio.state(studio.versions()[-1]))
            exported = studio.downloads.get(route)
            if exported and exported.resolve() == exported and exported.is_file():
                return self.send(exported.read_bytes(), 'application/pdf', download=exported.name)
            match = re.fullmatch(r'/v/([0-9]+)/(state|[a-z0-9]+[.]pdf|[a-z0-9]+/[0-9]+[.]png)', route)
            if match:
                rev, file = int(match[1]), match[2]
                if file == 'state':
                    return self.send(studio.state(rev))
                parent = studio.folder(rev)
                key = file.split('/')[0].split('.')[0]
                path = parent / file
                if key in PAPERS and path.resolve() == path and path.is_file():
                    return self.send(path.read_bytes(), 'application/pdf' if file.endswith('.pdf') else 'image/png')
        except (OSError, ValueError, KeyError, yaml.YAMLError):
            return self.send(dict(error='未找到指定的版本或页面'), status=404)
        self.send({}, status=404)

    def do_POST(self):
        if (self.path not in ('/save', '/export') or self.headers.get('Host') != self.server.host or
                self.headers.get('Origin') != 'http://' + self.server.host or
                self.headers.get_content_type() != 'application/json'):
            return self.send({}, status=403)
        try:
            length = int(self.headers.get('Content-Length', 0))
            if not 0 < length <= 15 * 1024 * 1024:
                raise ValueError('请求大小超出限制')
            payload = json.loads(self.rfile.read(length))
            studio = self.server.studio
            with self.server.writer:
                updated = studio.export(payload) if self.path == '/export' else studio.save(payload)
            return self.send(updated)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, yaml.YAMLError,
                PdfiumError, ElementTree.ParseError) as err:
            return self.send(dict(error=str(err)), status=400)


def serve(folder, typst, port, product=None):
    studio = Studio(folder, typst, product)
    with ThreadingHTTPServer(('127.0.0.1', port), ReviewHandler) as server:
        server.writer = Lock()
        server.studio = studio
        server.host = f'127.0.0.1:{server.server_port}'
        print('http://' + server.host + '/', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
