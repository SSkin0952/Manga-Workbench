package com.local.mangareader

import com.local.mangareader.data.*
import org.junit.Assert.*
import org.junit.Test

class LibrarySearchTest {
    private val root = "root"
    private val folder = Comic("category", root, "分类", "分类", 0, 0, parent = root, kind = "folder")
    private val direct = Comic("root-zip", root, "漫画 第一卷", "漫画 第一卷.ZIP", 1, 1, parent = root)
    private val nested = Comic("nested", root, "Target 第二卷", "分类/Target 第二卷.cbz", 1, 1, parent = folder.uri)
    private val deeper = nested.copy(uri = "deeper", relativePath = "分类/章节/Target3.zip", parent = "chapter")
    private val sibling = nested.copy(uri = "sibling", relativePath = "分类2/Target4.zip", parent = "other-category")
    private val foreign = direct.copy(uri = "foreign", root = "other-library", relativePath = "Target.zip")
    private val books = listOf(folder, direct, nested, deeper, sibling, foreign)

    @Test fun rootArchiveMatchesFullFilenameWithWhitespaceAndCase() {
        assertEquals(listOf(direct), filterLibrary(books, root, null, "  第一卷.zip  "))
    }
    @Test fun nestedArchivesMatchFilenameAtAllDepths() {
        assertEquals(listOf(nested, deeper, sibling), filterLibrary(books, root, null, "target"))
    }
    @Test fun folderSearchKeepsItsOwnSubtree() {
        assertEquals(listOf(nested, deeper), filterLibrary(books, root, folder, "target"))
    }
    @Test fun containerNameDoesNotMatchUnrelatedArchiveFilenames() {
        assertEquals(listOf(folder), filterLibrary(books, root, null, "分类"))
    }
    @Test fun blankSearchRestoresDirectChildren() {
        assertEquals(listOf(folder, direct), filterLibrary(books.filter { it.root == root }, root, null, "  "))
        assertEquals(listOf(nested), filterLibrary(books, root, folder, ""))
    }
    @Test fun importedArchiveIsSearchableWithoutASelectedRoot() {
        val imported = direct.copy(uri = "imported", root = "", parent = "")
        assertEquals(listOf(imported), filterLibrary(listOf(imported), "", null, ".zip"))
    }
}
