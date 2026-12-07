package com.local.mangareader.data

/** Search display filenames (including ZIP/CBZ suffixes) within the current subtree. */
fun filterLibrary(books: List<Comic>, activeRoot: String, folder: Comic?, query: String): List<Comic> {
    val term = query.trim()
    val parent = folder?.uri ?: activeRoot
    return books.filter { comic ->
        if (term.isEmpty()) {
            (comic.parent == parent && (folder == null || comic.uri != parent)) ||
                (folder == null && comic.root.isEmpty())
        } else {
            val inLibrary = comic.root == activeRoot || comic.root.isEmpty()
            val inFolder = folder == null || comic.parent == parent ||
                (folder.relativePath.isNotEmpty() && comic.relativePath.startsWith(folder.relativePath + '/'))
            val filename = comic.relativePath.substringAfterLast('/').ifEmpty { comic.title }
            inLibrary && inFolder && (filename.contains(term, ignoreCase = true) || comic.title.contains(term, ignoreCase = true))
        }
    }
}
