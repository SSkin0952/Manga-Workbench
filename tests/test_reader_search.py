from pathlib import Path
import queue
import sys
import tempfile
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / '_runtime')]
from manga_workbench.desktop.reader import Reader, scan_archives, scan_library


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.direct = self.root / '漫画 第一卷.ZIP'
        self.nested = self.root / '分类' / '无关目录' / 'Target 第2卷.cbz'
        for path in [self.direct, self.nested, self.root / '.hidden' / 'Target.zip',
                     self.root / '分类' / '.private.zip', self.root / 'Target.txt']:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

    def reader(self):
        reader = Reader.__new__(Reader)
        reader.items = scan_library(self.root)
        reader.location = reader.base = self.root
        reader.archive_index = scan_archives(self.root)
        reader.archive_index_pending = False
        reader.archive_index_error = ''
        reader.search = Mock()
        reader.search.get.return_value = 'target'
        reader.sort_field = Mock(); reader.sort_field.get.return_value = '名称'
        reader.sort_order = Mock(); reader.sort_order.get.return_value = '升序'
        for name in ['shelf_canvas', 'library_title', 'directory_text', 'shelf_info', 'render_shelf']:
            setattr(reader, name, Mock())
        return reader

    def test_index_includes_root_and_nested_archives_only(self):
        self.assertEqual(set(scan_archives(self.root)), {self.direct, self.nested})

    def test_nested_archive_matches_filename_not_container(self):
        reader = self.reader()
        reader.filter_library()
        self.assertEqual(reader.filtered, [self.nested])

    def test_root_filename_and_extension_match_case_insensitively(self):
        reader = self.reader()
        reader.search.get.return_value = ' 第一卷.zip '
        reader.filter_library()
        self.assertEqual(reader.filtered, [self.direct])

    def test_clearing_search_restores_current_shelf(self):
        reader = self.reader()
        reader.filter_library()
        reader.search.get.return_value = ''
        reader.filter_library()
        self.assertIn(self.direct, reader.filtered)
        self.assertIn(self.root / '分类', reader.filtered)
        self.assertNotIn(self.nested, reader.filtered)

    def test_direct_match_is_not_duplicated_by_index(self):
        reader = self.reader()
        reader.search.get.return_value = '漫画'
        reader.filter_library()
        self.assertEqual(reader.filtered, [self.direct])

    def test_cancelled_scan_stops(self):
        self.assertEqual(scan_archives(self.root, cancelled=lambda: True), [])

    def test_stale_directory_result_is_ignored(self):
        reader = self.reader()
        reader.results = queue.Queue()
        reader.results.put(('archives', (1, self.root), [self.nested], None))
        reader.shelf_generation = 2
        reader.closed = True
        reader.filter_library = Mock()
        original = reader.archive_index
        reader.poll()
        self.assertIs(reader.archive_index, original)
        reader.filter_library.assert_not_called()


if __name__ == '__main__': unittest.main()
