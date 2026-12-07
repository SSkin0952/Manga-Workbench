"""Source-checkout entry; installed users can use `manga-workbench` directly."""
from pathlib import Path
import multiprocessing
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))
if (ROOT / '_runtime').is_dir():
    sys.path.insert(0, str(ROOT / '_runtime'))

if __name__ == '__main__':
    multiprocessing.freeze_support()
    from manga_workbench.cli import main
    raise SystemExit(main())
