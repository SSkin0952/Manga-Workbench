package com.local.mangareader.data

import com.local.mangareader.archive.NaturalOrder

enum class LibrarySort(val label: String) { NAME("名称"), ADDED("加入日期"), SIZE("文件大小") }

fun sortComics(books: List<Comic>, field: LibrarySort, descending: Boolean): List<Comic> {
    val folders = books.filter { it.isFolder }.sortedWith { a, b -> NaturalOrder.compare(a.title, b.title) }
    val comparator = Comparator<Comic> { a, b ->
        val primary = when (field) {
            LibrarySort.NAME -> NaturalOrder.compare(a.title, b.title)
            LibrarySort.ADDED -> a.addedAt.compareTo(b.addedAt)
            LibrarySort.SIZE -> a.bytes.compareTo(b.bytes)
        }
        if (primary != 0) primary else NaturalOrder.compare(a.title, b.title)
    }
    return folders + books.filterNot { it.isFolder }.sortedWith(if (descending) comparator.reversed() else comparator)
}
