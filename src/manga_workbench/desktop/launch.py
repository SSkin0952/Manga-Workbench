"""Independent GUI entry points shared by source and portable distributions."""
import argparse


def reader_main(directory=None):
    import tkinter as tk
    from .reader import Reader
    root = tk.Tk()
    Reader(root, base=directory)
    root.mainloop()


def main(argv=None):
    parser = argparse.ArgumentParser(description='MangaWorkbench 桌面启动入口')
    parser.add_argument('application', nargs='?', choices=['workbench', 'reader'], default='workbench')
    parser.add_argument('--directory', help='阅读器打开的漫画目录')
    args = parser.parse_args(argv)
    if args.application == 'reader':
        reader_main(args.directory)
    else:
        from .app import main as workbench_main
        workbench_main()
