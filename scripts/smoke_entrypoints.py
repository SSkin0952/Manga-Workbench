"""Open each GUI through launcher.pyw and close it using its normal window handler."""
import os
from pathlib import Path
import runpy
import sys
import tempfile
import tkinter as tk

ROOT = Path(__file__).resolve().parents[1]
mode = sys.argv[1] if len(sys.argv) > 1 else 'default'
assert mode in {'default', 'workbench', 'reader'}

with tempfile.TemporaryDirectory(prefix='mangawb-entry-') as directory:
    temporary = Path(directory)
    library = temporary / 'library'; library.mkdir()
    os.environ['MANGA_WORKBENCH_HOME'] = str(temporary / 'settings')
    expected = '漫画阅读器' if mode == 'reader' else '漫画处理工作台'
    observed, errors = [], []
    mainloop = tk.Tk.mainloop
    def check_and_close(root):
        def finish():
            observed.append(root.title())
            errors.extend(child.title() for child in root.winfo_children() if isinstance(child, tk.Toplevel))
            root.tk.call(root.protocol('WM_DELETE_WINDOW'))
        root.after(600, finish)
        mainloop(root)
    tk.Tk.mainloop = check_and_close
    sys.argv = [str(ROOT / 'launcher.pyw')]
    if mode != 'default': sys.argv.append(mode)
    if mode == 'reader': sys.argv.extend(['--directory', str(library)])
    runpy.run_path(str(ROOT / 'launcher.pyw'), run_name='__main__')
    assert len(observed) == 1 and expected in observed[0], observed
    assert not errors, f'Unexpected secondary window: {errors}'
    print(f'ENTRYPOINT_OK: {mode} -> {observed[0]}')
