from contextlib import contextmanager
from pathlib import Path, PurePosixPath
import hashlib
import json
import os
import re
import shutil
import stat
import uuid
import zipfile

from .ordering import IMAGE_EXTENSIONS, natural_key

MAX_MEMBER_BYTES = 256 * 1024 * 1024
MAX_ARCHIVE_BYTES = 32 * 1024**3
MAX_ARCHIVE_ENTRIES = 100_000


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for data in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(data)
    return digest.hexdigest()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name('.' + path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def safe_member(name):
    normalized = name.replace('\\', '/')
    parts = PurePosixPath(normalized).parts
    if not parts or normalized.startswith('/') or any(p in {'.', '..'} or ':' in p for p in parts):
        raise ValueError(f'不安全的压缩包路径：{name}')
    if any(p.rstrip('. ') != p or not p for p in parts):
        raise ValueError(f'不兼容的压缩包路径：{name}')
    if any(re.search(r'[<>"|?*\x00-\x1f]', p) or re.match(r'^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)', p, re.I) for p in parts):
        raise ValueError(f'不兼容的文件名：{name}')
    return Path(*parts)


def checked_infos(archive):
    infos = archive.infolist()
    if len(infos) > MAX_ARCHIVE_ENTRIES or sum(i.file_size for i in infos) > MAX_ARCHIVE_BYTES:
        raise ValueError('压缩包条目或解压后体积超过处理上限')
    seen = set()
    for info in infos:
        relative = safe_member(info.filename)
        if stat.S_ISLNK(info.external_attr >> 16):
            raise ValueError(f'不支持压缩包中的链接：{info.filename}')
        if info.flag_bits & 1:
            raise ValueError('不支持加密压缩包，请先解密')
        if info.is_dir():
            continue
        key = relative.as_posix().casefold()
        if key in seen:
            raise ValueError(f'压缩包存在重名条目：{info.filename}')
        seen.add(key)
    return infos


def image_infos(archive):
    return sorted((i for i in checked_infos(archive) if not i.is_dir()
                   and Path(i.filename).suffix.lower() in IMAGE_EXTENSIONS
                   and not any(p.startswith('.') or p == '__MACOSX' for p in PurePosixPath(i.filename).parts)),
                  key=lambda i: natural_key(i.filename))


def extract_archive(source, destination, cancelled=lambda: False):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(source) as archive:
        for info in checked_infos(archive):
            if cancelled():
                raise InterruptedError('任务已暂停')
            target = destination / safe_member(info.filename)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as inp, target.open('xb') as out:
                shutil.copyfileobj(inp, out, 1024 * 1024)
    return sum(1 for p in destination.rglob('*') if p.is_file())


def validate_archive(path, validate_images=False):
    from PIL import Image
    count = 0
    with zipfile.ZipFile(path) as archive:
        infos = checked_infos(archive)
        corrupt = archive.testzip()
        if corrupt:
            raise ValueError(f'ZIP 校验失败：{corrupt}')
        for info in infos:
            if info.is_dir() or Path(info.filename).suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            count += 1
            if validate_images:
                with archive.open(info) as stream, Image.open(stream) as image:
                    image.verify()
    return count


def pack_files(files, target, cancelled=lambda: False):
    """files is [(local path, archive member)]; stored pages avoid pointless recompression."""
    with zipfile.ZipFile(target, 'x', compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
        for path, name in files:
            if cancelled():
                raise InterruptedError('任务已暂停')
            safe_member(name)
            archive.write(path, name)


def folder_files(root):
    root = Path(root)
    files = []
    for current, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = sorted((d for d in dirs if not (Path(current) / d).is_symlink()), key=natural_key)
        for name in names:
            path = Path(current) / name
            if path.is_symlink():
                raise ValueError(f'不处理链接文件：{path}')
            files.append((path, path.relative_to(root).as_posix()))
    return sorted(files, key=lambda item: natural_key(item[1]))


def publish(source, target):
    source, target = Path(source), Path(target)
    if target.exists():
        raise FileExistsError(f'目标已存在，未覆盖：{target}')
    if os.name != 'nt' and source.is_file():
        os.link(source, target)  # same-volume staging, exclusive final publication
        source.unlink()
    else:
        source.rename(target)


@contextmanager
def task_lock(job_dir):
    lock = Path(job_dir) / 'running.lock'
    if lock.exists():
        try:
            pid = int(lock.read_text(encoding='utf-8'))
            if os.name == 'nt':
                import ctypes
                kernel = ctypes.WinDLL('kernel32', use_last_error=True)
                kernel.OpenProcess.restype = ctypes.c_void_p
                handle = kernel.OpenProcess(0x1000, False, pid)
                if handle:
                    code = ctypes.c_ulong()
                    kernel.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
                    kernel.CloseHandle(ctypes.c_void_p(handle))
                    alive = code.value == 259
                else:
                    alive = ctypes.get_last_error() == 5
            else:
                try: os.kill(pid, 0); alive = True
                except ProcessLookupError: alive = False
            if not alive: lock.unlink()
        except (ValueError, OSError):
            raise RuntimeError(f'任务锁无法验证，请确认任务未运行后检查：{lock}')
    with lock.open('x', encoding='utf-8') as stream:
        stream.write(str(os.getpid()))
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)
