"""MangaReader: local ZIP / image-folder reader, cover shelf and sliding sidebar."""
import hashlib
import io
import json
import math
import os
import queue
import re
import sys
import threading
import time
import zipfile
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, font as tkfont

HERE = Path(__file__).resolve().parent
from PIL import Image, ImageTk, ImageOps
from ..core.ordering import natural_key
from ..core.reader_io import image_entries, read_image, decode_image
from ..paths import app_home

EXTENSIONS = {'.webp', '.png', '.jpg', '.jpeg', '.gif', '.bmp'}
ARCHIVES = {'.zip', '.cbz'}
BG = '#11151d'
PANEL = '#1b222e'
CARD = '#202936'
FIELD = '#111923'
FG = '#edf1f5'
MUTED = '#93a2b7'
ACCENT = '#f5b39b'
BORDER = '#303b4c'
FONT = 'Microsoft YaHei UI'






def scan_library(directory, excluded=HERE):
    directory = Path(directory)
    items = [p for p in directory.iterdir() if p.resolve() != Path(excluded).resolve()
             and not p.name.startswith('.') and not p.is_symlink()
             and (p.is_dir() or p.suffix.lower() in ARCHIVES)]
    items.sort(key=lambda p: natural_key(p.name))
    if any(p.is_file() and p.suffix.lower() in EXTENSIONS for p in directory.iterdir()):
        items.insert(0, directory)
    return items


def scan_archives(root, cancelled=lambda: False):
    """Index archive filenames without opening ZIPs or traversing linked/hidden folders."""
    root = Path(root)
    archives, visited = [], set()
    for current, directories, files in os.walk(root, followlinks=False):
        if cancelled(): return []
        current = Path(current)
        resolved = current.resolve()
        if resolved in visited or resolved == HERE:
            directories[:] = []
            continue
        visited.add(resolved)
        directories[:] = [name for name in directories if not name.startswith('.')
                          and not (current / name).is_symlink()
                          and (current / name).resolve() not in visited
                          and (current / name).resolve() != HERE]
        for name in files:
            if cancelled(): return []
            path = current / name
            if not name.startswith('.') and path.suffix.lower() in ARCHIVES and not path.is_symlink():
                archives.append(path)
    return sorted(archives, key=lambda p: natural_key(p.relative_to(root)))


def sort_library(items, field='名称', descending=False, location=None):
    """Keep image folders together; sort archives by their compressed file metadata."""
    folders = sorted((p for p in items if p.is_dir()), key=lambda p: natural_key(p.name))
    if location in folders:
        folders.remove(location)
        folders.insert(0, location)
    def key(path):
        if field == '名称': return natural_key(path.name)
        try:
            stat = path.stat()
            value = stat.st_size if field == '文件大小' else getattr(stat, 'st_birthtime_ns', stat.st_ctime_ns)
        except OSError:
            value = -1
        return value, natural_key(path.name)
    archives = sorted((p for p in items if not p.is_dir()), key=key, reverse=descending)
    return folders + archives






def cover_source(path, visited=None):
    """Folders preview direct images first; containers preview their first readable descendant."""
    path = Path(path)
    visited = set() if visited is None else visited
    resolved = path.resolve()
    if resolved in visited or path.is_symlink():
        return None
    visited.add(resolved)
    entries = image_entries(path)
    if entries:
        return path, entries[0], len(entries)
    if path.is_dir():
        for child in scan_library(path):
            if child == path:
                continue
            try:
                result = cover_source(child, visited)
                if result:
                    return result[0], result[1], 0
            except (OSError, ValueError, zipfile.BadZipFile, RuntimeError):
                continue
    return None


def make_cover(path, size, cache_directory):
    source = cover_source(path)
    if source is None:
        return None, 0
    book, name, count = source
    stat = (book / name).stat() if book.is_dir() else book.stat()
    key = hashlib.sha256(f'{book}|{name}|{stat.st_size}|{stat.st_mtime_ns}|{size}|v2'.encode()).hexdigest()
    cache_file = Path(cache_directory) / (key + '.jpg')
    if cache_file.exists():
        try:
            with Image.open(cache_file) as image:
                return image.copy(), count
        except OSError:
            pass
    image = read_image(book, name)
    image = ImageOps.fit(image, size, Image.Resampling.LANCZOS, centering=(0.5, 0.25))
    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        image.save(cache_file, 'JPEG', quality=86)
    except OSError:
        pass
    return image, count


class Reader:
    PANEL_WIDTH = 292
    COLUMNS = 6
    ROWS = 4
    HIDE_SECONDS = 3.0

    def __init__(self, root, base=None, settings_path=None):
        self.root = root
        self.settings_path = Path(settings_path) if settings_path else app_home() / 'reader_settings.json'
        self.cover_directory = (self.settings_path.parent / '_cache' / 'covers') if settings_path else app_home() / 'cache' / 'covers'
        try:
            self.settings = json.loads(self.settings_path.read_text(encoding='utf-8'))
            if not isinstance(self.settings, dict): self.settings = {}
        except (OSError, ValueError):
            self.settings = {}
        selected = base if base is not None else self.settings.get('library_directory')
        self.base = Path(selected) if selected else None
        self.location = self.base
        self.progress = self.settings.get('books', {})
        if not isinstance(self.progress, dict): self.progress = {}
        self.entries, self.items, self.filtered = [], [], []
        self.path = None
        self.index, self.position = 0, 0.0
        self.generation = self.shelf_generation = 0
        self.cache, self.covers = OrderedDict(), OrderedDict()
        self.cover_counts, self.cover_errors = {}, {}
        self.pending, self.cover_pending = set(), set()
        self.results = queue.Queue()
        self.pool = ThreadPoolExecutor(max_workers=3)
        self.cover_pool = ThreadPoolExecutor(max_workers=2)
        self.search_pool = ThreadPoolExecutor(max_workers=1)
        self.search_cancel = threading.Event()
        self.archive_index = None
        self.archive_index_pending = False
        self.archive_index_error = ''
        self.animation = self.auto_job = self.resize_job = self.slide_job = None
        self.transition = None
        self.seek_job = None
        self.seek_target = 0
        self.seeking = self.seek_resume = False
        self.idle_job = self.poll_job = None
        self.sidebar_x, self.sidebar_target = -self.PANEL_WIDTH, -self.PANEL_WIDTH
        self.last_near = time.monotonic()
        self.reveal_blocked_until = 0.0
        self.library_visible = True
        self.fullscreen, self.closed = True, False
        self.mode = tk.StringVar(value=self.settings.get('mode', '纵向滚动'))
        self.seconds = tk.StringVar(value=str(self.settings.get('seconds', 5)))
        self.auto = tk.BooleanVar(value=False)
        self.page_var = tk.StringVar(value='1')
        self.status = tk.StringVar()
        self.search = tk.StringVar()
        self.shelf_info = tk.StringVar(value='正在扫描…')
        self.directory_text = tk.StringVar(value=str(self.location) if self.location else '尚未选择漫画目录')
        self.sort_field = tk.StringVar(value=self.settings.get('sort_field', '名称'))
        self.sort_order = tk.StringVar(value=self.settings.get('sort_order', '升序'))
        self.progress_text = tk.StringVar(value='打开漫画后可拖动')
        root.title('MangaWorkbench · 漫画阅读器')
        root.geometry('1440x900')
        root.minsize(1000, 650)
        root.configure(bg=BG)
        root.attributes('-fullscreen', True)
        self.configure_styles()
        self.canvas = tk.Canvas(root, bg=BG, highlightthickness=0)
        self.content_left = self.PANEL_WIDTH + 20
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.build_library()
        self.build_sidebar()
        self.footer = tk.Label(root, textvariable=self.status, bg=FIELD, fg=MUTED,
                               font=(FONT, 9), padx=15, pady=7, anchor='w')
        self.edge = tk.Label(root, text='›', bg=PANEL, fg=ACCENT, font=(FONT, 17), cursor='hand2')
        self.edge.place(x=0, rely=0.5, anchor='w', width=18, height=64)
        self.edge.bind('<Enter>', lambda e: self.show_controls())
        self.canvas.bind('<Configure>', self.resized)
        self.shelf_canvas.bind('<Configure>', self.shelf_resized)
        root.bind('<Escape>', self.escape)
        root.bind('<F11>', self.toggle_fullscreen)
        root.bind('<Left>', lambda e: self.key_move(e, -1))
        root.bind('<Right>', lambda e: self.key_move(e, 1))
        root.bind('<Up>', lambda e: self.key_move(e, -1))
        root.bind('<Down>', lambda e: self.key_move(e, 1))
        root.bind('<Prior>', lambda e: self.key_move(e, -1))
        root.bind('<Next>', lambda e: self.key_move(e, 1))
        root.bind('<Home>', lambda e: self.key_jump(e, 0))
        root.bind('<End>', lambda e: self.key_jump(e, len(self.entries) - 1))
        root.bind('<space>', self.space)
        root.bind('<MouseWheel>', self.wheel)
        root.bind('<Motion>', self.motion)
        root.bind('<Control-o>', lambda e: self.toggle_library())
        root.bind('<BackSpace>', self.back)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.search.trace_add('write', lambda *_: self.filter_library())
        self.root.after(80, self.startup)
        self.poll_job = self.root.after(30, self.poll)
        self.idle_job = self.root.after(100, self.check_sidebar)
        self.show_controls()

    def configure_styles(self):
        style = ttk.Style(self.root)
        style.theme_use('clam')
        style.configure('Dark.TSpinbox', fieldbackground=FIELD, background=CARD, foreground=FG,
                        bordercolor=BORDER, arrowcolor=MUTED, padding=6, insertcolor=FG)
        style.configure('Dark.Vertical.TScrollbar', background=BORDER, troughcolor=BG,
                        bordercolor=BG, arrowcolor=MUTED, lightcolor=BG, darkcolor=BG)
        style.map('Dark.TSpinbox', fieldbackground=[('readonly', FIELD)])
        style.configure('Dark.TCombobox', fieldbackground=FIELD, background=CARD, foreground=FG,
                        bordercolor=BORDER, arrowcolor=MUTED, padding=6)
        style.map('Dark.TCombobox', fieldbackground=[('readonly', FIELD)], foreground=[('readonly', FG)],
                  selectbackground=[('readonly', FIELD)], selectforeground=[('readonly', FG)])
        self.title_font = tkfont.Font(family=FONT, size=10)

    def button(self, parent, text, command, accent=False, **kwargs):
        bg, fg = (ACCENT, '#2b211e') if accent else (CARD, FG)
        button = tk.Button(parent, text=text, command=command, bg=bg, fg=fg, activebackground='#ffd0bc' if accent else '#303e50',
                           activeforeground=fg, relief='flat', bd=0, font=(FONT, 10), cursor='hand2',
                           padx=12, pady=9, anchor='center', **kwargs)
        button.bind('<Enter>', lambda e: button.configure(bg='#ffd0bc' if accent else '#303e50'))
        button.bind('<Leave>', lambda e: button.configure(bg=bg))
        return button

    def label(self, parent, text, size=10, color=FG, **kwargs):
        return tk.Label(parent, text=text, bg=parent.cget('bg'), fg=color, font=(FONT, size), **kwargs)

    def build_library(self):
        self.library = tk.Frame(self.root, bg=BG)
        self.place_library()
        header = tk.Frame(self.library, bg=BG)
        header.pack(fill='x', padx=36, pady=(24, 8))
        titles = tk.Frame(header, bg=BG)
        self.label(titles, 'M A N G A   R E A D E R', 9, ACCENT).pack(anchor='w')
        self.library_title = self.label(titles, '我的书架', 24)
        self.library_title.pack(anchor='w', pady=(3, 3))
        tk.Label(titles, textvariable=self.shelf_info, bg=BG, fg=MUTED, font=(FONT, 9), anchor='w').pack(anchor='w')
        actions = tk.Frame(header, bg=BG)
        actions.pack(side='right', anchor='center')
        titles.pack(side='left', fill='x', expand=True)
        self.label(actions, '搜索', 9, MUTED).pack(side='left', padx=(0, 9))
        self.search_entry = tk.Entry(actions, textvariable=self.search, bg=CARD, fg=FG, insertbackground=ACCENT,
                                     relief='flat', bd=0, font=(FONT, 11), width=23)
        self.search_entry.pack(side='left', ipady=10, padx=(0, 12))
        self.button(actions, '上一级', self.parent_library).pack(side='left', padx=4)
        self.button(actions, '刷新书架', self.scan).pack(side='left', padx=4)
        self.button(actions, '全屏  F11', self.toggle_fullscreen).pack(side='left', padx=4)
        sorting = tk.Frame(self.library, bg=BG)
        sorting.pack(fill='x', padx=36, pady=(6, 0))
        self.button(sorting, '选择漫画目录', self.choose_directory, True).pack(side='left', padx=(0, 14))
        self.label(sorting, '排序', 9, MUTED).pack(side='left', padx=(0, 10))
        for variable, values, width in ((self.sort_field, ('名称', '创建日期', '文件大小'), 11),
                                        (self.sort_order, ('升序', '降序'), 7)):
            combo = ttk.Combobox(sorting, textvariable=variable, values=values, state='readonly',
                                 style='Dark.TCombobox', width=width, font=(FONT, 10))
            combo.pack(side='left', padx=(0, 10))
            combo.bind('<<ComboboxSelected>>', self.sort_changed)
        self.label(sorting, '文件夹在前 · ZIP / CBZ 按所选方式排列', 9, MUTED).pack(side='left', padx=8)
        tk.Label(self.library, textvariable=self.directory_text, bg=BG, fg=MUTED,
                 font=(FONT, 9), anchor='w').pack(fill='x', padx=36, pady=(9, 0))
        body = tk.Frame(self.library, bg=BG)
        body.pack(fill='both', expand=True, padx=(32, 18), pady=(14, 20))
        self.shelf_canvas = tk.Canvas(body, bg=BG, highlightthickness=0, yscrollincrement=30)
        self.shelf_canvas.pack(side='left', fill='both', expand=True)
        self.shelf_scrollbar = ttk.Scrollbar(body, orient='vertical', style='Dark.Vertical.TScrollbar', command=self.shelf_scroll)
        self.shelf_scrollbar.pack(side='right', fill='y', padx=(8, 0))
        self.shelf_canvas.configure(yscrollcommand=self.shelf_scrollbar.set)

    def build_sidebar(self):
        self.sidebar = tk.Frame(self.root, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        self.sidebar.place(x=self.sidebar_x, y=0, width=self.PANEL_WIDTH, relheight=1)
        self.sidebar_canvas = tk.Canvas(self.sidebar, bg=PANEL, highlightthickness=0, yscrollincrement=24)
        self.sidebar_canvas.pack(fill='both', expand=True)
        content = tk.Frame(self.sidebar_canvas, bg=PANEL)
        window = self.sidebar_canvas.create_window(0, 0, window=content, anchor='nw', width=self.PANEL_WIDTH - 2)
        content.bind('<Configure>', lambda e: self.sidebar_canvas.configure(scrollregion=self.sidebar_canvas.bbox('all')))
        self.sidebar_canvas.bind('<Configure>', lambda e: self.sidebar_canvas.itemconfigure(window, width=e.width))
        body = tk.Frame(content, bg=PANEL)
        body.pack(fill='both', expand=True, padx=21, pady=22)
        self.label(body, 'M A N G A   R E A D E R', 9, ACCENT).pack(anchor='w')
        self.label(body, '阅读控制', 21).pack(anchor='w', pady=(5, 20))
        self.button(body, '▦  返回封面书架', lambda: self.show_library(self.location), True).pack(fill='x')
        self.button(body, '选择漫画目录', self.choose_directory).pack(fill='x', pady=(8, 0))
        self.button(body, '浏览当前文件夹', self.browse_current).pack(fill='x', pady=(8, 16))
        self.label(body, '翻页与阅读', 9, MUTED).pack(anchor='w', pady=(0, 8))
        row = tk.Frame(body, bg=PANEL)
        row.pack(fill='x')
        self.button(row, '‹  上一页', lambda: self.move(-1)).pack(side='left', fill='x', expand=True, padx=(0, 4))
        self.button(row, '下一页  ›', lambda: self.move(1)).pack(side='left', fill='x', expand=True, padx=(4, 0))
        self.mode_buttons = {}
        for mode in ('纵向滚动', '左右翻页'):
            button = self.button(body, mode, lambda value=mode: self.set_mode(value))
            button.pack(fill='x', pady=(8, 0))
            self.mode_buttons[mode] = button
        self.update_modes()
        tk.Frame(body, bg=BORDER, height=1).pack(fill='x', pady=17)
        self.auto_button = self.button(body, '自动翻页  ·  已关闭', self.toggle_auto)
        self.auto_button.pack(fill='x')
        row = tk.Frame(body, bg=PANEL)
        row.pack(fill='x', pady=(9, 17))
        self.label(row, '间隔', 10, MUTED).pack(side='left')
        spin = ttk.Spinbox(row, from_=0.5, to=3600, increment=0.5, textvariable=self.seconds,
                           width=7, style='Dark.TSpinbox', command=self.schedule_auto)
        spin.pack(side='left', padx=10)
        spin.bind('<Return>', lambda e: self.schedule_auto())
        spin.bind('<FocusOut>', lambda e: self.schedule_auto())
        self.label(row, '秒 / 页', 9, MUTED).pack(side='left')
        row = tk.Frame(body, bg=PANEL)
        row.pack(fill='x')
        self.label(row, '页码', 10, MUTED).pack(side='left')
        entry = tk.Entry(row, textvariable=self.page_var, width=7, bg=FIELD, fg=FG, insertbackground=ACCENT,
                         relief='flat', font=(FONT, 11), justify='center')
        entry.pack(side='left', ipady=8, padx=10)
        entry.bind('<Return>', self.jump_input)
        self.button(row, '跳转', self.jump_input).pack(side='right', fill='x', expand=True)
        progress_row = tk.Frame(body, bg=PANEL)
        progress_row.pack(fill='x', pady=(13, 0))
        self.label(progress_row, '阅读进度', 9, MUTED).pack(side='left')
        tk.Label(progress_row, textvariable=self.progress_text, bg=PANEL, fg=ACCENT, font=(FONT, 9)).pack(side='right')
        self.progress_canvas = tk.Canvas(body, height=32, bg=PANEL, highlightthickness=0, cursor='hand2')
        self.progress_canvas.pack(fill='x', pady=(2, 0))
        self.progress_canvas.bind('<Configure>', lambda e: self.render_progress())
        self.progress_canvas.bind('<Button-1>', self.seek_press)
        self.progress_canvas.bind('<B1-Motion>', self.seek_drag)
        self.progress_canvas.bind('<ButtonRelease-1>', self.seek_release)
        tk.Frame(body, bg=BORDER, height=1).pack(fill='x', pady=17)
        self.button(body, '全屏 / 窗口  ·  F11', self.toggle_fullscreen).pack(fill='x')
        self.button(body, '退出阅读器', self.close).pack(fill='x', pady=(8, 0))
        self.label(body, '鼠标离开 3 秒后，面板向左收起\n靠近屏幕左边缘即可展开\n\n方向键翻页  ·  空格自动播放\nEsc 退出全屏  ·  Ctrl+O 返回书架', 9, MUTED,
                   justify='left', anchor='w').pack(anchor='w', pady=(19, 0))
        self.collapse_button = tk.Button(self.sidebar, text='‹', command=self.force_hide_controls,
            bg=CARD, fg=ACCENT, activebackground=BORDER, activeforeground=FG,
            relief='flat', bd=0, font=(FONT, 15), cursor='hand2', takefocus=False)
        self.collapse_button.place(relx=1, x=-3, y=16, anchor='ne', width=25, height=32)

    def startup(self):
        if self.base is None:
            self.scan()
            self.choose_directory()
        else:
            self.scan()

    def choose_directory(self, directory=None):
        if directory is None:
            options = dict(parent=self.root, title='选择漫画目录（支持外接硬盘）', mustexist=True)
            if self.location is not None and self.location.is_dir():
                options['initialdir'] = str(self.location)
            directory = filedialog.askdirectory(**options)
        if not directory:
            return False
        selected = Path(directory)
        try:
            if not selected.is_dir():
                raise OSError('目录不存在或硬盘尚未连接。')
            # Validate access before replacing the current selection.
            next(selected.iterdir(), None)
        except OSError as exc:
            messagebox.showerror('无法选择目录', str(exc), parent=self.root)
            return False
        self.base = selected
        self.show_library(selected)
        return True

    def scan(self):
        self.items = []
        self.shelf_generation += 1
        self.search_cancel.set()
        self.search_cancel = threading.Event()
        self.archive_index = None
        self.archive_index_pending = False
        self.archive_index_error = ''
        self.covers.clear()
        self.cover_counts.clear()
        self.cover_errors.clear()
        if self.location is None:
            self.filter_library()
            return
        try:
            self.items = scan_library(self.location)
        except OSError as exc:
            self.filter_library()
            self.shelf_info.set('目录不可用：连接硬盘后刷新，或重新选择漫画目录')
            messagebox.showerror('无法读取目录', f'{self.location}\n\n{exc}\n\n若使用外接硬盘，请连接后刷新，或选择其他目录。', parent=self.root)
            return
        self.filter_library()

    def filter_library(self):
        query = self.search.get().strip().casefold()
        candidates = self.items
        if query and self.location is not None:
            if self.archive_index is None and not self.archive_index_pending:
                self.request_archive_index()
            candidates = list(dict.fromkeys([*self.items, *(self.archive_index or [])]))
        self.filtered = sort_library([p for p in candidates if query in p.name.casefold()],
                                     self.sort_field.get(), self.sort_order.get() == '降序', self.location)
        self.shelf_canvas.yview_moveto(0)
        self.library_title.configure(text='我的书架' if self.location is None or self.location == self.base else self.location.name)
        self.directory_text.set(str(self.location) if self.location else '尚未选择漫画目录 · 可选择本机或外接硬盘上的文件夹')
        folders = sum(p.is_dir() for p in self.filtered)
        self.shelf_info.set(f'{len(self.filtered)} 项  ·  {folders} 个文件夹  ·  {self.COLUMNS} 列 × {self.ROWS} 行')
        if query and self.archive_index_pending:
            self.shelf_info.set(self.shelf_info.get() + '  ·  正在搜索子目录…')
        elif query and self.archive_index_error:
            self.shelf_info.set(self.shelf_info.get() + '  ·  搜索未完成，请刷新重试')
        self.render_shelf()

    def request_archive_index(self):
        self.archive_index_pending = True
        key = (self.shelf_generation, self.location)
        future = self.search_pool.submit(scan_archives, self.location, self.search_cancel.is_set)
        def done(result):
            try: self.results.put(('archives', key, result.result(), None))
            except Exception as error: self.results.put(('archives', key, [], str(error)))
        future.add_done_callback(done)

    def sort_changed(self, event=None):
        self.filter_library()
        self.persist_settings()

    def shelf_resized(self, event=None):
        self.render_shelf()

    def shelf_scroll(self, *args):
        self.shelf_canvas.yview(*args)
        self.render_shelf()

    def shorten(self, text, width):
        if self.title_font.measure(text) <= width: return text
        while text and self.title_font.measure(text + '…') > width: text = text[:-1]
        return text + '…'

    def shelf_layout(self):
        width, height = max(1, self.shelf_canvas.winfo_width()), max(1, self.shelf_canvas.winfo_height())
        gap = 14
        return max(30, (width - gap * (self.COLUMNS - 1)) / self.COLUMNS), max(60, (height - gap * (self.ROWS - 1)) / self.ROWS), gap

    def render_shelf(self):
        if not self.library_visible or self.closed: return
        canvas = self.shelf_canvas
        canvas.delete('all')
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < 100 or height < 100: return
        if not self.filtered:
            canvas.configure(scrollregion=(0, 0, width, height))
            canvas.create_text(width / 2, height / 2 - 45, text=('请选择漫画目录' if self.location is None else '还没有找到漫画') if not self.search.get() else '没有匹配的项目', fill=FG, font=(FONT, 20))
            canvas.create_text(width / 2, height / 2 - 5, text='支持本机、外接硬盘中的 ZIP、CBZ 和图片文件夹', fill=MUTED, font=(FONT, 11))
            canvas.create_rectangle(width / 2 - 90, height / 2 + 30, width / 2 + 90, height / 2 + 76,
                                    fill=ACCENT, outline='', tags='choose-directory')
            canvas.create_text(width / 2, height / 2 + 53, text='选择漫画目录', fill='#2b211e', font=(FONT, 11), tags='choose-directory')
            canvas.tag_bind('choose-directory', '<Button-1>', lambda e: self.choose_directory())
            return
        cell_w, cell_h, gap = self.shelf_layout()
        stride = cell_h + gap
        rows = math.ceil(len(self.filtered) / self.COLUMNS)
        canvas.configure(scrollregion=(0, 0, width, max(height, rows * stride - gap)))
        top = max(0, canvas.canvasy(0))
        first_row, last_row = max(0, int(top // stride) - 1), min(rows, math.ceil((top + height) / stride) + 1)
        image_size = (max(1, int(cell_w - 2)), max(1, int(cell_h - 43)))
        keep = set()
        for index in range(first_row * self.COLUMNS, min(len(self.filtered), last_row * self.COLUMNS)):
            path = self.filtered[index]
            key = (str(path), image_size)
            keep.add(key)
            x, y = (index % self.COLUMNS) * (cell_w + gap), (index // self.COLUMNS) * stride
            tag = f'book:{index}'
            canvas.create_rectangle(x, y, x + cell_w, y + cell_h - 41, fill=CARD, outline=BORDER, width=1, tags=(tag, f'border:{index}'))
            picture = self.covers.get(key)
            if picture is not None:
                canvas.create_image(x + cell_w / 2, y + (cell_h - 43) / 2 + 1, image=picture, tags=tag)
            else:
                canvas.create_text(x + cell_w / 2, y + (cell_h - 43) / 2, text='▱' if path.is_dir() else '▤', fill='#53677f', font=(FONT, 28), tags=tag)
                self.request_cover(path, image_size)
            canvas.create_rectangle(x + 6, y + 6, x + (49 if path.is_dir() else 37), y + 25, fill=FIELD, outline='', tags=tag)
            canvas.create_text(x + 12, y + 15, text='文件夹' if path.is_dir() else 'ZIP', anchor='w', fill=FG, font=(FONT, 8), tags=tag)
            label = '本目录图片' if path == self.location else (path.name if path.is_dir() else path.stem)
            canvas.create_text(x + 1, y + cell_h - 29, text=self.shorten(label, cell_w - 3), anchor='w', fill=FG, font=self.title_font, tags=tag)
            count = self.cover_counts.get(str(path), 0)
            progress = self.progress.get(str(path), {})
            detail = ('读取失败 · 右键重试' if self.cover_errors.get(str(path)) else
                      f'继续第 {progress.get("page", 0) + 1} 页' if progress else
                      f'{count} 页' if count else '浏览文件夹' if path.is_dir() else '读取封面中…')
            if self.search.get().strip() and not path.is_dir() and path.parent != self.location:
                detail = f'{path.parent.relative_to(self.location)} · {detail}'
            canvas.create_text(x + 1, y + cell_h - 9, text=self.shorten(detail, cell_w - 3), anchor='w', fill=MUTED, font=(FONT, 8), tags=tag)
            canvas.tag_bind(tag, '<Button-1>', lambda e, p=path: self.open_item(p))
            canvas.tag_bind(tag, '<Button-3>', lambda e, p=path: self.item_menu(e, p))
            canvas.tag_bind(tag, '<Enter>', lambda e, i=index: canvas.itemconfigure(f'border:{i}', outline=ACCENT, width=2))
            canvas.tag_bind(tag, '<Leave>', lambda e, i=index: canvas.itemconfigure(f'border:{i}', outline=BORDER, width=1))
        for key in list(self.covers):
            if key not in keep: del self.covers[key]

    def request_cover(self, path, size):
        key = (self.shelf_generation, str(path), size)
        if key in self.cover_pending or (str(path), size) in self.covers or str(path) in self.cover_errors: return
        self.cover_pending.add(key)
        future = self.cover_pool.submit(make_cover, path, size, self.cover_directory)
        def done(result):
            try:
                image, count = result.result()
                self.results.put(('cover', key, image, count, None))
            except Exception as exc:
                self.results.put(('cover', key, None, 0, str(exc)))
        future.add_done_callback(done)

    def item_menu(self, event, path):
        menu = tk.Menu(self.root, tearoff=False, bg=PANEL, fg=FG, activebackground=CARD, activeforeground=ACCENT, font=(FONT, 10))
        menu.add_command(label='打开 / 继续阅读', command=lambda: self.open_item(path))
        menu.add_command(label='从第一页开始', command=lambda: self.open_item(path, True))
        if path.is_dir(): menu.add_command(label='浏览文件夹内的项目', command=lambda: self.show_library(path))
        menu.add_separator()
        menu.add_command(label='重新加载封面', command=lambda: self.reload_cover(path))
        try: menu.tk_popup(event.x_root, event.y_root)
        finally: menu.grab_release()

    def reload_cover(self, path):
        self.cover_errors.pop(str(path), None)
        for key in list(self.covers):
            if key[0] == str(path): del self.covers[key]
        self.render_shelf()

    def show_library(self, directory=None):
        self.remember_progress()
        self.auto.set(False)
        self.schedule_auto()
        self.cancel_animation()
        self.library_visible = True
        self.render_progress()
        self.location = Path(directory) if directory else self.location
        self.search.set('')
        self.place_library()
        self.library.lift()
        self.edge.lift()
        self.sidebar.lift()
        self.footer.place_forget()
        self.scan()
        self.root.focus_set()
        self.persist_settings()

    def toggle_library(self, show=None):
        if show is False or (show is None and self.library_visible and self.entries):
            self.library_visible = False
            self.library.place_forget()
            self.canvas.focus_set()
            self.draw()
        else:
            self.show_library()

    def place_library(self):
        # Keep this gutter reserved even while the panel is hidden; covers never sit beneath it.
        self.library.place(x=self.content_left, y=0, relwidth=1, width=-self.content_left, relheight=1)

    def parent_library(self):
        if self.location is not None and self.location != self.base:
            self.show_library(self.location.parent)

    def browse_current(self):
        self.show_library(self.path if self.path and self.path.is_dir() else self.path.parent if self.path else self.location)

    def back(self, event=None):
        if self.input_focused(): return
        if self.library_visible: self.parent_library()
        else: self.show_library()
        return 'break'

    def open_item(self, path, from_start=False):
        path = Path(path)
        try:
            entries = image_entries(path)
            if not entries:
                if path.is_dir(): self.show_library(path); return
                raise ValueError('压缩包中没有支持的图片。')
        except Exception as exc:
            messagebox.showerror('无法打开漫画', str(exc), parent=self.root)
            return
        self.remember_progress()
        self.cancel_animation()
        self.generation += 1
        self.cache.clear()
        self.path, self.entries = path, entries
        stored = self.progress.get(str(path), {})
        legacy = self.settings.get('page', 0) if self.settings.get('archive') == str(path) else 0
        self.index = 0 if from_start else max(0, min(len(entries) - 1, int(stored.get('page', legacy))))
        self.position = float(self.index)
        self.toggle_library(False)
        self.show_controls()
        self.schedule_auto()

    def request_image(self, index):
        key = (self.generation, index)
        if key in self.pending or index in self.cache: return
        self.pending.add(key)
        size = (max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height()))
        future = self.pool.submit(decode_image, self.path, self.entries[index], size)
        def done(result):
            try: self.results.put(('page', key, result.result(), None))
            except Exception as exc: self.results.put(('page', key, None, str(exc)))
        future.add_done_callback(done)

    def poll(self):
        changed = shelf_changed = False
        while True:
            try: result = self.results.get_nowait()
            except queue.Empty: break
            if result[0] == 'archives':
                _, (generation, location), archives, error = result
                if generation != self.shelf_generation or location != self.location: continue
                self.archive_index = archives
                self.archive_index_pending = False
                self.archive_index_error = error or ''
                self.filter_library()
            elif result[0] == 'cover':
                _, key, image, count, error = result
                self.cover_pending.discard(key)
                generation, path, size = key
                if generation != self.shelf_generation: continue
                self.cover_counts[path] = count
                if image is not None:
                    self.covers[(path, size)] = ImageTk.PhotoImage(image)
                else:
                    self.cover_errors[path] = error or ''
                shelf_changed = True
            else:
                _, (generation, index), image, error = result
                self.pending.discard((generation, index))
                if generation != self.generation: continue
                self.cache[index] = ImageTk.PhotoImage(image) if image is not None else '图片读取失败：' + str(error)
                changed = True
        if changed: self.draw()
        if shelf_changed: self.render_shelf()
        if not self.closed: self.poll_job = self.root.after(30, self.poll)

    def draw(self):
        self.canvas.delete('all')
        if not self.entries or self.library_visible: return
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        center = round(self.position)
        keep = set(range(max(0, center - 2), min(len(self.entries), center + 3)))
        if self.transition: keep.add(self.transition['from'])
        for index in list(self.cache):
            if index not in keep: del self.cache[index]
        for index in sorted(keep, key=lambda i: abs(i - self.position)): self.request_image(index)
        pages = range(max(0, math.floor(self.position)), min(len(self.entries), math.ceil(self.position) + 1))
        if self.transition: pages = (self.transition['from'], self.transition['to'])
        for index in pages:
            if self.transition:
                direction = 1 if self.transition['to'] > self.transition['from'] else -1
                offset = (-self.transition['fraction'] if index == self.transition['from'] else 1 - self.transition['fraction']) * direction
            else: offset = index - self.position
            x = w / 2 + (offset * w if self.mode.get() == '左右翻页' else 0)
            y = h / 2 + (offset * h if self.mode.get() == '纵向滚动' else 0)
            picture = self.cache.get(index)
            if picture is None or isinstance(picture, str):
                self.canvas.create_text(x, y, text=picture or '正在读取图片…', fill=FG, font=(FONT, 15), width=max(200, w - 80))
            else: self.canvas.create_image(x, y, image=picture)
        self.page_var.set(str(self.index + 1))
        self.render_progress()
        self.status.set(f'{self.index + 1} / {len(self.entries)}   ·   {self.path.name}   ·   {self.entries[self.index]}')

    def cancel_animation(self):
        if self.animation: self.root.after_cancel(self.animation); self.animation = None
        self.transition = None

    def go(self, target, smooth=True):
        if not self.entries or self.library_visible: return
        previous = self.index
        self.cancel_animation()
        target = max(0, min(len(self.entries) - 1, target))
        self.index = target
        start = self.position
        if not smooth or abs(target - start) < 0.001:
            self.position = float(target); self.draw(); return
        distant = abs(target - start) > 2
        if distant:
            self.position = float(target)
            self.transition = {'from': previous, 'to': target, 'fraction': 0.0}
        began = time.monotonic()
        def frame():
            t = min(1.0, (time.monotonic() - began) / 0.48)
            eased = t * t * (3 - 2 * t)
            if distant:
                self.transition['fraction'] = eased
                if t >= 1: self.transition = None
            else: self.position = start + (target - start) * eased
            self.draw()
            if t < 1: self.animation = self.root.after(16, frame)
            else: self.animation = None
        frame()

    def render_progress(self):
        canvas = self.progress_canvas
        canvas.delete('all')
        width = max(24, canvas.winfo_width())
        enabled = bool(self.entries) and not self.library_visible
        value = self.seek_target if self.seeking else self.index
        fraction = value / max(1, len(self.entries) - 1) if enabled else 0
        x = 10 + (width - 20) * fraction
        canvas.create_line(10, 16, width - 10, 16, fill=BORDER, width=5, capstyle=tk.ROUND)
        if enabled:
            canvas.create_line(10, 16, x, 16, fill=ACCENT, width=5, capstyle=tk.ROUND)
        canvas.create_oval(x - 6, 10, x + 6, 22, fill=ACCENT if enabled else MUTED, outline='')
        self.progress_text.set(f'{value + 1} / {len(self.entries)}' if enabled else '打开漫画后可拖动')

    def seek_press(self, event):
        if not self.entries or self.library_visible: return 'break'
        self.seeking = True
        self.seek_resume = self.auto.get()
        self.auto.set(False); self.schedule_auto()
        self.seek_drag(event)
        return 'break'

    def seek_drag(self, event):
        if not self.seeking: return 'break'
        width = max(24, self.progress_canvas.winfo_width())
        fraction = max(0, min(1, (event.x - 10) / (width - 20)))
        self.seek_target = round(fraction * max(0, len(self.entries) - 1))
        self.render_progress()
        if self.seek_job is None: self.seek_job = self.root.after(65, self.commit_seek)
        return 'break'

    def commit_seek(self):
        self.seek_job = None
        if self.seek_target != self.index: self.go(self.seek_target)

    def seek_release(self, event):
        if not self.seeking: return 'break'
        self.seek_drag(event)
        if self.seek_job: self.root.after_cancel(self.seek_job); self.seek_job = None
        self.commit_seek()
        self.seeking = False
        self.render_progress()
        self.auto.set(self.seek_resume); self.schedule_auto()
        return 'break'

    def move(self, delta):
        self.go(self.index + delta)
        self.schedule_auto()

    def input_focused(self):
        return isinstance(self.root.focus_get(), (tk.Entry, ttk.Entry, ttk.Spinbox))

    def key_move(self, event, delta):
        if not self.input_focused() and not self.library_visible:
            self.move(delta); return 'break'

    def key_jump(self, event, target):
        if not self.input_focused() and not self.library_visible:
            self.go(target, False); self.schedule_auto(); return 'break'

    def wheel(self, event):
        x, y = self.pointer_position()
        if 0 <= x <= self.sidebar_x + self.PANEL_WIDTH and self.sidebar_x > -self.PANEL_WIDTH:
            self.sidebar_canvas.yview_scroll(-2 if event.delta > 0 else 2, 'units')
            return 'break'
        if self.library_visible:
            if event.widget == self.search_entry: return
            self.shelf_canvas.yview_scroll(-3 if event.delta > 0 else 3, 'units')
            self.render_shelf(); return 'break'
        if self.input_focused() or not self.entries: return
        # Scrolling over the panel edits its controls, rather than turning a page.
        if self.pointer_position()[0] <= self.sidebar_x + self.PANEL_WIDTH and self.sidebar_x > -self.PANEL_WIDTH: return
        if self.mode.get() == '左右翻页': self.move(-1 if event.delta > 0 else 1)
        else:
            self.cancel_animation()
            self.position = max(0, min(len(self.entries) - 1, self.position - event.delta / 120 * 0.18))
            self.index = round(self.position)
            self.draw(); self.schedule_auto()
        return 'break'

    def jump_input(self, event=None):
        try:
            self.go(int(self.page_var.get()) - 1, False)
            self.canvas.focus_set(); self.schedule_auto()
        except ValueError: self.page_var.set(str(self.index + 1))

    def set_mode(self, value):
        self.mode.set(value); self.change_mode()

    def update_modes(self):
        for value, button in self.mode_buttons.items():
            button.configure(text=('●  ' if self.mode.get() == value else '○  ') + value,
                             fg=ACCENT if self.mode.get() == value else MUTED)

    def change_mode(self, event=None):
        self.cancel_animation(); self.position = float(self.index)
        self.update_modes(); self.canvas.focus_set(); self.draw(); self.schedule_auto()

    def interval(self):
        try:
            value = float(self.seconds.get())
            if not math.isfinite(value): raise ValueError()
            return max(0.5, min(3600, value))
        except ValueError: return 5.0

    def toggle_auto(self):
        self.auto.set(not self.auto.get()); self.schedule_auto()

    def schedule_auto(self):
        if self.auto_job: self.root.after_cancel(self.auto_job); self.auto_job = None
        self.auto_button.configure(text='自动翻页  ·  ' + ('播放中' if self.auto.get() else '已关闭'), fg=ACCENT if self.auto.get() else FG)
        if self.auto.get() and self.entries and not self.library_visible:
            self.auto_job = self.root.after(round(self.interval() * 1000), self.auto_next)

    def auto_next(self):
        self.auto_job = None
        if not self.auto.get() or self.library_visible: return
        if self.index >= len(self.entries) - 1:
            self.auto.set(False); self.schedule_auto(); self.show_controls(); return
        if self.index + 1 not in self.cache:
            self.request_image(self.index + 1); self.auto_job = self.root.after(150, self.auto_next); return
        self.go(self.index + 1); self.schedule_auto()

    def space(self, event):
        if not self.input_focused() and not self.library_visible:
            self.toggle_auto(); self.show_controls(); return 'break'

    def resized(self, event):
        if self.resize_job: self.root.after_cancel(self.resize_job)
        self.resize_job = self.root.after(180, self.finish_resize)

    def finish_resize(self):
        self.resize_job = None; self.generation += 1; self.cache.clear(); self.draw()

    def toggle_fullscreen(self, event=None):
        self.fullscreen = not self.fullscreen
        self.root.attributes('-fullscreen', self.fullscreen); self.show_controls()

    def escape(self, event=None):
        self.fullscreen = False
        self.root.attributes('-fullscreen', False); self.show_controls()

    def pointer_position(self):
        return self.root.winfo_pointerx() - self.root.winfo_rootx(), self.root.winfo_pointery() - self.root.winfo_rooty()

    def motion(self, event):
        self.canvas.configure(cursor='')
        x, y = self.pointer_position()
        near = 0 <= x < (self.PANEL_WIDTH + 36 if self.sidebar_target == 0 else 24) and 0 <= y < self.root.winfo_height()
        if near:
            self.last_near = time.monotonic()
            self.show_controls(reset=False)

    def check_sidebar(self):
        if self.closed: return
        x, y = self.pointer_position()
        near = 0 <= x < (self.PANEL_WIDTH + 36 if self.sidebar_target == 0 else 24) and 0 <= y < self.root.winfo_height()
        if near:
            self.last_near = time.monotonic()
            self.show_controls(reset=False)
        elif time.monotonic() - self.last_near >= self.HIDE_SECONDS:
            self.hide_controls()
        self.idle_job = self.root.after(100, self.check_sidebar)

    def slide_sidebar(self, target):
        if self.sidebar_target == target and (self.slide_job or abs(self.sidebar_x - target) < 0.5): return
        if self.slide_job: self.root.after_cancel(self.slide_job)
        self.sidebar_target = target
        start, began = self.sidebar_x, time.monotonic()
        self.sidebar.lift(); self.edge.lift()
        def frame():
            t = min(1.0, (time.monotonic() - began) / 0.26)
            self.sidebar_x = start + (target - start) * (1 - (1 - t) ** 3)
            self.sidebar.place_configure(x=round(self.sidebar_x))
            if t < 1: self.slide_job = self.root.after(16, frame)
            else:
                self.slide_job = None
                if target < 0:
                    self.footer.place_forget()
                    if self.input_focused() and not self.library_visible: self.canvas.focus_set()
        frame()

    def show_controls(self, reset=True):
        if time.monotonic() < self.reveal_blocked_until:
            return
        if reset: self.last_near = time.monotonic()
        self.slide_sidebar(0)
        if not self.library_visible:
            self.footer.place(x=self.content_left, rely=1, anchor='sw', relwidth=1, width=-self.content_left)
            self.footer.lift()

    def hide_controls(self):
        self.slide_sidebar(-self.PANEL_WIDTH)

    def force_hide_controls(self):
        self.reveal_blocked_until = time.monotonic() + 2.0
        if self.slide_job:
            self.root.after_cancel(self.slide_job)
            self.slide_job = None
        self.sidebar_x = self.sidebar_target = -self.PANEL_WIDTH
        self.sidebar.place_configure(x=-self.PANEL_WIDTH)
        self.footer.place_forget()
        if self.input_focused():
            self.canvas.focus_set()

    def remember_progress(self):
        if self.path and self.entries:
            self.progress[str(self.path)] = {'page': self.index, 'count': len(self.entries)}

    def persist_settings(self):
        self.remember_progress()
        settings = {'mode': self.mode.get(), 'seconds': self.interval(), 'archive': str(self.path) if self.path else '',
                    'page': self.index, 'books': self.progress, 'sort_field': self.sort_field.get(), 'sort_order': self.sort_order.get(),
                    'library_directory': str(self.base) if self.base is not None else ''}
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.settings_path.with_suffix('.tmp')
            temporary.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding='utf-8')
            temporary.replace(self.settings_path)
        except OSError: pass

    def close(self):
        if self.closed: return
        self.persist_settings(); self.closed = True
        for job in (self.animation, self.auto_job, self.resize_job, self.slide_job, self.idle_job, self.poll_job, self.seek_job):
            if job:
                try: self.root.after_cancel(job)
                except tk.TclError: pass
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.cover_pool.shutdown(wait=False, cancel_futures=True)
        self.search_cancel.set()
        self.search_pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


if __name__ == '__main__':
    root = tk.Tk()
    Reader(root)
    root.mainloop()
