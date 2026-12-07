from dataclasses import dataclass, field, asdict
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import os
import re
import uuid
import zipfile

from .archives import checked_infos, image_infos, folder_files
from .conversion import ConversionOptions
from .ordering import ARCHIVE_EXTENSIONS, IMAGE_EXTENSIONS, natural_key, safe_name

OPERATIONS = {'pipeline', 'group', 'extract', 'convert', 'merge', 'split', 'pack'}


@dataclass
class TaskSpec:
    input: str
    output: str
    workspace: str
    operation: str = 'pipeline'
    format: str = 'cbz'
    conversion: ConversionOptions = field(default_factory=ConversionOptions)
    merge: bool = False
    group: bool = False
    split_pages: int = 0
    split_bytes: int = 0
    workers: int = 8
    single_book: bool = False

    def validate(self):
        if any(not str(p).strip() for p in (self.input, self.output, self.workspace)):
            raise ValueError('原件、成品和工作目录均不可为空')
        if self.operation not in OPERATIONS or self.format not in {'folder', 'zip', 'cbz'}:
            raise ValueError('未知处理操作或导出格式')
        source, output, work = (Path(p).expanduser().resolve() for p in (self.input, self.output, self.workspace))
        if not source.exists() or source.is_symlink():
            raise ValueError('原件不存在或为链接，请重新选择')
        if source.is_dir() and (output == source or source in output.parents or work == source or source in work.parents):
            raise ValueError('成品和工作目录必须位于原件目录之外，避免重复扫描处理结果')
        if output == work or work in output.parents or output in work.parents:
            raise ValueError('工作目录和成品目录应为互不包含的独立目录')
        if output.exists() and not output.is_dir() or work.exists() and not work.is_dir():
            raise ValueError('工作目录或成品目录不是文件夹')
        if not 1 <= self.workers <= 32 or self.split_pages < 0 or not 0 <= self.split_bytes <= 2_000_000_000:
            raise ValueError('并发应为 1～32，分卷页数不可为负，单卷体积上限为 2000 MB')
        self.conversion.validate()
        if self.operation == 'pack' and (not source.is_dir() or self.format == 'folder'):
            raise ValueError('打包需要选择文件夹，导出格式应为 ZIP 或 CBZ')
        self.input, self.output, self.workspace = map(str, (source, output, work))


def file_stamp(path):
    path = Path(path).resolve()
    stat = path.stat()
    return {'path': str(path), 'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns}


def _signature(stamp, member=None):
    text = f'{stamp["path"]}|{stamp["size"]}|{stamp["mtime_ns"]}'
    if member:
        text += f'|{member.filename}|{member.CRC}|{member.file_size}'
    return hashlib.sha256(text.encode()).hexdigest()


def _archive_book(path):
    path = Path(path).resolve()
    stamp = file_stamp(path)
    with zipfile.ZipFile(path) as archive:
        infos = checked_infos(archive)
        pages = [{'source': str(path), 'member': i.filename, 'name': i.filename, 'book': path.stem,
                  'bytes': i.file_size, 'signature': _signature(stamp, i)} for i in image_infos(archive)]
        other = sum(not i.is_dir() for i in infos) - len(pages)
    return {'title': path.stem, 'kind': 'archive', 'source': str(path), 'sources': [stamp], 'pages': pages, 'other_files': other}


def _folder_book(path):
    path = Path(path).resolve()
    files = folder_files(path)
    pages = []
    for image, relative in files:
        if image.suffix.lower() not in IMAGE_EXTENSIONS or any(p.startswith('.') or p == '__MACOSX' for p in Path(relative).parts):
            continue
        stamp = file_stamp(image)
        pages.append({'source': str(image), 'member': None, 'name': relative, 'book': path.name,
                      'bytes': stamp['size'], 'signature': _signature(stamp)})
    return {'title': path.name, 'kind': 'folder', 'source': str(path),
            'sources': [file_stamp(p) for p, _ in files], 'pages': pages, 'other_files': len(files) - len(pages)}


def discover_books(spec):
    source = Path(spec.input)
    if source.is_file():
        if source.suffix.lower() not in ARCHIVE_EXTENSIONS:
            raise ValueError('请选择 ZIP / CBZ 文件或包含漫画的文件夹')
        return [_archive_book(source)]
    if spec.single_book:
        return [_folder_book(source)]
    if spec.operation == 'pack':
        children = sorted((p for p in source.iterdir() if p.is_dir() and not p.is_symlink() and not p.name.startswith('.')), key=lambda p: natural_key(p.name))
        direct_images = any(p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS for p in source.iterdir())
        return [_folder_book(p) for p in ([source] if direct_images or not children else children)]
    books = []
    def walk(directory):
        children = sorted((p for p in directory.iterdir() if not p.is_symlink() and not p.name.startswith('.') and p.name != '__MACOSX'), key=lambda p: natural_key(p.name))
        images = [p for p in children if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS]
        if images:
            # A selected book may contain chapter subfolders; keep the complete relative order.
            books.append(_folder_book(directory))
            for p in children:
                if p.is_file() and p.suffix.lower() in ARCHIVE_EXTENSIONS:
                    books.append(_archive_book(p))
            return
        for child in children:
            if child.is_file() and child.suffix.lower() in ARCHIVE_EXTENSIONS:
                books.append(_archive_book(child))
            elif child.is_dir():
                has_archive = any(p.is_file() and p.suffix.lower() in ARCHIVE_EXTENSIONS for p in child.rglob('*') if not p.is_symlink())
                if has_archive:
                    walk(child)
                else:
                    book = _folder_book(child)
                    if book['pages']:
                        books.append(book)
    walk(source)
    return books


def merge_books(books):
    groups, remaining = {}, []
    for book in books:
        match = re.fullmatch(r'(.+?)(\d+)', book['title'])
        if match:
            groups.setdefault(match[1], []).append((int(match[2]), book))
        else:
            remaining.append(book)
    for prefix, entries in groups.items():
        entries.sort(key=lambda pair: (pair[0], natural_key(pair[1]['title'])))
        if len(entries) < 2:
            remaining.append(entries[0][1]); continue
        ordered = [b for _, b in entries]
        remaining.append({'title': prefix.rstrip(), 'kind': 'merged', 'source': '',
                          'sources': [s for b in ordered for s in b['sources']],
                          'pages': [p for b in ordered for p in b['pages']],
                          'volumes': [b['title'] for b in ordered],
                          'other_files': sum(b['other_files'] for b in ordered)})
    return sorted(remaining, key=lambda b: natural_key(b['title']))


def build_plan(spec):
    spec.validate()
    books = discover_books(spec)
    warnings = []
    if spec.operation in {'group', 'extract'}:
        books = [b for b in books if b['kind'] == 'archive']
    elif spec.operation != 'pack':
        books = [b for b in books if b['pages']]
    if not books:
        raise ValueError('没有找到可处理的项目；检查原件目录，或勾选“所选文件夹作为一本”')
    if spec.merge or spec.operation == 'merge':
        if spec.operation in {'group', 'extract', 'pack'}:
            raise ValueError('分组、解包和原样打包不能同时合卷')
        books = merge_books(books)
    if spec.operation == 'split' and not spec.split_pages and not spec.split_bytes:
        raise ValueError('拆卷需要设置每卷页数或体积上限')
    used = set()
    for number, book in enumerate(books, 1):
        book['id'] = f'book-{number:05d}'
        title = safe_name(book['title'])
        category = ''
        match = re.match(r'^\[([^\]]+)\]', book['title'])
        if (spec.group or spec.operation == 'group') and match:
            category = safe_name(match[1])
        candidate, counter = title, 1
        while (category.casefold(), candidate.casefold()) in used:
            counter += 1; candidate = f'{title}__{counter}'
        used.add((category.casefold(), candidate.casefold()))
        book['export_name'], book['category'] = candidate, category
        if book['other_files'] and spec.operation not in {'pack', 'extract', 'group'}:
            warnings.append(f'{book["title"]}：{book["other_files"]} 个非图片项不进入页图成品，原件保留')
    return {'schema': 1, 'id': uuid.uuid4().hex, 'created': datetime.now(timezone.utc).isoformat(),
            'spec': asdict(spec), 'books': books, 'warnings': warnings,
            'total_pages': sum(len(b['pages']) for b in books), 'status': 'planned', 'results': {}, 'errors': []}


def spec_from_dict(data):
    data = dict(data)
    data['conversion'] = ConversionOptions(**data.get('conversion', {}))
    return TaskSpec(**data)
