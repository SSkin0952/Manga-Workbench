import argparse
from dataclasses import asdict
import json
import multiprocessing
from pathlib import Path
import sys

from . import __version__
from .core.archives import atomic_json
from .core.conversion import ConversionOptions
from .core.planning import TaskSpec, build_plan
from .core.workflow import load_plan, run_plan


def add_spec_arguments(parser):
    parser.add_argument('--input', required=True, help='原件目录或 ZIP/CBZ')
    parser.add_argument('--output', required=True, help='独立成品目录')
    parser.add_argument('--workspace', required=True, help='独立工作目录')
    parser.add_argument('--operation', choices=['pipeline', 'group', 'extract', 'convert', 'merge', 'split', 'pack'], default='pipeline')
    parser.add_argument('--format', choices=['folder', 'zip', 'cbz'], default='cbz')
    parser.add_argument('--mode', choices=['preserve', 'quality', 'lossless', 'size'], default='size')
    parser.add_argument('--quality', type=int, default=95)
    parser.add_argument('--max-bytes', type=int, default=500000)
    parser.add_argument('--no-resize', action='store_true')
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--merge', action='store_true')
    parser.add_argument('--group', action='store_true')
    parser.add_argument('--split-pages', type=int, default=0)
    parser.add_argument('--split-mb', type=float, default=0)
    parser.add_argument('--single-book', action='store_true')


def spec_from_args(args):
    mode = args.mode
    if args.operation in {'pack', 'group', 'extract'}: mode = 'preserve'
    return TaskSpec(input=args.input, output=args.output, workspace=args.workspace, operation=args.operation,
        format=args.format, conversion=ConversionOptions(mode, args.quality, args.max_bytes, not args.no_resize),
        merge=args.merge, group=args.group, split_pages=args.split_pages, split_bytes=int(args.split_mb * 1_000_000),
        workers=args.workers, single_book=args.single_book)


def main(argv=None):
    multiprocessing.freeze_support()
    parser = argparse.ArgumentParser(prog='manga-workbench', description='漫画处理工作台与阅读器；原件始终保留。')
    parser.add_argument('--version', action='version', version=__version__)
    sub = parser.add_subparsers(dest='command')
    sub.add_parser('gui', help='打开桌面工作台')
    reader = sub.add_parser('reader', help='打开阅读器')
    reader.add_argument('--directory')
    inspect = sub.add_parser('inspect', help='只读扫描、预览原件结构')
    add_spec_arguments(inspect)
    plan_parser = sub.add_parser('plan', help='生成计划，不处理图片')
    add_spec_arguments(plan_parser)
    plan_parser.add_argument('--save', help='将计划写到指定 JSON 文件')
    run = sub.add_parser('run', help='执行已审核计划，或直接指定处理参数')
    run.add_argument('--plan')
    # Parameters are optional here because --plan is an alternate input.
    for operation in ['pipeline', 'group', 'extract', 'convert', 'merge', 'split', 'pack']:
        command = sub.add_parser(operation, help=f'预览或执行 {operation} 操作')
        add_spec_arguments(command)
        command.set_defaults(operation=operation)
        command.add_argument('--execute', action='store_true', help='实际执行；默认只输出计划')
    resume = sub.add_parser('resume', help='继续已暂停或失败的任务')
    resume.add_argument('manifest')
    resume.add_argument('--workers', type=int)
    args = parser.parse_args(argv)
    try:
        if args.command in (None, 'gui'):
            from .desktop.app import main as gui
            gui(); return 0
        if args.command == 'reader':
            import tkinter as tk
            from .desktop.reader import Reader
            root = tk.Tk(); Reader(root, base=args.directory); root.mainloop(); return 0
        def notify(event):
            print(f'[{event.get("completed", 0)}/{event.get("total", 0)}] {event["message"]}', flush=True)
        if args.command in {'run', 'resume'}:
            path = args.manifest if args.command == 'resume' else args.plan
            if not path: parser.error('run 需要 --plan；先使用 plan 或操作子命令预览')
            plan = load_plan(path)
            result = run_plan(plan, notify, workers_override=getattr(args, 'workers', None))
            print(json.dumps({'status': result['status'], 'output': result['spec']['output'], 'task': result['id']}, ensure_ascii=False))
            return 0 if result['status'] == 'completed' else 2
        plan = build_plan(spec_from_args(args))
        if getattr(args, 'save', None): atomic_json(args.save, plan)
        if getattr(args, 'execute', False):
            result = run_plan(plan, notify)
            return 0 if result['status'] == 'completed' else 2
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0
    except KeyboardInterrupt:
        print('已中断；可使用任务记录继续。', file=sys.stderr); return 130
    except Exception as error:
        print(f'错误：{error}', file=sys.stderr); return 1


if __name__ == '__main__':
    raise SystemExit(main())
