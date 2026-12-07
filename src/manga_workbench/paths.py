from pathlib import Path
import os


def app_home():
    override = os.environ.get('MANGA_WORKBENCH_HOME')
    if override:
        return Path(override).expanduser()
    base = Path(os.environ['LOCALAPPDATA']) if os.environ.get('LOCALAPPDATA') else Path.home() / '.local/share'
    return base / 'MangaWorkbench'


def default_data_home():
    return Path.home() / 'MangaWorkbenchData'
