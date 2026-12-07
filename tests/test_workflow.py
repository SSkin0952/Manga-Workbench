import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / '_runtime')]
from PIL import Image
from manga_workbench.core.archives import checked_infos, sha256_file
from manga_workbench.core.conversion import ConversionOptions, compress_image, process_page
from manga_workbench.core.planning import TaskSpec, build_plan
from manga_workbench.core.workflow import run_plan, load_plan


def picture(color='red'):
    stream = io.BytesIO()
    Image.new('RGBA', (64, 96), color).save(stream, 'PNG')
    return stream.getvalue()


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'originals'
        self.source.mkdir()
        self.output, self.work = self.root / 'exports', self.root / 'workspace'

    def archive(self, name='Book1.zip', pages=None, notes=False):
        path = self.source / name
        with zipfile.ZipFile(path, 'w') as z:
            for page, color in pages or [('10.png', 'blue'), ('2.png', 'red'), ('1.png', 'green')]:
                z.writestr(page, picture(color))
            if notes: z.writestr('notes/info.txt', 'original metadata')
        return path

    def spec(self, **options):
        return TaskSpec(str(self.source), str(self.output), str(self.work), workers=1, **options)

    def test_preview_is_read_only_and_natural_order(self):
        self.archive(notes=True)
        plan = build_plan(self.spec())
        self.assertFalse(self.output.exists())
        self.assertFalse(self.work.exists())
        self.assertEqual([p['name'] for p in plan['books'][0]['pages']], ['1.png', '2.png', '10.png'])
        self.assertEqual(len(plan['warnings']), 1)

    def test_pipeline_source_unchanged_map_and_resume(self):
        original = self.archive(notes=True)
        before = sha256_file(original)
        plan = run_plan(build_plan(self.spec(split_pages=2)))
        self.assertEqual(plan['status'], 'completed')
        artifacts = plan['results']['book-00001']['artifacts']
        self.assertEqual(len(artifacts), 2)
        with zipfile.ZipFile(artifacts[0]['path']) as z:
            self.assertEqual(z.namelist(), ['00001.webp', '00002.webp'])
            self.assertLessEqual(len(z.read('00001.webp')), 500000)
        mapping = json.loads(Path(plan['results']['book-00001']['page_map']).read_text(encoding='utf-8'))
        self.assertEqual([p['member'] for p in mapping], ['1.png', '2.png', '10.png'])
        self.assertEqual(sha256_file(original), before)
        run_plan(plan)
        self.assertEqual(len(list(self.output.glob('*.cbz'))), 2)

    def test_merge_numeric_volumes_and_mixed_folder(self):
        self.archive('Series10.zip', [('1.png', 'blue')])
        self.archive('Series2.zip', [('1.png', 'green')])
        folder = self.source / 'Series1'; folder.mkdir()
        (folder / '1.png').write_bytes(picture())
        plan = build_plan(self.spec(operation='merge'))
        self.assertEqual(plan['books'][0]['volumes'], ['Series1', 'Series2', 'Series10'])
        self.assertEqual(plan['total_pages'], 3)

    def test_extract_keeps_notes_and_original(self):
        original = self.archive(notes=True)
        plan = run_plan(build_plan(self.spec(operation='extract')))
        target = Path(plan['results']['book-00001']['artifacts'][0]['path'])
        self.assertEqual((target / 'notes/info.txt').read_text(), 'original metadata')
        self.assertTrue(original.exists())

    def test_pack_keeps_non_images(self):
        book = self.source / 'Book'; book.mkdir()
        (book / '1.png').write_bytes(picture())
        (book / 'info.txt').write_text('keep me')
        plan = run_plan(build_plan(self.spec(operation='pack')))
        with zipfile.ZipFile(plan['results']['book-00001']['artifacts'][0]['path']) as z:
            self.assertEqual(z.read('info.txt'), b'keep me')

    def test_group_copies_with_prefix(self):
        original = self.archive('[Author] Book.zip')
        plan = run_plan(build_plan(self.spec(operation='group')))
        copy = Path(plan['results']['book-00001']['artifacts'][0]['path'])
        self.assertEqual(copy.parent.name, 'Author')
        self.assertEqual(sha256_file(copy), sha256_file(original))

    def test_existing_export_is_not_overwritten(self):
        self.archive()
        self.output.mkdir(); existing = self.output / 'Book1.cbz'; existing.write_bytes(b'existing')
        plan = run_plan(build_plan(self.spec()))
        self.assertEqual(existing.read_bytes(), b'existing')
        self.assertTrue(Path(plan['results']['book-00001']['artifacts'][0]['path']).name.endswith('__2.cbz'))

    def test_pause_and_resume(self):
        self.archive()
        cancel = threading.Event(); cancel.set()
        plan = run_plan(build_plan(self.spec()), cancel=cancel)
        self.assertEqual(plan['status'], 'paused')
        self.assertFalse(list(self.output.glob('*.cbz')))
        self.assertEqual(run_plan(plan)['status'], 'completed')

    def test_partial_publication_resumes_without_duplicate(self):
        self.archive()
        plan = build_plan(self.spec(split_pages=1))
        from manga_workbench.core.archives import publish
        calls = []
        def fail_second(source, target):
            calls.append(target)
            if len(calls) == 2: raise OSError('simulated disk disconnect')
            publish(source, target)
        with patch('manga_workbench.core.workflow.publish', side_effect=fail_second):
            with self.assertRaises(OSError): run_plan(plan)
        self.assertEqual(len(list(self.output.glob('*.cbz'))), 1)
        manifest = self.work / 'jobs' / plan['id'] / 'task.json'
        resumed = run_plan(load_plan(manifest))
        self.assertEqual(resumed['status'], 'completed')
        self.assertEqual(len(list(self.output.glob('*.cbz'))), 3)
        self.assertFalse(any('__2' in p.name for p in self.output.glob('*.cbz')))

    def test_changed_published_file_is_not_replaced(self):
        self.archive()
        plan = run_plan(build_plan(self.spec()))
        target = Path(plan['results']['book-00001']['artifacts'][0]['path'])
        target.write_bytes(b'user changed this')
        with self.assertRaisesRegex(ValueError, '被修改'): run_plan(plan)
        self.assertEqual(target.read_bytes(), b'user changed this')

    def test_changed_source_requires_new_plan(self):
        original = self.archive()
        plan = build_plan(self.spec())
        original.write_bytes(original.read_bytes() + b'changed')
        with self.assertRaisesRegex(ValueError, '原件已变化'): run_plan(plan)
        self.assertFalse(list(self.output.glob('*.cbz')))

    def test_corrupt_page_is_not_published(self):
        with zipfile.ZipFile(self.source / 'bad.zip', 'w') as z: z.writestr('1.png', b'bad image')
        with self.assertRaises(Exception): run_plan(build_plan(self.spec()))
        self.assertFalse(list(self.output.glob('*.cbz')))

    def test_path_traversal_and_duplicate_rejected(self):
        for names in [('../escape.png',), ('C:/escape.png',), ('A.png', 'a.png'), ('CON.png',)]:
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, 'w') as z:
                for name in names: z.writestr(name, picture())
            stream.seek(0)
            with zipfile.ZipFile(stream) as z:
                with self.assertRaises(ValueError): checked_infos(z)

    def test_source_output_overlap_rejected(self):
        with self.assertRaises(ValueError):
            build_plan(TaskSpec(str(self.source), str(self.source / 'output'), str(self.work)))

    def test_modified_manifest_cannot_escape_job_cache(self):
        self.archive()
        plan = build_plan(self.spec())
        plan['books'][0]['id'] = '../../outside'
        with self.assertRaisesRegex(ValueError, '编号'): run_plan(plan)
        self.assertFalse(self.work.exists())

    def test_exact_archive_size_split(self):
        self.archive()
        page_size = max(len(picture(color)) for color in ['red', 'green', 'blue'])
        limit = page_size + 22 + 76 + 2 * len('00001.png')
        plan = run_plan(build_plan(self.spec(conversion=ConversionOptions(mode='preserve'), split_bytes=limit)))
        artifacts = plan['results']['book-00001']['artifacts']
        self.assertTrue(all(Path(a['path']).stat().st_size <= limit for a in artifacts))
        self.assertEqual(len(artifacts), 3)

    def test_lossless_alpha_and_budget(self):
        image = Image.new('RGBA', (100, 100), (20, 40, 60, 80))
        data, size, policy, resized = compress_image(image, ConversionOptions(mode='lossless'))
        with Image.open(io.BytesIO(data)) as result:
            self.assertEqual(result.convert('RGBA').getpixel((50, 50)), (20, 40, 60, 80))
        self.assertFalse(resized)
        noise = Image.effect_noise((256, 256), 100).convert('RGB')
        result, size, policy, resized = compress_image(noise, ConversionOptions(max_bytes=1000))
        self.assertLessEqual(len(result), 1000)
        self.assertTrue(resized)
        with self.assertRaises(ValueError): compress_image(noise, ConversionOptions(max_bytes=1000, allow_resize=False))

    def test_staged_page_reused_with_hash(self):
        self.archive()
        page = build_plan(self.spec())['books'][0]['pages'][0]
        from dataclasses import asdict
        target = self.root / 'staged.webp'
        first = process_page(page, target, asdict(ConversionOptions()))
        second = process_page(page, target, asdict(ConversionOptions()))
        self.assertTrue(second['resumed'])
        self.assertEqual(first['output_sha256'], second['output_sha256'])


if __name__ == '__main__': unittest.main()
