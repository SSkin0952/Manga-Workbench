from dataclasses import asdict
from pathlib import Path
import json
import multiprocessing
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from ..core.archives import atomic_json
from ..core.conversion import ConversionOptions
from ..core.planning import TaskSpec, build_plan, spec_from_dict
from ..core.workflow import run_plan, load_plan
from ..paths import app_home, default_data_home

OPERATIONS = {'完整工作流': 'pipeline', '前缀分组（复制）': 'group', '解包（保留原 ZIP）': 'extract',
              '图片转换': 'convert', '同前缀数字卷合并': 'merge', '按页数 / 大小拆卷': 'split', '原样打包文件夹': 'pack'}
MODES = {'每张体积上限': 'size', '指定质量': 'quality', '无损 WebP': 'lossless', '保留原格式': 'preserve'}
FORMATS = {'CBZ': 'cbz', 'ZIP': 'zip', '图片文件夹': 'folder'}
BG, PANEL, FIELD, FG, MUTED, ACCENT = '#11151d', '#1b222e', '#101720', '#edf1f5', '#9baabe', '#f5b39b'


def open_directory(path):
    path = Path(path)
    if not path.is_dir(): raise ValueError('目录尚不存在，请先选择或执行任务')
    if os.name == 'nt': os.startfile(path)
    elif sys.platform == 'darwin': subprocess.Popen(['open', str(path)])
    else: subprocess.Popen(['xdg-open', str(path)])


class Workbench:
    def __init__(self, root):
        self.root, self.plan, self.busy, self.closing = root, None, False, False
        self.events = queue.Queue()
        self.cancel = threading.Event()
        self.worker = None
        self.inputs = []
        self.settings_file = app_home() / 'workbench_settings.json'
        try: self.settings = json.loads(self.settings_file.read_text(encoding='utf-8'))
        except (OSError, ValueError): self.settings = {}
        if not isinstance(self.settings, dict): self.settings = {}
        data = default_data_home()
        self.source = tk.StringVar(value=self.settings.get('source', ''))
        self.output = tk.StringVar(value=self.settings.get('output', str(data / 'exports')))
        self.workspace = tk.StringVar(value=self.settings.get('workspace', str(data / 'workspace')))
        self.operation = tk.StringVar(value='完整工作流')
        self.mode = tk.StringVar(value='每张体积上限')
        self.format = tk.StringVar(value='CBZ')
        self.quality = tk.StringVar(value='95')
        self.limit_mb = tk.StringVar(value='0.5')
        self.workers = tk.StringVar(value='8')
        self.split_pages = tk.StringVar(value='0')
        self.split_mb = tk.StringVar(value='0')
        self.merge = tk.BooleanVar(value=False)
        self.group = tk.BooleanVar(value=False)
        self.single = tk.BooleanVar(value=False)
        self.resize = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value='选择原件目录，预览计划后再开始。原件始终保留。')
        self.summary = tk.StringVar(value='尚未生成处理计划')
        self.percent = tk.DoubleVar(value=0)
        self.manifest = None
        self.style()
        root.title('MangaWorkbench · 漫画处理工作台')
        root.geometry('1360x900'); root.minsize(1080, 740); root.configure(bg=BG)
        try: root.iconbitmap(str(Path(__file__).parent / 'assets/app.ico'))
        except tk.TclError: pass
        self.build()
        for variable in (self.source, self.output, self.workspace, self.operation, self.mode, self.format,
                         self.quality, self.limit_mb, self.workers, self.split_pages, self.split_mb,
                         self.merge, self.group, self.single, self.resize):
            variable.trace_add('write', self.invalidate)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.after(80, self.poll)
        self.refresh_history()

    def style(self):
        style = ttk.Style(self.root); style.theme_use('clam')
        style.configure('WB.TFrame', background=BG)
        style.configure('Panel.WB.TFrame', background=PANEL)
        style.configure('WB.TLabel', background=BG, foreground=FG, font=('Microsoft YaHei UI', 10))
        style.configure('Muted.WB.TLabel', background=BG, foreground=MUTED, font=('Microsoft YaHei UI', 9))
        style.configure('Title.WB.TLabel', background=BG, foreground=FG, font=('Microsoft YaHei UI', 23, 'bold'))
        style.configure('WB.TButton', background=PANEL, foreground=FG, padding=(12, 8), font=('Microsoft YaHei UI', 10))
        style.map('WB.TButton', background=[('active', '#303e50')])
        style.configure('Accent.WB.TButton', background=ACCENT, foreground='#2b211e', padding=(14, 9))
        style.map('Accent.WB.TButton', background=[('active', '#ffd0bc'), ('disabled', '#66594f')])
        style.configure('WB.TEntry', fieldbackground=FIELD, foreground=FG, bordercolor='#344255', padding=6, insertcolor=FG)
        style.configure('WB.TCombobox', fieldbackground=FIELD, background=PANEL, foreground=FG, padding=6)
        style.map('WB.TCombobox', fieldbackground=[('readonly', FIELD)], foreground=[('readonly', FG)])
        style.configure('WB.TCheckbutton', background=BG, foreground=FG, padding=4)
        style.map('WB.TCheckbutton', background=[('active', BG)], foreground=[('disabled', MUTED)])
        style.configure('WB.Treeview', background=FIELD, fieldbackground=FIELD, foreground=FG, rowheight=30,
                        bordercolor=PANEL, font=('Microsoft YaHei UI', 9))
        style.configure('WB.Treeview.Heading', background=PANEL, foreground=FG, font=('Microsoft YaHei UI', 9))
        style.map('WB.Treeview', background=[('selected', '#3b4c63')])
        style.configure('WB.TNotebook', background=BG, borderwidth=0)
        style.configure('WB.TNotebook.Tab', background=PANEL, foreground=FG, padding=(18, 10))
        style.map('WB.TNotebook.Tab', background=[('selected', '#344255')])

    def label(self, parent, text, **kw):
        return ttk.Label(parent, text=text, style='WB.TLabel', **kw)

    def button(self, parent, text, command, accent=False, managed=False):
        button = ttk.Button(parent, text=text, command=command, style='Accent.WB.TButton' if accent else 'WB.TButton')
        if managed: self.inputs.append(button)
        return button

    def entry(self, parent, variable, width=None):
        entry = ttk.Entry(parent, textvariable=variable, style='WB.TEntry', width=width)
        self.inputs.append(entry)
        return entry

    def combo(self, parent, variable, values, width=15):
        combo = ttk.Combobox(parent, textvariable=variable, values=list(values), width=width, state='readonly', style='WB.TCombobox')
        self.inputs.append(combo)
        return combo

    def check(self, parent, text, variable):
        check = ttk.Checkbutton(parent, text=text, variable=variable, style='WB.TCheckbutton')
        self.inputs.append(check)
        return check

    def build(self):
        header = ttk.Frame(self.root, style='WB.TFrame'); header.pack(fill='x', padx=24, pady=(20, 12))
        ttk.Label(header, text='MangaWorkbench', style='Title.WB.TLabel').pack(side='left')
        ttk.Label(header, text='漫画原件 → 处理与校验 → 封面书架', style='Muted.WB.TLabel').pack(side='left', padx=22)
        self.button(header, '打开阅读器', self.open_reader, True).pack(side='right')
        tabs = ttk.Notebook(self.root, style='WB.TNotebook'); tabs.pack(fill='both', expand=True, padx=24)
        process = ttk.Frame(tabs, style='WB.TFrame'); history = ttk.Frame(tabs, style='WB.TFrame'); library = ttk.Frame(tabs, style='WB.TFrame')
        tabs.add(process, text='处理工作台'); tabs.add(library, text='我的书架'); tabs.add(history, text='任务记录 / 继续处理')
        paths = ttk.Frame(process, style='WB.TFrame'); paths.pack(fill='x', pady=12)
        paths.columnconfigure(1, weight=1)
        for row, (label, variable) in enumerate((('原件位置', self.source), ('成品目录', self.output), ('工作目录', self.workspace))):
            self.label(paths, label).grid(row=row, column=0, sticky='w', padx=(0, 12), pady=5)
            self.entry(paths, variable).grid(row=row, column=1, sticky='ew', pady=5)
            self.button(paths, '选择目录', lambda v=variable: self.pick_directory(v), managed=True).grid(row=row, column=2, padx=(8, 0))
        self.button(paths, '选择 ZIP / CBZ', self.pick_zip, managed=True).grid(row=0, column=3, padx=(8, 0))
        self.button(paths, '打开', lambda: self.reveal(self.output.get())).grid(row=1, column=3, padx=(8, 0), sticky='ew')
        self.button(paths, '打开', lambda: self.reveal(self.workspace.get())).grid(row=2, column=3, padx=(8, 0), sticky='ew')
        row = ttk.Frame(process, style='WB.TFrame'); row.pack(fill='x', pady=(2, 8))
        self.label(row, '处理模式').pack(side='left', padx=(0, 10))
        operation = self.combo(row, self.operation, OPERATIONS, 23); operation.pack(side='left')
        operation.bind('<<ComboboxSelected>>', self.operation_changed)
        self.label(row, '导出为').pack(side='left', padx=(20, 10))
        self.combo(row, self.format, FORMATS, 12).pack(side='left')
        self.label(row, '并发进程').pack(side='left', padx=(20, 10))
        self.entry(row, self.workers, 5).pack(side='left')
        self.check(row, '所选文件夹作为一本', self.single).pack(side='left', padx=14)
        row = ttk.Frame(process, style='WB.TFrame'); row.pack(fill='x', pady=(0, 8))
        self.label(row, '图片处理').pack(side='left', padx=(0, 10))
        self.combo(row, self.mode, MODES, 15).pack(side='left')
        self.label(row, '质量').pack(side='left', padx=(16, 8)); self.entry(row, self.quality, 5).pack(side='left')
        self.label(row, '每张上限 MB').pack(side='left', padx=(16, 8)); self.entry(row, self.limit_mb, 7).pack(side='left')
        self.check(row, '允许缩小尺寸', self.resize).pack(side='left', padx=(12, 0))
        row = ttk.Frame(process, style='WB.TFrame'); row.pack(fill='x', pady=(0, 10))
        self.check(row, '同前缀数字卷合并', self.merge).pack(side='left')
        self.check(row, '按 [前缀] 分类导出', self.group).pack(side='left', padx=8)
        self.label(row, '每卷页数（0 不限制）').pack(side='left', padx=(16, 8)); self.entry(row, self.split_pages, 6).pack(side='left')
        self.label(row, '每卷 MB（0 不限制）').pack(side='left', padx=(16, 8)); self.entry(row, self.split_mb, 7).pack(side='left')
        controls = ttk.Frame(process, style='WB.TFrame'); controls.pack(fill='x', pady=(0, 10))
        self.preview_button = self.button(controls, '1. 预览处理计划', self.preview, managed=True); self.preview_button.pack(side='left')
        self.run_button = self.button(controls, '2. 执行已预览计划', self.run, True); self.run_button.pack(side='left', padx=10); self.run_button.state(['disabled'])
        self.pause_button = self.button(controls, '暂停任务', self.pause); self.pause_button.pack(side='left'); self.pause_button.state(['disabled'])
        self.button(controls, '阅读成品', lambda: self.open_reader(self.output.get())).pack(side='right')
        ttk.Label(process, textvariable=self.summary, style='Muted.WB.TLabel').pack(fill='x', pady=(0, 7))
        self.preview_tree = ttk.Treeview(process, columns=('title', 'pages', 'source', 'action'), show='headings', style='WB.Treeview', height=6)
        for name, title, width in [('title', '导出名称 / 分组', 260), ('pages', '页数', 65), ('source', '原件 / 卷序', 330), ('action', '处理方式', 200)]:
            self.preview_tree.heading(name, text=title); self.preview_tree.column(name, width=width, minwidth=50)
        self.preview_tree.pack(fill='both', expand=True)
        self.log = tk.Text(process, height=6, bg=FIELD, fg=MUTED, insertbackground=FG, relief='flat', font=('Microsoft YaHei UI', 9), state='disabled')
        self.log.pack(fill='x', pady=(10, 8))
        library_body = ttk.Frame(library, style='WB.TFrame'); library_body.pack(expand=True)
        ttk.Label(library_body, text='处理后，直接检查成品', style='Title.WB.TLabel').pack(pady=14)
        self.label(library_body, '封面书架支持 ZIP、CBZ 和图片文件夹。阅读设置、页码和目录独立保存在用户配置中。').pack(pady=8)
        self.button(library_body, '打开我的书架', self.open_reader, True).pack(pady=12)
        self.button(library_body, '打开本次成品目录', lambda: self.open_reader(self.output.get())).pack(pady=8)
        self.button(library_body, '导入旧阅读器设置', self.import_reader_settings).pack(pady=8)
        history_controls = ttk.Frame(history, style='WB.TFrame'); history_controls.pack(fill='x', pady=14)
        self.button(history_controls, '刷新任务记录', self.refresh_history).pack(side='left')
        self.resume_button = self.button(history_controls, '继续选中任务', self.resume_selected); self.resume_button.pack(side='left', padx=10)
        self.button(history_controls, '载入任务 JSON', self.load_task_dialog, managed=True).pack(side='left')
        self.history_tree = ttk.Treeview(history, columns=('time', 'status', 'title', 'task'), show='headings', style='WB.Treeview')
        for name, title, width in [('time', '创建时间', 170), ('status', '状态', 100), ('title', '原件位置', 420), ('task', '任务 ID', 240)]:
            self.history_tree.heading(name, text=title); self.history_tree.column(name, width=width)
        self.history_tree.pack(fill='both', expand=True, pady=(0, 12))
        self.history_paths = {}
        bottom = ttk.Frame(self.root, style='WB.TFrame'); bottom.pack(fill='x', padx=24, pady=14)
        ttk.Label(bottom, textvariable=self.status, style='Muted.WB.TLabel').pack(fill='x', pady=(0, 6))
        ttk.Progressbar(bottom, variable=self.percent, maximum=100).pack(fill='x')

    def pick_directory(self, variable):
        value = filedialog.askdirectory(parent=self.root, title='选择目录（支持外接硬盘）', mustexist=variable is self.source)
        if value: variable.set(value)

    def pick_zip(self):
        value = filedialog.askopenfilename(parent=self.root, filetypes=[('漫画压缩包', '*.zip *.cbz'), ('所有文件', '*.*')])
        if value: self.source.set(value)

    def operation_changed(self, event=None):
        operation = OPERATIONS[self.operation.get()]
        self.merge.set(operation == 'merge')
        if operation in {'group', 'extract', 'pack'}: self.mode.set('保留原格式')
        if operation in {'extract', 'convert'}: self.format.set('图片文件夹')
        if operation == 'pack': self.format.set('CBZ')
        if operation == 'split' and self.split_pages.get() == '0' and self.split_mb.get() == '0': self.split_pages.set('100')

    def invalidate(self, *_):
        if self.busy: return
        self.plan = None; self.run_button.state(['disabled'])
        self.summary.set('选项已变化，请重新预览处理计划')

    def get_spec(self):
        if not self.source.get().strip(): raise ValueError('请先选择原件目录或 ZIP / CBZ')
        return TaskSpec(self.source.get(), self.output.get(), self.workspace.get(), OPERATIONS[self.operation.get()],
            FORMATS[self.format.get()], ConversionOptions(MODES[self.mode.get()], int(self.quality.get()),
                int(float(self.limit_mb.get()) * 1_000_000), self.resize.get()),
            self.merge.get(), self.group.get(), int(self.split_pages.get()), int(float(self.split_mb.get()) * 1_000_000),
            int(self.workers.get()), self.single.get())

    def set_busy(self, busy):
        self.busy = busy
        for widget in self.inputs:
            widget.state(['disabled'] if busy else ['!disabled'])
            if not busy and isinstance(widget, ttk.Combobox): widget.state(['readonly'])
        self.run_button.state(['disabled'] if busy or self.plan is None else ['!disabled'])
        self.pause_button.state(['!disabled'] if busy else ['disabled'])
        self.resume_button.state(['disabled'] if busy else ['!disabled'])

    def preview(self):
        if self.busy: return
        try: spec = self.get_spec()
        except Exception as error: messagebox.showerror('检查参数', str(error), parent=self.root); return
        self.set_busy(True); self.status.set('正在只读扫描原件并生成计划…')
        def work():
            try: self.events.put(('plan', build_plan(spec)))
            except Exception as error: self.events.put(('error', str(error)))
            finally: self.events.put(('preview-finished', None))
        self.worker = threading.Thread(target=work, daemon=True); self.worker.start()

    def display_plan(self, plan):
        self.plan = plan
        for item in self.preview_tree.get_children(): self.preview_tree.delete(item)
        for book in plan['books']:
            source = ' → '.join(book.get('volumes', [])) or book['source']
            title = '/'.join(filter(None, [book['category'], book['export_name']]))
            self.preview_tree.insert('', 'end', values=(title, len(book['pages']), source,
                f'{plan["spec"]["operation"]} / {plan["spec"]["format"]}'))
        self.summary.set(f'{len(plan["books"])} 项 · {plan["total_pages"]} 页 · 原件保留 · 已存在成品使用新名称导出')
        self.status.set('计划就绪，请核对卷序与页数，然后执行。')
        for warning in plan['warnings']: self.append_log(warning)
        self.run_button.state(['!disabled'])

    def run(self):
        if self.busy or self.plan is None: return
        try:
            if asdict(self.get_spec()) != self.plan['spec']:
                raise ValueError('参数与预览不一致，请重新预览')
            self.start_plan(self.plan)
        except Exception as error: messagebox.showerror('无法执行', str(error), parent=self.root)

    def start_plan(self, plan):
        if self.busy: return
        self.cancel = threading.Event(); self.set_busy(True); self.percent.set(0)
        self.manifest = Path(plan['spec']['workspace']) / 'jobs' / plan['id'] / 'task.json'
        self.status.set('任务正在执行，原件不会被移动或删除。')
        def work():
            try:
                result = run_plan(plan, lambda record: self.events.put(('progress', record)), self.cancel)
                self.events.put(('done', result))
            except Exception as error:
                self.events.put(('error', str(error))); self.events.put(('done', plan))
        self.worker = threading.Thread(target=work, daemon=True); self.worker.start()
        self.save_settings()

    def pause(self):
        if self.busy:
            self.cancel.set(); self.status.set('正在暂停，当前页处理结束后保存任务记录…')

    def append_log(self, text):
        self.log.configure(state='normal'); self.log.insert('end', text + '\n'); self.log.see('end'); self.log.configure(state='disabled')

    def poll(self):
        while True:
            try: kind, value = self.events.get_nowait()
            except queue.Empty: break
            if kind == 'plan': self.display_plan(value)
            elif kind == 'error':
                self.status.set(value); self.append_log('错误：' + value)
                if not self.closing: messagebox.showerror('任务提示', value, parent=self.root)
            elif kind == 'preview-finished': self.set_busy(False)
            elif kind == 'progress':
                self.status.set(value['message']); self.append_log(value['message'])
                if value.get('total'): self.percent.set(min(100, 100 * value['completed'] / value['total']))
            elif kind == 'done':
                self.plan = value; self.set_busy(False); self.refresh_history()
                if value['status'] == 'completed': self.percent.set(100)
                self.append_log('任务记录：' + str(self.manifest))
                self.status.set({'completed': '处理完成，可点击“阅读成品”检查。', 'paused': '任务已暂停，可在任务记录中继续。', 'failed': '任务失败，原件保留；查看日志或继续任务。'}.get(value['status'], value['status']))
        if self.closing and (self.worker is None or not self.worker.is_alive()):
            self.save_settings(); self.root.destroy(); return
        self.root.after(100, self.poll)

    def refresh_history(self):
        for item in self.history_tree.get_children(): self.history_tree.delete(item)
        self.history_paths = {}
        directory = Path(self.workspace.get()) / 'jobs'
        for manifest in sorted(directory.glob('*/task.json'), key=lambda p: p.stat().st_mtime, reverse=True) if directory.exists() else []:
            try:
                plan = load_plan(manifest)
                item = self.history_tree.insert('', 'end', values=(plan['created'][:19].replace('T', ' '), plan['status'], plan['spec']['input'], plan['id'][:12]))
                self.history_paths[item] = manifest
            except (OSError, ValueError, KeyError): continue

    def resume_selected(self):
        if self.busy: return
        selection = self.history_tree.selection()
        if not selection: messagebox.showinfo('选择任务', '请先选择一条任务记录。', parent=self.root); return
        self.load_and_resume(self.history_paths[selection[0]])

    def load_task_dialog(self):
        if self.busy: return
        path = filedialog.askopenfilename(parent=self.root, title='选择 task.json', filetypes=[('任务记录', '*.json')])
        if path: self.load_and_resume(path)

    def load_and_resume(self, path):
        try:
            plan = load_plan(path); spec_from_dict(plan['spec']).validate()
            self.display_plan(plan); self.start_plan(plan)
        except Exception as error: messagebox.showerror('无法继续任务', str(error), parent=self.root)

    def open_reader(self, directory=None):
        from .reader import Reader
        if directory and not Path(directory).is_dir():
            messagebox.showinfo('成品目录', '成品目录尚不存在，请先执行任务或选择其他目录。', parent=self.root); return
        child = tk.Toplevel(self.root)
        Reader(child, base=directory)

    def import_reader_settings(self):
        path = filedialog.askopenfilename(parent=self.root, title='选择旧阅读器的 reader_settings.json', filetypes=[('阅读器设置', '*.json')])
        if not path: return
        target = app_home() / 'reader_settings.json'
        try:
            settings = json.loads(Path(path).read_text(encoding='utf-8'))
            if not isinstance(settings, dict): raise ValueError('设置文件不是对象')
            if target.exists() and not messagebox.askyesno('导入设置', '替换当前阅读器的目录和页码设置？', parent=self.root): return
            if target.exists(): atomic_json(target.with_suffix('.backup.json'), json.loads(target.read_text(encoding='utf-8')))
            atomic_json(target, settings)
            messagebox.showinfo('导入完成', '阅读目录与进度已导入，重新打开阅读器生效。', parent=self.root)
        except Exception as error: messagebox.showerror('导入失败', str(error), parent=self.root)

    def reveal(self, path):
        try: open_directory(path)
        except Exception as error: messagebox.showerror('打开目录', str(error), parent=self.root)

    def save_settings(self):
        atomic_json(self.settings_file, {'source': self.source.get(), 'output': self.output.get(), 'workspace': self.workspace.get()})

    def close(self):
        if self.busy:
            if self.closing: return
            if not messagebox.askyesno('暂停并退出', '正在执行任务，是否保存进度、暂停后退出？', parent=self.root): return
            self.pause(); self.closing = True
        else:
            self.save_settings(); self.root.destroy()


def main():
    multiprocessing.freeze_support()
    root = tk.Tk(); Workbench(root); root.mainloop()


if __name__ == '__main__': main()
