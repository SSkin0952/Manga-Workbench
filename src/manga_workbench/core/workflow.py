from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from dataclasses import asdict
from pathlib import Path
from datetime import datetime, timezone
import json
import os
import re
import shutil
import threading
import zipfile

from .archives import (atomic_json, extract_archive, folder_files, pack_files, publish,
                       sha256_file, task_lock, validate_archive)
from .conversion import process_page
from .planning import file_stamp, spec_from_dict


def partition_pages(records, max_pages=0, max_bytes=0, archive=True):
    parts, current, size = [], [], 22 if archive else 0
    for record in records:
        suffix = Path(record['output']).suffix
        name = f'{len(current) + 1:05d}{suffix}'
        cost = record['bytes'] + (76 + 2 * len(name.encode('utf-8')) if archive else 0)
        if current and ((max_pages and len(current) >= max_pages) or (max_bytes and size + cost > max_bytes) or (max_bytes and len(current) >= 60_000)):
            parts.append(current); current = []; size = 22 if archive else 0
            name = f'00001{suffix}'
            cost = record['bytes'] + (76 + 2 * len(name.encode('utf-8')) if archive else 0)
        if max_bytes and size + cost > max_bytes:
            raise ValueError('单张图片超过分卷体积上限，请提高上限或压缩图片')
        current.append(record); size += cost
    if current: parts.append(current)
    return parts


def _unique_target(parent, name, suffix=''):
    counter, path = 1, parent / (name + suffix)
    while path.exists():
        counter += 1; path = parent / f'{name}__{counter}{suffix}'
    return path


def _verify_sources(book):
    for expected in book['sources']:
        if file_stamp(expected['path']) != expected:
            raise ValueError(f'原件已变化，请重新生成计划：{expected["path"]}')


def _output_valid(result):
    for item in result.get('artifacts', []):
        path = Path(item['path'])
        if not path.exists(): return False
        if path.is_file():
            if sha256_file(path) != item['sha256']: return False
        else:
            actual = {name: sha256_file(file) for file, name in folder_files(path)}
            if actual != item['files']: return False
    return bool(result.get('artifacts'))


def _artifact(path):
    path = Path(path)
    if path.is_file(): return {'path': str(path), 'bytes': path.stat().st_size, 'sha256': sha256_file(path)}
    return {'path': str(path), 'files': {name: sha256_file(file) for file, name in folder_files(path)}}


def run_plan(plan, notify=lambda event: None, cancel=None, workers_override=None):
    cancel = cancel or threading.Event()
    if plan.get('schema') != 1 or not re.fullmatch(r'[0-9a-f]{32}', str(plan.get('id', ''))):
        raise ValueError('无效任务记录')
    spec = spec_from_dict(plan['spec'])
    spec.validate()
    output_root = Path(spec.output).resolve()
    seen_ids = set()
    for book in plan['books']:
        if not re.fullmatch(r'book-[0-9]{5}', str(book.get('id', ''))) or book['id'] in seen_ids:
            raise ValueError('无效或重复的书籍编号')
        seen_ids.add(book['id'])
        for name in (book['export_name'], book['category']):
            if name and (name in {'.', '..'} or '/' in name or '\\' in name or ':' in name):
                raise ValueError('任务包含无效导出名称')
    previous_artifacts = [artifact for result in plan.get('results', {}).values() for artifact in result.get('artifacts', [])]
    previous_artifacts += [artifact for slots in plan.get('partial_results', {}).values() for artifact in slots.values()]
    for artifact in previous_artifacts:
        if output_root not in Path(artifact['path']).resolve().parents:
            raise ValueError('任务的已有成品不在指定成品目录内')
    if workers_override is not None:
        spec.workers = workers_override
        spec.validate()
    job = Path(spec.workspace) / 'jobs' / plan['id']
    job.mkdir(parents=True, exist_ok=True)
    manifest = job / 'task.json'
    output = Path(spec.output)
    output.mkdir(parents=True, exist_ok=True)
    completed = 0
    def save(): atomic_json(manifest, plan)
    def event(message, **extra):
        record = {'time': datetime.now(timezone.utc).isoformat(), 'message': message, 'completed': completed, 'total': plan['total_pages'], **extra}
        with (job / 'events.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + '\n')
        notify(record)
    def paused():
        if cancel.is_set(): raise InterruptedError('任务已暂停，可从任务记录继续')
    with task_lock(job):
        plan['status'], plan['errors'] = 'running', []
        save()
        try:
            for book in plan['books']:
                paused()
                _verify_sources(book)
                previous = plan['results'].get(book['id'])
                if previous and _output_valid(previous):
                    completed += len(book['pages'])
                    event(f'已验证并跳过已完成项目：{book["title"]}')
                    continue
                parent = output / book['category'] if book['category'] else output
                parent.mkdir(parents=True, exist_ok=True)
                event(f'开始：{book["title"]}')
                artifacts, mapping = [], []
                partials = plan.setdefault('partial_results', {}).setdefault(book['id'], {})
                def commit(slot, staged, name, suffix=''):
                    existing = partials.get(str(slot))
                    if existing and _output_valid({'artifacts': [existing]}):
                        if staged.is_dir(): shutil.rmtree(staged)
                        elif staged.exists(): staged.unlink()
                        return existing
                    if existing:
                        target = Path(existing['path'])
                        if target.exists():
                            raise ValueError(f'已发布成品被修改，未覆盖：{target}')
                    else:
                        target = _unique_target(parent, name, suffix)
                    record = _artifact(staged)
                    record['path'] = str(target)
                    partials[str(slot)] = record
                    save()  # publish intent allows recovery even if power fails after rename
                    paused()
                    publish(staged, target)
                    save()
                    return record
                token = f'.mangawb-{plan["id"]}-{book["id"]}'
                temp = parent / token
                # Only this job's exact generated staging entry may be cleaned on resume.
                if temp.exists():
                    if temp.is_dir(): shutil.rmtree(temp)
                    else: temp.unlink()
                if spec.operation == 'extract':
                    count = extract_archive(book['source'], temp, cancel.is_set)
                    with zipfile.ZipFile(book['source']) as archive:
                        if archive.testzip(): raise ValueError('源 ZIP CRC 校验失败')
                    artifacts.append(commit(1, temp, book['export_name']))
                    target = Path(artifacts[-1]['path'])
                    completed += len(book['pages'])
                    mapping = [{'source': book['source'], 'action': 'extract', 'files': count, 'output': str(target)}]
                elif spec.operation == 'group':
                    source = Path(book['source'])
                    with source.open('rb') as inp, temp.open('xb') as out:
                        shutil.copyfileobj(inp, out, 1024 * 1024)
                    if sha256_file(temp) != sha256_file(source): raise ValueError('分组副本校验失败')
                    artifacts.append(commit(1, temp, book['export_name'], source.suffix.lower()))
                    target = Path(artifacts[-1]['path']); completed += len(book['pages'])
                    mapping = [{'source': str(source), 'action': 'copy-group', 'output': str(target)}]
                elif spec.operation == 'pack':
                    files = folder_files(book['source'])
                    pack_files(files, temp, cancel.is_set)
                    validate_archive(temp, validate_images=True)
                    artifacts.append(commit(1, temp, book['export_name'], '.' + spec.format))
                    target = Path(artifacts[-1]['path']); completed += len(book['pages'])
                    mapping = [{'source': str(file), 'output': str(target), 'member': name} for file, name in files]
                else:
                    page_dir = job / 'pages' / book['id']
                    page_dir.mkdir(parents=True, exist_ok=True)
                    records = [None] * len(book['pages'])
                    iterator = iter(enumerate(book['pages']))
                    options = asdict(spec.conversion)
                    with ProcessPoolExecutor(max_workers=spec.workers) as executor:
                        pending = {}
                        def submit():
                            item = next(iterator, None)
                            if item is None: return
                            index, page = item
                            suffix = Path(page['name']).suffix.lower() if spec.conversion.mode == 'preserve' else '.webp'
                            target = page_dir / f'{index + 1:05d}{suffix}'
                            pending[executor.submit(process_page, page, str(target), options)] = index
                        for _ in range(spec.workers * 2): submit()
                        try:
                            while pending:
                                paused()
                                done, _ = wait(pending, timeout=0.2, return_when=FIRST_COMPLETED)
                                for future in done:
                                    index = pending.pop(future)
                                    records[index] = future.result()
                                    completed += 1
                                    event(f'{book["title"]}：{index + 1}/{len(records)}', page=index + 1)
                                    if completed % 20 == 0:
                                        plan['completed_pages'] = completed; save()
                                    submit()
                        finally:
                            for future in pending: future.cancel()
                    parts = partition_pages(records, spec.split_pages, spec.split_bytes, spec.format != 'folder')
                    if not parts: raise ValueError('没有可导出的图片')
                    global_index = 0
                    for part_index, part in enumerate(parts, 1):
                        paused()
                        name = book['export_name'] + (f'_{part_index:03d}' if len(parts) > 1 else '')
                        suffix = '' if spec.format == 'folder' else '.' + spec.format
                        files = [(Path(record['output']), f'{i:05d}{Path(record["output"]).suffix}') for i, record in enumerate(part, 1)]
                        if spec.format == 'folder':
                            temp.mkdir()
                            for file, member in files:
                                paused()
                                shutil.copyfile(file, temp / member)
                                if sha256_file(file) != sha256_file(temp / member): raise ValueError('导出副本校验失败')
                        else:
                            pack_files(files, temp, cancel.is_set)
                            count = validate_archive(temp, validate_images=True)
                            if count != len(part): raise ValueError('导出页数不一致')
                            if spec.split_bytes and temp.stat().st_size > spec.split_bytes: raise ValueError('压缩包超过分卷体积上限')
                        artifacts.append(commit(part_index, temp, name, suffix))
                        target = Path(artifacts[-1]['path'])
                        for local_index, (record, (_, member)) in enumerate(zip(part, files), 1):
                            global_index += 1
                            mapping.append({**record, 'global_index': global_index, 'part': part_index,
                                            'output_artifact': str(target), 'output_member': member, 'page_in_part': local_index})
                atomic_json(job / 'maps' / (book['id'] + '.json'), mapping)
                plan['results'][book['id']] = {'title': book['title'], 'artifacts': artifacts,
                    'page_map': str(job / 'maps' / (book['id'] + '.json'))}
                plan['completed_pages'] = completed
                save(); event(f'完成：{book["title"]}', artifacts=artifacts)
            plan['status'], plan['finished'] = 'completed', datetime.now(timezone.utc).isoformat()
            save(); event('任务完成：成品已验证，原件保留', status='completed', manifest=str(manifest))
        except InterruptedError as error:
            plan['status'] = 'paused'; save(); event(str(error), status='paused', manifest=str(manifest))
        except Exception as error:
            plan['status'] = 'failed'; plan['errors'].append(str(error)); save()
            event(str(error), status='failed', manifest=str(manifest))
            raise
    return plan


def load_plan(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))
