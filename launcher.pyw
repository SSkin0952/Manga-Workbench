from pathlib import Path
import multiprocessing
import sys
import traceback

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))
if (ROOT / '_runtime').is_dir(): sys.path.insert(0, str(ROOT / '_runtime'))

if __name__ == '__main__':
    multiprocessing.freeze_support()
    try:
        from manga_workbench.desktop.launch import main
        main()
    except Exception:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk(); root.withdraw()
        messagebox.showerror('MangaWorkbench 启动失败', traceback.format_exc() + '\n请按 README 安装依赖，或运行 python run.py 查看详细信息。')
        root.destroy()
