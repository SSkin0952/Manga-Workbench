"""Local integration smoke test; opens Tk windows using synthetic images only."""
import io
import multiprocessing
import os
from pathlib import Path
import sys
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / '_runtime')]


def main():
    import tkinter as tk
    from PIL import Image
    from manga_workbench.desktop.app import Workbench
    from manga_workbench.desktop.reader import Reader
    with tempfile.TemporaryDirectory(prefix='mangawb-gui-') as temporary:
        base = Path(temporary)
        os.environ['MANGA_WORKBENCH_HOME'] = str(base / 'settings')
        source = base / 'originals'; source.mkdir()
        for volume in range(1, 3):
            with zipfile.ZipFile(source / f'Demo{volume}.zip', 'w') as archive:
                for page in range(1, 4):
                    buffer = io.BytesIO()
                    Image.new('RGB', (480, 720), (55 * page, 60 * volume, 110)).save(buffer, 'PNG')
                    archive.writestr(f'{page}.png', buffer.getvalue())
        root = tk.Tk(); app = Workbench(root)
        errors = []
        root.report_callback_exception = lambda kind, value, traceback: errors.append(str(value))
        app.source.set(str(source)); app.output.set(str(base / 'exports')); app.workspace.set(str(base / 'workspace'))
        app.workers.set('2'); app.merge.set(True); app.split_pages.set('4')
        app.preview()
        deadline = time.monotonic() + 60
        while app.busy:
            root.update(); time.sleep(0.03)
            assert time.monotonic() < deadline, 'Preview timed out'
        assert app.plan and app.plan['total_pages'] == 6
        app.run()
        while app.busy:
            root.update(); time.sleep(0.03)
            assert time.monotonic() < deadline, 'Processing timed out'
        assert app.plan['status'] == 'completed', app.plan
        assert app.percent.get() == 100
        child = tk.Toplevel(root)
        reader = Reader(child, base=base / 'exports')
        for _ in range(12): root.update(); time.sleep(0.05)
        book = sorted((base / 'exports').glob('*.cbz'))[0]
        reader.open_item(book, from_start=True)
        for _ in range(30): root.update(); time.sleep(0.05)
        assert len(reader.entries) == 4
        reader.go(2, smooth=False)
        assert reader.index == 2
        reader.escape()
        root.update()
        assert not child.attributes('-fullscreen')
        assert not errors, errors
        print('GUI_SMOKE_OK: preview, conversion, merge, split, reader, seek, Esc', flush=True)
        hold = int(os.environ.get('MANGAWB_QA_HOLD', '0'))
        reader.show_library()
        until = time.monotonic() + hold
        while time.monotonic() < until:
            root.update(); time.sleep(0.04)
        reader.close(); app.close()


if __name__ == '__main__':
    multiprocessing.freeze_support()
    main()
