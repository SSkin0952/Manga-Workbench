from dataclasses import dataclass, asdict
from io import BytesIO
from pathlib import Path
import hashlib
import json
import zipfile
from PIL import Image, ImageOps
from .archives import MAX_MEMBER_BYTES, atomic_json, sha256_file


@dataclass
class ConversionOptions:
    mode: str = 'size'  # preserve, quality, lossless, size
    quality: int = 95
    max_bytes: int = 500_000
    allow_resize: bool = True
    method: int = 4

    def validate(self):
        if self.mode not in {'preserve', 'quality', 'lossless', 'size'}:
            raise ValueError('未知图片转换模式')
        if not 1 <= self.quality <= 100 or self.max_bytes < 100:
            raise ValueError('质量应为 1～100，体积上限至少为 100 字节')
        if not 0 <= self.method <= 6:
            raise ValueError('WebP method 应为 0～6')


def encode_webp(image, quality, options, lossless=False):
    with BytesIO() as buffer:
        image.save(buffer, 'WEBP', quality=quality, lossless=lossless, method=options.method)
        return buffer.getvalue()


def compress_image(source, options):
    source.seek(0)
    with ImageOps.exif_transpose(source) as oriented:
        mode = 'RGBA' if 'A' in oriented.getbands() or 'transparency' in oriented.info else 'RGB'
        image = oriented.convert(mode)
    resized = False
    try:
        if max(image.size) > 16383:
            if options.mode == 'lossless' or not options.allow_resize:
                raise ValueError('图片尺寸超过 WebP 单边 16383 像素上限；可保留原格式或允许缩小')
            image.thumbnail((16383, 16383), Image.Resampling.LANCZOS)
            resized = True
        if options.mode == 'lossless':
            return encode_webp(image, 100, options, True), image.size, 'lossless', resized
        if options.mode == 'quality':
            return encode_webp(image, options.quality, options), image.size, f'quality:{options.quality}', resized
        while True:
            data = encode_webp(image, 95, options)
            if len(data) <= options.max_bytes:
                return data, image.size, 'quality:95', resized
            data = encode_webp(image, 60, options)
            if len(data) <= options.max_bytes:
                best, quality = data, 60
                choices = (65, 70, 75, 80, 85, 90)
                low, high = 0, len(choices) - 1
                while low <= high:
                    middle = (low + high) // 2
                    candidate = encode_webp(image, choices[middle], options)
                    if len(candidate) <= options.max_bytes:
                        best, quality = candidate, choices[middle]
                        low = middle + 1
                    else:
                        high = middle - 1
                return best, image.size, f'quality:{quality}', resized
            if not options.allow_resize:
                raise ValueError('保留尺寸时无法满足体积上限；请提高上限或允许缩小')
            if image.size == (1, 1):
                raise ValueError('无法满足图片体积上限')
            scale = min(0.85, (options.max_bytes / len(data))**0.5 * 0.95)
            smaller = image.resize((max(1, int(image.width * scale)), max(1, int(image.height * scale))), Image.Resampling.LANCZOS)
            image.close()
            image = smaller
            resized = True
    finally:
        image.close()


def page_signature(page):
    path = Path(page['source'])
    stat = path.stat()
    signature = f'{path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}'
    if page.get('member') is not None:
        with zipfile.ZipFile(path) as archive:
            info = archive.getinfo(page['member'])
            signature += f'|{info.filename}|{info.CRC}|{info.file_size}'
    return hashlib.sha256(signature.encode()).hexdigest()


def process_page(page, target, settings):
    """Spawn-safe worker. Every output is job-owned; originals are read only."""
    options = ConversionOptions(**settings)
    options.validate()
    target = Path(target)
    metadata = target.with_suffix(target.suffix + '.json')
    if page_signature(page) != page['signature']:
        raise ValueError(f'原件已变化，请重新预览：{page["source"]}')
    if target.exists() and metadata.exists():
        saved = json.loads(metadata.read_text(encoding='utf-8'))
        if saved.get('source_signature') == page['signature'] and saved.get('settings') == settings and saved.get('output_sha256') == sha256_file(target):
            saved['output'] = str(target)
            saved['bytes'] = target.stat().st_size
            saved['resumed'] = True
            return saved
    # Incomplete files belong exclusively to this job's staging area.
    target.unlink(missing_ok=True)
    metadata.unlink(missing_ok=True)
    if page.get('member') is not None:
        with zipfile.ZipFile(page['source']) as archive:
            info = archive.getinfo(page['member'])
            if info.file_size > MAX_MEMBER_BYTES:
                raise ValueError('单页图片超过 256 MiB 上限')
            data = archive.read(info)
    else:
        path = Path(page['source'])
        if path.stat().st_size > MAX_MEMBER_BYTES:
            raise ValueError('单页图片超过 256 MiB 上限')
        data = path.read_bytes()
    source_hash = hashlib.sha256(data).hexdigest()
    with Image.open(BytesIO(data)) as source:
        before = source.size
        if source.width * source.height > 100_000_000:
            raise ValueError('图片超过 1 亿像素处理上限')
        animated = bool(getattr(source, 'is_animated', False))
        source.seek(0)
        source.load()
        reuse = (options.mode == 'size' and source.format == 'WEBP' and not animated
                 and source.getexif().get(274, 1) == 1 and len(data) <= options.max_bytes)
        if options.mode == 'preserve' or reuse:
            result, after = data, before
            policy, resized = ('preserved' if options.mode == 'preserve' else 'reused-webp'), False
        else:
            result, after, policy, resized = compress_image(source, options)
    if options.mode == 'size' and len(result) > options.max_bytes:
        raise ValueError('输出超过体积上限，未写入')
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with target.open('xb') as stream:
            stream.write(result)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    saved = {'source': page['source'], 'member': page.get('member'), 'source_book': page.get('book'),
             'source_signature': page['signature'], 'source_sha256': source_hash,
             'output': str(target), 'output_sha256': hashlib.sha256(result).hexdigest(),
             'bytes': len(result), 'before': list(before), 'after': list(after), 'policy': policy,
             'resized': resized, 'first_frame_only': animated and options.mode != 'preserve', 'settings': settings}
    atomic_json(metadata, saved)
    return saved
