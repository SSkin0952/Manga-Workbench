import re

IMAGE_EXTENSIONS = {'.png', '.webp', '.jpg', '.jpeg', '.bmp', '.gif'}
ARCHIVE_EXTENSIONS = {'.zip', '.cbz'}


def natural_key(value):
    name = str(value).replace('\\', '/').casefold()
    return tuple((1, int(part)) if part.isdigit() else (0, part)
                 for part in re.split(r'(\d+)', name)), str(value)


def safe_name(value):
    result = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', value).strip().rstrip('. ')
    if not result or result in {'.', '..'}:
        result = 'Untitled'
    if re.match(r'^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)', result, re.I):
        result = '_' + result
    return result[:160]
