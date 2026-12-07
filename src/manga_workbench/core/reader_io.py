from io import BytesIO
from pathlib import Path
import zipfile
from PIL import Image, ImageOps
from .ordering import IMAGE_EXTENSIONS, natural_key
from .archives import image_infos, MAX_MEMBER_BYTES


def image_entries(path):
    path = Path(path)
    if path.is_dir():
        return sorted((p.name for p in path.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
                       and not p.name.startswith('.')), key=natural_key)
    with zipfile.ZipFile(path) as archive:
        return [i.filename for i in image_infos(archive)]


def read_image(path, name):
    path = Path(path)
    if path.is_dir():
        source = Image.open(path / name)
    else:
        with zipfile.ZipFile(path) as archive:
            info = archive.getinfo(name)
            if info.file_size > MAX_MEMBER_BYTES:
                raise ValueError('单页图片超过处理上限')
            source = Image.open(BytesIO(archive.read(info)))
    with source:
        source.seek(0)
        return ImageOps.exif_transpose(source).convert('RGB')


def decode_image(path, name, size):
    image = read_image(path, name)
    scale = min(size[0] / image.width, size[1] / image.height)
    return image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.Resampling.LANCZOS)
