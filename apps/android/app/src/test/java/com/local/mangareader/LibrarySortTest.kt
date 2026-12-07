package com.local.mangareader

import com.local.mangareader.data.*
import org.junit.Assert.*
import org.junit.Test

class LibrarySortTest {
    @Test fun allSixOrdersUseArchiveMetadataAndKeepFoldersFirst() {
        fun book(name: String, size: Long, added: Long) = Comic(name, "", name, name, size, 0, addedAt = added)
        val one = book("Book 1", 20, 30)
        val two = book("Book 2", 50, 20)
        val ten = book("Book 10", 3, 10)
        val folder = book("Images", 0, 0).copy(kind = "folder")
        val input = listOf(two, folder, ten, one)
        for ((field, expected) in listOf(LibrarySort.NAME to listOf(one, two, ten),
            LibrarySort.ADDED to listOf(ten, two, one), LibrarySort.SIZE to listOf(ten, one, two))) {
            assertEquals(listOf(folder) + expected, sortComics(input, field, false))
            assertEquals(listOf(folder) + expected.reversed(), sortComics(input, field, true))
        }
    }
}
