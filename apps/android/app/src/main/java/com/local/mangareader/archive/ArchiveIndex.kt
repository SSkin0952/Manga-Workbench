package com.local.mangareader.archive

import java.util.Locale
import java.util.zip.ZipFile

/** Arbitrary-length numeric chunks: no Int overflow for filenames with long IDs. */
object NaturalOrder : Comparator<String> {
    private val chunks = Regex("[0-9]+|[^0-9]+")
    override fun compare(a: String, b: String): Int {
        val aa = chunks.findAll(a.lowercase(Locale.ROOT)).map { it.value }.toList()
        val bb = chunks.findAll(b.lowercase(Locale.ROOT)).map { it.value }.toList()
        for (i in 0 until minOf(aa.size, bb.size)) {
            val x = aa[i]; val y = bb[i]
            val result = if (x[0] in '0'..'9' && y[0] in '0'..'9') {
                val nx = x.trimStart('0').ifEmpty { "0" }
                val ny = y.trimStart('0').ifEmpty { "0" }
                nx.length.compareTo(ny.length).takeIf { it != 0 } ?: nx.compareTo(ny)
            } else x.compareTo(y)
            if (result != 0) return result
        }
        return aa.size.compareTo(bb.size).takeIf { it != 0 } ?: a.compareTo(b)
    }
}

object ArchiveIndex {
    private val extensions = setOf("webp", "jpg", "jpeg", "png", "gif", "bmp")
    fun entries(zip: ZipFile): List<String> = zip.entries().asSequence().filter { entry ->
        !entry.isDirectory && entry.name.substringAfterLast('.', "").lowercase(Locale.ROOT) in extensions &&
            entry.name.split('/').none { it.startsWith('.') || it == "__MACOSX" }
    }.map { it.name }.sortedWith(NaturalOrder).toList()
}
